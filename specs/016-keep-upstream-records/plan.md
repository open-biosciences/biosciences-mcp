# Implementation Plan: Keep Upstream Records

**Branch**: `feature/016-keep-upstream-records` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/016-keep-upstream-records/spec.md`

**Gate**: approved by the owner on 2026-12-27, with the three proposed decisions below (Constitution V).

## Summary

Two tools reject or misreport real data. The fix stops checking the format of values that come from the source, keeps checking what callers send, reads the organism fields BioGRID actually sends, and lets each source do its own filtering. No tool name, parameter or response field changes.

## Owner decisions

| # | Decided | Alternative | Why |
|---|---|---|---|
| 1 | Return unfamiliar records as sent | Skip them and list them in a new field | They are real findings. A new field would change an envelope that ADR-001 §8 fixes |
| 2 | An unreadable record fails the lookup with a clear error | Return the rest and note the gap | None seen in 42,626 records. Returning part of the data needs the new field from row 1 |
| 3 | BioGRID leaves out other species by default, as its documentation says | Keep returning them, correctly labelled | Matches the documented default. TP53 drops from 6,125 rows to 5,988 |

## Technical Context

**Language/Version**: Python 3.11+

**Primary Dependencies**: FastMCP 2.14.5, httpx, pydantic 2 (no change)

**Storage**: N/A

**Testing**: pytest, with recorded upstream responses for the new unit tests

**Target Platform**: Linux server; FastMCP Cloud

**Project Type**: single Python package

**Performance Goals**: no extra upstream calls

**Constraints**: published tool schemas stay the same; no new dependencies

**Scale/Scope**: 2 clients, 2 models, 2 tool descriptions, 4 issues

## Constitution Check

| Principle | Result | Notes |
|---|---|---|
| I. Async-first | Pass | No new I/O |
| II. Fuzzy-to-Fact | Pass | Free text is still refused; the check on caller input stays |
| III. Schema determinism | Pass | Envelopes unchanged. Bare errors from associations become standard envelopes |
| IV. Token budgeting | Pass, existing gap | `get_associations` has no slim mode (spec 004 T052); not made worse |
| V. Specification before code | Pass | This document |
| VI. Platform skills | N/A | No new server or endpoint |

**After design**: unchanged. No violations to justify.

## Approach

### BioGRID (#32, #40)

1. `models/biogrid.py`: `GeneticInteraction` checks that names and the experimental system are not blank. The gene symbol pattern stays on `query_gene` and search results.
2. `clients/biogrid.py`:
   - read `ORGANISM_A` and `ORGANISM_B`, with no fallback to the caller's organism;
   - send `interSpeciesExcluded` instead of `includeInterspecies`;
   - drop the invented default for interaction type;
   - take the Entrez cross-reference from the side of a row that matches the query (#42);
   - turn a record that cannot be read into the error in [contracts/tools.md](contracts/tools.md).

### Open Targets (#33, #39)

1. `models/target.py`: `Association.disease_id` and `disease_name` must not be blank. The disease pattern is removed from this file, leaving one copy.
2. `clients/opentargets.py`:
   - add the disease filter to the query and remove the filter on the fetched page;
   - replace the vocabulary list with the general form in research R4, and update the hint;
   - drop the invented name and score;
   - return the same kind of error for a record that cannot be read.
3. `servers/opentargets.py`: add one line to the `disease_id` description.

## Validation tiers

Each tier is compared with `main` on the same day, by the names of failing tests.

| Tier | Command | Pass means |
|---|---|---|
| New unit tests | `uv run pytest tests/unit/test_biogrid_client.py tests/unit/test_opentargets_client.py -q` | Written first and seen to fail |
| Unit | `uv run pytest -m unit -q` | No failures |
| Offline contract | `uv run pytest -m "contract and unit" -q` | No failures |
| Wire contract | `uv run pytest -m "contract and integration and biogrid" -q`, then `opentargets` | No failures |
| Live | BioGRID and Open Targets suites, one at a time, paced | No new failures |
| Acceptance | [quickstart.md](quickstart.md) | Every row matches |
| Competency questions | Those that call either tool, before and after | No gold entity or edge lost; every changed count explained |
| Lint and types | `uv run ruff check .`, `uv run pyright` | No worse than `main` |

New unit tests use recorded responses that include `BRCA2(IV)`, a mouse row and a GO row, with personal data and keys removed. Constructed rows cover the missing-value cases.

## Delivery

| Step | Contents | Why separate |
|---|---|---|
| PR A | BioGRID: #32, #40 and #42 together | #32 alone would label a plant protein as human, and give RAD51 the ID of BRCA2 |
| PR B | Open Targets: #33 and #39 | Different client, can be reverted on its own |

Each PR updates `CLAUDE.md`, `tests/README.md` and the older spec it replaces a rule in, and ends with `/speckit-converge` for this feature.

**Deployment**: merging does not deploy while Horizon auto-deploy is suspended. After a manual build, rerun quickstart against the live server.

**Rollback**: revert the PR's merge commit, then build again.

## Risks

| Risk | Response |
|---|---|
| Callers see fewer BioGRID rows | Stated in the PR; the dropped rows are mislabelled today |
| Answers to recorded competency questions change | Run them before and after, and list each change |
| PR #20 edits the same two server files | Only one description line is added; check with a trial merge |
| PR #16 keeps its own copy of the old disease list | Tell that PR; its hook would block the newly accepted IDs |

## Project Structure

### Documentation (this feature)

```text
specs/016-keep-upstream-records/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/tools.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/biosciences_mcp/
├── clients/{biogrid,opentargets}.py
├── models/{biogrid,target}.py
└── servers/opentargets.py
tests/
├── fixtures/{biogrid,opentargets}/          # recorded responses
└── unit/test_{biogrid,opentargets}_client.py
```

**Structure Decision**: existing single-package layout; no new modules.

## Complexity Tracking

None.
