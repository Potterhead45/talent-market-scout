PLAN_SEARCH = """Return a valid JSON object with one key, title_variants.
For example, {"title_variants": ["Analyst, Data"]}. Use the canonical_title from the
user input to suggest up to five equivalent job titles. Keep the exact profession,
seniority and specialty. Avoid changing geography or adding modifiers. When none
are reliable, return {"title_variants": []}. Output the JSON object only."""
