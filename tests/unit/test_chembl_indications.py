"""A failed or skipped indications lookup must not look like "no indications".

ChEMBL serves indications from a second endpoint. When that call fails, or is not made,
the compound leaves ``indications`` out. An empty list means that ChEMBL lists none
(ADR-007 §2(d), spec 003 FR-032). The cases run through ``fastmcp.Client``, so they check
what an agent receives. No network.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastmcp import Client

from biosciences_mcp.clients.chembl import ChEMBLClient, ChEMBLSchemaUnavailable
from biosciences_mcp.servers import chembl

pytestmark = [pytest.mark.unit, pytest.mark.chembl]

ASPIRIN = {"molecule_chembl_id": "CHEMBL25", "pref_name": "ASPIRIN", "max_phase": "4.0"}


class FakeMolecule:
    def get(self, _chembl_id: str) -> dict[str, Any]:
        return ASPIRIN

    def filter(self, **_filters: Any) -> list[dict[str, Any]]:
        return [ASPIRIN]


class FakeIndications:
    """Stands in for the SDK resource and counts the lookups."""

    def __init__(self, rows: Callable[[], Iterator[dict[str, Any]]]) -> None:
        self.rows = rows
        self.calls = 0

    def filter(self, **_filters: Any) -> Iterator[dict[str, Any]]:
        self.calls += 1
        return self.rows()


def _rows(*headings: str) -> Callable[[], Iterator[dict[str, Any]]]:
    return lambda: iter([{"mesh_heading": heading} for heading in headings])


def _fails(error: Exception, after: int = 0) -> Callable[[], Iterator[dict[str, Any]]]:
    """A lookup that yields ``after`` rows and then fails, as a later page can."""

    def rows() -> Iterator[dict[str, Any]]:
        for n in range(after):
            yield {"mesh_heading": f"Heading {n}"}
        raise error

    return rows


@pytest.fixture
def call(monkeypatch):
    """Call a ChEMBL tool with a fake SDK, and return (record, number of lookups)."""
    monkeypatch.setattr(ChEMBLClient, "BASE_DELAY", 0.0)

    async def _call(tool: str, args: dict[str, Any], rows: Callable[[], Any]) -> tuple[Any, int]:
        client = ChEMBLClient()
        client._molecule = FakeMolecule()
        client._drug_indication = indications = FakeIndications(rows)
        monkeypatch.setattr(chembl, "_client", client)
        async with Client(chembl.mcp) as mcp_client:
            result = await mcp_client.call_tool(tool, args)
        return result.structured_content["result"], indications.calls

    return _call


@pytest.mark.parametrize(
    "rows",
    [
        _fails(TimeoutError("ChEMBL SDK request timeout after 30.0s")),
        _fails(Exception("Error for url x, server response: 500")),
        _fails(Exception("Error for url x, server response: 429")),
        _fails(ConnectionError("connection refused")),
        _fails(ChEMBLSchemaUnavailable("ChEMBL schema fetch from EBI failed: ReadTimeout")),
        _fails(TimeoutError("page 2 timed out"), after=20),
    ],
    ids=["timeout", "500", "429", "connection", "schema", "second-page"],
)
async def test_a_failed_lookup_leaves_indications_out(call, rows):
    compound, _ = await call("get_compound", {"chembl_id": "CHEMBL:25"}, rows)
    assert "indications" not in compound
    assert (compound["id"], compound["name"], compound["max_phase"]) == ("CHEMBL:25", "ASPIRIN", 4)


async def test_no_listed_indications_is_an_empty_list(call):
    compound, lookups = await call("get_compound", {"chembl_id": "CHEMBL:25"}, _rows())
    assert compound["indications"] == []
    assert lookups == 1


async def test_listed_indications_are_unique_and_sorted(call):
    rows = _rows("Pain", "Fever", "Pain")
    compound, _ = await call("get_compound", {"chembl_id": "CHEMBL:25"}, rows)
    assert compound["indications"] == ["Fever", "Pain"]


@pytest.mark.parametrize("slim", [True, False])
async def test_a_batch_does_not_look_indications_up_and_leaves_them_out(call, slim):
    args = {"chembl_ids": ["CHEMBL:25"], "slim": slim}
    (compound,), lookups = await call("get_compounds_batch", args, _rows("Pain"))
    assert lookups == 0
    assert "indications" not in compound
    assert compound["name"] == "ASPIRIN"


async def test_slim_does_not_look_indications_up_and_leaves_them_out(call):
    args = {"chembl_id": "CHEMBL:25", "slim": True}
    compound, lookups = await call("get_compound", args, _rows("Pain"))
    assert lookups == 0
    assert "indications" not in compound
