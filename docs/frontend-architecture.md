# Frontend architecture

React, TypeScript and Vite implement a single-page recruiter workspace. Tailwind provides resets and reusable style utilities alongside the design tokens and component rules in `frontend/src/styles.css`. Lucide provides navigation and state icons. Recharts renders the observed skills chart with a text alternative. An individual salary observation has an accessible labelled range with endpoints and its annualized midpoint when available.

| Module | Responsibility |
| --- | --- |
| `App.tsx` | Navigation, application shell, examples, local import, and methodology. |
| `Research.tsx` | Hiring request, synthetic or local-live mode, optional budgets and example prompts. |
| `RunPage.tsx` | Actual clarification payload, resume, cooperative cancel, scope, counters and progress. |
| `Report.tsx` | Versioned brief, data sections, evidence dialog and download controls. |
| `useWorkspace.ts` | Session recovery, polling, cancellation of stale reads, serialized mutations, retry and brief caching. |
| `api.ts`, `types.ts` | Typed API calls and contracts maintained alongside the FastAPI response schemas. |

The browser stores the active run UUID in `sessionStorage`. The owner token is an HttpOnly cookie, and the brief is cached in React memory until the workspace switches runs or reloads. A page reload reopens the current run with read-only requests. Polling runs every 650 ms during active execution, uses bounded retries after a read failure, and stops at clarification or terminal status. Resume, cancel and new research are explicit writes. API failures show a safe message and a retry control.

The UI formats server-provided values. Pydantic validates counts, confidence, evidence links, and the report version. Downloads come from `app/reporting/render.py`. Missing data appears as unavailable or with an explained empty state. Source excerpts are rendered as React text, and source links use HTTP(S), a separate tab and `noopener noreferrer`. Report JSON import validates the file, re-renders both exports, and requires no research calls.

The Vite dev server uses a same-origin `/api` proxy. A completed Vite build can also be served by FastAPI at startup. The npm lockfile selects the official Rollup and esbuild WebAssembly packages to work under the observed Windows Application Control policy. Only the public `SCOUT_PUBLIC_` Vite prefix is configured and no runtime secrets are passed to Vite or stored in the browser. No public hosting is configured.
