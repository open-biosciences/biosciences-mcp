"""Shared fixtures for integration tests.

This module provides health check fixtures that skip tests when external services
are unavailable, preventing hanging tests and improving CI/CD reliability.
"""

import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx
import pytest


@pytest.fixture(scope="function")
async def check_iuphar_available():
    """Check if IUPHAR/GtoPdb service is reachable before running tests.

    Skips tests if the service is down to prevent hanging tests.
    Uses a quick connectivity check with strict timeout.
    """
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=5.0, write=5.0, pool=5.0)
        ) as client:
            response = await client.get(
                "https://www.guidetopharmacology.org/services/ligands",
                params={"name": "test"},
            )
            # 200 (results), 204 (no results), or 404 (no results) are all acceptable
            if response.status_code in (200, 204, 404):
                return True
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        pytest.skip(f"IUPHAR/GtoPdb service unavailable: {e}")
    except Exception as e:
        pytest.skip(f"IUPHAR/GtoPdb health check failed: {e}")
    return False


@pytest.fixture(scope="function")
async def check_wikipathways_available():
    """Check if the WikiPathways static JSON host is reachable before running tests.

    The legacy REST webservice was decommissioned; we now hit the CDN-served
    bulk JSON files used by the WikiPathways Python client.
    """
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=10.0, write=10.0, pool=10.0)
        ) as client:
            response = await client.head(
                "https://www.wikipathways.org/json/findPathwaysByText.json",
            )
            if response.status_code == 200:
                return True
            pytest.skip(f"WikiPathways JSON unhealthy: status={response.status_code}")
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        pytest.skip(f"WikiPathways service unavailable: {e}")
    except Exception as e:
        pytest.skip(f"WikiPathways health check failed: {e}")
    return False


@pytest.fixture(scope="function")
async def check_string_available():
    """Check if STRING database service is reachable before running tests."""
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=5.0, write=5.0, pool=5.0)
        ) as client:
            response = await client.get(
                "https://string-db.org/api/json/get_string_ids",
                params={"identifiers": "TP53", "species": 9606},
            )
            if response.status_code == 200:
                return True
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        pytest.skip(f"STRING database service unavailable: {e}")
    except Exception as e:
        pytest.skip(f"STRING health check failed: {e}")
    return False


@pytest.fixture(scope="function")
async def check_chembl_available():
    """Check if ChEMBL service is reachable before running tests."""
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=5.0, write=5.0, pool=5.0)
        ) as client:
            response = await client.get(
                "https://www.ebi.ac.uk/chembl/api/data/molecule/CHEMBL25.json"
            )
            if response.status_code == 200:
                return True
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        pytest.skip(f"ChEMBL service unavailable: {e}")
    except Exception as e:
        pytest.skip(f"ChEMBL health check failed: {e}")
    return False


@pytest.fixture(scope="function")
async def check_ensembl_available():
    """Check if Ensembl REST API is reachable before running tests.

    Uses the dedicated /info/ping endpoint for health checks.
    Skips tests if the service is down to prevent cascading failures.
    """
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=5.0, write=5.0, pool=5.0)
        ) as client:
            response = await client.get(
                "https://rest.ensembl.org/info/ping",
                headers={"Content-Type": "application/json"},
            )
            if response.status_code == 200:
                data = response.json()
                if data.get("ping") == 1:
                    return True
            pytest.skip(f"Ensembl API unhealthy: status={response.status_code}")
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        pytest.skip(f"Ensembl API unavailable: {e}")
    except Exception as e:
        pytest.skip(f"Ensembl health check failed: {e}")
    return False


@pytest.fixture(scope="function")
async def check_entrez_available():
    """Check if NCBI Entrez service is reachable before running tests.

    Uses einfo as a lightweight health check endpoint.
    """
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
        ) as client:
            response = await client.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/einfo.fcgi",
                params={"retmode": "json"},
            )
            if response.status_code == 200:
                return True
    except (httpx.TimeoutException, httpx.ConnectError) as e:
        pytest.skip(f"NCBI Entrez service unavailable: {e}")
    except Exception as e:
        pytest.skip(f"Entrez health check failed: {e}")
    return False


# ADR-007 §2(c) / §2(e) retry constants for the ClinicalTrials.gov live probe.
_CT_PROBE_URL = "https://clinicaltrials.gov/api/v2/studies/NCT00461032"
_CT_PROBE_MAX_RETRIES = 3  # 4 attempts including the first
_CT_PROBE_BACKOFF_BASE = 1.0
_CT_PROBE_BACKOFF_FACTOR = 2.0
_CT_PROBE_MAX_BACKOFF = 60.0


def _parse_retry_after(value: str | None) -> float | None:
    """Parse an HTTP Retry-After header (seconds or RFC 9110 HTTP-date)."""
    if not value:
        return None
    stripped = value.strip()
    try:
        seconds = float(stripped)
        return max(0.0, seconds)
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(stripped)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=UTC)
    return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())


def _probe_clinicaltrials_available(
    get: Callable[..., httpx.Response] = httpx.get,
    sleep: Callable[[float], None] = time.sleep,
    uniform: Callable[[float, float], float] = random.uniform,
) -> bool:
    """Probe ClinicalTrials.gov per ADR-007 §2(c) and §2(e).

    Retries HTTP 429 with Retry-After or full-jitter exponential backoff up to
    _CT_PROBE_MAX_RETRIES times, and calls pytest.skip only when HTTP 429
    persists after exhausting retries. Every other non-200 status (e.g., 301,
    403, 404, 503) and any transport error fails loudly.
    """
    for attempt in range(_CT_PROBE_MAX_RETRIES + 1):
        response = get(
            _CT_PROBE_URL,
            params={"fields": "NCTId"},
            timeout=10.0,
        )
        if response.status_code == 200:
            return True
        if response.status_code == 429:
            if attempt < _CT_PROBE_MAX_RETRIES:
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                if retry_after is not None:
                    delay = min(retry_after, _CT_PROBE_MAX_BACKOFF)
                else:
                    cap = min(
                        _CT_PROBE_BACKOFF_BASE * (_CT_PROBE_BACKOFF_FACTOR**attempt),
                        _CT_PROBE_MAX_BACKOFF,
                    )
                    delay = uniform(0.0, cap)
                sleep(delay)
                continue
            pytest.skip(
                "ClinicalTrials.gov rate-limited (HTTP 429) after "
                f"{_CT_PROBE_MAX_RETRIES + 1} attempts"
            )
        pytest.fail(
            f"ClinicalTrials.gov probe failed with unexpected status={response.status_code}"
        )
    return False  # unreachable; satisfies type checkers


@pytest.fixture(scope="session")
def check_clinicaltrials_available() -> bool:
    """Verify ClinicalTrials.gov is reachable once per session (ADR-007 §2(e)).

    Skips only when HTTP 429 persists after retries; all other status codes
    and transport errors fail loudly so upstream regressions are not hidden.
    """
    return _probe_clinicaltrials_available()
