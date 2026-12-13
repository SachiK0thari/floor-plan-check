.PHONY: setup test lint format train-seg ingest-code validate-rules budget baselines eval eval-explain eval-explain-extend eval-explain-report api up web demo public-demo image mcp

# Targets that belong to a later milestone fail loudly instead of doing nothing.
define NOT_YET
	@echo "make $@: not implemented yet (milestone $(1), see docs/PROJECT_SPEC.md §15)"; exit 1
endef

setup:
	uv sync

# The coverage gate lives here, not in pytest's default options, so running one test file
# with plain pytest does not trip it. Line and branch coverage of plancheck/ (pyproject.toml).
COVERAGE_MIN := 90

test:
	uv run python -m pytest --cov --cov-fail-under=$(COVERAGE_MIN)

lint:
	uv run python -m ruff check .
	uv run python -m ruff format --check .
	uv run python -m mypy

format:
	uv run python -m ruff check --fix .
	uv run python -m ruff format .

validate-rules:
	uv run python -m plancheck.compliance.registry

budget:
	uv run python -m plancheck.evaluation.budget

train-seg:
	$(call NOT_YET,M3)

api up:
	$(call NOT_YET,M6)

web:
	uv run python -m plancheck.web

ingest-code baselines:
	$(call NOT_YET,M8)

eval:
	uv run python -m plancheck.evaluation.validate
	uv run python -m plancheck.evaluation.explain_eval check

# Calls the language model (OPENROUTER_API_KEY), then rewrites eval/rag/citation_labels.yaml,
# keeping every label already given, and eval/reports/explanation-eval.md.
eval-explain:
	uv run python -m plancheck.evaluation.explain_eval run --runs 3

# After a rule or plan change: measures only the prompts the saved runs lack (calls the model).
eval-explain-extend:
	uv run python -m plancheck.evaluation.explain_eval extend

# Recomputes the explanation report from the saved runs and the labels. No model call.
eval-explain-report:
	uv run python -m plancheck.evaluation.explain_eval report

demo:
	uv run python -m plancheck.demo

# The checks as tools for an AI assistant, over MCP on standard input and output (docs/mcp.md).
mcp:
	uv run --extra mcp python -m plancheck.mcp_server

# The public, sample-only demo at http://127.0.0.1:8080, from freshly checked samples.
public-demo:
	folder=$$(mktemp -d) && uv run python -m plancheck.public_demo prepare $$folder && \
		uv run python -m plancheck.public_demo serve $$folder

# The demo's container image, for the processor type Cloud Run uses (docs/deployment.md).
image:
	docker build --platform linux/amd64 -t plancheck-demo .
