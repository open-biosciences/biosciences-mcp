"""Shared test utilities and helper functions."""

import asyncio
import dataclasses
from collections import Counter
from collections.abc import Callable
from itertools import pairwise
from types import ModuleType, SimpleNamespace
from typing import Any, TypeVar

import httpx
import pytest

from biosciences_mcp.clients.base import LifeSciencesClient
from biosciences_mcp.models.envelopes import ErrorCode, ErrorEnvelope

ClientT = TypeVar("ClientT", bound=LifeSciencesClient)


def connect(client: ClientT, api: Callable[[httpx.Request], Any]) -> ClientT:
    """Answer every request ``client`` makes with ``api`` instead of the network."""
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(api), base_url=client.base_url)
    return client


class SlowApi:
    """An API that takes a while to answer, and notes when requests start and overlap.

    Each distinct request is refused with a 429 the first ``refusals`` times.
    """

    def __init__(self, clock: "FakeClock", body: Any, refusals: int = 0) -> None:
        self.clock, self.body, self.refusals = clock, body, refusals
        self.started: list[float] = []
        self.most_at_once = 0
        self._open = 0
        self._asked: Counter[str] = Counter()

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.started.append(self.clock.now)
        self._asked[str(request.url)] += 1
        refused = self._asked[str(request.url)] <= self.refusals
        self._open += 1
        self.most_at_once = max(self.most_at_once, self._open)
        for _ in range(5):
            await asyncio.sleep(0)  # let other tasks run while this request is open
        self._open -= 1
        return httpx.Response(429) if refused else httpx.Response(200, json=self.body)

    @property
    def gaps(self) -> list[float]:
        return [round(b - a, 6) for a, b in pairwise(self.started)]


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
            **{**vars(asyncio), "sleep": self.sleep, "get_event_loop": lambda: self}
        )
        monkeypatch.setattr(module, "asyncio", fake_asyncio)
        if hasattr(module, "time"):
            monkeypatch.setattr(
                module, "time", SimpleNamespace(monotonic=self.time, time=self.time)
            )


def skip_if_rate_limited(result: Any) -> None:
    """Skip a live test when a 429 outlasted the client's retries (ADR-007 §2(e))."""
    if isinstance(result, ErrorEnvelope) and result.error.code == ErrorCode.RATE_LIMITED:
        pytest.skip("rate limit outlasted the retries")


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
