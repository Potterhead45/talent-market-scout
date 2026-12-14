# Fictional report examples

| Hiring request | What to inspect | Files |
| --- | --- | --- |
| Data Analyst, Bangalore | The fixture returns 222 rows, including one deliberately repeated source. The real graph deduplicates them, retains 221 postings and processes them in 12 skills batches. The brief shows comparable pay, evidence-linked skills and recruiting recommendations. | [JSON](bangalore-analyst.json) · [Markdown](bangalore-analyst.md) |
| Engineer, Texas | The actual graph asks for a specialty. The fixture answers Mechanical Engineer and resumes the original thread. The approved search exhausts three fictional provider calls and returns an insufficient-evidence brief. | [JSON](texas-mechanical-engineer.json) · [Markdown](texas-mechanical-engineer.md) |

From the project root, run `python -m scripts.generate_synthetic_examples` in the project virtual environment. Both reports are created by the research graph with a fixed fixture clock and stable report IDs. Both are validated against MarketBrief. The examples use fictional employers, values, snippets and `.example` listing URLs.

The older [`texas-zero-evidence.json`](texas-zero-evidence.json) is a separate deterministic test fixture for saved-report compatibility.
