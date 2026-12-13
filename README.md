# PlanCheck

PlanCheck turns a floor plan into a structured, editable building model (walls, doors, windows, rooms), exports it to DXF, IFC, and glTF, and checks it against the 2010 ADA Standards and the building code adopted by the project's own jurisdiction. The scope for now is India and the USA. Each finding is drawn on the plan with the measured value, the required value, and the cited section.

> **This is a design-assist tool, not a code review.** It checks a small number of provisions, and it cannot see anything that is not drawn on a floor plan. A report with no findings does not mean a design complies. The code that applies depends on the jurisdiction, the edition it adopted, and the project's permit date. Verify every result against the adopted code.

![The PlanCheck page showing a synthetic office plan with two failing doors and one borderline door marked on the drawing, beside the findings table](docs/images/findings-on-plan.png)

*A synthetic seven-room sample (`make demo`), checked against the 2010 ADA Standards. The narrow toilet-room door and the entrance fail; the office door is within its measurement uncertainty of the minimum, so it is reported as borderline, not as a pass.*

## Status

Early development. The project is built in milestones; progress, engineering rules and open decisions are in [docs/IMPROVEMENT_PLAN.md](docs/IMPROVEMENT_PLAN.md), and the full specification is in [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md).

## Measured results

Every figure here comes from a file in [eval/reports/](eval/reports/) or [training/README.md](training/README.md). Proportions carry their count and a Wilson 95% interval.

**Checks.** 748 tests pass with 91.9% line and branch coverage (90% gate); CI runs them on Python 3.11, 3.12 and 3.13. The three review fixtures, each translated, rotated and mirrored, reproduce their expected verdicts in 12 of 12 cases (75.8% to 100%), through both exact input paths (semantic DXF and tagged PDF). A [synthetic accuracy budget](eval/reports/accuracy-budget.md) gives, for each check, how much geometry and scale error it tolerates before its verdicts change.

**Explanations** ([report](eval/reports/explanation-eval.md)). A language model explains each finding that needs attention; it never decides a verdict, is never sent a number or an element id, and code fills in every value and citation.

| Measurement | Result |
|---|---|
| Distinct prompts over 316 synthetic plans (1,459 findings) | 35 |
| First outputs the validator rejected, per run (3 runs) | 0 of 35 each run (0.0% to 9.9%) |
| Injected drawing text that reached a prompt, 2 adversarial plans | none: prompts byte-identical to the clean plans, verdicts unchanged |
| Citation support, hand-labelled: prompts whose every explanation is backed by its source | 32 of 35 (77.6% to 97.0%) |

A sentence about the code is judged against the section it cites, and a sentence about what the check found against the finding the model was given. The three unsupported prompts have two causes: the model gives the wrong reason why a result is open (two prompts), or draws on an exception but cites the rule's own section (one). Both are prompt changes to make next. All 103 explanations were labelled by the author.

**Segmentation** (in progress, not yet connected to the checks). A U-Net with a ResNet-34 encoder trained on CubiCasa5K; test split, 400 plans: IoU wall 0.792, door 0.699, window 0.788, room 0.914. Temperature scaling lowers the pixel-level expected calibration error from 0.021 to 0.006. The paper's figures (wall 0.730, door 0.536, window 0.668) use a different class set, so the comparison is indicative only.

**Limits.**

- Every plan above is synthetic. No plan drawn by a person has been checked yet.
- Only seven provisions of the 2010 ADA Standards are checked. Six rule files are signed off by the author against the source text, each with stated limits ([rule verification](docs/rule_verification.md)); the door maneuvering rule is not signed yet.
- Reading scanned or ordinary drawings is not built: inputs must follow the semantic DXF or tagged-PDF convention. The segmentation model is the first step toward it.
- Local building codes cannot be run yet; no jurisdiction's adopted code is verified.
- The web page was clicked through in headless Chrome by a one-off script; there are no automated browser tests yet, and plan shapes cannot be reached with the keyboard.

## Setup

Requires Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```
make setup
make lint
make test
```

## Exact-input engineering demo

```sh
make demo
make eval
make budget
```

Open `out/demo/sample-office/dxf/report.html` for a seven-room sample with its findings
drawn on the plan. The generated folders include saved runs,
readable reports, the plan drawing, IFC, BCF, DXF and GLB from both exact input paths.
This uses three one-room synthetic fixtures pending independent author review, plus the
synthetic sample, which has no expected verdicts. The importer supports an
explicit semantic DXF/tagged-PDF convention; ordinary untagged drawings and raster
extraction remain future work. See [supported inputs and acceptance gaps](docs/exact-input-demo.md).

Ordinary PDF/DXF location text can now be extracted independently of geometry import,
with unconfirmed candidates and source-page/position evidence. See
[location evidence extraction](docs/location-evidence.md) for the command and supported labels.

## Local web page

```sh
make web
```

Open http://127.0.0.1:8000 for local drawing-location review, manual authority selection, confirmation and saved project drafts. Supported semantic DXF/tagged PDF drawings can run an explicitly selected ADA reference comparison, which shows the plan beside the findings table and offers the reports and model exports as downloads. To try it, upload `out/demo/sample-office/source.dxf`. With `OPENROUTER_API_KEY` set in `.env`, an "Explain findings" button adds a plain-language explanation to each finding that needs attention; the model writes the words and PlanCheck fills in every number and citation. OCR and local-code execution remain pending. See [location evidence](docs/location-evidence.md#local-confirmation-webpage).

## Public demo

```sh
make public-demo
```

Open http://127.0.0.1:8080 for the sample-only version of the page: three synthetic plans with their findings, saved explanations and downloads, and a button that runs the checks again. It takes no uploads, stores nothing and calls no model, so it needs no API key. `make image` builds it as a container; [deployment](docs/deployment.md) covers hosting it.

## Use from an AI assistant (MCP)

```sh
make mcp
```

An MCP server offers the checks as four read-only tools to Claude Desktop, Claude Code or another MCP client: list the checked provisions, check a sample plan, check a drawing on your computer, and read a section of the stored ADA text. The engine decides every verdict and number; the assistant only reports them. Setup and the tool reference are in [docs/mcp.md](docs/mcp.md).

## HTTP API

Both web servers speak JSON. The routes, request bodies and error codes are in [docs/api.md](docs/api.md).

## How it decides

Every pass or fail comes from a deterministic geometry check on the building model. Each measurement carries an uncertainty, and a result is only called a pass or a fail when the measurement clears the requirement by more than that uncertainty. A language model explains results and cites code text; it never decides them.

## Architecture

```mermaid
flowchart LR
    DXF["Semantic DXF or<br/>tagged vector PDF"] --> Ingest["Importers<br/>plancheck/ingest"]
    DXF --> Hints["Location hints from<br/>drawing text"]
    Address["Site address (US)"] --> Census["Census geocoder<br/>cached, retried"]
    Hints --> Confirm["User confirms location,<br/>authority, permit date,<br/>facility and work type"]
    Census --> Confirm
    Ingest --> Model["Building model<br/>walls, doors, rooms;<br/>every length with its uncertainty"]
    Confirm --> Model
    Rules["Rule files<br/>rules/ada_2010<br/>quotes matched to stored ADA text"] --> Engine
    Model --> Engine["Compliance engine<br/>one check per provision;<br/>verdicts only via verdict.py"]
    Engine --> Run["Saved check run<br/>findings + provenance"]
    Run --> Outputs["Reports, plan drawing,<br/>IFC, BCF, DXF, glTF"]
    Run --> Explain["Explanation layer<br/>model writes a slotted template"]
    Explain <--> LLM["OpenRouter<br/>rate-limited, retried"]
    Explain --> Validator{"Validator<br/>no digits, only the rule's<br/>own sections"}
    Validator -- accepted --> Outputs
    Run --> Web["Web page<br/>local and public demo"]
    Run --> MCP["MCP server<br/>tools for AI assistants"]
    Seg["Segmentation model<br/>training/ (CubiCasa5K)"] -. not connected yet .-> Ingest
```

The language model sits off to one side: it receives a finding after the verdict is fixed, never sees a number or a drawing label, and its text is rejected unless every value and citation goes through a slot that code fills in. The specification ([PROJECT_SPEC.md](docs/PROJECT_SPEC.md)) gives the design behind each box.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `uv: command not found` | Install [uv](https://docs.astral.sh/uv/). Homebrew puts it in `/opt/homebrew/bin`, which a fresh shell may not have on its `PATH`. |
| `make test` fails on coverage when you run one test file | The 90% gate is in the Makefile and applies to the whole suite. Run one file with `uv run python -m pytest tests/test_x.py`. |
| Every finding is `unknown` | The facility type, work type and permit date decide which rules apply. On the page they are under "Check inputs and PDF scale"; over MCP, pass them to `check_plan`. |
| The page says "Use the localhost address for this local service." | The local server answers only on http://127.0.0.1:8000 or http://localhost:8000, not on a network address. |
| An upload is refused, or a run fails on an ordinary drawing | Only the semantic DXF and tagged vector PDF conventions can be read; scanned and untagged drawings cannot yet. See [supported inputs](docs/exact-input-demo.md). `out/demo/sample-office/source.dxf` (from `make demo`) is a drawing that works. |
| "Results are stale or unavailable" | The project changed after its last run. Run the checks again. |
| "Explanations are off" | Set `OPENROUTER_API_KEY` in the environment or in `.env`. |
| Explanations fail with HTTP 429 | The service's rate limit, still hit after retries with backoff. Wait, or lower `requests_per_minute` in `configs/explain.yaml`. |
| "Internal error (reference abcd1234)" | A fault in PlanCheck. The terminal running `make web` has the traceback under the same reference; please report it with that log. |
| `OSError: ... Address already in use` | Another copy of the server is running on that port. Stop it, or close the other terminal. |
| `make public-demo` stops: "A sample finding has no labelled explanation" | A rule or sample changed since the explanations were measured. Run `make eval-explain-extend` and label the new prompts. |
| PlanCheck's tools do not appear in Claude Desktop | Use the full path to `uv` and an absolute `--directory` in the config, then restart Claude Desktop. Its log for the server is in `~/Library/Logs/Claude/` on macOS. See [docs/mcp.md](docs/mcp.md). |

## Licences and data

- The segmentation model is trained on [CubiCasa5K](https://zenodo.org/records/2613548) (Kalervo et al., 2019), licensed CC BY-NC-SA 4.0. The trained weights and anything else derived from the dataset are released under the same licence, for non-commercial use only. See [data sources](docs/data_sources.md).
- The International Building Code is copyrighted. This repository stores section numbers, short paraphrases, and numeric requirements, and links to the publisher for the text.
- Dependency licences are listed in [docs/dependencies.md](docs/dependencies.md).
