# Confidence methodology

Confidence describes evidence sufficiency for the observed sample. It is an ordinal rule and has no interpretation as a calibrated probability. Results retain supporting IDs, evidence counts, denominators and limitations. Evidence from rejected and uncertain discovery listings stays outside these rules.

| Area | High | Medium | Low |
| --- | --- | --- | --- |
| Demand | At least 100 eligible postings, at least 80% publication-date coverage and employer coverage, the discovery target reached, and no source limitations. | At least 30 eligible postings, 40% publication-date coverage, 60% employer coverage, at least half the discovery target, and no source limitations. | Remaining cases. |
| Publication or update recency | At least 100 timestamped records, 85% coverage over accepted discovery evidence, and no source limitations. | At least 30 timestamped records, 50% coverage and no source limitations. | Remaining cases. An update-date label only describes update dates. |
| Compensation group | At least 30 annual observations within one currency and kind, 40% coverage of eligible evidence, advertised salary, no source limitations, and adequate original publication dates. | At least 10 annual observations, 20% coverage of eligible evidence, and no source limitations. | Remaining cases. A single observed salary always has Low confidence. |
| Skills | Reserved for stronger source completeness than the provider snippets currently available. | At least 20 successfully analyzed postings, 70% analysis coverage, explicit evidence, and no source limitations. An individual skill also requires at least five supporting postings. | Remaining cases, including missing snippets and partial coverage below those thresholds. |

Demand confidence applies to the breakdowns of the same observed sample. Compensation confidence is independently based on the largest comparable currency-and-kind group; group and seniority statistics carry their own confidence. Compensation disclosure is separate from annual comparability. Skill prevalence is measured only among successfully analyzed snippets. Failed or skipped batches lower coverage rather than inflating it. Source limitations include a known incomplete discovery run, recorded provider failures, or missing provider/run metadata in a historical export.

Report recommendations inherit the confidence of their underlying evidence. The report never promotes an observed skill's label during legacy requalification. A potential core requirement needs Medium or High skill confidence and explicit required wording from at least two postings and 30% of analyzed postings. The salary recommendation has its own comparability gate. [Report generation](report-generation.md)
