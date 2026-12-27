# Tasks: BioGRID Slim Partners

**Input**: Design documents from `/specs/017-biogrid-slim-partners/`

**Tests**: required. Each test is written first and seen to fail.

## Phase 1: Setup

- [x] T001 Record trimmed BioGRID responses for `HER2`, `MLL2` and `MET` in `tests/fixtures/biogrid/`, with synonyms. No API key or author name

## Phase 2: User Stories 2 and 3, the right gene (Priority: P1, P2)

These come first, because Story 1 needs to know the queried gene.

- [x] T002 [US2] In `tests/unit/test_biogrid_client.py`: make the fake API match names as BioGRID does
- [x] T003 [US2] Tests: `MET` returns only MET's rows; `MLL2` gives an error that lists both genes; an official symbol with only cross-species rows is not answered by another gene's alias
- [x] T004 [US3] Tests: `HER2` has ERBB2's ID; a strain-level species still gives an ID; the ID is omitted when BioGRID gives none
- [x] T005 [US2] Tests: search returns the official symbol for `HER2`, and two candidates for `MLL2`
- [x] T006 [US2] [US3] Identify the queried gene in `src/biosciences_mcp/clients/biogrid.py`, and use it for rows, cross-reference and search

## Phase 3: User Story 1, slim by partner (Priority: P1)

- [x] T007 [US1] Tests: partners on either side, self-interaction, species, counts that add up, order, row limit, and the response an MCP caller receives
- [x] T008 [US1] Group by partner in `InteractionResult.to_slim()` in `src/biosciences_mcp/models/biogrid.py`
- [x] T009 [US1] Update both descriptions in `src/biosciences_mcp/servers/biogrid.py`

## Phase 4: Checks and documentation

- [x] T010 Update the live slim test, and add live tests for `MET` and `HER2`, in `tests/integration/test_biogrid_api.py`
- [x] T011 Update spec 007 (`spec.md`, `data-model.md`, `research.md`, `contracts/`), `CLAUDE.md`, `README.md` and `tests/README.md`; close T026 of spec 016
- [x] T012 Run every tier in plan.md, the quickstart rows and the seven gene pairs
- [x] T013 Trial merge with PR #20, and list the baseline lines it must update
- [x] T014 Run `/speckit-converge` for this feature, and add its row to `docs/speckit-process-record.md`

## Phase 5: Review of PR #49

- [x] T015 Look for the gene in the requested species first, so mouse `Kif4` cannot answer for human KIF4A
- [x] T016 Refuse a name that no row lists, in both tools, and point to Entrez search
- [x] T017 Show `official_symbol` in slim mode for an alias, and use `UNRESOLVED_ENTITY` for a shared alias
- [x] T018 Correct the partner example in the spec 007 quickstart
- [x] T019 Accept an alias only if one gene lists it and is in every row, then query its official symbol
- [x] T020 Use a fixed table for the two species that BioGRID reports under a strain
- [x] T021 Give a way forward for a symbol that search returns but callers cannot send
- [x] T022 Check random real aliases against BioGRID's own rows

## Dependencies

T001 and T002 come before T003 to T007. T006 comes before T008.
