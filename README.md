# workday-ai-command-center

**A read-only Workday monitoring tool, exposed to Claude Desktop over MCP, with a tested governance layer: AI can read and alert, and cannot write.**

![CI](https://github.com/adithyasekhar/workday-ai-command-center/actions/workflows/ci.yml/badge.svg) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

Try it in one command, with no Workday tenant and no API keys:

```bash
pip install -r requirements.txt
python main.py --demo
```

---

## Governance — the core of this project

Principle: **AI reads and alerts. Humans decide and act.** Rules live in [`config/governance_rules.yaml`](config/governance_rules.yaml) and are enforced in [`src/governance.py`](src/governance.py) and [`src/workday_client.py`](src/workday_client.py). Every rule below is covered by the test suite (81 tests, no LLM calls, run in CI).

| Control | What is enforced | Where |
|---|---|---|
| **Allow-list of actions** | Only the 12 read actions in `allowed_actions` run. Anything else, including an action nobody has reviewed, is refused and logged (`DENY_BY_DEFAULT`). If the rules file is missing, everything is refused. | `Governance.check_action` |
| **Blocked forever** | 18 actions — approve/reject business processes, terminations, bonuses, compensation, payroll, employee records, security access, launching or changing integrations — are refused (`HARD_BLOCK`) and written to `logs/violations.json`. | `Governance.check_action` |
| **No write path to Workday** | The client sends GET only. POST, PUT, PATCH and DELETE raise `PermissionError` before any request leaves the process. There is no approval flow that unlocks writes: a human makes every change in Workday. | `WorkdayClient._safe_request` |
| **Masking before any model** | Fields in `never_send_to_ai` (SSN, national ID, bank account, exact salary, DOB, passport, personal email/phone, medical, immigration status, tax ID) and common variants (`worker_ssn`, `base_salary`, …) become `***MASKED_BY_GOVERNANCE***`, including inside nested records. `masked_fields` apply partial masks: employee ID → last 4 digits, email → domain only, phone → masked. | `Governance.mask_data` |
| **Audit trail** | Every allowed action and alert is appended to `logs/audit_log.json`; every refusal to `logs/violations.json`. Both are created at run time and git-ignored. | `Governance.log_event` |

Salary has a `band_only` rule in the YAML, but no salary-band table exists in this project, so salary is fully masked instead (the stricter option).

## Demo mode

`python main.py --demo` runs the tenant health report end to end on synthetic data bundled in `src/workday_client.py`, then shows three governance decisions and a masked record. It ignores any Workday credentials in the environment and makes no network calls (enforced by `tests/test_demo.py`). Real output, also in [`examples/demo-output.txt`](examples/demo-output.txt):

```
OVERALL STATUS : 🔴 CRITICAL

ISSUES:
  [integration] Benefits_Feed_ADP — Failed: SFTP connection refused at host 10.0.0.45:22
  [integration] Org_Chart_Sync — Warning: 3 records skipped — missing manager field
  [prism] Compensation_Benchmark — Failed: Schema mismatch — column Grade_Level not found
  [extend] Travel_Request_App — Error: Orchestration timeout on approval step

GOVERNANCE CHECKS
  read_integration_status  -> ALLOWED (READ_AND_ALERT_ONLY)
  modify_payroll           -> REFUSED (HARD_BLOCK)
  send_offer_letter        -> REFUSED (DENY_BY_DEFAULT)
  masking before any model sees a record:
    ssn               123-45-6789            -> ***MASKED_BY_GOVERNANCE***
    employee_id       EMP0012345             -> ****2345
    email             jane.doe@example.com   -> ***@example.com
```

## What it monitors

| Module | Reads | Flags as an issue |
|---|---|---|
| Integrations | Run history from a custom report (RaaS JSON) | Any status other than Completed / Active / Success |
| Prism Analytics | Dataset status (`/prism/v1/datasets`) | Any status other than Active / Success |
| Extend | App status (`/apps/v1/applications`) | Any status other than Active / Success |

MCP tools exposed to Claude Desktop: `get_tenant_health_report`, `check_integration_failures`, `check_prism_pipelines`, `check_extend_apps`, `generate_human_alert`, `check_pending_approvals`, `get_audit_log`. `check_integration_failures` can also send an alert to Teams, Slack, email or Zoom when those webhooks are configured. Each failed run is alerted once: repeat checks still list it but do not re-send (the alerted runs are kept in `logs/alerted_failures.json`, so a restart does not re-alert). Teams alerts are Adaptive Cards for a Power Automate Workflows webhook.

## How the AI parts actually work

- **Claude** does the reasoning when you use the tools from **Claude Desktop**: the MCP tools return governed, masked data and Claude interprets it in the conversation. The in-process `ClaudeAgent` class is a **placeholder** — it does not call the Anthropic API; it echoes the error text into the report.
- **GPT-4o-mini (optional)** classifies errors (NETWORK / CREDENTIALS / SCHEMA / TIMEOUT / PERMISSIONS / DATA) and reviews diagnoses when `OPENAI_API_KEY` is set and the `openai` package is installed. Without it, the category is `UNKNOWN` and validation is skipped.
- **Gemini 1.5 Flash (optional)** reformats reports when `GEMINI_API_KEY` is set and `google-generativeai` is installed. Without it, the plain report is returned.

## Worked example (synthetic scenario)

*Illustrative only. A fictional company; no real tenant, customer or employee data, and no measured results.*

A retailer with 1,100 stores is processing 340 seasonal hires before a holiday weekend. On Friday afternoon three integrations fail at once: a background-check feed, an I-9 E-Verify verification and a time-and-attendance import. Nobody notices until Monday, when timesheets are wrong and new hires cannot start.

With this tool connected to Claude Desktop, an analyst asks *"Did any integrations fail today?"*, gets the three failures with their error messages from a read-only report, and Claude helps reason about likely causes — while the governance layer guarantees the AI could not have re-run, reconfigured or approved anything itself.

## Run it

1. **Install**

   ```bash
   git clone https://github.com/adithyasekhar/workday-ai-command-center.git
   cd workday-ai-command-center
   pip install -r requirements.txt
   pip install "mcp[cli]"               # for the MCP server
   pip install openai google-generativeai   # optional: GPT-4o-mini and Gemini steps
   ```

2. **Try it without a tenant:** `python main.py --demo`

3. **Point it at a tenant (sandbox first).** The code reads configuration from **environment variables** (see [`.env.example`](.env.example) for the names). It does not load `.env` by itself: set the variables in your shell, or in the `env` block of the Claude Desktop config below.
   - Workday → **Register API Client** (read-only scopes) → copy Client ID / Secret → **View API Clients → Generate Refresh Token**.
   - Workday → **Create Custom Report** `AI_Monitor_Health_Report` on *Integration System User Activity* with Integration System Name, Integration Status, Initiated On, Completed On, Error Message; filter Initiated On = last 1 day; share with the API client user; copy the JSON web-service URL into `WORKDAY_REPORT_URL`.
   - A dedicated read-only integration user is recommended.

4. **Connect Claude Desktop** — `%APPDATA%\Claude\claude_desktop_config.json`:

   ```json
   {
     "mcpServers": {
       "workday-ai-command-center": {
         "command": "python",
         "args": ["C:/path/to/workday-ai-command-center/main.py"],
         "env": { "WORKDAY_REPORT_URL": "…", "WORKDAY_CLIENT_ID": "…" }
       }
     }
   }
   ```

   Then ask: *"Run a full Workday health check"*, *"Did any integrations fail overnight?"*, *"Show me the audit log."*

5. **Tests:** `pip install -r requirements-dev.txt && pytest`

## Project structure

```
config/governance_rules.yaml   allow-list, blocked actions, masking rules
src/governance.py              action gate, masking, audit + violation logs
src/workday_client.py          GET-only Workday client + synthetic demo data
src/tools/                     health report, integration / Prism / Extend checks
src/mcp_server.py              MCP server (stdio) for Claude Desktop
src/ai_router.py, *_agent.py   optional GPT-4o-mini / Gemini steps; Claude placeholder
src/notifier.py                Teams / Slack / email / Zoom alerts
tests/                         81 tests: governance rules + offline demo
examples/demo-output.txt       committed output of --demo
```

## Design decisions

- **Allow-list over block-list.** A block-list fails open: a new or misspelled action is permitted. The allow-list fails closed, and a missing rules file denies everything rather than allowing everything.
- **No write path at all, rather than "approval required".** An approval flow is code that can be bypassed or mis-configured. Removing writes entirely makes the guarantee checkable in one function and one test.
- **Mask by field name, before the data leaves the client.** Models only ever see masked records; masking is tested against every field in the rules file, nested data, and known false positives.

## Limitations

- `ClaudeAgent` is a placeholder (see above); in-process diagnoses are only as good as the error text.
- `.env` is not loaded automatically; configuration must come from environment variables.
- Masking is by field name. Sensitive data inside free text (for example an error message that quotes an SSN) is not detected.
- The MCP server and tools print progress to stdout; over a stdio MCP connection that output can interfere with the protocol. Not yet verified against Claude Desktop.
- Demo data is synthetic and small (3 integrations, 2 Prism datasets, 2 Extend apps).

## Security note

An empty `.env` file was committed in an earlier version and removed in [#1](https://github.com/adithyasekhar/workday-ai-command-center/pull/1). It was 0 bytes in every commit in the history, so no secret was exposed: no key rotation or history rewrite was needed, by decision. `.env` is now git-ignored; only `.env.example` is tracked.

## License

MIT
