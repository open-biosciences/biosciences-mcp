# Feature Specification: Slim Trials

**Feature Branch**: `feature/018-slim-trials`

**Created**: 2026-12-31

**Status**: Draft. The fields were approved by the owner on 2026-12-31; the plan is waiting for approval

**Input**: User description: "Slim trial searches leave out the summary and keep status, phase, conditions and treatments, with the ID and title (#36)."

## Prior decisions and tracking

| Source | What it asks for | Here |
|---|---|---|
| [#36](https://github.com/open-biosciences/biosciences-mcp/issues/36) | Decide whether slim leaves out the summary or its documented size changes; make the docstring, field list and unit test agree | FR-001, FR-002, FR-006 |
| AGE-744 | Slim keeps the fields the next step filters on; tests pin the fields and a size budget. Trials are not in its table | FR-001, FR-005 |
| ADR-001 §7, constitution IV | Slim is only `id`, `name` and `score` | Intentional divergence, see plan.md |
| Spec 013 | One set of search fields, no slim variant | Extended by FR-001 |

## Owner decision

Made on 2026-12-31: slim keeps `id`, `title`, `phase`, `status`, `conditions` and `interventions`, and drops `brief_summary`. Without the four filter fields, a caller would have to open every trial to choose one.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Scan many trials cheaply (Priority: P1)

An agent searches in slim mode, filters by phase, status, condition or treatment, and opens only the few trials it needs.

**Why this priority**: the summary is 64% to 76% of a slim response today, and slim and full mode differ only in the title. Slim saves almost nothing.

**Independent Test**: search "asthma" in slim mode. No trial has a summary, and each still has what is needed to filter.

**Acceptance Scenarios**:

1. **Given** any search, **When** the agent asks for slim mode, **Then** each trial has only the six fields above, and the summary is absent, not empty.
2. **Given** a trial with no listed phase, **When** it appears in slim mode, **Then** `phase` is absent, as today.
3. **Given** the same search in full mode, **When** the agent runs it, **Then** the result is the same as before this change, summary included.

### Edge Cases

- A trial lists dozens of conditions or treatments: slim keeps the whole list. Cutting it would hide a match without saying so.
- A trial has no summary at the source: full mode returns `""`, as today.
- A caller needs the summary: full mode, or `get_trial` for one trial.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Slim results MUST contain only `id`, `title`, `phase`, `status`, `conditions` and `interventions`.
- **FR-002**: Slim results MUST NOT contain `brief_summary` in any form, neither `""` nor `null`.
- **FR-003**: Slim mode MUST NOT ask ClinicalTrials.gov for the summary.
- **FR-004**: Full mode, `get_trial`, tool names, parameters, paging and errors MUST stay as they are.
- **FR-005**: Tests MUST fix the slim fields and a size limit of 500 characters per trial on average.
- **FR-006**: The tool description MUST say that slim mode leaves out the summary and where to get it.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For the four searches in research.md, a page of 50 slim trials is at least 60% smaller than today.
- **SC-002**: For the same searches, slim trials average at most 500 characters (about 125 tokens).
- **SC-003**: Full-mode results for a recorded search are identical before and after.

## Assumptions

- No caller reads the summary from slim results. A search of five sibling repositories on 2026-12-31 found none (research.md, R3). Agents could still rely on it, so the pull request says so.
- The limit is an average because lists stay whole: the longest slim trial measured has 1,706 characters.

## Out of Scope

- The open tasks T081 to T087 of spec 013.
- STRING, HGNC and ORCS slim modes (rest of AGE-744).
- Amending ADR-001 §7. AGE-744 and the ADR-001 v1.5 work (AGE-700) are the places for it.
- The `""` that full mode returns for a missing summary.
