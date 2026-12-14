# Analysis pipeline

Live analysis starts after discovery finalizes its evidence. Saved-data analysis starts from a validated Phase 2 export and never enters discovery. The input validator checks the approved plan, aggregate discovery counts, evidence market and identity, and each listing's original provenance. Exports written by Phase 3 preserve the explicit-date flag and discovery metadata. For earlier exports, the two documented Phase 2 default-window assumptions identify a fully default window. Missing discovery diagnostics are disclosed.

## Preparation and batching

Preparation uses only relevant discovery IDs. Known out-of-window original publications are excluded. An explicit date window also excludes unknown original publications. Default windows may retain records with unknown original publication dates. Publication, update, and retrieval time stay separate. Recency totals cover the accepted discovery sample and demand breakdowns use the analysis-eligible subset.

The model receives stable evidence IDs and sanitized snippets only. Preparation decodes entities, strips markup and hidden script/style content, normalizes whitespace, removes common instruction-like segments, and limits snippet length. Source fields remain in their original evidence record. Jooble provides snippets, so these inputs are classified as snippets or missing. No full description is inferred. The extraction model has no tools and receives neither source URLs nor account credentials. LangSmith tracing is disabled for the extraction call.

The graph sorts IDs, packs up to 20 postings or 24,000 serialized evidence characters per turn, and runs exactly one batch at a time. A per-snippet cap of 1,000 characters can shrink with tighter configured input budgets. The exact encoded JSON payload is measured, and the system prompt is small and fixed. The verified Groq model advertises a 131,072-token context window. The 32,000-character configuration ceiling and 8,192 generated-token cap keep requests below that context limit. The default run allows 20 model requests including retries. This supports more than 200 snippets within the standard budget when packing permits. [Groq model limits](https://console.groq.com/docs/model/openai/gpt-oss-20b)

## Verification and merging

Groq suggests explicit technical skills, tools, domain or soft skills, and separately labelled responsibility, seniority, and salary context. Responses use JSON or schema mode and pass the same Pydantic validation. The batch must account for every supplied evidence ID, including snippets with no mention. Each finding's supporting excerpt must occur in that snippet after normalizing case and whitespace. The phrase must occupy a literal, token-bounded span in the excerpt. Clear negations and instruction-like evidence are rejected. Required or preferred status needs an explicit cue in the excerpt. Model context findings never set salary amounts or enter explicit skill counts.

An invalid response or entirely unsupported set of nonempty findings is retried under the configured malformed-output budget. Rate-limit or availability errors halt further requests. Failed or skipped batches do not count as successfully analyzed. The graph still runs demand and compensation. Validated results are ordered deterministically and deduplicated by evidence ID across batches. Frequency percentages divide each canonical skill's unique posting count by the number of successfully analyzed postings, including successfully processed postings with no explicit mention.

| Reported canonical name | Reviewed equivalents |
| --- | --- |
| JavaScript | JS, JavaScript |
| React | React, React.js, ReactJS |
| PostgreSQL | PostgreSQL, Postgres |
| Microsoft Excel | Microsoft Excel, MS Excel, Excel |
| AWS | Amazon Web Services, AWS |
| SQL | Structured Query Language, SQL |

The output preserves the original extracted phrase, evidence ID, support, and requirement status. Related technologies remain separate. Responsibilities, seniority and salary context appear separately from the explicit skill frequencies. Demand breakdowns use original posting fields and conservative title and locality normalization. Provider totals remain outside verified demand counts.

Phase 4 applies a second, deterministic competency check before aggregation and to imported Phase 3 extracts. Reviewed source phrases can map to a different canonical label. Chart-building maps to Data visualization, pulling data maps to Data extraction, and working with numbers maps to Numerical aptitude. “Clean it” maps to Data cleaning only when the supporting excerpt identifies a data object. Lists of product surfaces and business objectives remain context. Generic tool references are omitted. Requirement labels still need explicit local wording. Saved-analysis requalification preserves the original phrase and excerpt and makes no extraction requests.
