"""How the local server reports errors: the user's to fix (400), missing (404), the
explanation service (502), or PlanCheck's own fault (500, logged with a reference)."""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4

import pytest

from plancheck import web
from plancheck.local_projects import LocalProjects
from plancheck.rag.client import LLMError


@pytest.fixture
def connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[HTTPConnection]:
    monkeypatch.setattr(web, "STORE", tmp_path)
    server = web.LocalServer(("127.0.0.1", 0), web.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    try:
        yield client
    finally:
        client.close()
        server.shutdown()
        server.server_close()
        thread.join()


def post(client: HTTPConnection, path: str, body: object) -> tuple[int, dict[str, str]]:
    client.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
    response = client.getresponse()
    return response.status, json.loads(response.read())


def get(client: HTTPConnection, path: str) -> tuple[int, dict[str, str]]:
    client.request("GET", path)
    response = client.getresponse()
    return response.status, json.loads(response.read())


def test_a_fault_in_plancheck_is_a_500_with_a_logged_reference(
    connection: HTTPConnection, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(self: LocalProjects) -> list[object]:
        raise KeyError("internal detail /Users/someone/secret")

    monkeypatch.setattr(LocalProjects, "list", broken)
    with caplog.at_level(logging.ERROR, logger="plancheck.web"):
        status, body = get(connection, "/api/projects")
    assert status == 500
    match = re.fullmatch(r"Internal error \(reference ([0-9a-f]{8})\)\.", body["error"])
    assert match is not None
    assert "secret" not in body["error"]
    assert f"reference {match.group(1)}" in caplog.text
    assert "KeyError" in caplog.text  # the traceback is in the log


def test_a_fault_while_posting_is_a_500_too(
    connection: HTTPConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: LocalProjects, *args: object) -> object:
        raise RuntimeError("boom")

    monkeypatch.setattr(LocalProjects, "run", broken)
    status, body = post(connection, "/api/run", {"id": str(uuid4()), "revision": 1})
    assert status == 500
    assert body["error"].startswith("Internal error (reference ")


def test_an_invalid_request_names_the_field_not_the_value(connection: HTTPConnection) -> None:
    status, body = post(connection, "/api/run", {"id": "not-a-uuid", "revision": 0})
    assert status == 400
    assert body["error"].startswith("Invalid request. ")
    assert "id: " in body["error"]
    assert "revision: " in body["error"]
    assert "not-a-uuid" not in body["error"]


def test_malformed_json_is_the_users_to_fix(connection: HTTPConnection) -> None:
    connection.request("POST", "/api/run", "{not json", {"Content-Type": "application/json"})
    response = connection.getresponse()
    assert response.status == 400
    response.read()


def test_a_bad_download_path_is_a_400(connection: HTTPConnection) -> None:
    status, body = get(connection, "/api/download/too/short")
    assert status == 400
    assert body["error"] == "Invalid download path"


def test_a_missing_project_is_a_404(connection: HTTPConnection) -> None:
    status, body = post(connection, "/api/run", {"id": str(uuid4()), "revision": 1})
    assert status == 404
    assert "not found" in body["error"]


def test_an_explanation_service_failure_is_a_502_with_its_reason(
    connection: HTTPConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable() -> object:
        raise LLMError("Explanations are off: set OPENROUTER_API_KEY in the environment or in .env")

    monkeypatch.setattr(web, "explainer", unavailable)
    status, body = post(connection, "/api/explain", {"id": str(uuid4()), "run_id": str(uuid4())})
    assert status == 502
    assert "Explanations are off" in body["error"]


def test_requests_are_logged(connection: HTTPConnection, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="plancheck.web"):
        get(connection, "/api/projects")
    assert '"GET /api/projects HTTP/1.1" 200' in caplog.text
