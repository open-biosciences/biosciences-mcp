"""BioGRID client tests against recorded rows (spec 016; #32, #40, #42)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from biosciences_mcp.clients.biogrid import BioGridClient
from biosciences_mcp.models.biogrid import InteractionResult
from biosciences_mcp.models.envelopes import ErrorCode, ErrorEnvelope
from biosciences_mcp.servers import biogrid as server

pytestmark = [pytest.mark.unit, pytest.mark.biogrid]

FIXTURES = Path(__file__).parent.parent / "fixtures" / "biogrid"


def _recorded(gene: str) -> dict[str, dict[str, Any]]:
    return json.loads((FIXTURES / f"interactions_{gene}.json").read_text())


def _client(rows: dict[str, dict[str, Any]], seen: list[httpx.Request] | None = None):
    """A client whose API returns ``rows``, leaving out cross-species ones when asked to."""

    def api(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        exclude = request.url.params.get("interSpeciesExcluded") == "true"
        kept = {
            i: r
            for i, r in rows.items()
            if not (exclude and r.get("ORGANISM_A") != r.get("ORGANISM_B"))
        }
        return httpx.Response(200, json=kept or [])  # BioGRID sends [] when nothing is left

    client = BioGridClient(api_key="test")
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(api))
    return client


async def _interactions(rows: dict[str, dict[str, Any]], gene: str, **kwargs: Any):
    result = await _client(rows).get_interactions(gene, **kwargs)
    assert isinstance(result, InteractionResult), result
    return result


async def test_unfamiliar_symbol_is_returned_as_sent() -> None:
    result = await _interactions(_recorded("RAD51"), "RAD51", include_interspecies=True)
    assert result.total_count == 4
    assert "BRCA2(IV)" in [i.symbol_a for i in result.interactions]


async def test_default_request_leaves_out_other_species() -> None:
    result = await _interactions(_recorded("RAD51"), "RAD51")
    assert {(i.organism_a_id, i.organism_b_id) for i in result.interactions} == {(9606, 9606)}
    assert result.total_count == 3


@pytest.mark.parametrize("include,excluded", [(False, "true"), (True, "false")])
async def test_species_choice_is_sent_to_the_source(include: bool, excluded: str) -> None:
    seen: list[httpx.Request] = []
    await _client(_recorded("RAD51"), seen).get_interactions("RAD51", include_interspecies=include)
    assert seen[0].url.params["interSpeciesExcluded"] == excluded


async def test_gene_with_only_other_species_rows_says_how_to_get_them() -> None:
    """HPV18 E6 has 340 interactions, all with human proteins."""
    rows = {"245967": _recorded("TP53")["245967"]}
    result = await _client(rows).get_interactions("BANP", organism=10090)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
    assert "include_interspecies=true" in result.error.recovery_hint


async def test_no_rows_at_all_is_not_found() -> None:
    result = await _client({}).get_interactions("ZZZZZ99", include_interspecies=True)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
    assert "include_interspecies" not in result.error.recovery_hint


async def test_organisms_come_from_the_source() -> None:
    result = await _interactions(_recorded("TP53"), "TP53", include_interspecies=True)
    banp = next(i for i in result.interactions if i.biogrid_interaction_id == 245967)
    assert (banp.symbol_a, banp.organism_a_id, banp.organism_b_id) == ("BANP", 10090, 9606)


@pytest.mark.parametrize("gene,entrez", [("RAD51", "5888"), ("TP53", "7157")])
async def test_cross_reference_belongs_to_the_query_gene(gene: str, entrez: str) -> None:
    """RAD51's first recorded row is BRCA2 - RAD51."""
    result = await _interactions(_recorded(gene), gene)
    assert result.cross_references.entrez == entrez


async def test_cross_reference_ignores_the_same_symbol_in_another_species() -> None:
    row = _recorded("TP53")["245967"] | {"OFFICIAL_SYMBOL_A": "Tp53", "ENTREZ_GENE_A": "22059"}
    result = await _interactions({"1": row}, "TP53", include_interspecies=True)
    assert result.cross_references.entrez == "7157"


async def test_cross_reference_is_omitted_when_no_row_names_the_query_gene() -> None:
    row = _recorded("TP53")["16305"] | {"OFFICIAL_SYMBOL_A": "OTHER"}
    result = await _interactions({"1": row}, "TP53")
    assert result.cross_references.entrez is None


@pytest.mark.parametrize(
    "field,value,named",
    [
        ("OFFICIAL_SYMBOL_B", "", "symbol_b"),
        ("OFFICIAL_SYMBOL_A", None, "symbol_a"),
        ("EXPERIMENTAL_SYSTEM", "", "experimental_system"),
        ("EXPERIMENTAL_SYSTEM_TYPE", None, "experimental_system_type"),
        ("ORGANISM_A", None, "organism_a_id"),
    ],
)
async def test_unreadable_record_is_named_and_not_blamed_on_the_network(
    field: str, value: str | None, named: str
) -> None:
    rows = _recorded("TP53")
    rows["16334"][field] = value
    result = await _client(rows).get_interactions("TP53", include_interspecies=True)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UPSTREAM_ERROR
    assert "BioGRID interaction 16334" in result.error.message
    assert named in result.error.message
    assert "network" not in result.error.recovery_hint.lower()
    assert result.error.invalid_input == "TP53"


async def test_badly_formed_query_symbol_is_still_rejected() -> None:
    seen: list[httpx.Request] = []
    result = await _client({}, seen).get_interactions("BRCA2(IV)")
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.AMBIGUOUS_QUERY
    assert seen == []


async def test_species_labels_reach_the_mcp_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_client", _client(_recorded("RAD51")))
    async with Client(server.mcp) as mcp_client:
        result = await mcp_client.call_tool(
            "get_interactions", {"gene_symbol": "RAD51", "include_interspecies": True}
        )
    rows = json.loads(result.content[0].text)["interactions"]  # type: ignore[union-attr]
    plant = next(r for r in rows if r["symbol_a"] == "BRCA2(IV)")
    assert (plant["organism_a_id"], plant["organism_b_id"]) == (3702, 9606)
