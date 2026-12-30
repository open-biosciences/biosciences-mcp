"""BioGRID client tests against recorded rows (specs 016 and 017; #32, #40, #42, #43)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from biosciences_mcp.clients.biogrid import BioGridClient
from biosciences_mcp.models.biogrid import InteractionResult
from biosciences_mcp.models.envelopes import ErrorCode, ErrorEnvelope, PaginationEnvelope
from biosciences_mcp.servers import biogrid as server

pytestmark = [pytest.mark.unit, pytest.mark.biogrid]

FIXTURES = Path(__file__).parent.parent / "fixtures" / "biogrid"


def _recorded(gene: str) -> dict[str, dict[str, Any]]:
    return json.loads((FIXTURES / f"interactions_{gene}.json").read_text())


# BioGRID reports yeast under its strain. The last one is a strain the client does not know.
STRAINS = {4932: 559292, 4896: 284812, 111: 112}


def _names(row: dict[str, Any], side: str) -> tuple[set[str], set[str]]:
    """The official name of one side of a row, and the other names BioGRID matches."""
    other = [*(row.get(f"SYNONYMS_{side}") or "").split("|"), row.get(f"SYSTEMATIC_NAME_{side}")]
    return {(row[f"OFFICIAL_SYMBOL_{side}"] or "").upper()}, {n.upper() for n in other if n}


def _client(
    rows: dict[str, dict[str, Any]],
    seen: list[httpx.Request] | None = None,
    unlisted: str | None = None,
) -> BioGridClient:
    """A client whose API selects from ``rows`` by name and species, as BioGRID does.

    BioGRID also matches some names that its rows do not list. ``unlisted`` is a name that
    matches every row in that way.
    """

    def api(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        params = request.url.params
        gene, taxon = params["geneList"].upper(), int(params["taxId"])

        def matches(row: dict[str, Any]) -> bool:
            if params.get("interSpeciesExcluded") == "true":
                if row["ORGANISM_A"] != row["ORGANISM_B"]:
                    return False
            for side in "AB":
                official, other = _names(row, side)
                if params.get("searchNames") == "true":
                    names = official
                else:
                    names = official | other | {unlisted}
                if gene in names and row[f"ORGANISM_{side}"] == STRAINS.get(taxon, taxon):
                    return True
            return False

        kept = {i: r for i, r in rows.items() if matches(r)}
        if params["format"] == "count":
            return httpx.Response(200, text=str(len(kept)))
        return httpx.Response(200, json=kept or [])  # BioGRID sends [] when nothing is left

    client = BioGridClient(api_key="test")
    client.RATE_LIMIT = 0
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(api))
    return client


async def _interactions(rows: dict[str, dict[str, Any]], gene: str, **kwargs: Any):
    result = await _client(rows).get_interactions(gene, **kwargs)
    assert isinstance(result, InteractionResult), result
    return result


async def _slim(
    rows: dict[str, dict[str, Any]], gene: str, include_interspecies: bool = False, **kwargs: Any
) -> dict[str, Any]:
    result = await _client(rows).get_interactions(
        gene, include_interspecies=include_interspecies, slim=True, **kwargs
    )
    assert isinstance(result, dict), result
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


async def test_cross_reference_is_omitted_when_the_source_gives_none() -> None:
    row = _recorded("TP53")["16305"] | {"ENTREZ_GENE_A": "-"}
    result = await _interactions({"1": row}, "TP53")
    assert result.cross_references.entrez is None


async def test_cross_reference_of_an_alias_is_the_gene_it_names() -> None:
    result = await _interactions(_recorded("HER2"), "HER2")
    assert result.total_count == 2
    assert result.cross_references.entrez == "2064"


async def test_cross_reference_survives_a_strain_level_species() -> None:
    rows = _recorded("TP53")
    strain = {"1": rows["16305"] | {"ORGANISM_A": 559292, "ORGANISM_B": 559292}}
    result = await _interactions(strain, "TP53", organism=4932)
    assert result.cross_references.entrez == "7157"


async def test_rows_of_a_gene_that_has_the_name_as_a_synonym_are_left_out() -> None:
    """MET is a synonym of SLTM and RNMT."""
    result = await _interactions(_recorded("MET"), "MET")
    assert all("MET" in (i.symbol_a, i.symbol_b) for i in result.interactions)
    assert result.total_count == 3


async def test_alias_of_several_genes_lists_them() -> None:
    result = await _client(_recorded("MLL2")).get_interactions("mll2")
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
    assert "KMT2D, KMT2B" in result.error.message
    assert "KMT2D, KMT2B" in result.error.recovery_hint
    assert result.error.invalid_input == "mll2"


async def test_another_genes_alias_does_not_answer_for_a_gene_with_only_other_species() -> None:
    met, human = _recorded("MET"), _recorded("TP53")["245967"]
    only_mouse_partner = human | {"OFFICIAL_SYMBOL_B": "MET", "ENTREZ_GENE_B": "4233"}
    rows = {"1": only_mouse_partner, "556310": met["556310"]}
    result = await _client(rows).get_interactions("MET")
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
    assert "include_interspecies=true" in result.error.recovery_hint


@pytest.mark.parametrize("slim", [False, True])
async def test_name_that_the_rows_do_not_explain_is_refused(slim: bool) -> None:
    """ERBB2 is in every row, but that does not show that the name means ERBB2.

    BioGRID answers mouse MT-ND6 with rows that all contain ND5.
    """
    client = _client(_recorded("HER2"), unlisted="UNLISTED")
    result = await client.get_interactions("UNLISTED", slim=slim)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
    assert "ERBB2" not in result.error.message + (result.error.recovery_hint or "")
    assert "entrez" in (result.error.recovery_hint or "")


async def test_search_does_not_guess_a_name_that_the_rows_do_not_explain() -> None:
    result = await _client(_recorded("HER2"), unlisted="UNLISTED").search_genes("UNLISTED")
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
    assert "entrez" in (result.error.recovery_hint or "")


@pytest.mark.parametrize("slim", [False, True])
async def test_alias_is_refused_when_its_gene_is_not_in_every_row(slim: bool) -> None:
    """RAF is listed for ZHX2 only, but most of the rows BioGRID returns are RAF1's."""
    client = _client(_recorded("HER2") | _recorded("MET"), unlisted="HER2")
    result = await client.get_interactions("HER2", slim=slim)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
    assert "ERBB2" in result.error.message
    assert "ERBB2" in (result.error.recovery_hint or "")


async def test_alias_returns_what_the_official_symbol_returns() -> None:
    client = _client(_recorded("KIF4"))
    for include in (False, True):
        alias = await client.get_interactions("KIF4", include_interspecies=include)
        official = await client.get_interactions("KIF4A", include_interspecies=include)
        assert isinstance(alias, InteractionResult) and isinstance(official, InteractionResult)
        assert alias.interactions == official.interactions
        assert alias.cross_references == official.cross_references


async def test_alias_shared_with_a_gene_that_has_only_other_species_is_refused() -> None:
    """P38: one of the genes appears only with other species, which are left out by default."""
    rows = _recorded("MLL2")
    rows["449063"]["ORGANISM_A"] = 10090
    result = await _client(rows).get_interactions("MLL2")
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
    assert "KMT2D, KMT2B" in result.error.message


async def test_alias_of_a_gene_with_only_other_species_says_how_to_get_them() -> None:
    rows = {"577117": _recorded("KIF4")["577117"]}
    result = await _client(rows).get_interactions("KIF4")
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
    assert "include_interspecies=true" in (result.error.recovery_hint or "")


async def test_yeast_alias_is_not_answered_by_another_species() -> None:
    """FEN1 is an alias of two yeast genes, and one yeast row has human FEN1."""
    rows = {
        i: {k: 559292 if v == 9606 else v for k, v in row.items()}
        for i, row in _recorded("KIF4").items()
    }
    client = _client(rows)
    search = await client.search_genes("KIF4", organism=4932)
    assert isinstance(search, PaginationEnvelope)
    assert [(c.symbol, c.interaction_count) for c in search.items] == [("KIF4A", 3)]

    result = await client.get_interactions("KIF4", organism=4932, include_interspecies=True)
    assert isinstance(result, InteractionResult)
    assert result.cross_references.entrez == "24137"


async def test_rows_of_an_unexpected_species_are_refused() -> None:
    """The client must not claim that rows are about a gene that is not in them."""
    row = _recorded("TP53")["16305"] | {"ORGANISM_A": 112, "ORGANISM_B": 112}
    result = await _client({"1": row}).get_interactions("TP53", organism=111)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UNRESOLVED_ENTITY


async def test_symbol_that_only_search_can_return_has_a_way_forward() -> None:
    """Search returns L(1)G0148 for fly CDC7, but callers cannot send brackets."""
    result = await _client({}).get_interactions("L(1)G0148", organism=7227)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.AMBIGUOUS_QUERY
    assert "alias" in (result.error.recovery_hint or "")

    row = _recorded("KIF4")["257852"] | {"OFFICIAL_SYMBOL_A": "L(1)G0148"}
    slim = await _slim({"1": row}, "KIF4")
    assert slim["official_symbol"] == "L(1)G0148"


async def test_alias_is_not_answered_by_a_gene_of_that_name_in_another_species() -> None:
    """KIF4 is an alias of human KIF4A, which has one row with mouse Kif4."""
    client = _client(_recorded("KIF4"))
    search = await client.search_genes("KIF4")
    assert isinstance(search, PaginationEnvelope)
    assert [(c.symbol, c.interaction_count) for c in search.items] == [("KIF4A", 3)]

    result = await client.get_interactions("KIF4", include_interspecies=True)
    assert isinstance(result, InteractionResult)
    assert result.cross_references.entrez == "24137"

    slim = await _slim(_recorded("KIF4"), "KIF4", include_interspecies=True)
    assert [(p["partner"], p.get("organism_id")) for p in slim["partners"]] == [
        ("DNPEP", None),
        ("HMG20B", None),
        ("KIF4", 10090),
    ]


@pytest.mark.parametrize(
    "query,found",
    [
        ("TP53", [("TP53", 4)]),
        ("HER2", [("ERBB2", 2)]),
        ("MLL2", [("KMT2D", 2), ("KMT2B", 1)]),
    ],
)
async def test_search_returns_official_symbols(query: str, found: list[tuple[str, int]]) -> None:
    result = await _client(_recorded(query)).search_genes(query)
    assert isinstance(result, PaginationEnvelope)
    assert [(c.symbol, c.interaction_count) for c in result.items] == found
    assert result.pagination.total_count == len(found)


async def test_search_returns_an_unfamiliar_official_symbol_as_sent() -> None:
    row = _recorded("HER2")["240215"] | {"OFFICIAL_SYMBOL_A": "BRCA2(IV)"}
    result = await _client({"1": row}).search_genes("HER2")
    assert isinstance(result, PaginationEnvelope), result
    assert result.items[0].symbol == "BRCA2(IV)"


async def test_slim_names_each_partner_once_whichever_side_it_is_on() -> None:
    slim = await _slim(_recorded("MET"), "MET")
    assert slim["partners"] == [
        {"partner": "GRB2", "physical": {"Reconstituted Complex": 2}},
        {"partner": "MET", "physical": {"Biochemical Activity": 1}},
    ]


async def test_slim_shows_species_and_type_and_adds_up() -> None:
    slim = await _slim(_recorded("TP53"), "TP53", include_interspecies=True)
    by_name = {p["partner"]: p for p in slim["partners"]}
    assert by_name["BANP"] == {
        "partner": "BANP",
        "organism_id": 10090,
        "physical": {"Co-localization": 1},
    }
    assert by_name["ATM"] == {"partner": "ATM", "genetic": {"Phenotypic Enhancement": 1}}
    for kind in ("physical", "genetic"):
        counted = sum(n for p in slim["partners"] for n in p.get(kind, {}).values())
        assert counted == slim[f"{kind}_count"]
    assert slim["total_count"] == 4


async def test_slim_orders_ties_by_name() -> None:
    slim = await _slim(_recorded("TP53"), "TP53")
    assert [p["partner"] for p in slim["partners"]] == ["ATM", "CDC14A", "WWOX"]
    assert "official_symbol" not in slim  # Only shown when it differs from the query


async def test_slim_keeps_the_same_partner_name_in_two_species_apart() -> None:
    banp = _recorded("TP53")["245967"]
    slim = await _slim({"1": banp, "2": banp | {"ORGANISM_A": 9606}}, "TP53", True)
    assert [p.get("organism_id") for p in slim["partners"]] == [None, 10090]


async def test_slim_species_is_relative_to_the_strain_the_source_reports() -> None:
    row = _recorded("TP53")["16305"] | {"ORGANISM_A": 559292, "ORGANISM_B": 559292}
    slim = await _slim({"1": row}, "TP53", organism=4932)
    assert slim["partners"] == [{"partner": "WWOX", "physical": {"Two-hybrid": 1}}]


async def test_row_limit_counts_interactions_in_slim_mode() -> None:
    slim = await _slim(_recorded("MET"), "MET", max_results=1)
    assert slim["partners"] == [{"partner": "GRB2", "physical": {"Reconstituted Complex": 1}}]
    assert slim["total_count"] == 1


async def test_slim_partners_reach_the_mcp_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_client", _client(_recorded("HER2")))
    async with Client(server.mcp) as mcp_client:
        result = await mcp_client.call_tool(
            "get_interactions", {"gene_symbol": "HER2", "slim": True}
        )
    wire = json.loads(result.content[0].text)  # type: ignore[union-attr]
    assert "interactions" not in wire
    assert (wire["query_gene"], wire["official_symbol"]) == ("HER2", "ERBB2")
    assert [p["partner"] for p in wire["partners"]] == ["MUC1", "SHC1"]


@pytest.mark.parametrize(
    "record,field,value,named",
    [
        ("16334", "OFFICIAL_SYMBOL_B", "", "symbol_b"),
        ("244645", "OFFICIAL_SYMBOL_A", None, "symbol_a"),
        ("16334", "EXPERIMENTAL_SYSTEM", "", "experimental_system"),
        ("16334", "EXPERIMENTAL_SYSTEM_TYPE", None, "experimental_system_type"),
        ("244645", "ORGANISM_A", None, "organism_a_id"),
    ],
)
async def test_unreadable_record_is_named_and_not_blamed_on_the_network(
    record: str, field: str, value: str | None, named: str
) -> None:
    rows = _recorded("TP53")
    rows[record][field] = value
    result = await _client(rows).get_interactions("TP53", include_interspecies=True)
    assert isinstance(result, ErrorEnvelope)
    assert result.error.code == ErrorCode.UPSTREAM_ERROR
    assert f"BioGRID interaction {record}" in result.error.message
    assert named in result.error.message
    assert "network" not in result.error.recovery_hint.lower()
    assert result.error.invalid_input == "TP53"


@pytest.mark.parametrize(
    "status,code", [(429, ErrorCode.RATE_LIMITED), (503, ErrorCode.UPSTREAM_ERROR)]
)
async def test_failures_left_after_retries_keep_their_error(status: int, code: ErrorCode) -> None:
    client = _client({})
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(status, headers={"Retry-After": "0"})
        )
    )
    for result in (await client.get_interactions("TP53"), await client.search_genes("TP53")):
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == code
        assert "after retries" in result.error.message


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
