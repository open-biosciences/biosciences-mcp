"""Parsing tests for the ClinicalTrials.gov client against recorded API responses.

Expected values come from specs/013-clinicaltrials-mcp-server/data-model.md
("Field Mappings") applied to the recorded JSON in tests/fixtures/clinicaltrials.
"""

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastmcp import Client

from biosciences_mcp.clients import ClinicalTrialsClient
from biosciences_mcp.models import PaginationEnvelope
from biosciences_mcp.models.trial import Trial
from biosciences_mcp.servers import clinicaltrials as server

pytestmark = [pytest.mark.unit, pytest.mark.clinicaltrials]

FIXTURES = Path(__file__).parent.parent / "fixtures" / "clinicaltrials"


def _recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text())


def _reply(payload: dict[str, Any]) -> AsyncMock:
    response = MagicMock(spec=httpx.Response)
    response.status_code = 200
    response.json.return_value = payload
    return AsyncMock(return_value=response)


async def _get_trial(payload: dict[str, Any], nct_id: str) -> Trial:
    client = ClinicalTrialsClient()
    with patch.object(client, "_rate_limited_request", _reply(payload)):
        trial = await client.get_trial(nct_id)
    assert isinstance(trial, Trial), trial
    return trial


@pytest.fixture
async def single_phase_trial() -> Trial:
    return await _get_trial(_recorded("study_NCT00461032.json"), "NCT:00461032")


@pytest.fixture
async def multi_phase_trial() -> Trial:
    return await _get_trial(_recorded("study_NCT03290248.json"), "NCT:03290248")


async def test_get_trial_reads_brief_summary(single_phase_trial: Trial) -> None:
    assert single_phase_trial.brief_summary.startswith(
        "This study, in children with chronic asthma"
    )


async def test_get_trial_reads_phase(single_phase_trial: Trial) -> None:
    assert single_phase_trial.phase == "PHASE3"


async def test_get_trial_uses_first_phase_of_a_multi_phase_trial(multi_phase_trial: Trial) -> None:
    assert multi_phase_trial.phase == "PHASE1"


async def test_get_trial_reads_enrollment(single_phase_trial: Trial) -> None:
    assert single_phase_trial.enrollment == 1162


async def test_get_trial_reads_detailed_description(multi_phase_trial: Trial) -> None:
    assert multi_phase_trial.detailed_description
    assert len(multi_phase_trial.detailed_description) == 1662


async def test_get_trial_reports_healthy_volunteers_accepted(multi_phase_trial: Trial) -> None:
    assert multi_phase_trial.eligibility_criteria is not None
    assert multi_phase_trial.eligibility_criteria.accepts_healthy_volunteers is True


async def test_get_trial_reports_healthy_volunteers_not_accepted(single_phase_trial: Trial) -> None:
    assert single_phase_trial.eligibility_criteria is not None
    assert single_phase_trial.eligibility_criteria.accepts_healthy_volunteers is False


async def test_get_trial_uses_last_update_posted_date() -> None:
    payload = _recorded("study_NCT00461032.json")
    status = payload["protocolSection"]["statusModule"]
    status["lastUpdateSubmitDate"] = "2020-01-01"
    status["lastUpdatePostDateStruct"] = {"date": "2020-01-15", "type": "ACTUAL"}
    trial = await _get_trial(payload, "NCT:00461032")
    assert trial.last_update_date == "2020-01-15"


async def test_get_trial_without_optional_modules_omits_their_fields() -> None:
    payload = _recorded("study_NCT00461032.json")
    del payload["protocolSection"]["descriptionModule"]
    del payload["protocolSection"]["designModule"]["phases"]
    del payload["protocolSection"]["designModule"]["enrollmentInfo"]
    trial = await _get_trial(payload, "NCT:00461032")
    assert trial.brief_summary == ""
    assert (trial.detailed_description, trial.phase, trial.enrollment) == (None, None, None)


async def test_search_trials_reads_summary_and_phase() -> None:
    client = ClinicalTrialsClient()
    payload = _recorded("search_asthma_phase3.json")
    with patch.object(client, "_rate_limited_request", _reply(payload)):
        result = await client.search_trials(query="asthma", phase="PHASE3", page_size=2)
    assert isinstance(result, PaginationEnvelope)
    first = result.items[0]
    assert first.id == "NCT:01621321"
    assert first.brief_summary.startswith("This is a research project to evaluate")
    assert first.phase == "PHASE2"  # recorded phases: ["PHASE2", "PHASE3"]


async def test_get_trial_fields_reach_the_mcp_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression for #22: the tool succeeded while these values were missing."""
    client = ClinicalTrialsClient()
    monkeypatch.setattr(server, "_client", client)
    monkeypatch.setattr(
        client, "_rate_limited_request", _reply(_recorded("study_NCT03290248.json"))
    )
    async with Client(server.mcp) as mcp_client:
        result = await mcp_client.call_tool("get_trial", {"nct_id": "NCT:03290248"})
    wire = json.loads(result.content[0].text)  # type: ignore[union-attr]
    assert wire["phase"] == "PHASE1"
    assert wire["enrollment"] == 71
    assert wire["brief_summary"]
    assert wire["detailed_description"]
    assert wire["eligibility_criteria"]["accepts_healthy_volunteers"] is True
