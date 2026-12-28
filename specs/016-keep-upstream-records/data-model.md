# Data Model: Keep Upstream Records

No field is added, removed or renamed. Only the checks on values change.

## GeneticInteraction (BioGRID)

| Field | Upstream field | Check today | Check after |
|---|---|---|---|
| `symbol_a`, `symbol_b` | `OFFICIAL_SYMBOL_A`, `_B` (upper-cased) | Matches the gene symbol pattern | Not blank |
| `experimental_system` | `EXPERIMENTAL_SYSTEM` | None; missing becomes `""` | Not blank |
| `experimental_system_type` | `EXPERIMENTAL_SYSTEM_TYPE` | `physical` or `genetic`; missing becomes `physical` | Same values; missing is an error |
| `organism_a_id`, `organism_b_id` | `ORGANISM_A`, `ORGANISM_B` | Reads the wrong field; always the caller's organism | Positive integer from upstream; missing is an error |

`cross_references.entrez` is the ID of the queried gene, taken from the side of a row that matches its symbol and species. Today it is the first gene of the first row.

`query_gene` and the caller's `gene_symbol` keep the gene symbol pattern. Spec 017 later extended the cross-reference to aliases and changed slim mode.

## Association (Open Targets)

| Field | Upstream field | Check today | Check after |
|---|---|---|---|
| `disease_id` | `disease.id` | One of six vocabularies | Not blank |
| `disease_name` | `disease.name` | None; missing becomes `Unknown` | Not blank |
| `score` | `score` | 0 to 1; missing becomes 0.0 | 0 to 1; missing is an error |

## Replaced rules

- Spec 004 `data-model.md` and `contracts/get_associations.json`: `disease_id` matches `^EFO_\d+$`.
- Spec 007 `data-model.md`: `symbol_a` and `symbol_b` match the gene symbol pattern; organisms come from `ORGANISM_A_ID` and `ORGANISM_B_ID`.

Both specs get a short note that points here.
