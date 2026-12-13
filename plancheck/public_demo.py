"""The public, sample-only web demo (docs/IMPROVEMENT_PLAN.md, demo-first route, stage 5).

``prepare`` builds a folder of saved synthetic projects: it runs the checks on each sample
and attaches explanations from the author-labelled measurement, without calling a model.
``serve`` publishes that folder read-only.

This is a separate server, not a setting of ``plancheck.web``. That one accepts uploads,
lists every saved project and can spend the OpenRouter credit, so it stays on the loopback
address. Here only the routes listed in ``PublicDemoHandler`` exist, nothing a visitor does
is stored, and no API key is read.
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import signal
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import yaml

from plancheck.config import load_config
from plancheck.evaluation.plans import review_plans, sample_office_plan
from plancheck.export.dxf import export_dxf
from plancheck.jurisdiction.proposal import ProjectSettings
from plancheck.local_projects import DOWNLOADS, LocalProject, LocalProjects, SaveRequest
from plancheck.model.types import BuildingModel
from plancheck.rag.client import LLMError
from plancheck.rag.explain import prompt_hash
from plancheck.web import ROOT, Handler, RunRequest

LABELS = ROOT / "eval" / "rag" / "citation_labels.yaml"
# Set on the page's root element, so it is laid out as the demo before any script runs.
PAGE_MARKER = '<html lang="en">'
DEMO_MARKER = '<html lang="en" data-public-demo>'
MAX_BODY_BYTES = 1_000
BUSY_AFTER_S = 10.0

log = logging.getLogger("plancheck.public_demo")


def samples() -> dict[str, BuildingModel]:
    """The published plans, in the order the page lists them. All are synthetic."""
    fixtures = review_plans()
    return {
        "Seven-room office": sample_office_plan(),
        "Narrow corridor": fixtures["narrow"],
        "Room with missing door data": fixtures["missing"],
    }


def sample_settings() -> ProjectSettings:
    """Settings for a plan that has no real site. The authority is named as an example."""
    return ProjectSettings(
        country="US",
        region="Synthetic example",
        authority="Synthetic example, not a real authority",
        permit_date=date(2026, 1, 1),
        confirmed=True,
        ada_reference=True,
        facility_type="commercial_facility",
        work_type="new",
    )


class SavedExplanations:
    """Answers prompts from the labelled measurement instead of calling a model.

    The first measured run gives one explanation per prompt. One that the author labelled
    unsupported is withheld, and the finding is then counted as unexplained. A prompt the
    measurement does not hold stops the build: it means a rule or a sample has changed
    since the explanations were measured (``make eval-explain-extend``).
    """

    def __init__(self, labels: Path = LABELS) -> None:
        data = yaml.safe_load(labels.read_text(encoding="utf-8"))
        self.service = str(load_config("explain")["service"])
        self.model_id = str(data["model"])
        self._items = {
            item["prompt_hash"]: item
            for item in data["items"]
            if item["run"] == 1 and item.get("current", True)
        }

    def complete(self, system: str, user: str) -> str:
        item = self._items.get(prompt_hash(self.model_id, user))
        if item is None or item["label"] is None:
            raise ValueError("A sample finding has no labelled explanation in the measurement")
        if item["label"] != "supported":
            raise LLMError("withheld: the author labelled this explanation unsupported")
        return str(item["template"])


def prepare(folder: Path) -> list[LocalProject]:
    """Run the checks on every sample and save the results, reports and explanations."""
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty; choose a new folder")
    store = LocalProjects(folder)
    client = SavedExplanations()
    prepared = []
    with tempfile.TemporaryDirectory() as scratch:
        for name, model in samples().items():
            path = export_dxf(model, Path(scratch) / f"{name.lower().replace(' ', '-')}.dxf")
            drawing = store.upload(path.name, path.read_bytes())
            project = store.save(
                SaveRequest(name=name, settings=sample_settings(), upload_id=drawing.id)
            )
            project = store.run(project.id, project.revision)
            assert project.check_results is not None
            prepared.append(store.explain(project.id, project.check_results.id, client))
    return prepared


def run_again(store: LocalProjects, project: LocalProject, revision: int) -> float:
    """Run the checks on a saved sample in a scratch copy. Returns the seconds taken.

    The same code runs as for a user's own drawing. The published results are left alone:
    the new report must equal the published one, so its downloads and explanations apply.
    """
    if project.drawing is None or project.check_results is None:
        raise RuntimeError("a published sample has no drawing or results")
    with tempfile.TemporaryDirectory() as scratch:
        copy = LocalProjects(Path(scratch))
        (copy.folder / "uploads").mkdir()
        shutil.copy(
            store.folder / "uploads" / project.drawing.id,
            copy.folder / "uploads" / project.drawing.id,
        )
        shutil.copy(store.folder / f"{project.id}.json", copy.folder)
        started = time.perf_counter()
        fresh = copy.run(project.id, revision)
        seconds = time.perf_counter() - started
    if fresh.check_results is None or fresh.check_results.report != project.check_results.report:
        raise RuntimeError(f"{project.name}: the new run differs from the published results")
    return seconds


class PublicDemoServer(ThreadingHTTPServer):
    """Serves one prepared folder. Loading it at startup fails early if it is unusable."""

    daemon_threads = True

    def __init__(self, address: tuple[str, int], folder: Path) -> None:
        self.store = LocalProjects(folder)
        order = list(samples())
        published = sorted(self.store.list(), key=lambda p: order.index(p.name))
        if [p.name for p in published] != order:
            raise ValueError(f"{folder} does not hold the prepared samples; run prepare first")
        self.projects = {p.id: p for p in published}
        self.run_lock = threading.Lock()  # one check run at a time
        super().__init__(address, PublicDemoHandler)

    def server_bind(self) -> None:
        TCPServer.server_bind(self)  # no reverse DNS lookup at startup
        self.server_name = str(self.server_address[0])
        self.server_port = self.server_address[1]


class RequestError(Exception):
    """A request that is refused, with text that is safe to show."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class PublicDemoHandler(Handler):
    """Read-only routes and one check run. Anything not listed here is not found."""

    server: PublicDemoServer
    timeout = 30  # seconds a connection may stay silent

    def log_message(self, format: str, *args: object) -> None:
        log.info(format % args)

    def _answer(self, respond: Callable[[str], None]) -> None:
        """Send ``respond``'s reply, or an error that reveals nothing about the server."""
        path = urlsplit(self.path).path
        try:
            respond(path)
        except RequestError as error:
            self.reply({"error": error.message}, error.status)
        except (ConnectionError, TimeoutError):
            self.close_connection = True  # the visitor left; there is no one to answer
        except Exception:
            reference = uuid4().hex[:8]
            log.exception("request failed, reference %s", reference)
            self.reply({"error": f"Internal error (reference {reference})."}, 500)

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def _get(self, path: str) -> None:
        if path == "/":
            page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
            if PAGE_MARKER not in page:
                raise RuntimeError("web/index.html no longer holds the demo marker")
            page = page.replace(PAGE_MARKER, DEMO_MARKER, 1)
            self.send_bytes(page.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/app.js":
            self.send_bytes(
                (ROOT / "web" / "app.js").read_bytes(), "text/javascript; charset=utf-8"
            )
        elif path == "/api/health":
            self.reply({"status": "ok", "samples": len(self.server.projects)})
        elif path == "/api/projects":
            self.reply([p.model_dump(mode="json") for p in self.server.projects.values()])
        elif path.startswith("/api/download/"):
            self._download(path)
        else:
            raise RequestError(404, "Not found")

    def _download(self, path: str) -> None:
        try:
            project_id, run_id, filename = path.removeprefix("/api/download/").split("/")
            project = self.server.projects[UUID(project_id)]
            run = UUID(run_id)
        except (ValueError, KeyError):
            raise RequestError(404, "Not found") from None
        results = project.check_results
        if results is None or results.id != run or filename not in DOWNLOADS:
            raise RequestError(404, "Not found")
        saved = self.server.store.download(project.id, run, filename)
        self.send_bytes(saved.read_bytes(), DOWNLOADS[filename], filename)

    def _post(self, path: str) -> None:
        if path != "/api/run":
            raise RequestError(404, "Not found. This demo does not accept drawings or changes.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY_BYTES:
                raise ValueError("body size")
            request = RunRequest.model_validate_json(self.rfile.read(length))
        except ValueError:
            raise RequestError(400, "Invalid request") from None
        project = self.server.projects.get(request.id)
        if project is None or project.revision != request.revision:
            raise RequestError(404, "Sample not found. Reload the page.")
        if not self.server.run_lock.acquire(timeout=BUSY_AFTER_S):
            raise RequestError(503, "The demo is busy. Try again in a moment.")
        try:
            seconds = run_again(self.server.store, project, request.revision)
        finally:
            self.server.run_lock.release()
        self.reply(project.model_dump(mode="json") | {"run_seconds": round(seconds, 3)})


class JsonLines(logging.Formatter):
    """One JSON object per line, with the field names Google Cloud Logging reads."""

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.exc_info:
            message += "\n" + self.formatException(record.exc_info)
        return json.dumps({"severity": record.levelname, "message": message})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare", help="run the checks and save the samples")
    build.add_argument("folder", type=Path)
    publish = commands.add_parser("serve", help="serve a prepared folder read-only")
    publish.add_argument("folder", type=Path)
    publish.add_argument("--host", default="127.0.0.1")
    publish.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if args.command == "prepare":
        for project in prepare(args.folder):
            print(f"Prepared: {project.name}")
        return
    output = logging.StreamHandler(sys.stdout)
    output.setFormatter(JsonLines())
    logging.basicConfig(level=logging.INFO, handlers=[output])
    server = PublicDemoServer((args.host, args.port), args.folder)
    # A container's main process ignores SIGTERM unless it handles it, and would be killed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log.info("PlanCheck public demo on http://%s:%s", args.host, server.server_port)
    server.serve_forever()


if __name__ == "__main__":
    main()
