# Feature Specification: BioGRID Slim Partners

**Feature Branch**: `feature/017-biogrid-slim-partners`

**Created**: 2026-12-27

**Status**: Approved by the owner on 2026-12-27

**Input**: User description: "BioGRID slim mode returns one entry per interaction partner, with counts by evidence type and method, and species when it differs from the one requested (#43, BioGRID part of AGE-744). Restore the gene cross-reference for aliases such as HER2." Extended during specification: the tool mixes in interactions of other genes that share the name.

## Prior decisions and tracking

| Source | What it asks for | Here |
|---|---|---|
| [#43](https://github.com/open-biosciences/biosciences-mcp/issues/43) | Slim mode names every partner and shows other species | FR-001 to FR-004 |
| AGE-744 | Slim rows keep the fields callers filter on. For BioGRID it accepts one entry per partner with counts by method | FR-002, SC-005. The STRING, HGNC and ORCS parts are not in scope |
| AGE-680, item 2 | A genetic-versus-physical summary for well-connected genes | FR-002 |
| Spec 016, FR-012 and review of [#44](https://github.com/open-biosciences/biosciences-mcp/pull/44) | The cross-reference belongs to the queried gene. It is currently omitted for aliases | FR-008 |
| Spec 007, FR-013 | Slim returns `symbol_b` and the interaction type | Replaced by FR-001 and FR-002 |

## Owner decisions

All made on 2026-12-27.

1. Slim mode groups by partner. Showing one entry per interaction was rejected: it costs about twice as many tokens as today.
2. The alias cross-reference is restored in the same change.
3. The change is checked against the competency questions that involve gene pairs BioGRID can hold.
4. Interactions of other genes that share the name are left out, in full and slim mode. BioGRID also matches synonyms, so a query for `MET` returns 301 rows that belong to SLTM and RNMT.
5. An alias of several genes returns an error that lists them, in both modes. `MLL2` is both KMT2D and KMT2B, and today the rows of both are mixed.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - See every partner in slim mode (Priority: P1)

An agent asks for a gene's interactions in slim mode. It gets each partner once, with how many interactions support it and by which methods.

**Why this priority**: today slim mode hides the partner in 57% of RAD51's rows and 38% of TP53's, and gives no sign that anything is missing.

**Independent Test**: request RAD51 in slim and full mode. Both name the same partners.

**Acceptance Scenarios**:

1. **Given** rows that list the queried gene first in some and second in others, **When** the agent asks for slim mode, **Then** every partner appears exactly once.
2. **Given** TP53 and TYMS have one "Negative Genetic" interaction, **When** the agent asks for TP53 in slim mode, **Then** the TYMS entry shows one genetic interaction by that method.
3. **Given** a gene that interacts with itself, **When** the agent asks for slim mode, **Then** the gene appears as its own partner.
4. **Given** a request that includes other species, **When** a partner is from another species, **Then** its entry shows that species. Partners from the requested species show none.

---

### User Story 2 - Get only the interactions of the gene that was asked about (Priority: P1)

An agent asks about MET. It gets MET's interactions, not those of other genes that have "MET" as a synonym.

**Why this priority**: the tool presents another gene's evidence as the queried gene's, with no error. Grouping by partner would make this harder to notice.

**Independent Test**: request MET. No returned interaction lacks MET.

**Acceptance Scenarios**:

1. **Given** a name that is one gene's official symbol and another gene's synonym, **When** the agent queries it, **Then** only the first gene's interactions are returned.
2. **Given** `HER2`, which is a synonym of one human gene only, **When** the agent queries it, **Then** ERBB2's interactions are returned, as today.
3. **Given** `MLL2`, a synonym of two genes, **When** the agent queries it, **Then** the error names KMT2D and KMT2B and asks for one of them.

---

### User Story 3 - Follow the cross-reference from an alias (Priority: P2)

An agent asks about `HER2` in full mode and gets the Entrez ID of ERBB2, so it can continue in another database.

**Why this priority**: the ID was dropped in #44 because the queried name does not appear in the rows. Omitting it is safe but unhelpful.

**Independent Test**: request `HER2` and `P53`. The IDs are 2064 and 7157.

**Acceptance Scenarios**:

1. **Given** an alias of exactly one gene, **When** the agent queries it in full mode, **Then** the cross-reference is that gene's ID.
2. **Given** a yeast gene queried with the species-level taxon 4932, **When** BioGRID reports the strain taxon 559292, **Then** the cross-reference is still returned.

### Edge Cases

- BioGRID matches a name that its rows do not list, as with `MT-CO1` (COX1): the tool returns an error that says where to find BioGRID's symbol. *(Changed in review: the first version took the gene present in every row, which gave ND5 for mouse `MT-ND6`.)*
- BioGRID returns rows of a gene that does not list the name, next to rows of one that does. `RAF` is listed for ZHX2, but most of its rows are RAF1's: the tool returns an error that names ZHX2 and says how many rows do not involve it.
- Another species has a gene officially named like the alias, as with mouse `Kif4` for the alias of human KIF4A: only the requested species counts.
- The row limit cuts the list: counts cover only the interactions returned, and the tool description says so.
- Partners with the same name in two species: two entries.
- A gene has no interactions, or only cross-species ones: unchanged from spec 016.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Slim mode MUST return one entry for each distinct partner, identified by name and species, whichever side of a row the partner is on.
- **FR-002**: Each entry MUST show the number of interactions by type (physical or genetic) and by experimental method. These counts MUST add up to the totals in the response.
- **FR-003**: An entry MUST show the partner's species when it differs from the requested one, and MUST omit it otherwise.
- **FR-004**: Entries MUST be ordered by number of interactions, highest first, with ties in name order.
- **FR-005**: The slim list MUST be called `partners`, not `interactions`, so a caller that expects the old format fails visibly.
- **FR-006**: If the queried name is a gene's official symbol in the requested species, the tool MUST return only that gene's interactions, in both modes. *(Decision 4)*
- **FR-007**: If the queried name is not an official symbol and belongs to several genes, the tool MUST return the standard "unresolved" error, listing the official symbols to choose from. *(Decision 5; ADR-001 §3 sets the code)*
- **FR-008**: The full-mode cross-reference MUST be the ID of the queried gene, including when the query is an alias. It MUST be omitted if BioGRID gives none.
- **FR-009**: Tool names, parameters, and the fields of full mode MUST stay as they are.
- **FR-010**: The tool description MUST state the slim fields, that slim mode omits publications and throughput, and that the row limit counts interactions, not partners.
- **FR-011**: Gene search MUST accept the same aliases. It MUST return the official symbol of each gene the alias refers to, with that gene's interaction count, highest first. Today it reports `HER2` as not found.
- **FR-012**: Slim mode MUST show the gene's official symbol when the query was an alias.
- **FR-013**: The tool MUST NOT state which gene an alias means unless exactly one gene of the requested species lists that name and that gene is in every row BioGRID returns for it. An alias MUST return the same interactions as the official symbol. *(Tightened in the second review: one row listing the name was enough before, so `RAF` was reported as ZHX2.)*

### Key Entities

- **Partner**: a gene that interacts with the queried gene, with its species when different and its evidence counts.
- **Queried gene**: the one gene a name refers to, by official symbol first and by synonym second.

### Example

```json
{
  "query_gene": "TP53",
  "partners": [
    {"partner": "MDM2", "physical": {"Affinity Capture-Western": 394, "Reconstituted Complex": 97}, "genetic": {"Synthetic Rescue": 2}},
    {"partner": "TYMS", "genetic": {"Negative Genetic": 1}},
    {"partner": "BANP", "organism_id": 10090, "physical": {"Two-hybrid": 1}}
  ],
  "physical_count": 492,
  "genetic_count": 3,
  "total_count": 495
}
```

Counts here are illustrative.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For RAD51, TP53 and EGFR, the partners in slim mode are the same as in full mode. Today 99 of RAD51's 243 are missing.
- **SC-002**: The slim list for those three genes is smaller than today's. Measured on recorded data, it is 59%, 61% and 83% of today's tokens.
- **SC-003**: MET, FAS, HTT, AR and APC return no interaction that lacks the queried gene. Today between 21 and 1,226 rows each belong to another gene.
- **SC-004**: `HER2`, `P53` and yeast `RAD51` with taxon 4932 return Entrez IDs 2064, 7157 and 856831.
- **SC-005**: For the seven gene pairs in the competency-question gold paths, every pair and method present in full mode is also present in slim mode. The pairs are APP–PSEN1, RAF1–MAP2K1, MAP2K1–MAPK1, BRCA1–RAD51, ARID1A–EZH2, TP53–MDM2 and TP53–TYMS, each queried from both sides.
- **SC-006**: Full-mode results for genes whose name is not shared are unchanged, apart from upstream updates.

## Assumptions

- No caller depends on today's slim fields. A search of the main branches of four downstream repositories found none in code. Agents may use them, because the graph-builder skill recommends slim mode for finding partners.
- Shared names are common enough to matter. Of 41 well-known genes tested, 5 returned another gene's rows: APC, HTT, AR, CAT and MET. For HTT (Huntington disease), 62 of 542 rows belong to the serotonin transporter SLC6A4.
- BioGRID can match on official symbols only, so FR-006 needs no guessing. An alias may need one extra request.
- Callers who need publications or throughput use full mode.

## Dependencies

- PR #20's tool-surface guard requires today's slim description word for word. FR-010 makes that text wrong, so whichever change merges second must update the guard's baseline.

## Out of Scope

- A limit on the number of partners. TP53 is still about 46,500 tokens in slim mode.
- Slim modes for STRING, HGNC and ORCS (rest of AGE-744).
- Interactions among a set of genes (AGE-742).
- Entrez IDs as query input. They are not documented for this tool.
