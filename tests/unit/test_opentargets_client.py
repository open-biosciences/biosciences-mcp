"""Unit tests for OpenTargetsClient (no network)."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client

from biosciences_mcp.clients.opentargets import OpenTargetsClient
from biosciences_mcp.models.envelopes import ErrorCode, ErrorEnvelope, PaginationEnvelope
from biosciences_mcp.servers import opentargets as server

pytestmark = [pytest.mark.unit, pytest.mark.opentargets]


class TestCrossReferenceRegistryForm:
    """AGE-691: values must be in ADR-001 Appendix A registry form."""

    @pytest.mark.parametrize(
        "source,raw,expected",
        [
            ("chembl", "CHEMBL4096", "CHEMBL4096"),
            ("chembl", "4096", "CHEMBL4096"),
            ("drugbank", "DB08363", "DB08363"),
            ("hgnc", "11998", "HGNC:11998"),
            ("hgnc", "HGNC:11998", "HGNC:11998"),
            ("uniprot_swissprot", "P04637", "P04637"),
            ("uniprot_swissprot", "UniProtKB:P04637", "P04637"),
        ],
    )
    def test_normalize_curie_returns_registry_form(self, source, raw, expected):
        assert OpenTargetsClient()._normalize_curie(source, raw) == expected

    def test_list_cardinality_keys_accumulate_as_lists(self):
        refs = OpenTargetsClient()._build_cross_references(
            [
                {"source": "uniprot_swissprot", "id": "P04637"},
                {"source": "uniprot_swissprot", "id": "Q53GA5"},
                {"source": "refseq", "id": "NM_000546.6"},
                {"source": "drugbank", "id": "DB08363"},
                {"source": "drugbank", "id": "DB01254"},
            ]
        )
        assert refs.uniprot == ["P04637", "Q53GA5"]
        assert refs.refseq == ["NM_000546"]
        assert refs.drugbank == "DB08363"  # String key keeps the first value


FIXTURES = Path(__file__).parent.parent / "fixtures" / "opentargets"
APP, TP53 = "ENSG00000142192", "ENSG00000141510"


def _recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"associations_{name}.json").read_text())


def _client(payload: dict[str, Any], sent: list[dict[str, Any]] | None = None) -> OpenTargetsClient:
    def api(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(json.loads(request.content))
        return httpx.Response(200, json=payload)

    client = OpenTargetsClient()
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(api), base_url=client.base_url)
    return client


class TestAssociations:
    """Spec 016: keep every association the source returns (#33, #39)."""

    async def test_unfamiliar_vocabulary_is_returned_in_place(self):
        payload = _recorded("APP_page1")
        rows = payload["data"]["target"]["associatedDiseases"]["rows"]
        result = await _client(payload).get_associations(APP)
        assert isinstance(result, PaginationEnvelope)
        assert [a.disease_id for a in result.items] == [r["disease"]["id"] for r in rows]
        go = next(a for a in result.items if a.disease_id == "GO_0050896")
        assert go.disease_name == "response to stimulus"

    async def test_filter_is_applied_by_the_source(self):
        sent: list[dict[str, Any]] = []
        client = _client(_recorded("TP53_filtered"), sent)
        result = await client.get_associations(TP53, disease_id="MONDO_0002561")
        assert "Bs: $diseaseIds" in sent[0]["query"]
        assert sent[0]["variables"]["diseaseIds"] == ["MONDO_0002561"]
        assert isinstance(result, PaginationEnvelope)
        assert [a.disease_name for a in result.items] == ["lysosomal storage disease"]
        assert (result.pagination.total_count, result.pagination.cursor) == (1, None)

    async def test_unfiltered_request_sends_no_filter(self):
        sent: list[dict[str, Any]] = []
        await _client(_recorded("APP_page1"), sent).get_associations(APP)
        assert sent[0]["variables"]["diseaseIds"] is None

    async def test_unlinked_disease_gives_an_empty_list(self):
        payload = _recorded("TP53_filtered")
        payload["data"]["target"]["associatedDiseases"] = {"rows": [], "count": 0}
        result = await _client(payload).get_associations(TP53, disease_id="EFO_0009999999")
        assert isinstance(result, PaginationEnvelope)
        assert result.items == []
        assert (result.pagination.total_count, result.pagination.cursor) == (0, None)

    @pytest.mark.parametrize(
        "disease_id",
        ["GO_0007613", "NCIT_C3262", "MP_0001914", "EFO_0000616", "Orphanet_586", "OBA_VT0001253"],
    )
    async def test_ids_the_tool_returns_are_accepted_as_filters(self, disease_id):
        result = await _client(_recorded("TP53_filtered")).get_associations(
            TP53, disease_id=disease_id
        )
        assert isinstance(result, PaginationEnvelope)

    async def test_filter_ignores_a_cursor_from_an_unfiltered_call(self):
        """The filtered list has one page, so a later page would hide the match."""
        sent: list[dict[str, Any]] = []
        client = _client(_recorded("TP53_filtered"), sent)
        await client.get_associations(
            TP53, disease_id="MONDO_0002561", cursor=client._encode_cursor(1, 50)
        )
        assert sent[0]["variables"]["index"] == 0

    @pytest.mark.parametrize(
        "text",
        [
            "breast cancer",
            "neoplasm",
            "Alzheimer's",
            "MONDO:0004975",
            "breast_cancer",
            "heart_attack",
            "mondo_0004975",
        ],
    )
    async def test_free_text_filters_are_still_rejected(self, text):
        sent: list[dict[str, Any]] = []
        result = await _client(_recorded("TP53_filtered"), sent).get_associations(
            TP53, disease_id=text
        )
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
        assert "MONDO_0004975" in result.error.recovery_hint
        assert "EFO_0000616" not in result.error.recovery_hint  # Retired: finds nothing
        assert sent == []

    @pytest.mark.parametrize(
        "row,named",
        [
            ({"disease": {"id": "", "name": "x"}, "score": 0.5}, "disease_id"),
            ({"disease": {"id": "EFO_1", "name": None}, "score": 0.5}, "disease_name"),
            ({"disease": {"id": "EFO_1", "name": "x"}}, "score"),
            ({"disease": {"id": "EFO_1", "name": "x"}, "score": 1.5}, "score"),
            ({"disease": None, "score": 0.5}, "disease_id"),
        ],
    )
    async def test_unreadable_record_is_named(self, row, named):
        payload = _recorded("APP_page1")
        payload["data"]["target"]["associatedDiseases"]["rows"][3] = row
        result = await _client(payload).get_associations(APP)
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.UPSTREAM_ERROR
        assert "Open Targets association 4" in result.error.message
        assert named in result.error.message
        assert result.error.invalid_input == APP

    async def test_unfamiliar_vocabulary_reaches_the_mcp_caller(self, monkeypatch):
        monkeypatch.setattr(server, "_client", _client(_recorded("APP_page1")))
        async with Client(server.mcp) as mcp_client:
            result = await mcp_client.call_tool("get_associations", {"target_id": APP})
        wire = json.loads(result.content[0].text)
        assert len(wire["items"]) == 50
        assert "GO_0050896" in [a["disease_id"] for a in wire["items"]]
