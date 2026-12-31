# Implementation Plan: Slim Trials

**Branch**: `feature/018-slim-trials` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/018-slim-trials/spec.md`

**Approval**: by the owner on 2026-12-31, before any code (constitution, principle V).

## Summary

Slim mode stops requesting the summary, and the search model lets it be absent. One client, one model and one parameter description change.

## Technical Context

**Language/Version**: Python 3.11+

**Primary Dependencies**: FastMCP `>=3.4.7,<3.4.19`, httpx, pydantic 2 (no change)

**Storage**: N/A

**Testing**: pytest, with the recorded search response; live tests for the size of a full page

**Target Platform**: Linux server; FastMCP Cloud

**Project Type**: single Python package

**Performance Goals**: at most 500 characters per slim trial on average, down from 1,070 to 1,390

**Constraints**: full mode, parameters and output schema stay the same; no new dependencies

**Scale/Scope**: 1 client, 1 model, 1 parameter description

## Constitution Check

| Principle | Result | Notes |
|---|---|---|
| I. Async-first | Pass | Same client |
| II. Fuzzy-to-Fact | Pass | Search still gives IDs for `get_trial` |
| III. Schema determinism | Pass | Envelopes unchanged; an absent value is omitted, as ADR-001 §4 requires |
| IV. Token budgeting | **Diverges** | Slim keeps more than `id`, `name`, `score`. Justified below |
| V. Specification before code | Pass | Plan approved 2026-12-31 |
| VI. Platform skills | N/A | No new server |

**After design**: unchanged. One justified divergence.

## Approach

1. **Client** (`search_trials`): remove `BriefSummary` from the slim field list, and set the summary to `None` in slim mode even if the source sends one. Full mode keeps its field list and its `""` for a missing summary.
2. **Model** (`TrialSearchCandidate`): `brief_summary` becomes optional. `OmitNoneModel` already leaves out `None`, so the key disappears. `Trial` does not change.
3. **Tool description**: add to `slim` that results have no `brief_summary`, and that full mode or `get_trial` gives it. The existing sentence stays, so the tool-surface baseline needs no edit. Its "~100 tokens/trial" becomes about right (63 to 102 measured). Its "~200 tokens/trial" for full mode is low (about 287 measured); it was wrong before, the baseline fixes that sentence, and it is left for a change of its own.

## Validation tiers

| Tier | Command | Pass means |
|---|---|---|
| New unit tests | `uv run pytest -m "unit and clinicaltrials" -q` | Written first and seen to fail |
| Unit and offline contract | `uv run pytest -m unit -q` | No failures; tool-surface guard included |
| Live and wire | `tests/integration/test_clinicaltrials_api.py`, then `-m "contract and integration and clinicaltrials"` | No failures, page average within the limit |
| Acceptance | [quickstart.md](quickstart.md) | Every row matches |
| Lint and types | `uv run ruff check .`, `uv run pyright` | No worse than `main` |

The live tier needs access to clinicaltrials.gov. If the machine that runs the change has none, the pull request says so and the owner's machine runs it before the merge.

## Risks

| Risk | Response |
|---|---|
| An agent expects the summary in slim mode | The key is absent, not empty, so it is visible. Stated in the description and the pull request |
| Making the field optional hides a missing summary in full mode | A test fixes full mode on recorded data |
| PR #54 also edits `CLAUDE.md` | Small text conflict at most; the second to merge resolves it |

**Rollback**: revert the merge commit, then build again.

## Project Structure

```text
specs/018-slim-trials/             spec, plan, research, data-model, contracts, quickstart, tasks
src/biosciences_mcp/
├── clients/clinicaltrials.py
├── models/trial.py
└── servers/clinicaltrials.py      # description only
tests/
├── unit/test_clinicaltrials_client.py, test_clinicaltrials_parsing.py
└── integration/test_clinicaltrials_api.py
```

**Structure Decision**: existing single-package layout; no new modules.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Constitution IV and ADR-001 §7: slim returns `id`, `title`, `phase`, `status`, `conditions`, `interventions` | These are the fields a caller filters on before opening a trial. Owner decision of 2026-12-31; same reasoning as AGE-744 and the BioGRID slim mode (spec 017) | `id` and `title` alone would mean one `get_trial` call, about 5,000 to 10,000 tokens each by its own description, for every trial to be filtered. The source gives no score |
