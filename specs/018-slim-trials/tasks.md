# Tasks: Slim Trials

**Input**: Design documents from `/specs/018-slim-trials/`

**Tests**: required. Each test is written first and seen to fail, except T003, which must pass before and after.

**Gate**: no task starts before the owner approves plan.md. Approved on 2026-12-31.

## Phase 1: User Story 1, slim without the summary (Priority: P1)

- [x] T001 [US1] In `tests/unit/test_clinicaltrials_client.py`: replace `test_slim_mode_field_selection` with a test of the exact field lists that slim and full mode request
- [x] T002 [US1] In `tests/unit/test_clinicaltrials_parsing.py`, through the MCP client and with the recorded search: slim trials have only the six fields, with `brief_summary` absent even if the source sends it; each stays under 500 characters; `phase` is absent when none is listed
- [x] T003 [US1] In the same file: full mode returns exactly the recorded values, and `""` for a missing summary
- [x] T004 [US1] Make `brief_summary` optional in `TrialSearchCandidate` in `src/biosciences_mcp/models/trial.py`
- [x] T005 [US1] Stop requesting and returning the summary in slim mode in `src/biosciences_mcp/clients/clinicaltrials.py`
- [x] T006 [US1] Extend the `slim` description in `src/biosciences_mcp/servers/clinicaltrials.py`

## Phase 2: Checks and documentation

- [x] T007 Add a live test in `tests/integration/test_clinicaltrials_api.py`: 50 slim trials average at most 500 characters
- [x] T008 Update spec 013 (`data-model.md`, `contracts/search_trials.md`), and the test totals and ClinicalTrials.gov note in `CLAUDE.md`, `README.md` and `tests/README.md`
- [ ] T009 Run every tier in plan.md and the quickstart rows. *(Unit, contract, lint and types done on 2026-12-31. The live tier and the quickstart need clinicaltrials.gov and are open)*
- [x] T010 Run `/speckit-converge` for this feature, and add its row to `docs/speckit-process-record.md`
- [x] T011 Get an independent review of the pull request, and fix what it finds

## Dependencies

T001 to T003 come before T004 to T006. T004 comes before T005.
