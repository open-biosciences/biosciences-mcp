# Contract: affected tools

Names, parameters and response fields are unchanged. These are the behaviour changes.

## `opentargets_get_associations`

| Call | Today | After |
|---|---|---|
| APP or APOE, no filter | Bare validation error | Page of associations, GO terms included |
| `disease_id` ranked below the page | Empty list, unfiltered total, a cursor | The association, `total_count` 1, null cursor |
| `disease_id` not linked to the gene | Empty list, unfiltered total | Empty list, `total_count` 0, null cursor |
| `disease_id="GO_0007613"` | `UNRESOLVED_ENTITY` | Accepted |
| `disease_id="breast cancer"`, `"breast_cancer"` or `"MONDO:0004975"` | `UNRESOLVED_ENTITY` | Same, with the hint "Use an ID returned by this tool, such as MONDO_0005070 or MONDO_0004975" |
| Unreadable upstream row | Bare validation error | `UPSTREAM_ERROR` envelope |

## `biogrid_get_interactions`

| Call | Today | After |
|---|---|---|
| RAD51 | `UPSTREAM_ERROR` that blames the network | Human interactions |
| RAD51, `include_interspecies=true` | Same error | Also includes `BRCA2(IV)`, labelled taxon 3702 |
| Default request | Cross-species rows labelled human | No cross-species rows |
| Default request for a gene with only cross-species rows, such as HPV18 `E6` | Rows labelled with the caller's organism | `ENTITY_NOT_FOUND`, with a hint that names `include_interspecies=true` |
| EGFR | `cross_references.entrez` is 1634, which is DCN | 1956 |
| Unreadable upstream row | `UPSTREAM_ERROR` that blames the network | `UPSTREAM_ERROR` that names the record |

## Error for an unreadable record

```json
{
  "success": false,
  "error": {
    "code": "UPSTREAM_ERROR",
    "message": "BioGRID interaction 245967 could not be read: missing or invalid symbol_b",
    "recovery_hint": "This is a problem with the source data, so retrying will not help. Report the record to BioGRID.",
    "invalid_input": "TP53"
  }
}
```
