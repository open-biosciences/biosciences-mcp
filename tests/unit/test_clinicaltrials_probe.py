"""Unit tests for the ClinicalTrials.gov live-suite probe (ADR-007 §2(e))."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import MagicMock

import httpx
import pytest
from _pytest.outcomes import Failed, Skipped

from tests.integration.conftest import (
    _CT_PROBE_MAX_BACKOFF,
    _CT_PROBE_MAX_RETRIES,
    _parse_retry_after,
    _probe_clinicaltrials_available,
)

pytestmark = [pytest.mark.unit, pytest.mark.clinicaltrials]


def _make_response(status_code: int, headers: dict[str, str] | None = None) -> httpx.Response:
    response = MagicMock(spec=httpx.Response)
    response.status_code = status_code
    response.headers = headers or {}
    return response


def _sequence_get(responses: Sequence[httpx.Response]):
    it = iter(responses)
    calls: list[dict] = []

    def _get(url: str, **kwargs) -> httpx.Response:
        calls.append({"url": url, **kwargs})
        return next(it)

    return _get, calls


def test_probe_succeeds_on_200() -> None:
    getter, calls = _sequence_get([_make_response(200)])
    sleeps: list[float] = []

    assert _probe_clinicaltrials_available(get=getter, sleep=sleeps.append) is True
    assert len(calls) == 1
    assert sleeps == []


def test_probe_retries_transient_429_and_succeeds() -> None:
    getter, calls = _sequence_get(
        [
            _make_response(429, {"Retry-After": "2"}),
            _make_response(429),
            _make_response(200),
        ]
    )
    sleeps: list[float] = []

    result = _probe_clinicaltrials_available(
        get=getter,
        sleep=sleeps.append,
        uniform=lambda lo, hi: hi / 2,
    )

    assert result is True
    assert len(calls) == 3
    assert sleeps == [2.0, 1.0]


def test_probe_skips_only_when_429_exhausts_retry_budget() -> None:
    responses = [_make_response(429) for _ in range(_CT_PROBE_MAX_RETRIES + 1)]
    getter, calls = _sequence_get(responses)
    sleeps: list[float] = []

    with pytest.raises(Skipped, match="HTTP 429"):
        _probe_clinicaltrials_available(
            get=getter,
            sleep=sleeps.append,
            uniform=lambda lo, hi: hi,
        )

    assert len(calls) == _CT_PROBE_MAX_RETRIES + 1
    assert sleeps == [1.0, 2.0, 4.0]


@pytest.mark.parametrize("status_code", [301, 403, 404, 500, 503])
def test_probe_fails_loudly_on_non_429_status(status_code: int) -> None:
    getter, calls = _sequence_get([_make_response(status_code)])
    sleeps: list[float] = []

    with pytest.raises(Failed, match=f"status={status_code}"):
        _probe_clinicaltrials_available(get=getter, sleep=sleeps.append)

    assert len(calls) == 1
    assert sleeps == []


def test_probe_propagates_transport_errors() -> None:
    def _boom(url: str, **kwargs) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    with pytest.raises(httpx.ConnectTimeout):
        _probe_clinicaltrials_available(get=_boom)


def test_parse_retry_after_handles_seconds_http_date_and_invalid() -> None:
    assert _parse_retry_after("5") == 5.0
    assert _parse_retry_after("-1") == 0.0
    assert _parse_retry_after(None) is None
    assert _parse_retry_after("not-a-date") is None

    future = datetime.now(UTC) + timedelta(seconds=15)
    parsed = _parse_retry_after(format_datetime(future))
    assert parsed is not None
    assert 0.0 <= parsed <= _CT_PROBE_MAX_BACKOFF
