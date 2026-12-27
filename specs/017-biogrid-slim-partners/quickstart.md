# Quickstart: validate BioGRID Slim Partners

Needs a free `BIOGRID_API_KEY`. Compare counts with BioGRID on the same day.

| # | Call | Before (2026-12-27) | After |
|---|---|---|---|
| 1 | `biogrid_get_interactions {"gene_symbol": "RAD51", "slim": true}` | 144 of 243 partners visible | 243 partners, plus RAD51 itself |
| 2 | `biogrid_get_interactions {"gene_symbol": "TP53", "slim": true}` | TYMS shown as `genetic` | TYMS shown with `Negative Genetic: 1` |
| 3 | Same with `"include_interspecies": true` | No species | Mouse `BANP` has `organism_id` 10090 |
| 4 | `biogrid_get_interactions {"gene_symbol": "MET"}` | 862 rows | 561 rows |
| 5 | `biogrid_get_interactions {"gene_symbol": "HER2"}` | No cross-reference | `entrez` 2064 |
| 6 | `biogrid_get_interactions {"gene_symbol": "MLL2"}` | 472 mixed rows | `UNRESOLVED_ENTITY` naming KMT2D and KMT2B |
| 7 | `biogrid_search_genes {"query": "HER2"}` | Not found | `ERBB2` |
| 8 | `biogrid_get_interactions {"gene_symbol": "RAD51", "organism": 4932}` | No cross-reference | `entrez` 856831 |
| 9 | `biogrid_get_interactions {"gene_symbol": "E6", "organism": 333761}` | `ENTITY_NOT_FOUND`, naming `include_interspecies` | Same |
| 10 | `biogrid_search_genes {"query": "KIF4"}` | Not found | `KIF4A` |
| 11 | `biogrid_get_interactions {"gene_symbol": "MT-ND6", "organism": 10090}` | ND5's rows, no cross-reference | `UNRESOLVED_ENTITY` |
