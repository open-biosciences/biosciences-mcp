# Retest of core on FastMCP 3.4.x after merging `main` (2026-12-30)

`main` (`e3a1183`, live in production) was merged into the PR #20 branch in `0e50f4d` and retested against `main`. The go/no-go (T026) is **not** recorded here; it belongs to the repository owner.

## Verdict

- **No regression found.** Executable code in `src/` equals `main`; only docstrings differ.
- **Horizon would no longer install 3.4.7.** It ignores `uv.lock`, and `fastmcp>=3.4.7,<3.5` resolves to **3.4.18** today, with httpx 0.29.0, mcp 1.30.0 and pydantic 2.14.4 (`horizon-resolved-2026-12-30.txt`). Every check below ran on that set too.
- **No preview has run on 3.4.18.** The October preview checks (`../core-preview.md`) were on 3.4.7.

## Environments

| Name | Code | Python | fastmcp |
|---|---|---|---|
| main | `e3a1183` | 3.13 | 2.14.5 (locked) |
| locked | merged branch | 3.13 (offline tests also on 3.11) | 3.4.7 |
| Horizon set | merged branch | 3.12 | 3.4.18, installed with `uv pip install ./.` |

## Results

| Check | main | locked | Horizon set |
|---|---|---|---|
| `-m unit` | 880 passed, 17 xfailed (3.11) | 1,024 passed, 17 xfailed (3.11 and 3.13) | 1,024 passed, 17 xfailed |
| `-m "contract and unit"` | 104 passed | 242 passed | 242 passed |
| `-m integration`, live | 304 passed, 55 failed, 12 skipped, 3 xfailed | 306 passed, 54 failed, 12 skipped, 2 xfailed | 304 passed, 55 failed, 12 skipped, 3 xfailed |
| 40 mocked error calls: `isError`, `structuredContent` | reference | 40 equal | 40 equal |
| 40 live calls: text, `structuredContent`, `isError` | reference | 40 identical | 40 identical |
| Sessionless `tools/call` and `tools/list` over HTTP (stateless) | 200, 34 tools | 200, 34 tools | 200, 34 tools |
| Broad HGNC search (13,846 matches): longest wait of another call | not run | 0.11 s | 0.17 s |
| biosciences-temporal client over stdio | not run | 34 tools, calls succeed | not run |

**Live failures** (`live-comparison.txt`). 53 fail in all three environments: 50 IUPHAR 401 (AGE-734) and 3 pathway-count assertions. The others are ClinicalTrials.gov 429 responses and one ChEMBL timing test, and both also failed on `main`. Rerun of the ClinicalTrials.gov file: both PR environments 15 of 15, `main` 14 of 15 (429 again). Each per-service test file ran on one version at a time, so the versions did not compete for one rate limit.

**Error text** differs from 2.14.5 in the ways the allowed-changes table lists (`wire-comparison.txt`). The wrong-type message on the Horizon set differs only in pydantic's documentation URL.

The mocked calls used `research/core-capture/core_capture.py` with two local changes: sleeps shortened to 10 ms instead of removed, because removing them makes a FastMCP 2.x background loop spin, and an 8 s call timeout. One case, `iuphar_get_ligand` under a 429, times out on all three versions (AGE-704).

## How the merge conflicts were settled

| File | Resolution |
|---|---|
| `servers/biogrid.py`, `servers/string.py` | `main`'s guidance kept, moved above `Args:` where it would otherwise be dropped. One stale example line in `string.py` had merged without a conflict and was updated |
| `CLAUDE.md` | Both sides kept; counts for the merged tree; `main`'s runbook text replaces the web-UI-only deployment text |
| `docs/speckit-process-record.md` | All rows from both sides |

The files that merged without conflict (`hgnc.py`, `opentargets.py`, `clinicaltrials.py`) lost nothing. Compared with `main` on 2.14.5, all 34 tools on 3.4.7 keep every guidance line, parameter and output schema.

**Tool-surface baseline.** Regenerated from `main` on 2.14.5. Six descriptions changed, each on purpose in `main`; no parameter or output schema changed:

- `biogrid_get_interactions`: new slim format, alias rules, `UNRESOLVED_ENTITY` (spec 017)
- `biogrid_search_genes`: aliases, and what the count includes (spec 017)
- `clinicaltrials_search_trials`: only the first phase is shown (#34)
- `hgnc_search_genes`: names for the first 10 results (#56)
- `opentargets_get_associations`: accepted disease IDs, and when the cursor is ignored (spec 016)
- `string_get_interactions`: own interactions only, ties, limit (#56)

## Host guard: changed inside the supported range

From **3.4.14**, `run()` turns the Host guard on when it binds to a loopback address. Requests with `Host: biosciences-mcp.fastmcp.app`:

| Server start | 3.4.7 | 3.4.18 |
|---|---|---|
| `run(host="127.0.0.1")` | 200 | **421** |
| `run(host="0.0.0.0")` | 200 | 200 |
| `http_app()` under uvicorn | 200 | 200 |

Horizon binds to `0.0.0.0:8080` (production runtime log, 2026-12-30T04:59Z), so it should not be affected. This is inferred from the 2.14.7 production server; it has not been seen on a Horizon build of 3.4.18. ADR-009 and `CLAUDE.md` now describe the exception.

## Independent review

A reviewer who did not do the merge compared code, tool text and 826 mocked calls per version. It found no lost fix, no lost guidance and no changed payload. Its findings:

| Finding | Status |
|---|---|
| Host guard on loopback from 3.4.14 | Documented (above) |
| CI and the policy test use the locked 3.4.7, so neither tests what Horizon installs | **Open**, owner's choice |
| `fastmcp dev <file>` is `fastmcp dev inspector <file>` on 3.x | Fixed in `README.md` and two module docstrings; **open** in `CLAUDE.md` |
| Two changes are missing from the allowed-changes table: unprefixed tool names are now rejected, and the server advertises `logging` and `extensions` but no longer `tasks` | **Open**: the table says each needs its own decision |
| `tests/README.md` did not list the tool-surface module | Fixed |

## Open before the go/no-go

1. A Horizon preview on 3.4.14 or later, or an equivalent check straight after release.
2. Whether to cap the range at what was tested, or test the resolved set in CI.
3. The two unlisted changes above.
