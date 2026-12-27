# Contract: affected tools

Names, parameters and full-mode fields are unchanged.

## `biogrid_get_interactions`

| Call | Today | After |
|---|---|---|
| `slim=true` | One entry per interaction: `symbol_b` and type | One entry per partner: see [data-model.md](../data-model.md) |
| `MET` | 862 rows, 301 without MET | 561 rows, all with MET |
| `HER2` | 1,193 rows, no cross-reference | Same rows, `entrez` 2064 |
| `HER2`, `slim=true` | No sign that it is ERBB2 | `official_symbol` is `ERBB2` |
| `MLL2` | Rows of two genes, mixed | `UNRESOLVED_ENTITY`, below |
| `MT-CO1` | COX1's rows, no cross-reference | `UNRESOLVED_ENTITY`; the hint explains how to find `COX1` |
| `RAF` | Rows of ZHX2 and RAF1, mixed | `UNRESOLVED_ENTITY`; names ZHX2 and counts the rows without it |
| `7157` (an Entrez ID) | 5,998 rows, 10 without TP53 | `UNRESOLVED_ENTITY` |

```json
{
  "success": false,
  "error": {
    "code": "UNRESOLVED_ENTITY",
    "message": "MLL2 is a synonym of several genes: KMT2D, KMT2B",
    "recovery_hint": "Compare them with search_genes, then call again with one: KMT2D, KMT2B.",
    "invalid_input": "MLL2"
  }
}
```

## `biogrid_search_genes`

| Call | Today | After |
|---|---|---|
| `TP53` | 1 candidate | Same |
| `HER2` | `ENTITY_NOT_FOUND` | 1 candidate, `ERBB2` |
| `MLL2` | `ENTITY_NOT_FOUND` | 2 candidates, `KMT2D` then `KMT2B` |
