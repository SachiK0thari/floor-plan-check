# PlanCheck over MCP

[`plancheck/mcp_server.py`](../plancheck/mcp_server.py) offers PlanCheck's checks as tools for an AI assistant through the [Model Context Protocol](https://modelcontextprotocol.io). An assistant such as Claude Desktop or Claude Code can then list the provisions PlanCheck checks, run the checks on a drawing, and quote the code text, with every verdict and number coming from PlanCheck's engine.

The server runs on your computer and talks to the assistant over standard input and output. It opens no network port, calls no language model and needs no API key.

## Start it

The server needs the optional `mcp` extra (the official MCP Python SDK, MIT licence). `make setup` installs it with the development tools; to run it on its own:

```sh
make mcp      # uv run --extra mcp python -m plancheck.mcp_server
```

It then waits for an MCP client on standard input. You normally let the client start it, as below.

### Claude Desktop

Add this to `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS (`%APPDATA%\Claude\claude_desktop_config.json` on Windows), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "plancheck": {
      "command": "/opt/homebrew/bin/uv",
      "args": [
        "--directory", "/absolute/path/to/floor-plan-check",
        "run", "--extra", "mcp", "python", "-m", "plancheck.mcp_server"
      ]
    }
  }
}
```

Use the full path that `which uv` prints for `command`: Claude Desktop does not read your shell's `PATH`.

### Claude Code

```sh
claude mcp add plancheck -- uv --directory /absolute/path/to/floor-plan-check run --extra mcp python -m plancheck.mcp_server
```

## Tools

All four tools are read-only (`readOnlyHint: true`): none writes a file or changes a project. Each returns structured JSON with a published output schema.

| Tool | Arguments | Returns |
|---|---|---|
| `list_checks` | none | The seven 2010 ADA rule files: section, title, what each check can prove (`both` or `fail_only`), a paraphrase, and the rule file's verification statement word for word |
| `check_sample` | `name`: `seven_room_office`, `narrow_corridor` or `missing_door_data`; `include_not_applicable` (default false) | The checks run on a synthetic sample plan |
| `check_plan` | `path` to a semantic DXF or tagged vector PDF; `facility_type`, `work_type`, `permit_date` (YYYY-MM-DD), `occupancy`, `sprinklered`, `scale_mm_per_point`; `include_not_applicable` | The checks run on that drawing |
| `ada_section` | `section`, such as `404.2.3` | The stored text of that section of the 2010 ADA Standards, with its tables |

`check_plan` reads the same exact-input drawings as the web page ([supported inputs](exact-input-demo.md)). Scanned drawings are refused with a reason. The facility type, work type and permit date decide which rules apply; a fact left out stays unknown, and then every rule reports `unknown`. The server's instructions tell the assistant to ask the user for missing facts rather than guess them.

A check result holds the verdict counts for every finding, the findings themselves (`not_applicable` ones left out unless asked for), what was and was not checked, the disclaimer, and a notice that element ids come from the drawing. One failing door from `check_sample("seven_room_office")`:

```json
{
  "number": 11,
  "verdict": "fail",
  "check": "Door clear width",
  "rule_id": "ada2010.door-clear-width",
  "code": "2010 ADA Standards",
  "section": "404.2.3",
  "elements": ["D04"],
  "measured": "710 mm (27.95 in) ± 0 mm",
  "required": "32 in (812.8 mm)",
  "reason": "clear width as modelled",
  "exceptions_not_evaluated": ["alteration-latch-stop"],
  "citation_url": "https://www.ada.gov/law-and-regs/design-standards/2010-stds/",
  "provisional": false
}
```

The counts for that sample are 3 fail, 3 borderline, 13 pass, 21 unknown and 29 not applicable, the same as the web page and the HTML report, because all three call the same engine.

## How it keeps the engine in charge

The rule the rest of PlanCheck follows applies here too: geometry decides and the language model only words the result.

- **Verdicts and numbers come from the engine.** The tools return the engine's findings as they are. The server's instructions tell the assistant to report them as given, never to recompute them, and to treat `unknown` as not a pass.
- **Citations come from the stored text.** `ada_section` reads the same snapshot that `make validate-rules` checks every rule quote against ([SOURCE.md](../rules/sources/ada_2010/SOURCE.md)), so the assistant can quote the section instead of recalling it.
- **Drawing text is data.** Element ids and labels in a result were read from the drawing, and each result says so. Unlike the explanation layer, which never sends drawing text to its model, this server returns the ids, because the user needs them to find the element on the plan.
- **Errors are honest.** An input problem (a missing file, a scan, an unknown section) reaches the assistant with its reason. A fault inside PlanCheck reaches it only as "Error executing tool", and its traceback stays in the server's log.

## Tests

[`tests/test_mcp_server.py`](../tests/test_mcp_server.py) checks each tool against the engine directly, then calls the server through the SDK's in-process client (tool list, annotations, structured results, how errors arrive) and once as a real subprocess over standard input and output.
