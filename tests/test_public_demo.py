"""The public demo: only sample plans, only read-only routes, and no model calls."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import yaml

from plancheck import public_demo, web
from plancheck.compliance.verdict import Verdict
from plancheck.local_projects import DOWNLOADS, LocalProject
from plancheck.public_demo import (
    DEMO_MARKER,
    LABELS,
    MAX_BODY_BYTES,
    PublicDemoServer,
    SavedExplanations,
    prepare,
    samples,
)


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("demo") / "samples"
    prepare(path)
    return path


@pytest.fixture
def server(folder: Path) -> Iterator[PublicDemoServer]:
    running = PublicDemoServer(("127.0.0.1", 0), folder)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield running
    running.shutdown()
    running.server_close()
    thread.join()


def ask(
    server: PublicDemoServer, method: str, path: str, body: str | None = None
) -> tuple[int, bytes]:
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    try:
        # A public host name, which the local server refuses.
        connection.request(method, path, body, {"Host": "plancheck-demo.example.com"})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def run_body(project: LocalProject) -> str:
    return json.dumps({"id": str(project.id), "revision": project.revision})


def test_every_explanation_shown_was_labelled_supported(server: PublicDemoServer) -> None:
    items = yaml.safe_load(LABELS.read_text(encoding="utf-8"))["items"]
    supported = {(i["prompt_hash"], i["template"]) for i in items if i["label"] == "supported"}
    needing_attention = {Verdict.FAIL, Verdict.BORDERLINE, Verdict.UNKNOWN}
    for project in server.projects.values():
        assert project.check_results is not None
        saved = project.check_results.explanations
        assert saved is not None
        assert saved.explanations
        assert all((e.prompt_hash, e.template) in supported for e in saved.explanations)
        # A finding that needs attention is either explained or counted as unexplained.
        wanted = [
            number
            for number, finding in enumerate(project.check_results.report.findings, start=1)
            if finding.verdict in needing_attention
        ]
        assert sorted([e.finding for e in saved.explanations] + saved.unexplained) == wanted
        assert all("withheld" in error for error in saved.service_errors)


def test_a_prompt_that_was_never_measured_stops_the_build() -> None:
    with pytest.raises(ValueError, match="no labelled explanation"):
        SavedExplanations().complete("system", "a finding no measurement holds")


def test_prepare_keeps_an_existing_folder_untouched(tmp_path: Path) -> None:
    (tmp_path / "mine.txt").write_text("keep")
    with pytest.raises(ValueError, match="not empty"):
        prepare(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["mine.txt"]


def test_server_refuses_a_folder_without_the_samples(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="run prepare first"):
        PublicDemoServer(("127.0.0.1", 0), tmp_path)


def test_page_health_projects_and_downloads(server: PublicDemoServer) -> None:
    status, page = ask(server, "GET", "/?project=anything")
    assert status == 200
    assert DEMO_MARKER.encode() in page
    assert ask(server, "GET", "/app.js")[0] == 200
    assert json.loads(ask(server, "GET", "/api/health")[1]) == {"status": "ok", "samples": 3}
    listed = json.loads(ask(server, "GET", "/api/projects")[1])
    assert [p["name"] for p in listed] == list(samples())
    for project in listed:
        for filename in DOWNLOADS:
            path = f"/api/download/{project['id']}/{project['check_results']['id']}/{filename}"
            status, data = ask(server, "GET", path)
            assert status == 200
            assert data


def test_run_gives_the_published_results_and_stores_nothing(
    server: PublicDemoServer, folder: Path
) -> None:
    before = {p: p.stat().st_mtime_ns for p in folder.rglob("*")}
    for project in server.projects.values():
        status, data = ask(server, "POST", "/api/run", run_body(project))
        assert status == 200
        result: dict[str, Any] = json.loads(data)
        assert result.pop("run_seconds") > 0
        assert result == project.model_dump(mode="json")
    assert {p: p.stat().st_mtime_ns for p in folder.rglob("*")} == before


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/extract"),
        ("POST", "/api/save"),
        ("POST", "/api/explain"),
        ("GET", "/api/explainer"),
        ("GET", "/api/authorities"),
        ("GET", "/.env"),
        ("GET", "/../.env"),
        ("GET", "/api/download/not-an-id/not-an-id/run.json"),
        ("GET", "/api/download/../../.env"),
    ],
)
def test_other_routes_do_not_exist(server: PublicDemoServer, method: str, path: str) -> None:
    assert ask(server, method, path, "{}" if method == "POST" else None)[0] == 404


def test_download_needs_the_published_run_and_a_listed_file(server: PublicDemoServer) -> None:
    project = next(iter(server.projects.values()))
    assert project.check_results is not None
    run = project.check_results.id
    for path in (
        f"{project.id}/{uuid4()}/run.json",
        f"{uuid4()}/{run}/run.json",
        f"{project.id}/{run}/project.json",
    ):
        assert ask(server, "GET", f"/api/download/{path}")[0] == 404


def test_bad_run_requests_are_refused(server: PublicDemoServer) -> None:
    project = next(iter(server.projects.values()))
    assert ask(server, "POST", "/api/run", "{bad")[0] == 400
    assert ask(server, "POST", "/api/run")[0] == 400
    assert ask(server, "POST", "/api/run", " " * (MAX_BODY_BYTES + 1))[0] == 400
    unknown = json.dumps({"id": str(uuid4()), "revision": 1})
    assert ask(server, "POST", "/api/run", unknown)[0] == 404
    stale = json.dumps({"id": str(project.id), "revision": project.revision + 1})
    assert ask(server, "POST", "/api/run", stale)[0] == 404


def test_a_second_run_waits_and_is_then_turned_away(
    server: PublicDemoServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(public_demo, "BUSY_AFTER_S", 0.05)
    project = next(iter(server.projects.values()))
    with server.run_lock:
        assert ask(server, "POST", "/api/run", run_body(project))[0] == 503
        # Reading is not blocked by a run.
        assert ask(server, "GET", "/api/health")[0] == 200
    assert ask(server, "POST", "/api/run", run_body(project))[0] == 200


def test_an_unexpected_error_is_logged_but_not_shown(
    server: PublicDemoServer, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: object) -> float:
        raise RuntimeError("private detail /app/secret")

    monkeypatch.setattr(public_demo, "run_again", broken)
    project = next(iter(server.projects.values()))
    status, data = ask(server, "POST", "/api/run", run_body(project))
    assert status == 500
    assert b"private detail" not in data
    reference = json.loads(data)["error"].split("reference ")[1].rstrip(").")
    assert any(reference in r.getMessage() and r.exc_info for r in caplog.records)
    assert not server.run_lock.locked()


def test_a_changed_result_is_an_error(
    server: PublicDemoServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that no longer matches the published report must not be passed off as it."""
    project = next(iter(server.projects.values()))
    assert project.check_results is not None
    report = project.check_results.report
    changed = report.model_copy(update={"findings": report.findings[1:]})
    other = project.model_copy(
        update={"check_results": project.check_results.model_copy(update={"report": changed})}
    )
    monkeypatch.setitem(server.projects, project.id, other)
    assert ask(server, "POST", "/api/run", run_body(project))[0] == 500


def test_the_local_server_still_refuses_public_host_names() -> None:
    local = web.LocalServer(("127.0.0.1", 0), web.Handler)
    thread = threading.Thread(target=local.serve_forever, daemon=True)
    thread.start()
    connection = HTTPConnection("127.0.0.1", local.server_port, timeout=10)
    try:
        connection.request("GET", "/", headers={"Host": "plancheck-demo.example.com"})
        assert connection.getresponse().status == 403
    finally:
        connection.close()
        local.shutdown()
        local.server_close()
        thread.join()
