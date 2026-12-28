#!/usr/bin/env python3
"""Check that a deployed gateway answers correctly. See docs/deploy-runbook.md.

Usage:
    uv run python scripts/verify_deployment.py [url]

Sends BIOSCIENCES_API_KEY as a bearer token if it is set. Exits 1 if any check fails.
Each check covers a fix that was once missing from production. IUPHAR is not checked,
because its source needs an API key (#30).
"""

import asyncio
import json
import os
import sys
from collections.abc import Callable
from typing import Any

from fastmcp import Client

URL = "https://biosciences-mcp.fastmcp.app/mcp"
TOOL_COUNT = 34


def _ids(result: dict[str, Any], key: str) -> list[str]:
    return [item[key] for item in result["items"]]


CHECKS: list[tuple[str, str, dict[str, Any], Callable[[dict[str, Any]], bool]]] = [
    (
        "HGNC resolves BRCA1",
        "hgnc_get_gene",
        {"hgnc_id": "HGNC:1100"},
        lambda r: r["symbol"] == "BRCA1",
    ),
    (
        "ClinicalTrials.gov fields are filled (#22)",
        "clinicaltrials_get_trial",
        {"nct_id": "NCT:00461032"},
        lambda r: r["phase"] == "PHASE3" and r["enrollment"] == 1162 and bool(r["brief_summary"]),
    ),
    (
        "BioGRID returns RAD51 partners (#32, #43)",
        "biogrid_get_interactions",
        {"gene_symbol": "RAD51", "slim": True},
        lambda r: "BRCA2" in [p["partner"] for p in r["partners"]],
    ),
    (
        "BioGRID refuses an ambiguous alias",
        "biogrid_get_interactions",
        {"gene_symbol": "MLL2"},
        lambda r: r["error"]["code"] == "UNRESOLVED_ENTITY",
    ),
    (
        "Open Targets keeps GO terms (#33)",
        "opentargets_get_associations",
        {"target_id": "ENSG00000142192", "page_size": 100},
        lambda r: any(i.startswith("GO_") for i in _ids(r, "disease_id")),
    ),
    (
        "Open Targets filters every page (#39)",
        "opentargets_get_associations",
        {"target_id": "ENSG00000141510", "disease_id": "MONDO_0002561"},
        lambda r: _ids(r, "disease_id") == ["MONDO_0002561"],
    ),
    (
        "Open Targets refuses free text",
        "opentargets_get_associations",
        {"target_id": "ENSG00000141510", "disease_id": "breast_cancer"},
        lambda r: r["error"]["code"] == "UNRESOLVED_ENTITY",
    ),
]


def passes(check: Callable[[dict[str, Any]], bool], text: str) -> bool:
    """Apply a check to a tool's reply. A reply it cannot read counts as a failure."""
    try:
        return bool(check(json.loads(text)))
    except (KeyError, TypeError, ValueError):
        return False


async def verify(target: Any) -> bool:
    """Run every check against ``target`` and print one line for each."""
    ok = True
    async with Client(target, auth=os.getenv("BIOSCIENCES_API_KEY") or None) as client:
        server = client.initialize_result.serverInfo  # type: ignore[union-attr]
        count = len(await client.list_tools())
        ok = count == TOOL_COUNT
        print(f"{'PASS' if ok else 'FAIL'}  {count} tools; {server.name}, FastMCP {server.version}")
        for name, tool, args, check in CHECKS:
            result = await client.call_tool(tool, args, raise_on_error=False)
            text = getattr(result.content[0], "text", "") if result.content else ""
            good = passes(check, text)
            ok = ok and good
            print(f"{'PASS' if good else 'FAIL'}  {name}" + ("" if good else f": {text[:200]}"))
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(verify(sys.argv[1] if len(sys.argv) > 1 else URL)) else 1)
