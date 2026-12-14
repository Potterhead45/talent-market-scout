# Discovery pipeline

## Tool execution and regional scope

Discovery starts after a validated plan. The provider resolver selects India or the United States using the plan's own country. It checks regional configuration before the first model tool turn. Missing regional credentials and unsupported markets are recoverable outcomes with zero HTTP calls. The legacy key works only on the market encoded by its base URL. The same credential cannot be configured in both markets. The transport disables redirects and automatic retries, and request logging displays a redacted Jooble path. [Jooble API reference](https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation)

On each turn Groq sees the approved plan, candidate keywords and their next eligible pages, the target, and compact counts from past tool calls. The selection node retains an `AIMessage` with scope-validated arguments. The executor checks the exact location, country, per-run page size, keyword, and eligible page. It runs the selected LangChain tool and returns a matching `ToolMessage` with counters and status. Invalid requests receive corresponding rejection messages and consume no provider calls. Job text, links, and employers stay outside the discovery model's input. The executor serializes parallel selections so the first call can exhaust the budget or reach the target before a second call is sent. [Groq local tool calling](https://console.groq.com/docs/tool-use/local-tool-calling)

## Budgets, pagination, and retries

| Control | Default and enforcement |
| --- | --- |
| Relevant unique target | 100. Stop scheduling as soon as a page reaches the goal. The last page is retained in full, so the final count can exceed the target. |
| Provider calls | 12 per run. Every adapter invocation for an eligible page counts, including a retry. |
| Model tool rounds | 4 per attempt. Empty and invalid selections consume a round. Each model turn can return up to eight tool calls. |
| Page ceiling | 20 pages per keyword query. Page size is the smaller of 20 and the requested target. |
| Broadening | 2 after the initial attempt. Each attempt has distinct candidate query fingerprints. |

Each query starts at page one. The model can choose an eligible next page or a different candidate. A full page remains pageable even when Jooble reports a low total. An empty page, no newly observed source IDs for that query, exhausted pages, or the page ceiling closes that candidate. Short pages can also continue when the provider reports more results. A location, country, and normalized keyword/page fingerprint prevents repeating a request as a new tool action. Provider-reported totals are advisory and are recorded per page.

Timeouts, network/server errors and rate limiting can receive one retry per selected page. The node uses the provider's `Retry-After` delta or HTTP date when present, with a maximum wait of two seconds. Longer delays end that request without another outbound call. Other retryable failures use a half-second wait. The graph stops sending requests after a permanent regional authentication failure, unavailable endpoint or unresolved rate limit. Bad payloads close the selected query. Accepted evidence from earlier pages survives failures.

## Sufficiency and broadening

After initialization and each tool round, a conditional edge follows the sufficiency decision. It checks relevant unique evidence, provider availability, the request and model budgets, and eligible pages. If an attempt cannot improve the result and a new eligible query is available, the next attempt changes keyword syntax from the initial quoted phrases to unquoted titles and then to a reordered expression of the same role tokens. The provider's interpretation of keywords varies, so broader syntax can still return overlapping pages. Deduplication applies across attempts.

The query generator uses the canonical title, safe word-order variants, and a small set of known role equivalents. This sacrifices some title recall to keep the variants within the approved specialty. The approved plan stays intact through every attempt, including the date range, seniority, employment type, work arrangement, and exact geography. Attempt records preserve old and new queries, the reason for trying them, preserved constraints, page results, and remaining budget.

Completion records the reason, including target reached, exhausted queries or budgets, model stop or failure, or an unavailable provider. CLI summaries count rejection and uncertainty reasons across unique records. The output distinguishes a usable partial dataset from a blocked run. Sessions use process-local checkpoints. Each normal discovery request gets its own thread.
