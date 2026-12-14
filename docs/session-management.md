# Web run and session management

FastAPI assigns a random owner token with 256 bits of entropy in the HttpOnly `talent_scout_session` cookie scoped to `/api`. It uses `SameSite=Strict` and sets `Secure` when served via HTTPS. The run manager holds a SHA-256 fingerprint of that token and checks ownership on every status, events, resume, cancel, report and download request. A run UUID and a LangGraph thread ID are distinct. The internal thread ID stays server-side. Requests for expired and unowned runs share a `404` response.

The run store is local to the server process, with a 32-record capacity and two workers by default. One execution per session may be active at a time. Paused runs release their worker slot and retain the graph and checkpointer. Completed runs retain validated artifacts for the session. Paused and completed runs expire after 45 minutes of inactivity by default and are purged during subsequent store access. Server restart loses the in-memory runs. Browser refresh in the same tab retains the current run ID and recovers the server state without restarting provider work.

```mermaid
stateDiagram-v2
    [*] --> running
    running --> awaiting_clarification: LangGraph interrupt
    awaiting_clarification --> running: Current revision and Command resume
    running --> discovering
    discovering --> analyzing
    analyzing --> generating_report
    generating_report --> completed
    generating_report --> completed_with_limitations
    running --> failed
    awaiting_clarification --> cancelled
    running --> cancelling
    discovering --> cancelling
    analyzing --> cancelling
    generating_report --> cancelling
    cancelling --> cancelled
```

The worker observes LangGraph `tasks` and `updates` streams. A stage whitelist and typed counter projection omit internal inputs, raw outputs and hidden reasoning. When `get_state()` exposes an actual graph interrupt, the manager publishes its questions, options and a fresh opaque revision. Resume claims the revision under the same lock used for run mutations and sends `Command(resume=answers)` with the original `thread_id`. The graph reassesses unclear answers, up to the configured clarification limit. Search-plan review is read-only. A separate plan-approval interrupt was deferred because editable plans would require a distinct scope-validation and authorization contract.

For cancellation, a paused run closes immediately. An active run switches to `cancelling`; execution checks the flag at dependency and graph boundaries and stops scheduling work. A synchronous HTTP request already in flight can finish. Report versions and links are validated before display. Output names derive from a UUID and downloads read in-memory renderer artifacts.

This is a loopback development service. Defaults exclude live research, restrict browser origins, enforce trusted hosts, cap request bodies, and bound worker and provider budgets. Public deployment with private data would require real authenticated tenancy, TLS, persistent shared sessions and checkpoints, rate limits, audit and deletion controls, plus provider licensing review. Keep live access disabled for public synthetic demonstrations.
