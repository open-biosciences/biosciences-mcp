"""Offline tests for scripts/verify_deployment.py: it must be able to fail."""

import importlib.util
from pathlib import Path

import pytest
from fastmcp import FastMCP

pytestmark = pytest.mark.unit

PATH = Path(__file__).resolve().parents[2] / "scripts" / "verify_deployment.py"
SPEC = importlib.util.spec_from_file_location("verify_deployment", PATH)
assert SPEC and SPEC.loader
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)


@pytest.fixture
def server(monkeypatch):
    """A one-tool gateway that reports BRCA1."""
    monkeypatch.delenv("BIOSCIENCES_API_KEY", raising=False)
    monkeypatch.setattr(verify, "TOOL_COUNT", 1)
    monkeypatch.setattr(verify, "CHECKS", verify.CHECKS[:1])
    mcp = FastMCP("test")

    @mcp.tool
    def hgnc_get_gene(hgnc_id: str) -> dict:
        return {"id": hgnc_id, "symbol": "BRCA1"}

    return mcp


async def test_a_correct_server_passes(server):
    assert await verify.verify(server) is True


async def test_a_missing_tool_fails(server, monkeypatch):
    monkeypatch.setattr(verify, "TOOL_COUNT", 34)
    assert await verify.verify(server) is False


async def test_a_wrong_answer_fails(server, monkeypatch):
    name, tool, args, _ = verify.CHECKS[0]
    monkeypatch.setattr(verify, "CHECKS", [(name, tool, args, lambda r: r["symbol"] == "TP53")])
    assert await verify.verify(server) is False


@pytest.mark.parametrize("text", ["", "Error calling tool", '{"error": {}}', "[]"])
def test_an_unreadable_reply_fails(text):
    assert verify.passes(lambda r: r["symbol"] == "BRCA1", text) is False
