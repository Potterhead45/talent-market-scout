# Phase 7.3 Render deployment review

The synthetic-only deployment profile is prepared locally. No Render service has been created. No authenticated Render integration was available in this workspace. The repository is [Talent Market Scout](https://github.com/Potterhead45/talent-market-scout), with the reviewed Phase 7.2 starting commit `72403c087e109fe5a1ab01679c64704c7502e1bf`. There is no verified deployment URL. The README remains unchanged.

## Build and service profile

The two-stage Docker build installs the committed npm lockfile and builds React. The runtime stage installs the pinned Python requirements and copies the built assets, application source and launcher. It runs as an unprivileged UID. The Docker build context excludes local outputs, environment files, confidential PDFs, dependencies and generated assets. FastAPI serves React and the API on a single service.

The container command is `python -m scripts.serve_render`. It uses `PORT`, binds `0.0.0.0`, sets exactly one Uvicorn worker and caps concurrent connections/tasks at 64. The launcher fails if the external HTTPS URL and hostname disagree or the hostname is outside the Render subdomain format. The synthetic factory uses credential-free settings regardless of process environment, and the public router rejects live runs. `render.yaml` specifies a Docker **Free** web service, `/api/health`, and auto-deploy off. [Render web services](https://render.com/docs/web-services) · [Default environment variables](https://render.com/docs/environment-variables)

## Security review

| Boundary | Public behavior |
| --- | --- |
| Host and origin | Only `RENDER_EXTERNAL_HOSTNAME` is trusted, with the corresponding exact HTTPS origin. API POST requests require it. API path variants do not redirect through an internal HTTP URL. |
| Proxy and TLS | Render terminates HTTPS. Uvicorn ignores generic forwarded headers. The `__Host-` owner cookie is Secure, HttpOnly, SameSite Strict, host-only and scoped to `/` even when the internal hop is HTTP. HSTS and frame protection apply to public responses. |
| Throttling | Render documents an edge-overwritten `CF-Connecting-IP` for public traffic. The app ignores caller-controlled `X-Forwarded-For`, groups IPv6 by `/64`, and gives missing or invalid client headers one shared bucket. Application-level limits are 150 requests and 5 POSTs per minute per client, and 360 requests and 12 POSTs per minute globally. Fixed-window resets can allow short bursts near a boundary. Health GET is exempt. Keep the service isolated from untrusted private Render peers that could bypass the public edge. [Render proxy guidance](https://render.com/articles/host-pocketbase-on-render) |
| In-memory work | One active graph run per process and at most 16 total run records. Paused and terminal records stop being accessible after ten minutes from creation. Expired records are reclaimed on subsequent run-store access. Restarts clear the store. |
| Ownership | A second session receives `404` for another owner's status, events, report, JSON and Markdown downloads. Refresh with the owning cookie preserves clarification. |
| Input and imports | Public report import is disabled server-side before the request body is read and hidden in React. Local private import remains available with its original 2 MB limit and URL checks. Other writes use a 16 KiB body cap and a five-second read timeout in public mode. |
| XSS and logs | Fixture data and user strings render as text. CSP restricts scripts, API connections and frames, with inline styles allowed for chart and layout styles. API responses are not cached. OpenAPI, Swagger UI and ReDoc are disabled, and the launcher disables HTTP access logs and the server header. |

## Resource and verification evidence

The Windows host has neither Docker nor WSL available. Windows process memory and local HTTPS tests measure the real application. A production Linux container build, cgroup limit test and hosted Render proxy smoke are separate checks. Free compute is currently 512 MB RAM and 0.1 CPU. Free services can sleep after 15 minutes idle, lose in-memory sessions on restart, and are subject to the workspace's free usage allowances. These constraints make it suitable for a small assessment demo. [Render compute plans](https://render.com/docs/compute-plans) · [Free Web Services](https://render.com/docs/free)

The Windows benchmark sampled the actual Uvicorn worker every 15 ms. It used real, certificate-verified HTTPS on loopback and 12 simultaneous clients performing 144 downloads alongside research. It filled the store with 14 reports and two paused runs and checked that the next start was refused. Peak memory below is the largest sampled value per phase. Local health became ready after about 3.45 seconds. Render cold-start time and CPU performance were not measured.

| Phase | Peak resident (MiB) | Peak private commit (MiB) |
| --- | ---: | ---: |
| Startup and initial requests | 92.4 | 80.1 |
| Bangalore research and report generation | 99.3 | 85.6 |
| Texas clarification | 99.7 | 86.1 |
| Texas resume and report generation | 102.7 | 89.6 |
| Concurrent downloads and research | 111.2 | 98.9 |
| Full 16-run store | 120.3 | 106.9 |

These measurements leave substantial headroom relative to the Free memory allowance. A Windows working set does not establish Linux container memory or turnaround at 0.1 CPU. Run the capped container preflight before creating a public service.

Local HTTPS and Edge checks served the production assets, passed Bangalore and Texas, and verified both export formats, literal text rendering, CSP, secure cookies, session recovery, and public import denial. The cross-session and live-denial checks ran against the real application. The backend tests also inspected the original LangGraph thread before and after the Texas pause. No provider requests were made.

| Automated check | Result |
| --- | --- |
| Backend | 182 passed, including six public-mode cases |
| Python dependency check and compilation | Passed |
| Frontend | 4 component tests and 4 Playwright tests passed |
| TypeScript, ESLint and production build | Passed |
| Render Linux image | Not built on this host. Capped container verification is required before public launch. |

## Review inventory

| Area | Exact files |
| --- | --- |
| Docker and Render | `.dockerignore`, `Dockerfile`, `render.yaml`, `scripts/serve_render.py` |
| Public API and session bounds | `app/api/policy.py`, `app/api/schemas.py`, `app/main.py`, `app/services/run_manager.py` |
| Browser behavior | `frontend/src/App.tsx`, `frontend/src/types.ts`, `frontend/tests/workspace.test.tsx` |
| Public policy regressions | `tests/integration/test_render_public.py` |
| Deployment guidance | `docs/deployment-readiness.md`, `docs/phase-7.3-report.md` |

The proposed commit message is `Add synthetic-only Render deployment profile`. The deployment commit and push require approval. The reviewed changes contain no configured provider credentials, private reports or generated build assets. The local benchmark, test TLS files and raw measurements remain ignored.

## Dashboard handoff after approval and container validation

1. Build the image from the approved commit on a Docker-capable host with `docker build -t scout-render-check .`. Run one local, unpublished container with the actual compute caps and a placeholder test hostname. Repeat the workload below while monitoring `docker stats` and any OOM or restart. The loopback port keeps the preflight private.

   ```bash
   docker run --rm --name scout-render-check --memory=512m --memory-swap=512m --cpus=0.1 \
     -p 127.0.0.1:10000:10000 -e PORT=10000 \
     -e RENDER_EXTERNAL_HOSTNAME=scout-local-check.onrender.com \
     -e RENDER_EXTERNAL_URL=https://scout-local-check.onrender.com scout-render-check
   ```

   For local health, use `curl --fail -H 'Host: scout-local-check.onrender.com' http://127.0.0.1:10000/api/health`. Exercise the two reports, pause/resume and concurrent downloads through a trusted local TLS test proxy or an API client that passes the exact Host and Origin and reuses the owner cookie. Keep the test container under observation under load. Stop if it cannot hold the 512 MB cap or passages become unreliable at 0.1 CPU.
2. After the reviewed Git commit is published and launch is approved, sign in to the Render Dashboard. Choose **New → Web Service**, connect only `Potterhead45/talent-market-scout`, and select branch `main`, repository root, runtime **Docker**, and instance type **Free**. Use `./Dockerfile` and the image's default command. Set the health path to `/api/health`, turn auto-deploy off, and keep one instance. Alternatively, review the existing `render.yaml` as a Blueprint and confirm that it creates exactly one Free service.
3. Add no secrets, environment groups, persistent disks, custom domains or additional services. Leave `PORT`, `RENDER_EXTERNAL_HOSTNAME` and `RENDER_EXTERNAL_URL` platform-provided. If the dashboard cannot confirm the free instance and available workspace allowance, stop before creating the service.
4. After startup, use the assigned HTTPS URL to verify health and the README-worthy public link. In two separate cookie sessions, verify Bangalore and both export formats, Texas clarification and refresh/resume, another session's `404`, live `403`, disabled imports and debug routes, and the secure owner cookie. Confirm resource stability and that the Render ingress prevents caller-supplied client identity from bypassing the per-client limit. Add only the verified URL to README after those checks.

No demo recording or deployment was performed. Provider requests are zero. Public release and hosted verification remain gated.
