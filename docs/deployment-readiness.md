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

For a future single-service host, install the Python and npm lockfiles during build, run `npm run build` from `frontend/`, and serve those static assets from the synthetic Uvicorn factory. Use `/api/health` for the HTTP probe. Pass the platform-assigned port explicitly to `--port`. The current browser origin and trusted-host configuration is local-only, so configure the deployment origin before enabling writes on a different public domain or port. Test at the intended memory limit with concurrent worst-case runs before choosing an instance size. No hosting plan, production memory target or public endpoint was selected.

## Public boundary to implement before launch

Use one HTTPS origin with explicit host and origin configuration. Current trusted hosts and accepted mutation origins are loopback developer values. Keep the synthetic-only entry point and omit provider credentials from its environment. Enforce request and per-client quotas at the edge, separate anonymous examples from private import/report routes, review retention and log content, and verify HTTPS cookie behavior. A private deployment also needs authenticated tenancy and an owner-scoped persistent store. Do not publicly serve the current local service or private report artifacts as files.

Provider-derived records and descriptions remain local until reuse permissions are established. Any public assessment demo should use the fictional examples. The [demo script](submission/demo-script.md) can be recorded from the local preview without a public service.

## Repository preparation

The current working tree has an unborn `main` branch. Use the reviewed [staging plan](submission/staging-plan.md) to create the initial commit only after review. The inventory excludes private reports, datasets, validation notes, credentials and build artifacts.
