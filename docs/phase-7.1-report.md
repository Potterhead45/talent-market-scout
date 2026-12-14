# Phase 7.1 submission preparation

The submission package is ready for review. Phase 7.1 kept the application and agent feature-frozen. Changes cover documentation, synthetic fixture generation, screenshots and the browser test that now uses a public fictional import by default. A packaging reproducibility check found that outlook citations used set iteration order. Sorting those citations now makes the examples byte-for-byte reproducible across separate generation runs without changing findings or counts.

## Repository and confidentiality

The repository remains on an unborn `main`, with zero tracked or staged files and no remote. The [explicit staging inventory](submission/staging-inventory.txt) contains 136 proposed public files. It includes source, provider adapters, tests, lockfiles, example artifacts and submission documentation. Historical phase reports and live validation notes were excluded through ignore rules and retained locally. The original assessment, private datasets and reports, debug logs, traces, dependencies, and built assets are outside the inventory. The original assessment and private compliance matrix were reviewed locally.

The replacement Groq credential was checked against the proposed tree and the built frontend. No configured key or real credential-bearing URL was found. Test-specific fake credentials and placeholder paths exercise validation and redaction. The only intentional author identity in submission materials is Fardeen Raza. The historical credential note is still ignored. Its removal and old-key revocation require user confirmation. No file was removed as part of the audit.

## Public package

| Area | Deliverable |
| --- | --- |
| Project presentation | [README](../README.md) with credential-free quick start, screenshots, architecture, live configuration, testing, limitations and author information |
| Architecture | [Architecture](architecture.md) with system, research graph, clarification sequence and evidence-to-report diagrams |
| Examples | [Bangalore JSON](examples/bangalore-analyst.json) and [Markdown](examples/bangalore-analyst.md), [Texas JSON](examples/texas-mechanical-engineer.json) and [Markdown](examples/texas-mechanical-engineer.md) |
| Example reproduction | [Generator instructions](examples/README.md), with 221 unique fictional Bangalore postings, one deduplicated repeat and 12 analysis batches, plus a genuine Texas interrupt, same-thread resume and zero evidence |
| Screenshots | [Intake](screenshots/01-new-research.png), [clarification](screenshots/02-clarification.png), [progress](screenshots/03-research-progress.png), [brief](screenshots/04-market-brief.png), [compensation](screenshots/05-compensation.png), [evidence](screenshots/06-evidence.png), [mobile insufficient evidence](screenshots/07-mobile.png), [skills](screenshots/08-skills.png), and [run notes](screenshots/09-run-notes.png) |
| Write-up and demo | [Technical write-up](submission/technical-writeup.md), [print-friendly HTML](submission/technical-writeup.html), and [demo narration and recording checklist](submission/demo-script.md) |
| Release handoff | [Submission checklist](submission/checklist.md), [staging commands](submission/staging-plan.md), and [deployment readiness](deployment-readiness.md) |

## Verification

| Check | Result |
| --- | --- |
| Python regression suite | 176 passed |
| Python dependency check and compilation | Passed |
| TypeScript and ESLint | Passed |
| Frontend component tests | 3 passed |
| Dependency lock and Vite production build | `npm ci` succeeded from the reviewed public tree. The production build passed with the pinned WebAssembly-compatible toolchain. |
| Edge browser suite | 4 passed. All use synthetic research or a public synthetic saved report. |
| Example regeneration | All four JSON and Markdown files matched byte for byte across separate runs. All public JSON examples passed MarketBrief validation. |
| Production preview | Actual single-worker Uvicorn served the built app from a copy of the public inventory without credentials. Edge checked Bangalore completion, Texas clarification and refresh/resume, and denial of live mode. |
| Technical write-up export | A4 print rendered as one page. |
| External service attempts | Groq 0, Jooble India 0, Jooble US 0 |

From the repository root, run `python -m pytest -v`, `python -m pip check` and `python -m compileall -q app` with the project interpreter. From `frontend/`, run `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` and `npm run test:e2e`. The [README](../README.md) gives complete PowerShell setup and startup commands.

## Remaining submission steps

Review the explicit file inventory, confirm removal of the old credential note and revocation of its old key, record the synthetic walkthrough, and place the verified video link in the checklist. `git add --dry-run` returned 136 proposals and left the index empty. After approval, use the staging plan to make an initial commit and link the real GitHub repository. Any optional public preview still needs an explicit HTTPS origin and host configuration, edge abuse controls, and single-worker sizing verification. No staging, commit, push, public deployment or publication occurred during Phase 7.1.
