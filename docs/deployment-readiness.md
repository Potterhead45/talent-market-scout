# Deployment readiness

## Single-server preview

Use the existing Python 3.12 virtual environment and Node toolchain. For a fresh environment install the pinned `requirements.txt` and the locked frontend dependencies first.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Push-Location frontend
npm ci
npm run build
Pop-Location
.\.venv\Scripts\python.exe -m uvicorn app.main:create_synthetic_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Open [the workspace](http://127.0.0.1:8000/) and check [health](http://127.0.0.1:8000/api/health). The factory constructs credential-free settings and guarantees live requests are rejected even when the process environment contains a live flag or credential variables. The synthetic preview uses the built React frontend, real LangGraph execution, and fictional fixtures. It keeps the existing session ownership and local import behavior. The usual local web and CLI entry points remain available for authorized private live research.

The regular local web service reads `WEB_LIVE_ENABLED=false` by default, with `WEB_MAX_ACTIVE_RUNS=2` and `WEB_SESSION_TTL_MINUTES=45`. The synthetic factory uses those safe defaults. Both store checkpoints, events and report artifacts per process. The default manager admits two active runs, retains up to 32 run records and expires paused and terminal records after the inactivity limit. Multiple workers would route polling or resume to a worker that cannot see the original thread. Current API body limits are 16 KiB for ordinary writes and 2 MB for report imports. [Session management](session-management.md) · [API reference](api-reference.md)

For Render, use the separate [synthetic deployment profile](phase-7.3-report.md). The image builds the locked frontend, copies its assets into the FastAPI image, and uses `python -m scripts.serve_render` as its command. The launcher uses the assigned `PORT` and a single worker. Local and private CLI workflows continue to use their existing commands.

## Public boundary to implement before launch

The Render profile accepts its single platform hostname and HTTPS origin and omits local report imports and interactive API documentation. Keep the service isolated from untrusted private-network peers, omit provider credentials, and test the image with the Free compute caps before creating a public service. A private deployment would need separate authenticated tenancy and persistent owner-scoped storage.

Provider-derived records and descriptions remain local until reuse permissions are established. Any public assessment demo should use the fictional examples. The [demo script](submission/demo-script.md) can be recorded from the local preview without a public service.

## Repository preparation

The public repository contains the reviewed synthetic release. Keep deployment changes under review until the commit and public launch are approved. The original [staging inventory](submission/staging-inventory.txt) records the first release and excludes private reports, datasets, validation notes, credentials and build artifacts.
