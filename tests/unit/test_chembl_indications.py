"""A failed or skipped indications lookup must not look like "no indications".

ChEMBL serves indications from a second endpoint. When that call fails, or is not made,
the compound leaves ``indications`` out. An empty list means that ChEMBL lists none
(ADR-007 §2(d), spec 003 FR-032). The cases run through ``fastmcp.Client`` and the real
ChEMBL SDK, with EBI's answers simulated below it. No network.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import requests
from chembl_webresource_client.query import Query
from fastmcp import Client

from biosciences_mcp.clients import chembl as chembl_client
from biosciences_mcp.servers import chembl

pytestmark = [pytest.mark.unit, pytest.mark.chembl]

SPORE_SUBSET = Path(__file__).parent.parent / "fixtures" / "chembl_spore_subset.json"
ASPIRIN = {"molecule_chembl_id": "CHEMBL25", "pref_name": "ASPIRIN", "max_phase": "4.0"}

Answer = Callable[[int], requests.Response]  # EBI's answer to one page, given its offset


def _response(body: Any, status: int = 200) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


def _rows(*headings: str, total: int | None = None) -> Answer:
    """EBI lists these headings, 20 to a page, and reports ``total`` rows."""

    def answer(offset: int) -> requests.Response:
        page = [{"mesh_heading": heading} for heading in headings[offset : offset + 20]]
        total_count = len(headings) if total is None else total
        return _response({"drug_indications": page, "page_meta": {"total_count": total_count}})

    return answer


def _fails(failure: Exception | int, from_offset: int = 0) -> Answer:
    """EBI raises, or answers with an error status, from one page on."""

    def answer(offset: int) -> requests.Response:
        if offset < from_offset:
            return _rows(*MANY)(offset)
        if isinstance(failure, Exception):
            raise failure
        return _response({"error_message": "simulated"}, status=failure)

    return answer


MANY = [f"Heading {n:03}" for n in range(155)]


class FakeMolecule:
    def get(self, _chembl_id: str) -> dict[str, Any]:
        return ASPIRIN

    def filter(self, **_filters: Any) -> list[dict[str, Any]]:
        return [ASPIRIN]


class FakeSession:
    """The HTTP session below the SDK. It records the offset of each page asked for."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer
        self.offsets: list[int] = []

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *_exc: Any) -> None:
        return None

    def post(self, url: str, json: list[Any], timeout: Any) -> requests.Response:
        params = dict(json)
        assert url.endswith("/drug_indication.json")
        assert params["molecule_chembl_id"] == "CHEMBL25"
        self.offsets.append(int(params["offset"]))
        response = self.answer(self.offsets[-1])
        response.url = url
        return response


@pytest.fixture
def call(monkeypatch):
    """Call a ChEMBL tool, and return (record, whether indications were looked up)."""
    monkeypatch.setattr(chembl_client.ChEMBLClient, "BASE_DELAY", 0.0)
    resources = chembl_client._build_sdk_resources(json.loads(SPORE_SUBSET.read_text()))

    async def _call(tool: str, args: dict[str, Any], answer: Answer) -> tuple[Any, bool]:
        session = FakeSession(answer)
        monkeypatch.setattr(Query, "_get_session", lambda _self: session)
        client = chembl_client.ChEMBLClient()
        client._molecule = FakeMolecule()
        client._drug_indication = resources["drug_indication"]
        monkeypatch.setattr(chembl, "_client", client)
        async with Client(chembl.mcp) as mcp_client:
            result = await mcp_client.call_tool(tool, args)
        return result.structured_content["result"], bool(session.offsets)

    return _call


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(_fails(requests.ReadTimeout("simulated")), id="timeout"),
        pytest.param(_fails(requests.ConnectionError("simulated")), id="connection"),
        pytest.param(_fails(429), id="429"),
        pytest.param(_fails(500), id="500"),
        pytest.param(_fails(504, from_offset=40), id="third-page-fails"),
        pytest.param(_rows(total=155), id="no-rows-of-155"),
        pytest.param(_rows(*MANY[:35], total=155), id="35-rows-of-155"),
    ],
)
async def test_a_failed_lookup_leaves_indications_out(call, answer):
    compound, looked_up = await call("get_compound", {"chembl_id": "CHEMBL:25"}, answer)
    assert looked_up
    assert "indications" not in compound
    assert (compound["id"], compound["name"], compound["max_phase"]) == ("CHEMBL:25", "ASPIRIN", 4)


async def test_no_listed_indications_is_an_empty_list(call):
    compound, looked_up = await call("get_compound", {"chembl_id": "CHEMBL:25"}, _rows())
    assert looked_up
    assert compound["indications"] == []


@pytest.mark.parametrize("count", [1, 20, 21, 155])
async def test_every_page_of_indications_is_returned(call, count):
    answer = _rows(*MANY[:count])
    compound, _ = await call("get_compound", {"chembl_id": "CHEMBL:25"}, answer)
    assert compound["indications"] == MANY[:count]


async def test_listed_indications_are_unique_and_sorted(call):
    answer = _rows("Pain", "Fever", "Pain")
    compound, _ = await call("get_compound", {"chembl_id": "CHEMBL:25"}, answer)
    assert compound["indications"] == ["Fever", "Pain"]


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        pytest.param("get_compound", {"chembl_id": "CHEMBL:25", "slim": True}, id="slim"),
        pytest.param("get_compounds_batch", {"chembl_ids": ["CHEMBL:25"]}, id="batch"),
        pytest.param(
            "get_compounds_batch", {"chembl_ids": ["CHEMBL:25"], "slim": False}, id="full-batch"
        ),
    ],
)
async def test_slim_and_batch_do_not_look_and_leave_indications_out(call, tool, args):
    record, looked_up = await call(tool, args, _rows("Pain"))
    compound = record[0] if isinstance(record, list) else record
    assert not looked_up
    assert "indications" not in compound
    assert compound["name"] == "ASPIRIN"
