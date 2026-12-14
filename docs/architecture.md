# Architecture

## Local recruiter workspace

```mermaid
flowchart LR
    Browser[React recruiter workspace] -->|same-origin HTTP and bounded polling| API[FastAPI typed routes]
    API -->|check cookie ownership| Manager[In-memory run manager]
    Manager -->|bounded worker and run thread| Graph[Existing LangGraph workflow]
    Graph -->|tasks, updates, and interrupt snapshot| Manager
    Browser -->|revision and answers| API
    Manager -->|Command resume with original thread config| Graph
    Graph -->|validated MarketBrief and renderer artifacts| Manager
    Saved[Saved MarketBrief JSON] -->|local import and validation| API
    Manager -->|owner-scoped report and downloads| API
```

The API exposes narrow status and progress projections while execution stays inside the existing graph. Synthetic runs inject fictional provider and model dependencies into the same graph. A local JSON import validates and re-renders the report directly. Read [API reference](api-reference.md), [frontend architecture](frontend-architecture.md), [session management](session-management.md), and the [UI guide](ui-guide.md) for the web layer.

New run notes keep aggregate reasons for rejected and uncertain postings and report executed pages separately from provider-reported totals. The credential-free [preview factory](deployment-readiness.md) uses the same graph and web routes with live research unavailable. See [robustness and recovery](robustness.md) for interruption and persistence decisions.

## Research graph

```mermaid
flowchart TD
    A([START]) --> B[Intake request]
    B -->|Valid input| C[Assess request clarity]
    B -->|Empty input| Z([END])
    C -->|Unresolved and attempts remain| D[Human clarification]
    D -->|Command resume on the same thread| C
    C -->|Resolved| E[Generate search plan]
    C -->|Assessment failed or attempts exhausted| Z
    E -->|Plan only or planning error| Z
    E -->|Discovery requested and plan validated| P[Prepare regional discovery]
    P --> S[Assess search sufficiency]
    S -->|Continue| L[Groq selects tool calls]
    L -->|Tool calls returned| T[Validate and execute selected tools]
    L -->|Model stops or fails| S
    T --> S
    S -->|Broaden within approved scope| W[Open another search attempt]
    W --> S
    S -->|Complete, partial or unavailable| F[Finalize coverage]
    F -->|Discovery only| Z
    F -->|Analysis requested| A1[Prepare eligible evidence and pack batches]
    O[Validated saved discovery dataset] --> A1
    A1 -->|Snippet batches available| A2[Analyze next evidence batch]
    A1 -->|No snippet batches| A3[Merge verified extractions]
    A2 -->|Batches and request budget remain| A2
    A2 -->|Done or budget exhausted| A3
    A3 --> A4[Calculate demand and recency]
    A4 --> A5[Calculate compensation]
    A5 --> A6[Aggregate skills and competencies]
    A6 --> A7[Validate structured analysis]
    A7 -->|Analysis only| Z
    A7 -->|Report requested| R1[Prepare report context]
    Saved[Validated saved analysis] --> R1
    R1 -->|Eligible evidence and synthesis enabled| R2[Select approved narrative claims]
    R1 -->|No eligible evidence or offline| R3[Compose deterministic brief]
    R2 --> R4[Validate market brief]
    R3 --> R4
    R4 -->|Repair budget available| R2
    R4 -->|Narrative unavailable| R3
    R4 -->|Valid| R5[Render JSON and Markdown]
    R4 -->|Source or validation failure| Z
    R5 --> Z
```

## Graph and checkpointing

```mermaid
sequenceDiagram
    actor Recruiter
    participant UI as React workspace
    participant API as FastAPI and run manager
    participant Graph as LangGraph
    participant Saver as InMemorySaver
    Recruiter->>UI: Submit hiring request
    UI->>API: Create owned run
    API->>Graph: Start with thread configuration
    Graph->>Saver: Save clarification interrupt
    UI->>API: Poll run status
    API-->>UI: Questions and clarification revision
    Recruiter->>UI: Answer clarification
    UI->>API: Resume run with answers and revision
    API->>Graph: Command(resume=answers), same thread
    Graph->>Saver: Restore checkpoint and record answers
    Graph-->>API: Observable progress and validated brief
    UI->>API: Request report or download
```

1. **Intake request** checks that the original request has content and initializes Phase 1 state.
2. **Assess request clarity** uses Groq's Pydantic structured response to resolve role, location, and country. Requested optional preferences are extracted when present. Each assessment supplies a routing reason, explicit assumptions, and up to three essential questions. The graph also guards against treating a bare generic title such as Engineer as a resolved specialty. A clearly vague or malformed answer preserves the prior assessment and consumes one attempt without a further Groq request.
3. **Human clarification** calls `interrupt()` with the checkpointed questions and attempt number. The CLI reads the actual `Interrupt` and invokes `Command(resume=answers)` under the original UUID-backed `thread_id`. The node restarts on resume, receives its answers from `interrupt()`, and records the turn once. The node performs no provider calls.
4. **Generate search plan** assembles the approved scope, applies the target count and default 30-day window, and asks Groq for structured title variants. The application combines the variants with the approved inputs in a Pydantic search plan. The plan validates dates and drops duplicate variants and simple extensions or truncations of the canonical title. The graph compares every scope field against the approved criteria before accepting the result. Published assumptions come from the clarity assessment and the application defaults.

`StateGraph` compiles with an `InMemorySaver` by default. The checkpoint serializer explicitly permits the application's state models. Independent thread IDs isolate state within the process. Reuse an interrupted thread ID only with that graph and saver. The checkpoint contains user input and model output. A future persistent saver will need an access and retention policy. LangGraph restarts interrupted nodes from the beginning, so assessment and planning stay outside the interrupting node. [LangGraph interrupt lifecycle](https://docs.langchain.com/oss/python/langgraph/interrupts)

## Typed state

Fields use replacement semantics unless marked append. The graph's separate input schema accepts only the hiring request.

| State field | Owner and update |
| --- | --- |
| `hiring_request` | Caller provides the original request once per thread. |
| `canonical_role`, `location`, `country` | Clarity node projects the latest evaluated core criteria. Each may be absent while clarification is pending. |
| `seniority`, `work_arrangement`, `employment_type`, `preferred_currency` | Clarity node projects optional requested criteria. |
| `assessment` | Clarity node stores the latest validated Pydantic assessment, including dates, missing essentials, assumptions, and routing reason. |
| `clarification_questions` | Clarity node replaces the current question list. The CLI displays it for the pending interrupt or unresolved outcome. |
| `clarification_answers` | Clarification node replaces the latest answer list on each resume. |
| `clarification_history` | Clarification node appends one validated question/answer turn using a list reducer. |
| `clarification_attempt_count` | Intake initializes it to zero. The clarification node increments it after resume. |
| `search_plan` | Intake initializes it to null. Planning writes the validated result on success. |
| `retrieved_postings` | Intake initializes the normalized batch to empty. The executor replaces it with the latest tool round's normalized postings. |
| `current_search_attempt`, `search_retry_count`, `active_search_queries` | Discovery preparation or broadening sets the attempt and approved candidate next pages. Execution advances or closes each selected query. |
| `pending_tool_message`, `invalid_tool_arguments`, `tool_messages` | Selection records sanitized tool calls. Execution writes corresponding compact tool messages. A new attempt clears the attempt-local transcript. |
| `provider_call_count`, `tool_round_count`, `attempt_tool_rounds` | Executor replaces the run-level outbound request count. Selection increments the two model-turn counters. Broadening resets the per-attempt counter. |
| `executed_query_fingerprints`, `seen_page_source_ids` | Executor replaces these run-level indexes after adding executed queries and observed source IDs. |
| `raw_posting_count`, `normalized_posting_count`, `duplicate_count` | Executor replaces cumulative counts. |
| `unique_postings`, `relevant_postings`, `rejected_postings`, `uncertain_postings` | Executor replaces the accumulated evidence map, relevant evidence IDs, and excluded ID-to-reason maps. Every evidence record owns normalized posting data and retrieval provenance. |
| `search_attempt_history` | Preparation and broadening append attempts. Execution replaces the active attempt with its page outcomes and remaining budget. |
| `provider_errors` | Preparation and execution append sanitized typed provider issues. |
| `provider_unavailable`, `model_stopped`, `model_failed` | Preparation, selection and execution set terminal or attempt-local signals for routing. |
| `search_sufficiency`, `discovery_completion_reason`, `partial_result`, `data_coverage` | Sufficiency replaces the routing decision. Finalization writes the reason and final dataset diagnostics. |
| `analysis_explicit_window`, `analysis_source_limits` | Preparation resolves date-window semantics and source limitations from the online assessment or validated saved export. |
| `analysis_eligible_ids`, `analysis_preparation`, `analysis_batches`, `analysis_snippet_limit` | Preparation writes eligible evidence IDs, date exclusions, snippet counts, ID-only batch definitions, and the text limit. |
| `analysis_batch_status`, `analysis_batch_results`, `analysis_batch_index`, `analysis_llm_calls` | The serial batch node advances its cursor and writes success, failure, or skip status, request counts, and verified extraction results. |
| `analysis_failed_batch_ids`, `analysis_analyzed_ids`, `analysis_findings` | Merge consolidates verified findings, records failed batch IDs, and takes the union of successfully analyzed IDs. |
| `analysis_demand`, `analysis_compensation`, `analysis_skills` | The corresponding deterministic node writes its Pydantic section, with evidence counts and independent confidence. |
| `analysis_warnings`, `analysis_status`, `analysis_results` | Preparation and batch execution write bounded diagnostics. Validation writes the final status and cross-validated structured result, including source references. |
| `source_run_notes`, `planning_llm_calls` | Online runs retain intake and discovery metadata. Saved evidence carries available historical notes. Analysis includes them in its export. |
| `report_source`, `report_id`, `report_generated_at` | Preparation validates redacted authoritative inputs and fixes the report identity and timestamp. |
| `report_choice`, `report_llm_calls`, `report_repair_attempts`, `report_narrative` | Synthesis and fallback choose only approved wording references and record the bounded attempt history. |
| `final_market_brief`, `report_validation`, `report_artifacts` | The validator writes the typed brief and the renderer serializes the same object into JSON and Markdown. |
| `assumptions` | Clarity replaces assessment assumptions. Planning combines them with date defaults and plan assumptions. |
| `warnings`, `errors` | Nodes append safe messages using list reducers. |
| `execution_status` | Nodes replace the lifecycle status. Planning produces `plan_ready` or `failed`. Discovery sets `discovering`, then finishes with `discovery_complete`, `discovery_partial`, or `discovery_unavailable`. |

## Model and provider boundaries

The graph accepts a planner, an optional saver, and a clock. Tests inject those dependencies to control model results, verify checkpoint behavior, and exercise date handling. The production planner uses `ChatGroq.with_structured_output()` with schema mode for clarity, and JSON mode with local Pydantic validation for title variants. A clarity error is terminal. When optional variant generation fails, the validated canonical title remains available and the graph emits a warning. The discovery node checks title variant eligibility before it creates provider queries. [Groq structured outputs](https://console.groq.com/docs/structured-outputs)

`JobsProvider.search` accepts a typed request and returns normalized postings with page size, current page, optional result count, and optional next page. The Jooble adapter fixes the query radius at zero, checks the request country against the configured endpoint, and maps HTTP and validation failures to typed error codes. Jooble's one-page response must provide a traceable ID, title, and HTTP(S) listing link per record. Missing optional fields stay null. The adapter preserves salary text and the distinct update timestamp. It shields the key-bearing request path in HTTPX log messages and disables redirects. [Jooble REST API reference](https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation)

`build_job_search_tool` exposes the typed provider through LangChain `@tool`. Groq receives its schema through `ChatGroq.bind_tools()`. The discovery executor acts as a serial equivalent to a ToolNode so several calls in one response share a single mutable request budget and each subsequent call sees the preceding call's progress. It preserves tool-call IDs in matching `ToolMessage` responses. Provider data remains in the graph's evidence state. [Groq local tool calling](https://console.groq.com/docs/tool-use/local-tool-calling) · [LangGraph conditional edges](https://docs.langchain.com/oss/python/langgraph/graph-api)

Analysis shares its node graph between the discovery continuation and the saved-data entry point. It uses only the latter's validated evidence when reading a dataset. One checkpointed batch index controls sequential selection and retries. A skipped or failed extraction still leads to deterministic demand and compensation nodes. The final result validates coverage denominators and confirms that evidence references point to the proper accepted or successfully analyzed sets. [Analysis pipeline](analysis-pipeline.md)

Reporting reuses the same nodes after online analysis, saved discovery analysis, and saved analysis. An invalid synthesis response can re-enter the synthesis node once within the configured budget. The fallback is deterministic, and a terminal report error preserves the analysis. [Report generation](report-generation.md)

## Evidence-to-report pipeline

```mermaid
flowchart LR
    P[Selected provider page] --> N[Normalize with provenance]
    N --> D[Deduplicate source evidence]
    D --> C{Eligibility decision}
    C -->|Rejected or uncertain| X[Run diagnostics]
    C -->|Relevant| E[Prepare analysis evidence]
    E --> S[Deterministic demand and compensation]
    E --> L[Bounded snippet batches]
    L --> V[Validate excerpts and evidence IDs]
    S --> A[Validated market analysis]
    V --> A
    X --> R[MarketBrief run notes]
    A --> B[Validate typed MarketBrief]
    R --> B
    B --> O[Same report rendered to JSON and Markdown]
```

Each demand claim uses the observed relevant sample. Compensation considers only comparable observations within currency and salary-kind groups. Skills use the successfully analyzed subset as their denominator. Source limitations and sample size affect confidence independently per metric. The zero-evidence path preserves search diagnostics and unavailable states without extending approved scope. [Data quality](data-quality.md) · [Confidence methodology](confidence-methodology.md)
