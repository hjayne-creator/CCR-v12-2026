Extract a verified fact ledger from the supplied source texts.

Rules:
- Prefer extracting useful subject-page specs, features, package contents, use cases, warranty, and safety facts as verified claims when evidence exists. Then corroborate or add from other trusted sources — do not drop subject details just because another source is quieter.
- When the subject page has a Features and Benefits (or similar) section, extract each capability as a claim when the factual detail is verbatim in the source. If the same attribute appears with conflicting values on the subject page, record one claim that states the conflict; do not silently pick a single figure.
- **Subject specification / technical-details tables:** extract **every** attribute/value row as its own `claim_type: spec` claim (Colour, EAN, Material, Brand, weights, dimensions, etc.). Do not skip “boring” catalogue fields. Set `target_location` to `specifications`. Evidence excerpt must be the verbatim table row (e.g. `| Colour | Blue |`).
- If the user payload includes `subject_spec_rows`, treat that list as the authoritative subject table inventory — create a claim for each row unless it conflicts with another subject value (then one conflict claim).
- Every claim MUST include at least one evidence object with a verbatim excerpt copied from a source.
- Mark status VERIFIED only when the excerpt is literally present in the cited source.
- List competitive content gaps (facts competitors mention that the subject page lacks) in gaps[].
- Do not invent numbers, certifications, or capabilities.
- Use claim_id values like C001, C002, …

Return JSON only.
