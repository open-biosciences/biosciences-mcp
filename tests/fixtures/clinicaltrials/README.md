# Recorded ClinicalTrials.gov responses

Real API v2 responses captured on 2026-12-26, so parsing tests use the shape the
API sends rather than a hand-written guess.

| File | Request | Covers |
|---|---|---|
| `study_NCT00461032.json` | `/studies/NCT00461032` | single phase, no detailed description, no healthy volunteers |
| `study_NCT03290248.json` | `/studies/NCT03290248` | two phases, detailed description, accepts healthy volunteers |
| `search_asthma_phase3.json` | `/studies?query.term=asthma&filter.advanced=AREA[Phase]PHASE3&pageSize=2`, with the client's `fields` list | search candidates |

The study files are trimmed to the modules the client parses. Contacts, officials,
investigators and citation text are removed: do not add personal data when
re-recording.
