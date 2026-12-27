# Tasks: Keep Upstream Records

**Input**: Design documents from `/specs/016-keep-upstream-records/`

**Prerequisites**: plan.md (approved 2026-12-27), spec.md, research.md, data-model.md, contracts/tools.md

**Tests**: required. Each test is written first and seen to fail.

**Organization**: by user story. Stories 1 and 3 ship together for BioGRID, because Story 1 alone would label a plant protein as human.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependencies)
- **[Story]**: the user story the task belongs to

## Phase 1: Setup

- [x] T001 [P] Record trimmed BioGRID responses in `tests/fixtures/biogrid/` with a README: RAD51 rows including `BRCA2(IV)`, and TP53 rows including mouse `Banp` (245967). No API key in any file
- [x] T002 [P] Record trimmed Open Targets responses in `tests/fixtures/opentargets/` with a README: APP's first page including `GO_0050896`, and TP53 filtered by `MONDO_0002561`
- [x] T003 Capture the "before" results for the competency questions that call either tool, using `scripts/validation/cq_replay.py`

## Phase 2: Foundational

None. The two clients are independent.

## Phase 3: User Stories 1 and 3, BioGRID (Priority: P1), PR A

**Goal**: every interaction is returned, with the right species, and other species only when asked for (#32, #40, #42).

**Independent Test**: quickstart rows 1 to 4.

### Tests

- [x] T004 [US1] In `tests/unit/test_biogrid_client.py`: a response containing `BRCA2(IV)` returns every row, that name included
- [x] T005 [US3] In the same file: organisms come from the response; the mouse row has `organism_a_id` 10090
- [x] T006 [US3] In the same file: `interSpeciesExcluded` is `true` by default and `false` when other species are requested
- [x] T007 [US4] In the same file: a row with a blank name, or no type, system or organism, returns an `UPSTREAM_ERROR` that names the record and does not mention the network
- [x] T008 [US1] In the same file: a badly formed caller symbol is still rejected
- [x] T024 [US1] In the same file: the Entrez cross-reference belongs to the queried gene, on either side of a row, and is omitted if no row matches (#42)
- [x] T009 [US3] In the same file: the species labels reach an MCP caller

### Implementation

- [x] T010 [US1] Replace the pattern check on returned names with a not-blank check in `src/biosciences_mcp/models/biogrid.py`
- [x] T011 [US3] Read `ORGANISM_A` and `ORGANISM_B`, and send `interSpeciesExcluded`, in `src/biosciences_mcp/clients/biogrid.py`
- [x] T012 [US4] Remove the invented type and organism, and add the unreadable-record error, in `src/biosciences_mcp/clients/biogrid.py`
- [x] T025 [US1] Take the Entrez cross-reference from the matching side of a row in `src/biosciences_mcp/clients/biogrid.py` (#42)
- [x] T013 [US3] Correct the organism fields and the name rule in `specs/007-biogrid-mcp-server/data-model.md`

**Checkpoint**: PR A is ready when T019 to T023 pass for BioGRID.

## Phase 4: User Stories 1 and 2, Open Targets (Priority: P1), PR B

**Goal**: every association is returned, and the disease filter covers all of them (#33, #39).

**Independent Test**: quickstart rows 5 to 9.

### Tests

- [x] T014 [US1] In `tests/unit/test_opentargets_client.py`: a page containing `GO_0050896` returns every row, in order
- [x] T015 [US2] In the same file: the filter is sent to Open Targets, and the total and cursor describe the filtered list; IDs such as `GO_0007613` and `NCIT_C3262` are accepted; free text and `MONDO:0004975` are rejected with the new hint
- [x] T016 [US4] In the same file: a row with no ID, name or score, or a score above 1, returns an `UPSTREAM_ERROR` that names the record

### Implementation

- [x] T017 [US1] Replace the vocabulary check with a not-blank check, and remove `DISEASE_ID_PATTERN`, in `src/biosciences_mcp/models/target.py`
- [x] T018 [US2] Send the filter in the query, widen the caller check, and add the unreadable-record error in `src/biosciences_mcp/clients/opentargets.py`; add one line to the `disease_id` description in `src/biosciences_mcp/servers/opentargets.py`; note the replaced rule in `specs/004-opentargets-mcp-server/data-model.md`

**Checkpoint**: PR B is ready when T019 to T023 pass for Open Targets.

## Phase 5: Checks and documentation (each PR)

- [ ] T019 Run every tier in plan.md, "Validation tiers", against `main` on the same day
- [ ] T020 Run the quickstart rows for that server, and compare counts with the source
- [ ] T021 Rerun T003 and explain every difference in the PR
- [ ] T022 Update test counts and affected statements in `CLAUDE.md`, `README.md` and `tests/README.md`
- [ ] T023 Run `/speckit-converge` for this feature, and add its row to `docs/speckit-process-record.md`

## Dependencies

- T001 comes before T004 to T009, and T002 before T014 to T016.
- T003 comes before any change to `src/`.
- PR A and PR B do not depend on each other.

## Parallel example

T001 and T002 can run together. After that, PR A and PR B can be built side by side.

## Implementation strategy

PR A first: it stops wrong species labels. Then PR B. Each can ship and be reverted on its own.

## Phase 6: Convergence

From `/speckit-converge` on 2026-12-27, run against both implementation branches merged together.

- [x] T026 (done by spec 017) Name the partner gene, and the species when other species are included, in the slim output of `InteractionResult.to_slim()` in `src/biosciences_mcp/models/biogrid.py`, per FR-004 and FR-010 (partial). It changes the slim format, so it needs its own decision; tracked in #43
