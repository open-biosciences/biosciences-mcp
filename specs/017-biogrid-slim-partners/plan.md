# Implementation Plan: BioGRID Slim Partners

**Branch**: `feature/017-biogrid-slim-partners` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/017-biogrid-slim-partners/spec.md`

## Summary

First work out which gene a name refers to, then return only that gene's interactions. With the gene known, slim mode can name the partner in every row and group by it. One client, one model and two tool descriptions change.

## Technical Context

**Language/Version**: Python 3.11+

**Primary Dependencies**: FastMCP 2.14.5, httpx, pydantic 2 (no change)

**Storage**: N/A

**Testing**: pytest, with recorded BioGRID responses

**Target Platform**: Linux server; FastMCP Cloud

**Project Type**: single Python package

**Performance Goals**: no extra request for an official symbol; at most two extra for an alias

**Constraints**: input schemas and full-mode fields stay the same; no new dependencies

**Scale/Scope**: 1 client, 1 model, 2 tool descriptions

## Constitution Check

| Principle | Result | Notes |
|---|---|---|
| I. Async-first | Pass | Same rate-limited client |
| II. Fuzzy-to-Fact | Pass, improved | Search resolves aliases to official symbols; the strict tool refuses a name that means several genes |
| III. Schema determinism | Pass | Envelopes and full mode unchanged. The slim list changes, by owner decision 1 |
| IV. Token budgeting | Pass, improved | Slim output shrinks for the three genes measured |
| V. Specification before code | Pass | Spec approved 2026-12-27 |
| VI. Platform skills | N/A | No new server |

**After design**: unchanged. No violations to justify.

## Approach

### Which gene does the name refer to?

1. Use the ID under which BioGRID reports the species: 559292 for 4932, and 284812 for 4896.
2. Ask for the name as an official symbol (`searchNames=true`). If there are rows, that is the gene.
3. Otherwise ask without that parameter and with all species, which also matches synonyms. If a gene of the species officially has the name, it only has cross-species rows, so return the "other species were left out" error from spec 016.
4. Accept the alias only if exactly one gene of the species lists it, and that gene is in every row. Then ask again with its official symbol, so the alias and the symbol give the same result.
5. If not, return `UNRESOLVED_ENTITY`. The message lists the genes that have the name as a synonym, or says that the rows do not explain it.

As a last check, a returned row that does not contain the gene gives the same error.

### Output

- `to_slim()` receives the queried gene, takes the other gene of each row as the partner, and groups by partner symbol and species.
- The cross-reference comes from the rows of the identified gene. If BioGRID gives two different IDs, it is omitted.
- The row limit applies after the gene is identified.

### Search

Search counts official-symbol matches, as today. If the count is 0, it asks as in step 3 and returns every gene of the species that lists the name. Search offers candidates, so a gene need not be in every row: `RAF` gives ZHX2.

## Validation tiers

| Tier | Command | Pass means |
|---|---|---|
| New unit tests | `uv run pytest tests/unit/test_biogrid_client.py -q` | Written first and seen to fail |
| Unit and offline contract | `uv run pytest -m unit -q` | No failures |
| Live and wire | `tests/integration/test_biogrid_api.py`, then `-m "contract and integration and biogrid"` | No failures |
| Acceptance | [quickstart.md](quickstart.md) | Every row matches |
| Competency questions | The seven gene pairs in SC-005, from both sides, slim against full | Same methods and counts |
| Unchanged results | Full mode against `main` for genes whose name is not shared | Identical |
| Lint and types | `uv run ruff check .`, `uv run pyright` | No worse than `main` |

## Risks

| Risk | Response |
|---|---|
| Callers see fewer rows for shared names, and an error for shared aliases | Owner decisions 4 and 5. Stated in the PR with examples |
| Agents that parse the old slim list | The new list name makes this fail visibly. No code caller found |
| PR #20's guard pins the old slim description | Trial merge; the second PR to merge updates the baseline |
| Aliases take longer | Up to two extra requests, about one second at the current rate limit |

**Rollback**: revert the merge commit, then build again.

## Project Structure

```text
specs/017-biogrid-slim-partners/   spec, plan, research, data-model, contracts, quickstart, tasks
src/biosciences_mcp/
├── clients/biogrid.py
├── models/biogrid.py
└── servers/biogrid.py             # descriptions only
tests/
├── fixtures/biogrid/              # adds alias responses
├── unit/test_biogrid_client.py
└── integration/test_biogrid_api.py
```

**Structure Decision**: existing single-package layout; no new modules.

## Complexity Tracking

None.
