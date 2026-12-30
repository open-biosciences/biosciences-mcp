"""Shared test utilities and helper functions."""

import asyncio
import dataclasses
from collections.abc import Callable
from types import ModuleType, SimpleNamespace
from typing import Any, TypeVar

import httpx
import pytest

from biosciences_mcp.clients.base import LifeSciencesClient

ClientT = TypeVar("ClientT", bound=LifeSciencesClient)


def connect(client: ClientT, api: Callable[[httpx.Request], httpx.Response]) -> ClientT:
    """Answer every request ``client`` makes with ``api`` instead of the network."""
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(api), base_url=client.base_url)
    return client


class FakeClock:
    """Time that moves only when the code under test sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)  # let other tasks run, as a real sleep does

    def install(self, monkeypatch: pytest.MonkeyPatch, module: ModuleType) -> None:
        """Replace ``asyncio`` and ``time`` as seen by one client module."""
        fake_asyncio = SimpleNamespace(
            Lock=asyncio.Lock, sleep=self.sleep, get_event_loop=lambda: self
        )
        monkeypatch.setattr(module, "asyncio", fake_asyncio)
        if hasattr(module, "time"):
            monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=self.time))


def to_dict(result: Any) -> Any:
    """Normalize a tool return value to a plain dict when possible.

    FastMCP exposes ``CallToolResult.data`` as a dynamically generated
    dataclass (``fastmcp.utilities.json_schema_type.Root``) whose fields
    mirror the tool's JSON response schema. Convert such dataclass
    instances recursively via ``dataclasses.asdict``. Pydantic models fall
    back to ``model_dump``. Plain values are returned unchanged.
    """
    if dataclasses.is_dataclass(result) and not isinstance(result, type):
        return dataclasses.asdict(result)
    if hasattr(result, "model_dump"):
        return result.model_dump()
    return result
