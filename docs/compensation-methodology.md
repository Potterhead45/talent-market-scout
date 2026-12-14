# Compensation methodology

The parser accepts narrowly defined explicit salary strings with point amounts or two ordered bounds. It handles INR and USD examples, supported currency codes and symbols, Indian and international grouping, thousand and million units, lakhs and crores, LPA, and explicit pay periods. A trailing range scale applies to both bounds when the first amount has no scale. Jooble's salary field and any original pay text remain available on the private observation.

The parser permits a bare dollar symbol as USD only for a US listing, and Rs as INR only for an India listing. Region-based interpretation is recorded on the observation. LPA means lakhs per annum, with INR inferred only in an India listing. Unsupported symbols, missing units or periods, inconsistent currencies, negative or reversed bounds, experience requirements, bonus-only pay, and free-form mixed compensation are excluded. Provider structured amounts are used when raw salary text is absent and the original currency and period are known.

## Annualization and comparability

| Pay period | Annualization |
| --- | --- |
| Annual | Retain the original bounds. |
| Monthly | Multiply each bound by 12. |
| Weekly | Multiply each bound by 52. |
| Hourly | Multiply by an unambiguous stated hours-per-week schedule and by 52. |
| Daily | Keep the normalized source observation without an annual figure. A workday schedule is unavailable. |

A full-time or part-time label supplies no hours. A stated schedule such as 20 hours per week is usable, while missing or conflicting schedules stay unannualized. Rates are gross advertised or indicated amounts. No tax, purchasing-power, currency conversion, or performance adjustment is applied. Source currencies remain separate when the requested preferred currency differs. Advertised, estimated and unknown salary kinds also stay separate.

## Statistics and coverage

The unit of analysis is one deduplicated posting. Each annual range contributes its midpoint; each point salary contributes its stated annual amount. Group minima and maxima are the smallest and largest posting midpoints. P25, median, and P75 are calculated on the combined, sorted midpoint array using linear interpolation at `(n - 1) × p`. The middle 50% band is P25–P75. Arithmetic uses decimal values at the calculation boundary and rounds currency outputs to the cent. Seniority groups appear only for observed title seniority and at least two annual observations in that group.

Salary disclosure coverage divides eligible postings with salary text by all analysis-eligible postings. Usable salary coverage divides eligible postings with comparable annual compensation by that same denominator. Estimated salaries can be comparable within their own group. Observations without annual comparability appear with their original pay period and no annual figure. Empty samples have null coverage percentages when the denominator is zero. One annual observation retains its individual annual amount or midpoint and leaves median, quartiles, and market band unavailable. Small multi-observation groups remain descriptive, with a separate confidence label.
