import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app, create_synthetic_app


@pytest.fixture
def client(monkeypatch):
    def external_call(*_args, **_kwargs):
        pytest.fail("Synthetic execution must never construct a live client")

    monkeypatch.setattr("app.services.runtime.build_chat_model", external_call)
    monkeypatch.setattr("app.services.runtime.route_jooble", external_call)
    with TestClient(create_app(Settings(_env_file=None, web_live_enabled=False))) as session:
        yield session


def start(client, request="Data Analyst, Bangalore", **kwargs):
    result = client.post("/api/runs", json={"request": request, **kwargs})
    assert result.status_code == 202, result.text
    return result.json()["id"]


def wait_for(client, run, *statuses):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        result = client.get(f"/api/runs/{run}")
        assert result.status_code == 200
        snapshot = result.json()
        if snapshot["status"] in {*statuses, "failed"}:
            assert snapshot["status"] in statuses, snapshot
            return snapshot
        sleep(.02)
    pytest.fail(f"Timed out waiting for {statuses}, last state was {snapshot['status']}")


def test_health_capabilities_and_session_cookie(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    capabilities = client.get("/api/capabilities")
    assert not capabilities.json()["live_enabled"]
    assert all(example["synthetic"] for example in client.get("/api/examples").json())
    assert "HttpOnly" in capabilities.headers["set-cookie"] and "SameSite=strict" in capabilities.headers["set-cookie"]
    assert client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "live"}).status_code == 403


def test_synthetic_preview_factory_keeps_live_unavailable_with_live_environment(monkeypatch):
    monkeypatch.setenv("WEB_LIVE_ENABLED", "true")
    monkeypatch.setenv("GROQ_API_KEY", "offline-fixture")
    monkeypatch.setenv("JOOBLE_IN_API_KEY", "offline-fixture")
    with TestClient(create_synthetic_app(), client=("127.0.0.1", 50000)) as browser:
        assert browser.get("/api/capabilities").json()["live_enabled"] is False
        denied = browser.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "live"})
        assert denied.json()["error"]["code"] == "live_disabled"


def test_clear_flow_progress_downloads_and_ownership(client):
    run = start(client, target_postings=18)
    state = wait_for(client, run, "completed", "completed_with_limitations")
    assert state["clarification"] is None and state["counts"]["relevant_postings"] >= 18
    assert {"intake", "search", "analysis", "validation", "rendering"} <= {event["stage"] for event in state["events"]}
    events = client.get(f"/api/runs/{run}/events", params={"after": state["events"][-2]["sequence"]})
    assert events.json() == state["events"][-1:]
    path = f"/api/runs/{run}"
    report = client.get(path + "/report")
    assert report.json()["compensation"]["metrics"]["usable_annual_count"] > 1
    downloaded = client.get(path + "/report.json")
    assert downloaded.json() == report.json()
    assert downloaded.headers["content-type"].startswith("application/json")
    assert "attachment; filename=\"market-brief-" in downloaded.headers["content-disposition"]
    markdown = client.get(path + "/report.md")
    assert markdown.headers["content-type"] == "text/markdown; charset=utf-8"
    assert "Data Analyst" in markdown.text and "E001" in markdown.text
    outsider = TestClient(client.app)
    outsider.get("/api/capabilities")
    for suffix in ("", "/events", "/report", "/report.json", "/report.md"):
        assert outsider.get(path + suffix).status_code == 404
    assert outsider.post(path + "/cancel").status_code == 404
    assert client.get(f"/api/runs/{uuid4()}").status_code == 404
    assert client.get("/api/runs/not-a-uuid").status_code == 422


def test_real_interrupt_stale_resume_and_same_checkpoint_thread(client):
    run = start(client, "Engineer, Texas", target_postings=4)
    paused = wait_for(client, run, "awaiting_clarification")
    record = client.app.state.runs.runs[UUID(run)]
    thread = record.config["configurable"]["thread_id"]
    interrupts = record.runtime.graph.get_state(record.config).interrupts
    assert interrupts and interrupts[0].value["questions"] == paused["clarification"]["questions"]
    assert paused["clarification"]["choices"]["0"][0] == "Mechanical Engineer"
    path = f"/api/runs/{run}/resume"
    resume = {"revision": paused["clarification"]["revision"], "answers": ["Mechanical Engineer"]}
    assert client.post(path, json={**resume, "answers": [" "]}).status_code == 422
    assert client.post(path, json={**resume, "revision": str(uuid4())}).status_code == 409
    assert client.post(path, json=resume).status_code == 202
    assert client.post(path, json=resume).status_code == 409
    final = wait_for(client, run, "completed", "completed_with_limitations")
    assert record.config["configurable"]["thread_id"] == thread
    assert (final["plan"]["canonical_title"], final["plan"]["location"], final["plan"]["country"]) == (
        "Mechanical Engineer", "Texas", "US",
    )
    history = client.get(f"/api/runs/{run}/report").json()["run_notes"]["source"]["clarification_history"]
    assert history[0]["questions"] == paused["clarification"]["questions"]
    assert history[0]["answers"] == ["Mechanical Engineer"]


def test_vague_answer_yields_fresh_interrupt_and_only_one_concurrent_resume(client):
    run = start(client, "Engineer, Texas", target_postings=4)
    path = f"/api/runs/{run}/resume"
    first = wait_for(client, run, "awaiting_clarification")["clarification"]
    assert client.post(path, json={"revision": first["revision"], "answers": ["Any type"]}).status_code == 202
    second = wait_for(client, run, "awaiting_clarification")["clarification"]
    assert second["attempt"] == first["attempt"] + 1 and second["revision"] != first["revision"]
    payload = {"revision": second["revision"], "answers": ["Mechanical Engineer"]}
    with ThreadPoolExecutor(max_workers=2) as threads:
        statuses = list(threads.map(lambda _: client.post(path, json=payload).status_code, range(2)))
    assert sorted(statuses) == [202, 409]
    wait_for(client, run, "completed", "completed_with_limitations")


def test_unresolved_clarification_stops_at_the_server_attempt_budget(client):
    run = start(client, "Engineer, Texas")
    for expected_attempt in (1, 2):
        clarification = wait_for(client, run, "awaiting_clarification")["clarification"]
        assert clarification["attempt"] == expected_attempt
        assert client.post(f"/api/runs/{run}/resume", json={
            "revision": clarification["revision"], "answers": ["Any type"],
        }).status_code == 202
    result = wait_for(client, run, "failed")
    assert result["clarification"] is None and not result["report_available"]


def test_zero_evidence_and_expiration(client):
    run = start(client, example_id="zero-evidence")
    state = wait_for(client, run, "completed_with_limitations")
    assert state["counts"]["relevant_postings"] == 0
    assert len(state["attempts"]) == 3 and state["counts"]["provider_requests"] == 3
    assert any(event["stage"] == "broaden" for event in state["events"])
    assert client.get(f"/api/runs/{run}/report").json()["market_outlook"]["classification"] == "insufficient_evidence"
    manager = client.app.state.runs
    with manager.lock:
        manager.runs[UUID(run)].touched -= manager.ttl + 1
    assert client.get(f"/api/runs/{run}").status_code == 404


def test_cancel_paused_run_and_forbid_resume(client):
    run = start(client, "Engineer, Texas")
    paused = wait_for(client, run, "awaiting_clarification")
    result = client.post(f"/api/runs/{run}/cancel")
    assert result.json()["status"] == "cancelled"
    assert result.json()["clarification"] is None
    assert client.post(f"/api/runs/{run}/resume", json={
        "revision": paused["clarification"]["revision"], "answers": ["Mechanical Engineer"],
    }).status_code == 409
    assert client.get(f"/api/runs/{run}/report").status_code == 409


def test_active_cancellation_and_worker_limit():
    entered, release = Event(), Event()

    def factory(_settings, _request, check):
        entered.set()
        release.wait(5)
        check()
        raise AssertionError("Cancelled worker scheduled more work")

    with TestClient(create_app(Settings(_env_file=None, web_max_active_runs=1), runtime_factory=factory)) as client:
        run = start(client)
        try:
            assert entered.wait(3)
            path = f"/api/runs/{run}"
            assert client.get(path + "/report").status_code == 409
            outsider = TestClient(client.app)
            assert outsider.post("/api/runs", json={"request": "Engineer, Texas"}).status_code == 429
            assert client.post(path + "/cancel").json()["status"] == "cancelling"
        finally:
            release.set()
        wait_for(client, run, "cancelled")


def test_request_controls_and_sanitized_failure(client):
    path = "/api/runs"
    assert client.post(path, json={"request": "x"}).status_code == 422
    assert client.post(path, json={"request": "Data Analyst, Bangalore", "max_provider_calls": 13}).status_code == 422
    assert client.post(path, json={"request": "x" * 16500}).status_code == 413
    assert client.post(path, headers={"Origin": "https://unapproved.example"}, json={"request": "Engineer, Texas"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "foreign.example"}).status_code == 400

    def fail(*_args):
        raise ValueError("credential-value in C:/private/file")

    client.app.state.runs.factory = fail
    run = start(client)
    response = wait_for(client, run, "failed")
    assert "credential-value" not in json.dumps(response) and "C:/private" not in json.dumps(response)


def test_import_legacy_brief_without_running_graph(client):
    source = Path("docs/examples/texas-zero-evidence.json").read_text(encoding="utf-8")
    client.app.state.runs.factory = lambda *_: pytest.fail("Import must not run a graph")
    result = client.post("/api/reports/import", json=json.loads(source))
    assert result.status_code == 201, result.text
    assert result.json()["mode"] == "imported" and result.json()["counts"]["provider_requests"] == 0
    assert client.get(f"/api/runs/{result.json()['id']}/report").json()["report_id"] == json.loads(source)["report_id"]
    assert client.post("/api/reports/import", json={"version": "unknown"}).status_code == 422
