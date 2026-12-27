# Quickstart: validate Keep Upstream Records

Needs a free `BIOGRID_API_KEY` in the environment. Space live calls a few seconds apart. Run against the local gateway first, then the deployed server.

| # | Call | Before (2026-12-27) | After |
|---|---|---|---|
| 1 | `biogrid_get_interactions {"gene_symbol": "RAD51"}` | Error | Succeeds; about 645 rows, all taxon 9606 |
| 2 | Same with `"include_interspecies": true` | Error | About 675 rows; `BRCA2(IV)` has taxon 3702 |
| 3 | `biogrid_get_interactions {"gene_symbol": "TP53"}` | 6,125 rows, all labelled 9606 | About 5,988 rows, all taxon 9606 |
| 4 | Same with `"include_interspecies": true` | 6,125 rows, all labelled 9606 | About 6,125 rows; interaction 245967 has `organism_a_id` 10090 |
| 5 | `opentargets_get_associations {"target_id": "ENSG00000142192"}` | Error | 50 rows, including `GO_0050896` |
| 6 | Same for APOE, `ENSG00000130203` | Error | 50 rows, including `GO_0036273` |
| 7 | `opentargets_get_associations {"target_id": "ENSG00000141510", "disease_id": "MONDO_0002561"}` | 0 rows, total 5,198 | 1 row, total 1, null cursor |
| 8 | Same with `"disease_id": "EFO_0009999999"` | 0 rows, total 5,198 | 0 rows, total 0, null cursor |
| 9 | Same with `"disease_id": "breast cancer"` | `UNRESOLVED_ENTITY` | Same |

Row counts follow upstream releases, so compare them with the source on the day. Row 9 checks that free text is still refused.
