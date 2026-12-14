# Market outlook methodology

The enum allows `favourable`, `competitive`, `hard_to_fill`, and `insufficient_evidence`. Job postings measure an employer-side sample. Neither a high nor a low sample count supplies candidate availability, qualified applicant volume, hiring success, or time-to-fill. The standard Jooble-backed workflow reports insufficient evidence.

The evaluator can also accept a separately identified operational indicator set from a caller. It requires the same role, geography and search window and at least 20 observed requisitions and 20 in the benchmark. It compares qualified applicants per opening and observed median time-to-fill divided by median benchmark time-to-fill.

| Classification | Qualified applicants per opening | Time-to-fill ratio |
| --- | ---: | ---: |
| Favourable | At least 10 | At most 0.85 |
| Competitive | More than 3 and fewer than 10 | More than 0.85 and less than 1.25 |
| Hard to fill | At most 3 | At least 1.25 |

Both indicators must satisfy the same row. Conflicting evidence, unavailable indicators, and smaller or mismatched samples return insufficient evidence. A supported label has Medium confidence because the rule is a limited operational heuristic. It has no claim to calibrated statistical significance. The report identifies the source and limitations of caller-supplied measures. The CLI does not solicit or manufacture this supplemental information.
