# Report generation

The graph supports online intake through reporting, a saved discovery dataset, or a validated saved analysis export. Preparation validates salary calculations against original normalized observations, applies reporting-only skill requalification to legacy inputs, and redacts configured credentials, credential-like strings and local paths. Legacy metadata is carried as null where unavailable. The original export remains intact.

## MarketBrief 1.0

The nested Pydantic schema stores a UUID, UTC generation time, original request where available, clarified criteria, approved search plan, executive summary, demand, compensation, skills, hiring recommendations, outlook, evidence appendix, run notes, warnings, limitations, status, and data origin. Evidence IDs remain stable and acquire deterministic display labels such as E001. Claim confidence carries the unique evidence IDs, count, denominator, and limitations. A missing source link is displayed as unavailable. The report distinguishes an insufficient market sample from whether the report itself was generated successfully.

## Grounded synthesis and validation

Groq receives compact verified counts and the list of available highlight options. It returns a Pydantic object selecting a supporting claim and a strategy focus. Templates supply the sentences, so the model cannot change a posting count, salary figure, evidence ID, recommendation gate, or outlook. The executive summary has two or three sentences. The model can receive one bounded repair request after malformed or unsupported output. Missing credentials, a zero request budget, sparse empty evidence, and exhausted repair all have deterministic paths.

The validator checks evidence IDs, unique counts, approved scope, and normalized salary arithmetic. It compares the proposed report to a fresh deterministic projection of the authoritative analysis and the allowed narrative choice. A salary range or confidence label outside that projection fails validation. The analysis remains available if publication validation fails.

## Recommendation rules

- **Title.** Use the approved canonical title and disclose whether it appears verbatim after normalization in the eligible postings. A report recommendation does not change the requested role or specialty.
- **Pay.** Recommend a provisional annual interquartile range only when one comparable advertised currency group fits the scope, contains at least 10 observations, has at least Medium confidence, and has identifiable source references. A requested seniority or currency must match. Multiple remaining currencies, estimated pay and single observations yield an unavailable recommendation.
- **Skills.** Medium or High confidence and explicit required wording in at least two postings and 30% of analyzed snippets can support a potential core requirement. Explicit preferred mentions can support optional competencies. Other grounded mentions go to hiring-manager confirmation. The skill ranking retains unique counts and marks ties.
- **Strategy.** Pay evidence collection, essential versus preferred requirements, and scoped sample expansion derive from the observed sample. These are recommendations with rationale, not predictions about candidate behaviour.

## Private outputs and audit

JSON and Markdown are rendered from the same validated object and written as a pair under `local-output/`. Markdown escapes untrusted text and creates links only for acceptable HTTP(S) sources without URL credentials or local hosts. JSON includes explicit nulls, stable evidence IDs, and brief supporting excerpts rather than raw provider responses. Markdown includes display labels, source links, and the confidence and evidence counts.

New discovery exports retain the original request, clarification history, interpreted criteria, discovery attempts and page records, provider budgets and errors, and completion status. New analysis exports carry those notes forward. Analysis and report call totals are recorded independently. A legacy analysis without discovery details still reports its validated analysis totals; it does not invent an earlier history.

See the [synthetic Markdown](examples/texas-zero-evidence.md) and [synthetic JSON](examples/texas-zero-evidence.json) examples. Their inputs are fictional. Real reports belong in the ignored private output directory.
