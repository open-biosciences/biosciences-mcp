# Research: Keep Upstream Records

All measurements were made against the live APIs on 2026-12-27.

## R1. What the rejected records are

| Source | Checked | Rejected by our format check | What they are |
|---|---|---|---|
| Open Targets | 17,238 associations, 7 genes | 26 | GO (15), MP (8), NCIT (2) and UBERON (1) terms, such as "memory" |
| BioGRID | 25,388 interactions, 7 genes | 1 | `BRCA2(IV)`, an *Arabidopsis* protein (taxon 3702) that interacts with human RAD51 |

In a separate check, all six genes had at least one such association. For APP and APOE one ranks inside the first 50, so the default call always fails.

**Decision**: return these records as sent. **Rejected**: extending the list of accepted formats (the next new vocabulary breaks it again), and skipping the records (loses real findings).

## R2. Records that cannot be represented

None of the 42,626 records lacked a name, identifier, type or score, or had a score outside 0 to 1.

**Decision**: if one ever appears, return an `UPSTREAM_ERROR` envelope that names the record. **Rejected**: skipping and reporting it in a new field. That would change `PaginationEnvelope`, which ADR-001 §8 fixes and the contract tests pin, for a case never seen.

The clients also fill gaps with invented values today: "physical" for a missing interaction type, "Unknown" for a missing disease name, 0.0 for a missing score. These hide the problem, so they go.

## R3. Disease filter

The client filters the page it has already fetched. TP53's 101st association is therefore reported as absent (#39).

Open Targets accepts `associatedDiseases(Bs: [...])`:

| Filter for TP53 | Result |
|---|---|
| `MONDO_0002561` | count 1, score 0.463 |
| `GO_0051726` | count 1 |
| `EFO_0009999999` (not linked) | count 0, no rows |

**Decision**: send the filter to Open Targets. The total and cursor then describe the filtered list with no extra code.

## R4. Checking the disease ID a caller supplies

**Decision**: `^(?:[A-Z]+|Orphanet)_[A-Za-z]*\d[A-Za-z0-9]*$`. It accepts all 46,288 IDs in the Open Targets disease dataset, and rejects `neoplasm`, `breast cancer`, `breast_cancer`, `Alzheimer's`, `mondo_0004975` and `MONDO:0004975`. (Tightened in review: the first version, `^[A-Za-z]+_[A-Za-z0-9]+$`, accepted `breast_cancer`.) This keeps the Fuzzy-to-Fact rule: free text is still refused.

**Rejected**: no check (free text would return an empty list, which reads as "no association").

## R5. BioGRID organisms (#40)

The client reads `ORGANISM_A_ID`, which BioGRID never sends (missing from all 25,388 rows), then substitutes the caller's organism. BioGRID sends `ORGANISM_A`. The client also sends `includeInterspecies`, which has no effect.

| TP53 request | Rows | Cross-species |
|---|---|---|
| As sent today | 6,125 | 137 |
| `interSpeciesExcluded=true` | 5,988 | 0 |

**Decision**: read the real fields and send `interSpeciesExcluded`. Spec 007's research already names that parameter.

**Added in review**: TP53 is not typical. Viral genes mostly interact with host proteins, so the default leaves out nearly everything: SARS-CoV-2 `ORF3A` goes from 3,026 rows to 42, and HPV18 `E6` from 340 to none. BioGRID sends `[]`, not `{}`, when no rows are left.

## R6. Cross-reference of the queried gene (#42)

The client takes the Entrez ID of the first gene in the first row. That is the partner for KRAS, EGFR and MYC, and would be for RAD51 once it works.

**Decision**: use the row side whose symbol and species match the query. If none does, omit the ID.

## R7. Effect on the tool surface

The format checks are Python validators, so they do not appear in the published schemas. Input and output schemas stay the same. One line is added to the `disease_id` description. PR #20's surface test allows added lines.
