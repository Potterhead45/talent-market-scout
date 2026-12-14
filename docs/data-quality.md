# Data quality and evidence

## Record handling

Jooble records require a provider ID, title, and a valid HTTP(S) listing URL. Invalid rows can be skipped within a partial page. Missing optional text and invalid optional update timestamps stay null. The graph preserves the original title and location plus normalized equivalents, derives the search market from regional routing, and records retrieval time separately from publication and update time. Jooble's documented `updated` field is a last-update timestamp. It is unavailable as evidence of original publication. [Jooble response schema](https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation)

## Deduplication and provenance

First match the provider and source ID. Otherwise match the listing URL after removing fragments and known tracking parameters while keeping other parameters, including requisition IDs. As a final option, match normalized title, employer, locality and country with the same explicit requisition identifier in the source snippet. Title, employer and locality alone are insufficient. A matching row adds search provenance to the original evidence record. Confirmed duplicates can fill missing fields on that record. The first provider/source pair determines the evidence UUID, which stays stable for that record through pagination and broadening. A separate run that sees a different alias first can assign a different UUID.

Each evidence record links its identifier to the provider, source ID and URL, selected keywords, approved geography, page, attempt and UTC retrieval time. The matcher can miss reposts with no common ID, URL or requisition identifier. Reused requisition IDs or tracking parameters misused as job identifiers can lead to rare false merges.

## Eligibility

Title checks recognize the selected role phrase and conservative equivalents. Locality checks include common Indian city aliases and US state names and postal abbreviations. Clear mismatches in title, place, country, explicit seniority, employment type, arrangement or publication-date bounds are rejected. Missing location or missing proof of a requested constraint creates an uncertain record when there is no clear mismatch. An unknown date under the default lookback may remain relevant and is counted as missing date coverage. An explicit date range requires an original publication date for confirmed eligibility. These rules can leave sparse, alternate, or ambiguous naming unconfirmed.

## Final coverage

| Metric | Definition |
| --- | --- |
| Raw records | Rows returned in recognized job arrays, including malformed job rows. |
| Valid normalized records | Rows that can be converted to a typed posting before deduplication. |
| Duplicates | Valid normalized rows minus unique evidence records. |
| Unique records | Number of evidence IDs after deduplication. |
| Relevant, rejected, uncertain | Mutually exclusive outcomes for each unique record. Only relevant records count toward target. |
| Field availability | Counts for employer, salary text, usable structured salary, currency, salary period, original publication date, update timestamp and snippet. |
| Field percentages | Each available field count divided by relevant unique records × 100. Empty relevant datasets have null percentages. |
| Distinct employers and geographic distribution | Counts over relevant unique records, based on normalized employer names and listing locality labels. |

Salary text availability is independent of usable compensation. The normalization rules recognize explicit currency codes and unambiguous currency markers with literal positive amounts and explicit periods, including supported ranges. A bare dollar symbol supplies no currency. A usable salary record requires at least one structured amount, a known currency and a known pay period, and excludes explicitly estimated amounts. Unrecognized salary phrasing remains as source text. The pipeline does not calculate market pay statistics.

Live Jooble evidence stays in the ignored `local-output/` directory. Test records are synthetic. Public reuse of Jooble-derived examples remains subject to permission under the applicable agreement. [Jooble India Terms of Service](https://in.jooble.org/info/terms) · [Jooble US Terms of Service](https://jooble.org/info/terms)

## Analysis eligibility and recency

Phase 3 leaves discovery classifications and source fields in place. It uses the accepted evidence as the recency denominator and independently checks known original publication dates for analysis eligibility. Unknown publication dates stay eligible under a default window, with the gap disclosed. When the user supplies a date bound, unknown publication dates are excluded from analysis. A last-update timestamp outside the requested window is tracked in the separate update distribution. It does not prove when the posting was published. Retrieval timestamps document when the evidence was captured.

Analysis normalizes historical salary text at read time using the [compensation rules](compensation-methodology.md). Historical discovery coverage describes the earlier provider adapter's output. Analysis coverage describes what the newer parser could substantiate from the stored source. The exported discovery dataset remains unchanged.

Skill frequencies use the successfully analyzed evidence set as their denominator. A posting can support several skills but contributes at most once to any particular skill. Unverified excerpts, excluded records, and failed batches do not contribute skill evidence. [Analysis pipeline](analysis-pipeline.md)
