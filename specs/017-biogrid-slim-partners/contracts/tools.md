# Contract: affected tools

Names, parameters and full-mode fields are unchanged.

## `biogrid_get_interactions`

| Call | Today | After |
|---|---|---|
| `slim=true` | One entry per interaction: `symbol_b` and type | One entry per partner: see [data-model.md](../data-model.md) |
| `MET` | 862 rows, 301 without MET | 561 rows, all with MET |
| `HER2` | 1,193 rows, no cross-reference | Same rows, `entrez` 2064 |
| `MLL2` | Rows of two genes, mixed | `AMBIGUOUS_QUERY`, below |

```json
{
  "success": false,
  "error": {
    "code": "AMBIGUOUS_QUERY",
    "message": "MLL2 is a synonym of several genes: KMT2D, KMT2B",
    "recovery_hint": "Call again with one of these official symbols: KMT2D, KMT2B.",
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
