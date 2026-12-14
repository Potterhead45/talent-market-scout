# Talent Market Scout

**Fardeen Raza · Technical write-up**

I built Talent Market Scout to turn a hiring request into a brief a recruiter can inspect and challenge. It records the approved role and geography, separates supported evidence from uncertain results, and links findings back to the postings that contributed to them.

I chose **LangGraph** because the workflow needed explicit branches, stable state and an interruption that could survive a user taking time to answer. A typed `StateGraph` routes intake through clarity assessment, bounded discovery, analysis and reporting. When an essential field is missing, `interrupt()` pauses the graph. `Command(resume=answers)` continues under the original thread ID, and the recruiter workspace can recover that run after a browser refresh. **Groq** supplies structured responses and tool selection. **Jooble** supplies searchable postings through separate India and US routes. **Pydantic** validates the search, analysis and report boundaries.

The graph checks model-selected searches against approved titles, geography and remaining budgets. It deduplicates by source ID, canonical URL or a conservative fingerprint. A posting missing proof of a required criterion remains uncertain and stays out of relevant counts. A bounded broadening step changes query syntax while keeping the agreed scope. Analysis processes snippets in batches. I use the model to propose skills and require a matching excerpt before retaining each finding. Deterministic code computes counts, salary normalization and percentiles. This keeps arithmetic reproducible and lets demand and compensation survive a model failure. The report has a deterministic wording fallback and uses the same validated data for JSON and Markdown.

I report confidence and coverage alongside the result because one salary, a few postings, or a low share of analyzed snippets support different conclusions. The report distinguishes original publication from last update. It leaves outlook insufficient when applicant supply and time-to-fill are unavailable. The public demo uses fictional data so anyone can exercise the real graph without credentials or publishing provider-derived evidence.

The project passed **176 backend tests, three frontend tests and four browser tests**. A synthetic stress case processed **221 unique postings in 12 analysis batches**. Real provider coverage, rate limits and missing metadata can constrain the sample. Checkpoints and run ownership are in memory, so a server restart ends active runs.
