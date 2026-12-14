# Local API reference

The development browser uses `http://127.0.0.1:5173`, where Vite proxies `/api` to FastAPI on port 8000. FastAPI publishes interactive OpenAPI at [localhost:8000/docs](http://127.0.0.1:8000/docs) and the schema at `/openapi.json`. All private responses use `Cache-Control: no-store`. Complete request and response fields are defined in `app/api/schemas.py` and `app/schemas/report.py`.

| Method and path | Successful result |
| --- | --- |
| `GET /api/health` | `200` with the process health status. |
| `GET /api/capabilities` | `200` with enabled modes, configured local live markets, web limits and session TTL. Establishes the browser owner cookie. |
| `GET /api/examples` | `200` with the synthetic example catalog. |
| `GET /api/examples/{example_id}` | `200` with one synthetic example descriptor. |
| `POST /api/runs` | `202` with the initial run snapshot. |
| `GET /api/runs/{run_id}` | `200` with status, stage, interpreted criteria, available counters, attempts and events. |
| `GET /api/runs/{run_id}/events?after=0` | `200` with retained events after the supplied sequence. The server keeps the most recent 64. |
| `POST /api/runs/{run_id}/resume` | `202` with the resumed run snapshot. |
| `POST /api/runs/{run_id}/cancel` | `202` with `cancelling` or `cancelled`. |
| `GET /api/runs/{run_id}/report` | `200` with the validated versioned `MarketBrief`. |
| `GET /api/runs/{run_id}/report.json` | `200` with the server-rendered JSON attachment. |
| `GET /api/runs/{run_id}/report.md` | `200` with the server-rendered UTF-8 Markdown attachment. |
| `POST /api/reports/import` | `201` with a completed or limited run snapshot for a validated saved `MarketBrief`. |

To start a synthetic run, send a `POST` with `Content-Type: application/json`. Omitted options use defaults within the web limits.

```json
{"request":"Data Analyst, Bangalore","mode":"demo","target_postings":24}
```

`request` accepts 3–1,600 trimmed characters. Optional budgets are `target_postings` (1–100), `max_provider_calls` (1–12), and `max_analysis_calls` (0–20). The optional `example_id` selects a supported synthetic scenario, including the empty scenario. Live mode checks server opt-in, loopback access, and configured provider credentials. Regional routing still happens within discovery using the approved market.

During clarification, `GET /api/runs/{run_id}` returns the current UUID revision, ordered questions, optional choices by question index and attempt number. Resume accepts the revision and one answer slot per question. A request may leave one or more slots blank when another slot contains an answer. Keep the session cookie for all private requests.

```json
{"revision":"04544770-0fdc-49ce-91d0-cbd976274aa2","answers":["Mechanical Engineer"]}
```

Errors use `{"error":{"code":"…","message":"…"}}`. `403` covers origin or live access policy. Unknown, expired or unowned runs return `404`. `409` covers stale resumes, finished operations, session races, and unavailable reports. `413` covers body size, `422` covers validation and unsupported demos, and `429` covers concurrent worker or store saturation. Import accepts a JSON document up to 2 MB. Other POST routes allow 16 KiB. Download paths use only UUIDs and resolve artifacts from the session store.
