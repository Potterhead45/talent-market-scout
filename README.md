# Talent Market Scout

Talent Market Scout turns a hiring request into an evidence-grounded market brief. It asks targeted questions when the role or geography is unclear, retrieves and filters postings within an approved scope, and exports a validated JSON and Markdown brief. The recruiter workspace supports a credential-free demo with visibly labeled fictional evidence.

[Live public demo](https://talent-market-scout-9uog.onrender.com) · [One-page technical write-up](docs/submission/technical-writeup.md) · [Print-friendly version](docs/submission/technical-writeup.html) · [GitHub repository](https://github.com/Potterhead45/talent-market-scout)

A job-search result count alone cannot tell a recruiter how many distinct, relevant postings were observed, which salaries are comparable, or whether the postings support claims about skills. This project tracks those denominators and source references throughout the run.

![Recruiter workspace showing a fictional Bangalore market brief](docs/screenshots/04-market-brief.png)

[Clarification](docs/screenshots/02-clarification.png) · [Compensation](docs/screenshots/05-compensation.png) · [Skills](docs/screenshots/08-skills.png) · [Evidence detail](docs/screenshots/06-evidence.png) · [Run notes](docs/screenshots/09-run-notes.png) · [Insufficient evidence](docs/screenshots/07-mobile.png)

## Live public demo (synthetic-only)

Open [the hosted Render demo](https://talent-market-scout-9uog.onrender.com) to test the deployed application without credentials.

- **Synthetic-only disclosure.** The public deployment runs with zero provider credentials and visibly disables live research and report import. Every listing, employer, and salary figure shown in the public demo is fictional fixture data, not real market data. Real Groq and Jooble integrations are available through local configuration (see [Local development and live configuration](#local-development-and-live-configuration)).
- **Render Free cold start.** The service runs on Render Free (`512 MiB` RAM, `0.1` CPU) and spins down after 15 minutes of inactivity; the first request after idle may take **50 seconds or more** to wake up.
- **Session-scoped, in-memory storage.** Runs, LangGraph checkpoints, and reports are stored in memory within a single Uvicorn worker, bound to an `__Host-` HTTP-only cookie, expire after **10 minutes** on the public demo, and are cleared on server restart.
- **Test the Bangalore workflow.** Select or enter **Data Analyst, Bangalore** and click **Start research** to observe real LangGraph progress stages, demand and compensation analysis, skill citations, evidence references, and JSON/Markdown downloads.
- **Test the Texas clarification workflow.** Select or enter **Engineer, Texas** and click **Start research**. The graph pauses at a human-in-the-loop interrupt (`Research clarification`). Refreshing the browser preserves the pending question; choose **Mechanical Engineer** and click **Continue research** to resume on the same LangGraph thread and inspect the final brief and limitations.

## Quick start without credentials

Use Python 3.12 and Node.js 20.19 or newer within the Node 20 line. Run the commands from the project root.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Push-Location frontend
npm ci
npm run build
Pop-Location
.\.venv\Scripts\python.exe -m uvicorn app.main:create_synthetic_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

### Linux and macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci && npm run build)
.venv/bin/python -m uvicorn app.main:create_synthetic_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Open [the recruiter workspace](http://127.0.0.1:8000/). Public synthetic mode executes the actual LangGraph workflow with deterministic fixture models and providers. Clarification, same-thread resume, retrieval, analysis, and report validation use the same graph as private live research. The preview needs no `.env` file or provider key and rejects live research even when credentials are configured on the host.

- **Data Analyst, Bangalore** shows a completed recruiting brief, compensation, skills, and evidence links.
- **Engineer, Texas** pauses for clarification. Choose **Mechanical Engineer** and continue on the same run.
- **Examples → Limited evidence** demonstrates a search with zero eligible postings. To show the clarified Texas zero-evidence case, use **Examples → Import a saved brief** with the Texas JSON below.

## Synthetic sample reports

| Sample | JSON | Markdown |
| --- | --- | --- |
| Bangalore · 221 accepted fictional postings, deduplication and 12 analysis batches | [JSON](docs/examples/bangalore-analyst.json) | [Markdown](docs/examples/bangalore-analyst.md) |
| Texas · clarification, same-thread resume and insufficient evidence | [JSON](docs/examples/texas-mechanical-engineer.json) | [Markdown](docs/examples/texas-mechanical-engineer.md) |

Regenerate both pairs with `.\.venv\Scripts\python.exe -m scripts.generate_synthetic_examples`. Use `--output` to compare regenerated artifacts in another directory. These examples exercise the same graph as the application and contain no live market evidence.

## How it works

```mermaid
flowchart LR
    I[Intake] --> C{Request clear?}
    C -->|No| H[Clarification interrupt]
    H -->|Resume same thread| C
    C -->|Yes| P[Validate search plan]
    P --> D[Bounded model-directed retrieval]
    D --> E[Normalize, deduplicate and filter]
    E -->|Broaden within scope| D
    E -->|Finish discovery| A[Batch analysis and deterministic metrics]
    A --> R[Validate and render MarketBrief]
```

- **Orchestration.** A typed LangGraph state machine controls clarification, tool selection, request budgets and conditional search broadening. The US and India routes use separate Jooble configuration.
- **Analysis.** Deterministic calculations handle demand, date coverage and like-for-like compensation. The model extracts candidate competencies in bounded batches and the pipeline checks each retained claim against an excerpt and evidence ID.
- **Reporting.** A Pydantic MarketBrief carries sample counts, coverage, confidence, limitations, search attempts and references. A deterministic narrative remains available when synthesis fails. The web app polls a session-owned run and renders the same validated JSON and Markdown.

**Stack** Python 3.12, LangGraph, LangChain, Groq, Jooble, Pydantic, FastAPI, React, TypeScript, Vite, Tailwind CSS, Recharts and Playwright.

| Directory | Contents |
| --- | --- |
| `app/agents/` | Graph orchestration, eligibility, discovery, analysis and report nodes |
| `app/providers/`, `app/schemas/` | Region-specific job adapters and validated models |
| `app/analysis/`, `app/reporting/` | Evidence validation, statistics, briefs and renderers |
| `app/api/`, `app/services/`, `frontend/` | Web API, session-owned runs, and recruiter interface |
| `tests/`, `scripts/`, `docs/examples/` | Automated checks, reproduction commands, and fictional reports |
| `docs/` | [Architecture](docs/architecture.md), [API reference](docs/api-reference.md), [UI guide](docs/ui-guide.md), and [submission checklist](docs/submission/checklist.md) |

## Local development and live configuration

For the Vite development server, start the credential-free Uvicorn factory from the quick start in one terminal. In another terminal run `cd frontend`, `npm ci`, then `npm run dev`. Open [Vite on port 5173](http://127.0.0.1:5173/). Vite proxies local API traffic to port 8000.

Live workflows are optional and use provider quota. Copy [the environment template](.env.example) to a local `.env`. Configure `GROQ_API_KEY` and the relevant `JOOBLE_IN_API_KEY` or `JOOBLE_US_API_KEY`. The default model is `openai/gpt-oss-20b`. Keep the supplied regional endpoints and review the budget variables in the template. Use separate credentials for each market.

```powershell
# Optional live commands. Each may consume provider quota.
.\.venv\Scripts\python.exe -m app.cli --plan-only "Data Analyst, Bangalore"
.\.venv\Scripts\python.exe -m app.cli --discover --target-postings 10 --max-provider-calls 3 "Data Analyst, Bangalore"
.\.venv\Scripts\python.exe -m app.cli --report --save-dataset "Engineer, Texas"
```

Pass `--help` for saved-dataset, saved-analysis and budget options. To opt into live web research locally, set `WEB_LIVE_ENABLED=true` and start `uvicorn app.main:app` with the same loopback binding and port. Use the synthetic factory for demonstrations. [Local preview and deployment boundaries](docs/deployment-readiness.md)

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q app
Push-Location frontend
npm run typecheck
npm run lint
npm test
npm run build
npm run test:e2e
Pop-Location
```

Stop local preview servers before Playwright claims ports 8000 and 5173. Windows uses Microsoft Edge. On other platforms, run `npx playwright install chromium` first. Automated tests use fixture dependencies and public synthetic reports. The standalone `scripts.verify_apis` and `scripts.verify_discovery` commands are live diagnostic tools and are outside the regression suite.

### Verified test counts and Linux container preflight

- **Automated regression suite (190 tests):** **182** backend tests (`pytest`), **4** frontend component tests (`vitest`), and **4** Playwright E2E browser tests.
- **Linux Docker preflight:** Passed on a `512 MiB` RAM / `0.1` CPU / `0` swap container ([GitHub Actions run 49347497098](https://github.com/Potterhead45/talent-market-scout/actions/runs/49347497098), defined in [docker-preflight.yml](.github/workflows/docker-preflight.yml)).
- **Measured container resources:** **107.92 MiB** peak kernel memory (`21.1%` of `512 MiB`), **1** Uvicorn worker, **0** OOM events, **0** container restarts, and **0** external provider requests across startup, Bangalore/Texas workflows, 144 concurrent downloads, and 16-run capacity retention.

## Evidence, limits, and privacy

Each metric states which sample it covers. Uncertain listings stay outside relevant job counts. Compensation groups keep currency, pay period and salary kind separate, and a single observation has no market median. Missing original publication dates are distinct from update timestamps. Job postings alone leave applicant supply and time-to-fill unknown. See [data quality](docs/data-quality.md), [compensation](docs/compensation-methodology.md), [confidence](docs/confidence-methodology.md), and [market outlook](docs/market-outlook-methodology.md).

Provider coverage, rate limits, incomplete fields and relevance filtering can leave evidence sparse. The local service uses one process with bounded in-memory runs. Restart ends active sessions. Keep credentials, saved datasets, real provider evidence and confidential materials local. Only the synthetic sample artifacts and synthetic screenshots are intended as public examples.

## Author

Fardeen Raza
