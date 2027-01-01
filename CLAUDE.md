# CLAUDE.md — biosciences-mcp

## Purpose

FastMCP wrappers for life sciences APIs, enabling LLM agents to query biological databases for drug discovery and repurposing. This repo is owned by the **MCP Platform Engineer** agent.

## Status

| Server | Version | Tests | Status |
|--------|---------|-------|--------|
| HGNC | v0.1.0 | 109 | ✅ Complete |
| UniProt | v0.1.0 | 12 | ✅ Complete |
| ChEMBL | v0.1.0 | 97 | ✅ Complete |
| Open Targets | v0.1.0 | 43 | ✅ Complete |
| DrugBank | v0.1.0 | 33 | ⛔ Blocked (API key required) |
| STRING | v0.1.0 | 124 | ✅ Complete |
| BioGRID | v0.1.0 | 65 | ✅ Complete |
| Ensembl | v0.1.0 | 86 | ✅ Complete |
| Entrez | v0.1.0 | 58 | ✅ Complete |
| PubChem | v0.1.0 | 85 | ✅ Complete |
| IUPHAR/GtoPdb | v0.1.0 | 59 | ✅ Complete |
| WikiPathways | v0.1.0 | 17 | ✅ Complete |
| ClinicalTrials.gov | v0.1.0 | 59 | ✅ Complete |

**Total: 12 active servers, 1,440+ tests (1,063 unit + 378 integration + 4 e2e; the `contract` marker selects 312 cases inside those: 242 unit, including the 138-case tool-surface guard, and 70 wire-level integration)**

**Framework:** FastMCP `>=3.4.7,<3.4.19` (spec 015). Horizon ignores `uv.lock` and installs the newest version allowed, so the cap is the newest version tested here: retest before raising it. The platform range (`>=3.4.7,<3.5`) and its known-bad versions are governed by ADR-009 (`docs/adr/proposed/adr-009-v0.1.md`), and `tests/unit/test_framework_version_policy.py` enforces them. FastMCP 4.x is not yet supported (ADR-009 §2.2).

## Architecture (ADR-001 v1.4)

### Package Structure (post-migration)
```
src/biosciences_mcp/
├── clients/          # Async HTTP clients (httpx-based)
│   ├── base.py       # LifeSciencesClient base class
│   ├── hgnc.py       # HGNCClient
│   ├── uniprot.py    # UniProtClient
│   └── ...           # 13 clients total
├── models/           # Pydantic v2 models
│   ├── envelopes.py  # PaginationEnvelope, ErrorEnvelope
│   ├── cross_references.py  # Shared cross-reference schema
│   ├── gene.py       # Gene, SearchCandidate
│   └── ...           # Entity models per API
└── servers/          # FastMCP server definitions
    ├── hgnc.py       # HGNC MCP server
    ├── gateway.py    # Unified gateway (mounts all 12 servers)
    └── ...           # 12 servers + gateway
```

### Core Patterns

1. **Hybrid Client**: Native `httpx` async for modern APIs; `run_in_executor` for ChEMBL SDK only
2. **Fuzzy-to-Fact Protocol**: Fuzzy search → ranked candidates → strict lookup requires CURIEs
3. **Agentic Biolink Schema**: Flattened JSON with `cross_references` object
4. **Token Budgeting**: `slim=True` for batch operations (~20 vs ~115 tokens/entity)

### Implemented Tools

| Server | Tools | CURIE Format |
|--------|-------|--------------|
| HGNC | `search_genes`, `get_gene` | `HGNC:1100` |
| UniProt | `search_proteins`, `get_protein` | `UniProtKB:P38398` |
| ChEMBL | `search_compounds`, `get_compound`, `get_compounds_batch` | `CHEMBL:25` |
| Open Targets | `search_targets`, `get_target`, `get_associations` | `ENSG00000141510` |
| STRING | `search_proteins`, `get_interactions`, `get_network_image_url` | `STRING:9606.ENSP*` |
| BioGRID | `search_genes`, `get_interactions` | Gene symbol |
| Ensembl | `search_genes`, `get_gene`, `get_transcript` | `ENSG*`, `ENST*` |
| Entrez | `search_genes`, `get_gene`, `get_pubmed_links` | `NCBIGene:7157` |
| PubChem | `search_compounds`, `get_compound` | `PubChem:CID2244` |
| IUPHAR | `search_ligands`, `get_ligand`, `search_targets`, `get_target` | `IUPHAR:2713` |
| WikiPathways | `search_pathways`, `get_pathway`, `get_pathways_for_gene`, `get_pathway_components` | `WP:WP534` |
| ClinicalTrials | `search_trials`, `get_trial`, `get_trial_locations` | `NCT:00461032` |
| DrugBank | `search_drugs`, `get_drug` | `DrugBank:DB00945` |

## Development Commands

```bash
# Package management
uv sync                          # Install dependencies
uv sync --extra dev              # Install with dev dependencies

# Testing (marker-based)
uv run pytest -m unit -v                              # Unit tests (1,063 tests, no network; CI runs this tier)
uv run pytest -m integration -v                       # Integration tests (378 tests)
uv run pytest -m e2e -v                               # End-to-end tests (4 tests)
uv run pytest -m "contract and unit" -v               # Serialisation contract + tool-surface guard (242, no network)
uv run pytest -m "contract and integration" -v        # ADR-001 wire contract per server (70, network)
uv run pytest -m "not integration" -v                 # Fast local dev
uv run pytest -m "unit and clinicaltrials" -v         # API-specific unit tests
uv run pytest -m "integration and chembl" -v          # API-specific integration tests

# Run MCP server
uv run fastmcp run src/biosciences_mcp/servers/hgnc.py
uv run fastmcp dev inspector src/biosciences_mcp/servers/<server>.py

# Linting
uv run ruff check --fix . && uv run ruff format .
uv run pyright
```

## Environment Variables

```bash
# Most life sciences APIs are public (no keys required)
BIOGRID_API_KEY=...              # BioGRID interactions (free)
DRUGBANK_API_KEY=...             # DrugBank (commercial tier)
NCBI_API_KEY=...                 # Entrez/PubMed rate limits (optional, free)
```

## Git Workflow

```bash
# Specification work
git switch -c feature/<id>-<description>

# Implementation work (after spec merged)
git switch -c implement/<id>-<description>
```

## Spec Kit

Spec Kit v1.0.4 (upgraded 2026-09-03, AGE-702). Commands are skills under `.claude/skills/speckit-*/` and are invoked with a hyphen: `/speckit-specify`, `/speckit-plan`, `/speckit-tasks`, `/speckit-implement`, `/speckit-analyze`, `/speckit-checklist`, `/speckit-converge`. The January 2026 dotted commands are gone.

- Select the feature explicitly: `SPECIFY_FEATURE_DIRECTORY=specs/NNN-<name>` in the environment, or `.specify/feature.json` (per-checkout, git-ignored). The branch name does not select it.
- `/speckit-converge` audits the code against `spec.md`, `plan.md`, `tasks.md`, and the constitution and **appends** a `## Phase N: Convergence` section to `tasks.md`; it never edits code or specs. Run it per feature after changing that feature's code; it is the artifact-side gate that pairs with `pytest -m contract`.
- `/speckit-analyze` reads artifacts only; it cannot see code drift.
- Converge grades against the constitution as written (v1.1.0, which predates ADR-007 and the ADR-001 v1.4 registry). Constitution-derived CRITICAL items are re-graded against accepted-ADR precedence before they become work items: a task that asks for a per-client rate limiter is pointed at ADR-007 §2 (one implementation in the base client, AGE-698), not implemented as written.
- The constitution (`.specify/memory/constitution.md`) was preserved byte-for-byte by the upgrade; five stock templates and six scripts were refreshed (no local customizations existed).

## Known Issues

- **HGNC names**: HGNC `/search` returns no gene name, and `/fetch` takes one ID per request. `search_genes` therefore looks up the first 10 names on each page and omits `name` on the other rows, as it does when a lookup fails or the lookups take over 5 seconds. Names are kept for the life of the process. Never fill in `""`.
- **STRING order**: many partners tie at the top score (TP53 has dozens at 0.999), and `get_interactions` keeps STRING's own order among them, which follows the protein ID and has no biological meaning. With `limit=10`, TP53's list does not reach MDM2.
- **Serialisation (ADR-001 §4)**: every entity model MUST inherit `OmitNoneModel` from `models/base.py`. FastMCP never calls `model_dump()`, so `model_dump` overrides and `ConfigDict(exclude_none=True)` do not reach the wire; `tests/contract/` fails on either. `PaginationEnvelope` stays on `BaseModel` (§8 allows null `cursor`/`total_count`); `ErrorDetail` is `OmitNoneModel` so `invalid_input` is omitted when absent.
- **Tool docstrings (FastMCP 3.2.4+)**: a tool's description keeps only the text before the first docstring section. The rule, measured 2026-10-01 on 3.4.7 and 4.0.10: when a docstring has an `Args:` section, the first column-0 line ending in `:` *that is followed by an indented block*, whatever its name, starts a section, and it and everything after it are dropped from the description. A column-0 `…:` line followed by unindented text is kept as plain text. A docstring with no `Args:` section (the 4 IUPHAR tools) is kept whole; adding `Args:` to such a docstring would drop its `Returns:`/`Examples:`/`Workflow:` blocks. Put return and error guidance in the leading prose, above `Args:`, and don't introduce a heading line followed by an indented block there. `Args:` text becomes per-parameter descriptions. `tests/contract/test_tool_surface.py` fails if baseline guidance disappears (gateway tools only; DrugBank isn't mounted, so it isn't covered).
- **Gateway mounts (ADR-009 §2.3)**: `tool_names` carries the full public name (`hgnc_search_genes`). Never also pass `namespace=`/`prefix=`: every 3.x/4.x release double-prefixes (`hgnc_hgnc_search_genes`). A new tool must get a `tool_names` entry, or it appears unprefixed. The tool-surface guard catches both.
- **Tool parameter constraints (ADR-001 §3)**: never put a CURIE `pattern=` on a `@mcp.tool` parameter. FastMCP validates arguments before the tool body runs and returns a pydantic string instead of the ErrorEnvelope (IUPHAR did this until AGE-695); validate in the client and return `UNRESOLVED_ENTITY`. `tests/contract/` fails on this.
- **Cross-reference values (ADR-001 Appendix A)**: build every `cross_references` value through `normalize_xref(key, value)` in `models/cross_references.py`; never hand-prefix or strip identifiers in a client. The registry form is bare local ids except for prefixed keys (`hgnc`, `orphanet`, `ucsc`, `pubmed`, `mondo`, `efo`).
- **Upstream values (spec 016)**: check the format of what callers send, not of what a source returns. In record fields, return unfamiliar names and IDs as sent (`cross_references` values still go through `normalize_xref`), and never fill in a missing value. If a record lacks required information, return `ErrorEnvelope.unreadable_record(...)`.
- **BioGRID names (spec 017)**: BioGRID matches synonyms unless `searchNames=true` is sent, so `MET` also returns rows of SLTM and RNMT. It also matches names that its rows do not list, so seeing a gene in some rows is not proof. `_resolve_alias` in `clients/biogrid.py` accepts an alias only if one gene lists it and is in every row.
- **Open Targets disease IDs**: accept any vocabulary and never list them in a check (spec 016). Open Targets retires IDs, and upstream filtering by a retired one returns an empty list (`EFO_0000616` is now `MONDO_0005070`); when a filtered query returns no rows, `OpenTargetsClient.get_associations()` verifies the ID via `disease(efoId:)` and returns `ENTITY_NOT_FOUND` for retired/unknown IDs. Use current IDs in examples.
- **ClinicalTrials.gov**: Cloudflare has blocked Python httpx clients (403) in the past; on 2026-12-26 httpx worked locally and from the deployed gateway. Live tests probe once per run (`check_clinicaltrials_available`) and skip only on a 429 that outlasts its retries (ADR-007 §2(e)); a 403, an outage or any other error fails. Parsing tests use recorded responses in `tests/fixtures/clinicaltrials/`; the field mapping is `specs/013-clinicaltrials-mcp-server/data-model.md`. Slim search results have no `brief_summary` (spec 018): never fill in `""` there.
- **DrugBank**: Requires commercial API key. Implementation complete, integration tests skip without key.
- **ChEMBL**: Frequently returns 500 errors. Use Open Targets `knownDrugs` GraphQL as fallback. `indications` comes from a second call: when it fails, or is not made (slim and batch), the key is left out. Never fill in `[]`, which means that ChEMBL lists none. The list includes conditions still in clinical trials, not only approved uses.

## FastMCP Deployment

### fastmcp.json Role

The `fastmcp.json` at the repo root declares the gateway entrypoint for the FastMCP CLI and FastMCP Cloud. Key fields:

- `source.path`: `src/biosciences_mcp/servers/gateway.py`
- `source.entrypoint`: `mcp` (the `FastMCP("Biosciences MCP Gateway")` variable)
- `environment.python`: `>=3.11`
- `environment.project`: `.` (uses `pyproject.toml` for dependency resolution)
- `deployment.transport`: `http`

Per the FastMCP documentation, only the `source` field is required. The `environment` and `deployment` sections are optional. **There is no `name` field in the `fastmcp.json` schema** — the deployment name (which determines the subdomain `biosciences-mcp.fastmcp.app`) is set via the FastMCP Cloud / Prefect Horizon web UI when creating the server, not in the config file.

### Deploying to FastMCP Cloud

Leave all `FASTMCP_HTTP_*` host settings unset. Turning host-origin protection on can return HTTP 421 on Horizon (ADR-009 §2.3). It is off by default from 3.4.4, except that from 3.4.14 it turns itself on when the server binds to localhost. Horizon binds to `0.0.0.0`, so it stays off there.

Follow `docs/deploy-runbook.md`. In short:

- `python scripts/horizon_deploy.py inspect` shows what is live and whether merges deploy automatically. **If auto-deploy is `ON`, and the Prefect GitHub app is active on the organization, merging to `main` is a production release.**
- `python scripts/horizon_deploy.py deploy --sha <commit>` is a dry run. Adding `--yes` changes production, so ask the owner first.
- `uv run python scripts/verify_deployment.py` checks the live answers. It only reads.

To create the project from scratch, use the [Horizon console](https://horizon.prefect.io): entrypoint `src/biosciences_mcp/servers/gateway.py:mcp`, server name `biosciences-mcp` (it sets the subdomain), and secrets `BIOGRID_API_KEY` and `NCBI_API_KEY`.

### Running E2E Tests Against Cloud

```bash
FASTMCP_CLOUD_ENDPOINT=https://biosciences-mcp.fastmcp.app/mcp \
  uv run pytest -m e2e -v
```

### Local Development Server

```bash
fastmcp dev inspector src/biosciences_mcp/servers/gateway.py
```

### Authentication

FastMCP Cloud requires a Bearer API key for all clients. Set `BIOSCIENCES_API_KEY` in your
environment — obtain the key from the Prefect Horizon console.

```bash
# In .env (gitignored) or shell environment
BIOSCIENCES_API_KEY=fmcp_<your-key>
```

The key is passed automatically by:
- **Python clients**: `Client(url, auth=os.getenv("BIOSCIENCES_API_KEY"))`
- **Claude Code .mcp.json**: `"Authorization": "Bearer ${BIOSCIENCES_API_KEY}"` header
- **E2E tests**: fixture reads `BIOSCIENCES_API_KEY` from env; skips if absent

### .mcp.json Integration (Claude Code)

```json
{
  "mcpServers": {
    "biosciences-mcp": {
      "type": "http",
      "url": "https://biosciences-mcp.fastmcp.app/mcp",
      "headers": {
        "Authorization": "Bearer ${BIOSCIENCES_API_KEY}"
      }
    }
  }
}
```

Set `BIOSCIENCES_API_KEY` in your shell or `.env` before starting Claude Code.

## Pull Request Review

Run `/pr-review <pr-number>` to review a PR with the three-agent team under
`.claude/agents/pr-review/` (ADR compliance, wire contract, correctness). The
shared standard the team applies, including decision precedence, the ADR
decision matrix, severity levels, and the finding format, lives in
`.claude/skills/pr-review-standard/SKILL.md`. Add `--comment` to post the
merged report to the PR. `REVIEW.md` at the repo root carries the same
calibration for Claude Code Review. Reviewers are read-only and never
approve or merge.

## Dependencies

- **Upstream**: `biosciences-architecture` (ADR schemas)
- **Downstream**: `biosciences-deepagents`, `biosciences-temporal`, `biosciences-research` (tool consumers)

## Spec Kit process record

`docs/speckit-process-record.md` records which Spec Kit commands actually ran per feature and when (AGE-699). Append a row in the PR that carries the artifact whenever you run one. `docs/speckit-standard-prompt-v2.md` is the intended process, not the log.
