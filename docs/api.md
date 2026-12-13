# HTTP API

PlanCheck has two web servers, both built on Python's `http.server`, and both speak JSON. There is no authentication, because neither is meant to be reachable by anyone else: the local server answers only on `127.0.0.1`, and the public demo can change nothing.

| Server | Start | Address | What it can do |
|---|---|---|---|
| Local review ([`plancheck/web.py`](../plancheck/web.py)) | `make web` | http://127.0.0.1:8000 | Upload drawings, save projects, run checks, call the language model, download outputs |
| Public demo ([`plancheck/public_demo.py`](../plancheck/public_demo.py)) | `make public-demo` | http://127.0.0.1:8080 | Show three synthetic samples and run their checks again. No uploads, nothing stored, no model call |

The same checks are offered to AI assistants over MCP; see [mcp.md](mcp.md).

## Local review server

**Who may call it.** A request whose `Host` header is not `127.0.0.1` or `localhost` gets 403, and so does a request whose `Origin` header names another site. This stops another web page in the same browser from driving the server.

**Errors.** Every error is `{"error": "<message>"}`.

| Status | Meaning |
|---|---|
| 400 | The request can be fixed by the caller: malformed JSON, a field that fails validation (the message names the field, not the value), a stale run, an unsupported drawing. |
| 403 | Not a loopback request, or a cross-origin one. |
| 404 | No such route, project, run or file. |
| 502 | The explanation service failed or no API key is set. The message says which. |
| 500 | A fault in PlanCheck. The message is `Internal error (reference abcd1234).` and nothing else; the traceback is in the server log under the same reference. |

### `GET /`, `GET /app.js`

The page and its script. The page reads `?project=<id>` itself to reopen a saved project.

### `GET /api/projects`

Every saved project, as a list of `LocalProject` objects:

```json
{
  "id": "6f1c…",
  "name": "Untitled plan",
  "settings": { "country": "US", "region": "…", "authority": "…", "permit_date": "2026-01-01",
                "confirmed": true, "ada_reference": true, "facility_type": "commercial_facility",
                "work_type": "new", "occupancy": "", "sprinklered": null,
                "scale_mm_per_point": null, "site_address": "", "city": "" },
  "drawing": { "id": "<sha256>.dxf", "name": "source.dxf", "sha256": "…", "evidence": { … } },
  "revision": 3,
  "status": "complete",
  "requires_new_run": false,
  "check_results": { "id": "…", "revision": 3, "source_sha256": "…",
                     "report": { "findings": [ … ], "group_findings": [ … ], "coverage": { … } },
                     "explanations": null },
  "error": null
}
```

`status` is one of `draft`, `ready`, `processing`, `complete` or `error`. A failed run sets `error` to its reason.

### `GET /api/authorities`

The adoption records on file (`configs/jurisdictions/`), used for the authority list on the page.

### `GET /api/explainer`

Whether explanations are available, and from which service and model. The key itself is never returned.

```json
{ "available": true, "service": "OpenRouter (openrouter.ai)",
  "model": "deepseek/deepseek-v4.1-flash-1017", "key_name": "OPENROUTER_API_KEY" }
```

### `POST /api/extract`

Upload a drawing and read location hints from its text. The body is at most 20 MB.

```json
{ "name": "source.dxf", "data": "<the file, base64>" }
```

Only `.pdf` and `.dxf` are accepted. The reply gives the stored drawing's id, the text evidence found (each item with its page and position), and a proposed set of location fields. Nothing in the proposal is confirmed: the user confirms it with `/api/save`.

```json
{ "upload_id": "<sha256>.dxf", "extraction": { … }, "proposal": { "settings": { … }, "matched_slugs": [], "conflicts": [], "notes": [] } }
```

### `POST /api/save`

Create a project, or save a new revision of one. Any change to the settings or the drawing marks earlier results stale.

```json
{ "id": null, "name": "Clinic ground floor", "upload_id": "<sha256>.dxf",
  "settings": { "country": "US", "region": "…", "authority": "…", "permit_date": "2026-01-01",
                "confirmed": true, "ada_reference": true,
                "facility_type": "commercial_facility", "work_type": "new" } }
```

`confirmed` may be `true` only when country, region, authority and permit date are all filled in. Replies with the saved `LocalProject`.

### `POST /api/run`

Run the ADA reference checks on a saved revision.

```json
{ "id": "6f1c…", "revision": 3 }
```

Runs only when the revision is the latest, the location is confirmed, `ada_reference` is set and a supported drawing is saved; otherwise 400 with the reason. Replies with the `LocalProject`, whose `check_results.report` holds every finding.

### `POST /api/explain`

Have the language model explain the findings of a run that need attention (`fail`, `borderline`, `unknown`).

```json
{ "id": "6f1c…", "run_id": "…" }
```

This sends each finding's check name, verdict, slot names and its rule file's quotes to the service in [`configs/explain.yaml`](../configs/explain.yaml). It sends no element id, room label, address or number. Calls are spaced to at most 120 a minute and retried with backoff after HTTP 429 or 5xx ([`plancheck/net.py`](../plancheck/net.py)). Replies with the `LocalProject`, with `check_results.explanations` filled in.

### `GET /api/download/{project_id}/{run_id}/{file}`

One output of the current run. `file` is one of `report.html`, `report.md`, `plan.svg`, `run.json`, `model.ifc`, `model.dxf`, `model.glb` or `issues.bcfzip`. A stale run gives 400.

## Public demo server

Only these routes exist; anything else is 404.

| Route | Reply |
|---|---|
| `GET /`, `GET /app.js` | The same page, laid out as the demo |
| `GET /api/health` | `{"status": "ok", "samples": 3}` |
| `GET /api/projects` | The three sample projects, as above |
| `GET /api/download/{project_id}/{run_id}/{file}` | One output of a sample's run |
| `POST /api/run` | `{"id": …, "revision": …}` (at most 1,000 bytes). Runs the sample's checks again in a scratch copy, which must reproduce the published report. Replies with the project and `run_seconds`. One run at a time: 503 if another has held the lock for 10 s |

Errors never carry internal detail: a fault is `Internal error (reference …).`, logged as one JSON line per event in the format Google Cloud Logging reads.
