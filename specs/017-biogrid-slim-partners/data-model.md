# Data Model: BioGRID Slim Partners

Full mode (`InteractionResult`, `GeneticInteraction`) has no field changes.

## Slim response

| Field | Type | Notes |
|---|---|---|
| `query_gene` | string | As the caller wrote it, upper-cased. Unchanged |
| `official_symbol` | string | Only when the query was an alias: `ERBB2` for `HER2` |
| `partners` | list | Replaces `interactions`. Most interactions first, then by name |
| `physical_count`, `genetic_count`, `total_count` | integer | Interactions, not partners. Unchanged |

## Partner entry

| Field | Type | Present |
|---|---|---|
| `partner` | string | Always. Official symbol, upper-cased |
| `organism_id` | integer | Only when the partner's species differs from the queried gene's |
| `physical` | method name to count | Only if there are physical interactions |
| `genetic` | method name to count | Only if there are genetic interactions |

The counts of all entries add up to `total_count`.

## BioGRID fields read in addition

`SYNONYMS_A`, `SYNONYMS_B` (separated by `|`), `SYSTEMATIC_NAME_A` and `SYSTEMATIC_NAME_B`, only to resolve an alias.

## Replaced rules

Spec 007 FR-013, its slim section in `data-model.md`, and the `slim` text in `contracts/get_interactions.yaml`.
