# Feature Specification: Keep Upstream Records

**Feature Branch**: `feature/016-keep-upstream-records`

**Created**: 2026-12-27

**Status**: Approved by the owner on 2026-12-27

**Input**: User description: "Fix #32 and #33: one unexpected BioGRID or Open Targets record fails the whole lookup. Keep every valid record, and never drop data silently." Extended during specification with #39 and #40, which make the same two tools give wrong answers.

## Prior decisions and tracking

| Source | What it asks for | Here |
|---|---|---|
| [#32](https://github.com/open-biosciences/biosciences-mcp/issues/32) (AGE-745) | RAD51 interactions are returned; an odd record never fails the call or disappears silently; the error stops blaming the network | FR-001, FR-004, FR-005 |
| [#33](https://github.com/open-biosciences/biosciences-mcp/issues/33) (AGE-747) | APP associations are returned; same rule for odd rows; errors use the standard envelope | FR-002, FR-004, FR-005 |
| [#39](https://github.com/open-biosciences/biosciences-mcp/issues/39) | The disease filter covers all associations, not one page | FR-006, FR-007 |
| [#40](https://github.com/open-biosciences/biosciences-mcp/issues/40) | Interactions carry the right organism; other species are left out unless requested | FR-010, FR-011 |
| [#42](https://github.com/open-biosciences/biosciences-mcp/issues/42) | The gene cross-reference belongs to the gene that was asked about | FR-012, added during implementation |
| Spec 004 converge T055, T062, T067 | Filter at the source; no parsing exception reaches the caller; settle the disease ID pattern | T055 and T067 in full; T062 for associations only |
| AGE-717 | One owner for identifier patterns | Not in scope; this removes one of the two copies of the disease pattern |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Get every interaction and association for a gene (Priority: P1)

A researcher's agent asks for the interactions or disease associations of a gene. It gets everything the source returned, including records whose names or identifiers use an unfamiliar format.

**Why this priority**: today the agent gets nothing at all for RAD51, APP and APOE, which are central to DNA repair and Alzheimer's questions.

**Independent Test**: request RAD51 interactions and APP associations. Both return data, including the records that fail today.

**Acceptance Scenarios**:

1. **Given** a BioGRID interaction whose partner is named `BRCA2(IV)`, **When** the agent requests RAD51 interactions including other species, **Then** all interactions are returned and that one shows `BRCA2(IV)`.
2. **Given** an Open Targets association with "response to stimulus" (`GO_0050896`), **When** the agent requests APP associations, **Then** it is returned with that identifier and name, in its ranked position.
3. **Given** a gene with only familiar records, **When** the agent makes the same request as before, **Then** the response is unchanged.

---

### User Story 2 - Ask about one disease and get a true answer (Priority: P1)

An agent asks whether a gene is linked to a particular disease. The answer covers every association the source holds, not only the strongest ones.

**Why this priority**: today the tool can say two things are not linked when the source says they are. A wrong answer is worse than an error.

**Independent Test**: ask for TP53 and lysosomal storage disease, its 101st-ranked association. One association is returned.

**Acceptance Scenarios**:

1. **Given** an association ranked below the first page, **When** the agent filters by that disease, **Then** that one association is returned, the total is 1 and there is no next page.
2. **Given** a disease the source does not link to the gene, **When** the agent filters by it, **Then** the list is empty and the total is 0.
3. **Given** any identifier returned by an earlier association lookup, **When** the agent passes it back as the filter, **Then** it is accepted.
4. **Given** a disease name instead of an identifier, **When** the agent filters by it, **Then** it is rejected as unresolved, with a hint that shows the expected form.

---

### User Story 3 - Know which species an interaction belongs to (Priority: P1)

An agent asks for a human gene's interactions and gets human interactions. If it asks for other species too, each interaction shows the species the source reports.

**Why this priority**: today mouse and plant proteins are presented as human genes. The record that breaks RAD51 is an *Arabidopsis* protein, so fixing Story 1 alone would return it labelled as human.

**Independent Test**: request TP53 interactions with and without other species. The first has none; the second labels them correctly.

**Acceptance Scenarios**:

1. **Given** the default request, **When** the agent asks for TP53 interactions, **Then** every interaction is between human proteins.
2. **Given** a request that includes other species, **When** the result contains mouse `Banp` with human TP53, **Then** the first organism is mouse and the second is human.

---

### User Story 4 - Understand a failure caused by bad source data (Priority: P2)

If a source ever returns a record that cannot be represented, the agent learns that the data is the problem and does not retry as if the network had failed.

**Why this priority**: no such record was found in 42,626 checked, but the current message for this case is wrong.

**Independent Test**: simulate a source record with no partner name. The response is a standard error that names the source and the record.

**Acceptance Scenarios**:

1. **Given** a record missing information the response must contain, **When** the lookup runs, **Then** the agent receives a standard error that identifies the record and does not suggest checking the network.

### Edge Cases

- A record uses a format nobody has seen yet: it is returned as sent.
- The gene requested by the caller is badly formed: still rejected, exactly as today.
- The caller writes `MONDO:0004975` with a colon: rejected, and the hint shows the underscore form.
- A page contains only unfamiliar records: they are all returned, and paging continues normally.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The BioGRID interactions tool MUST return every interaction the source returned, up to the requested limit, whatever format the gene names use.
- **FR-002**: The Open Targets associations tool MUST return every association on the requested page, whatever vocabulary the identifier comes from.
- **FR-003**: Names and identifiers from the source MUST NOT be altered, except that BioGRID gene names stay upper-cased as they are today.
- **FR-004**: No source record may be left out of a response without the caller being told.
- **FR-005**: If a record lacks information the response must contain, the lookup MUST return the standard error envelope. The message MUST name the source and the record, and the hint MUST NOT blame the network.
- **FR-006**: The disease filter MUST apply to all of a gene's associations. The total and next-page marker MUST describe the filtered list.
- **FR-007**: The disease filter MUST accept every identifier the tool returns, and MUST reject free text as unresolved.
- **FR-008**: Checks on what the caller supplies (gene symbol, Ensembl ID) MUST stay as they are.
- **FR-009**: Tool names, parameters and response fields MUST stay as they are.
- **FR-010**: Each interaction MUST carry the organisms the source reports. A missing organism MUST NOT be replaced by the one the caller asked about.
- **FR-011**: Interactions between species MUST be left out by default and returned when the caller asks for them, as the tool already documents.
- **FR-012**: The cross-reference on an interaction result MUST identify the gene that was asked about, or be omitted.

### Key Entities

- **Interaction**: a link between two genes, with the names and species the source uses.
- **Association**: a scored link between a gene and a disease, trait or biological process. The source draws identifiers from several vocabularies.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: RAD51 interactions (with and without other species), and APP and APOE associations, are returned. Today all of these fail.
- **SC-002**: For seven well-studied genes per source, the number of records returned equals the number the source reports for the same request.
- **SC-003**: Filtering TP53 by its 101st-ranked disease returns exactly one association.
- **SC-004**: Every identifier in the first page for APP and APOE is accepted when passed back as a filter.
- **SC-005**: Open Targets responses that succeed today without a disease filter are identical after the change, apart from upstream data updates.
- **SC-006**: A default TP53 interaction request returns no cross-species rows (137 of 6,125 today), and every remaining row is unchanged.

## Assumptions

- Records in unfamiliar formats are real data. Of 17,238 Open Targets associations checked across seven genes, 26 use a vocabulary the tool rejects, such as "memory" and "response to statin". Of 25,388 BioGRID interactions, one does.
- Callers do not rely on disease identifiers coming from a fixed list of vocabularies. Two downstream repositories mention such identifiers (7 places), and none depends on the list.
- Callers of the BioGRID tool expect the documented default, which is to leave other species out. Their counts will drop slightly.
- Spec 004 says `disease_id` is always an EFO identifier. The source stopped matching that long ago, and this spec replaces that rule.

## Out of Scope

- A field that lists skipped records. Nothing is skipped, so none is needed.
- A slim mode or evidence counts for associations (spec 004 T052, T056).
- The same error handling for the other Open Targets tools (rest of T062).
- A shared home for identifier patterns (AGE-717).
