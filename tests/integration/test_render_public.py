from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from app import main
from app.api import policy
from scripts import serve_render
from test_web_api import start, wait_for

HOST = "scout-test.onrender.com"
ORIGIN = f"https://{HOST}"


@pytest.fixture
def public_app(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<h1>Production assets</h1>", encoding="utf-8")
    monkeypatch.setattr(main, "_FRONTEND", tmp_path)
    monkeypatch.setenv("WEB_LIVE_ENABLED", "true")
    monkeypatch.setenv("GROQ_API_KEY", "offline-fixture")
    monkeypatch.setenv("JOOBLE_IN_API_KEY", "offline-fixture")

    def external_call(*_args, **_kwargs):
        pytest.fail("The public factory must not construct a live dependency.")

    monkeypatch.setattr("app.services.runtime.build_chat_model", external_call)
    monkeypatch.setattr("app.services.runtime.route_jooble", external_call)
    return main.create_synthetic_app(render_hostname=HOST)


def public_client(app, ip="192.0.2.1"):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN, "CF-Connecting-IP": ip})


def test_public_host_origin_cookie_and_debug_boundaries(public_app):
    # The application sees HTTP behind Render's TLS terminator. Cookie security is fixed by the factory.
    with TestClient(public_app, base_url=f"http://{HOST}") as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/health", headers={"Host": "foreign.example"}).status_code == 400
        assert client.get("/api/health", headers={"Host": f"{HOST}:8000"}).status_code == 400
        assert client.get("/api/health/", follow_redirects=False).status_code == 404
        assert all(client.get(path).status_code == 404 for path in ("/docs", "/redoc", "/openapi.json"))
        capabilities = client.get("/api/capabilities", headers={"X-Forwarded-Proto": "http"})
        assert capabilities.headers["set-cookie"].startswith("__Host-talent_scout_session=")
        for attribute in ("Secure", "HttpOnly", "Path=/", "SameSite=strict"):
            assert attribute in capabilities.headers["set-cookie"]
        assert "Domain=" not in capabilities.headers["set-cookie"]
        assert capabilities.json()["report_import_enabled"] is False
        assert capabilities.json()["live_enabled"] is False
        page = client.get("/")
        assert "Production assets" in page.text
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["strict-transport-security"].startswith("max-age=")
        for origin in (None, f"http://{HOST}", "https://foreign.example", "null"):
            headers = {"Origin": origin} if origin else {"X-Forwarded-Host": HOST, "X-Forwarded-Proto": "https"}
            rejected = client.post("/api/runs", headers=headers, json={"request": "Data Analyst, Bangalore"})
            assert rejected.status_code == 403 and rejected.json()["error"]["code"] == "invalid_origin"
            assert "access-control-allow-origin" not in rejected.headers


def test_public_imports_live_work_and_oversized_requests_are_blocked(public_app):
    with public_client(public_app) as client:
        assert client.get("/api/capabilities").headers["access-control-allow-origin"] == ORIGIN
        imported = client.post("/api/reports/import", headers={"Content-Length": "3000000"},
                               content=b'{"source_url":"javascript:bad"}')
        assert imported.status_code == 404 and imported.json()["error"]["code"] == "import_disabled"
        live = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "live"})
        assert live.status_code == 403 and live.json()["error"]["code"] == "live_disabled"
        assert client.post("/api/runs", content=b"x" * 16385).status_code == 413
        assert not client.app.state.runs.runs


def test_public_workflows_keep_thread_and_deny_other_sessions(public_app):
    with public_client(public_app) as owner:
        run = start(owner)
        wait_for(owner, run, "completed", "completed_with_limitations")
        outsider = public_client(public_app, "192.0.2.2")
        outsider.get("/api/capabilities")
        for suffix in ("", "/events", "/report", "/report.json", "/report.md"):
            path = f"/api/runs/{run}{suffix}"
            assert outsider.get(path).status_code == 404
            response = owner.get(path)
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert owner.get(f"/api/runs/{run}/report.json").json()["data_origin"] == "synthetic"
        assert owner.get(f"/api/runs/{run}/report.md").headers["content-disposition"].startswith("attachment;")
        texas = start(owner, "Engineer, Texas")
        paused = wait_for(owner, texas, "awaiting_clarification")
        refreshed = public_client(public_app, "192.0.2.1")
        refreshed.cookies.update(owner.cookies)
        record = owner.app.state.runs.runs[UUID(texas)]
        thread = record.config["configurable"]["thread_id"]
        assert record.runtime.graph.get_state(record.config).interrupts
        revision = paused["clarification"]["revision"]
        assert refreshed.get(f"/api/runs/{texas}").json()["clarification"]["revision"] == revision
        assert outsider.post(f"/api/runs/{texas}/resume", json={"revision": revision, "answers": ["Mechanical Engineer"]}).status_code == 404
        assert refreshed.post(f"/api/runs/{texas}/resume", json={"revision": revision, "answers": ["Mechanical Engineer"]}).status_code == 202
        assert wait_for(refreshed, texas, "completed", "completed_with_limitations")["plan"]["canonical_title"] == "Mechanical Engineer"
        assert record.config["configurable"]["thread_id"] == thread
        owner.app.state.runs.runs[UUID(texas)].created -= 601
        assert refreshed.get(f"/api/runs/{texas}/report").status_code == 404


def test_public_rate_caps_apply_across_cookie_reset_and_client_addresses(public_app, monkeypatch):
    now = 120
    monkeypatch.setattr(policy, "monotonic", lambda: now)
    with public_client(public_app) as client:
        for index in range(5):
            client.cookies.clear()
            response = client.post("/api/runs", headers={"X-Forwarded-For": f"198.51.100.{index}"}, json={})
            assert response.status_code == 422
        limited = client.post("/api/runs", json={})
        assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
        for index in range(7):
            assert client.post("/api/runs", headers={"CF-Connecting-IP": f"192.0.2.{index + 10}"}, json={}).status_code == 422
        assert client.post("/api/runs", headers={"CF-Connecting-IP": "192.0.2.100"}, json={}).status_code == 429
        for _ in range(3):
            assert client.get("/api/health").status_code == 200
        now += 60
        assert client.post("/api/runs", json={}).status_code == 422


def test_public_client_keys_use_only_the_edge_address_and_group_ipv6():
    assert policy.PublicRequestLimit._client(Headers({"X-Forwarded-For": "192.0.2.1"})) == "unattributed"
    assert policy.PublicRequestLimit._client(Headers({"CF-Connecting-IP": "192.0.2.1, 192.0.2.2"})) == "unattributed"
    assert policy.PublicRequestLimit._client(Headers({"CF-Connecting-IP": "2001:db8::a"})) == "2001:db8::/64"
    assert policy.PublicRequestLimit._client(Headers({"CF-Connecting-IP": "::ffff:192.0.2.1"})) == "192.0.2.1"


def test_render_launcher_has_explicit_single_worker_and_ignores_proxy_headers(public_app, monkeypatch):
    arguments = {}
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", HOST)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", ORIGIN)
    monkeypatch.setenv("WEB_CONCURRENCY", "5")
    monkeypatch.setattr(serve_render.uvicorn, "run", lambda app, **options: arguments.update(options))
    serve_render.main()
    assert arguments == {"host": "0.0.0.0", "port": 10000, "workers": 1, "proxy_headers": False,
                         "limit_concurrency": 64, "access_log": False, "server_header": False, "timeout_keep_alive": 5}
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://foreign.example")
    with pytest.raises(SystemExit, match="must agree"):
        serve_render.main()
