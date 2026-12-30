"""Unit tests for the STRING models (no network). Spec 006, tasks T058 to T061."""

from typing import Any

import pytest
from pydantic import ValidationError

from biosciences_mcp.models.interaction import (
    EvidenceScores,
    Interaction,
    InteractionNetwork,
    InteractionSearchCandidate,
)

pytestmark = [pytest.mark.unit, pytest.mark.string]

TP53 = "STRING:9606.ENSP00000269305"
CHANNELS = ["nscore", "fscore", "pscore", "ascore", "escore", "dscore", "tscore"]

CANDIDATE: dict[str, Any] = {"id": TP53, "preferred_name": "TP53", "taxon_id": 9606, "score": 1.0}
INTERACTION: dict[str, Any] = {
    "string_id_a": "9606.ENSP00000212015",
    "string_id_b": "9606.ENSP00000269305",
    "preferred_name_a": "SIRT1",
    "preferred_name_b": "TP53",
    "taxon_id": 9606,
    "score": 0.999,
    "evidence": {},
}
NETWORK: dict[str, Any] = {
    "id": TP53,
    "preferred_name": "TP53",
    "taxon_id": 9606,
    "interaction_count": 1,
    "interactions": [INTERACTION],
}
MALFORMED_IDS = ["TP53", "9606.ENSP00000269305", "STRING:TP53", "STRING:9606.ENSG00000141510", ""]


@pytest.mark.parametrize(
    "model,data", [(InteractionSearchCandidate, CANDIDATE), (InteractionNetwork, NETWORK)]
)
@pytest.mark.parametrize("bad_id", MALFORMED_IDS)
def test_id_must_be_a_string_curie(model, data, bad_id):
    model(**data)
    with pytest.raises(ValidationError, match="Invalid STRING CURIE format"):
        model(**{**data, "id": bad_id})


@pytest.mark.parametrize(
    "model,data", [(InteractionSearchCandidate, CANDIDATE), (Interaction, INTERACTION)]
)
@pytest.mark.parametrize(
    "score,valid", [(0, True), (1, True), (-0.01, False), (1.01, False), (999, False)]
)
def test_score_is_between_zero_and_one(model, data, score, valid):
    if valid:
        assert model(**{**data, "score": score}).score == score
    else:
        with pytest.raises(ValidationError, match="score"):
            model(**{**data, "score": score})


@pytest.mark.parametrize("channel", CHANNELS)
def test_evidence_channel_defaults_to_zero_and_is_bounded(channel):
    assert EvidenceScores().model_dump()[channel] == 0.0
    assert EvidenceScores(**{channel: 1}).model_dump()[channel] == 1.0
    for score in (-0.01, 1.01):
        with pytest.raises(ValidationError, match=channel):
            EvidenceScores(**{channel: score})


@pytest.mark.parametrize("model,data", [(Interaction, INTERACTION), (InteractionNetwork, NETWORK)])
def test_required_fields(model, data):
    for field in data:
        with pytest.raises(ValidationError, match=field):
            model(**{key: value for key, value in data.items() if key != field})


def test_interaction_count_cannot_be_negative():
    with pytest.raises(ValidationError, match="interaction_count"):
        InteractionNetwork(**{**NETWORK, "interaction_count": -1})


def test_absent_optional_fields_are_omitted():
    assert "annotation" not in InteractionSearchCandidate(**CANDIDATE).model_dump()
    assert set(InteractionNetwork(**NETWORK).model_dump()) == set(NETWORK)
