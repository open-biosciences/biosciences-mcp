"""Unit tests for STRINGClient (no network). Spec 006, tasks T062, T063 and T078.

Tests marked ``xfail(strict=True)`` record known defects. Each one fails the suite once
its defect is fixed, so the marker cannot outlive the bug.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from biosciences_mcp.clients import string as string_module
from biosciences_mcp.clients.string import STRINGClient
from biosciences_mcp.models.envelopes import ErrorCode, ErrorEnvelope, PaginationEnvelope
from biosciences_mcp.models.interaction import InteractionNetwork, InteractionSearchCandidate
from tests.fixtures.tier1_string_data import STRING_SEARCH_TP53
from tests.utils import FakeClock, SlowApi, connect

pytestmark = [pytest.mark.unit, pytest.mark.string]

TP53 = "STRING:9606.ENSP00000269305"
MOUSE_TP53 = "STRING:10090.ENSMUSP00000104298"


def _edge(a: str, b: str, score: float, **channels: float) -> dict[str, Any]:
    """One interaction as STRING sends it. STRING sends the taxon as text and the scores as 0-1."""
    proteins = {
        "SIRT1": "9606.ENSP00000212015",
        "MAPK1": "9606.ENSP00000215832",
        "AURKA": "9606.ENSP00000216911",
        "TP53": "9606.ENSP00000269305",
    }
    zero = dict.fromkeys(["nscore", "fscore", "pscore", "ascore", "escore", "dscore", "tscore"], 0)
    return {
        "stringId_A": proteins[a],
        "stringId_B": proteins[b],
        "preferredName_A": a,
        "preferredName_B": b,
        "ncbiTaxonId": "9606",
        "score": score,
        **zero,
        **channels,
    }


# Rows of the live /network answer for TP53 on 2026-12-29, in its order: sorted by protein,
# not by score, and including links between two partners.
NETWORK = [
    _edge("SIRT1", "MAPK1", 0.409, ascore=0.066, tscore=0.394),
    _edge("SIRT1", "TP53", 0.999, escore=0.999, dscore=0.9, tscore=0.886),
    _edge("MAPK1", "TP53", 0.999, ascore=0.052, escore=0.999, dscore=0.9, tscore=0.68),
    _edge("AURKA", "TP53", 0.999, ascore=0.075, escore=0.999, dscore=0.75, tscore=0.679),
]


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    clock = FakeClock()
    clock.install(monkeypatch, string_module)
    return clock


def _client(
    answer: list[dict[str, Any]] | httpx.Response | Exception,
    seen: list[httpx.Request] | None = None,
    **kwargs: Any,
) -> STRINGClient:
    """A client whose API always gives the same answer."""

    def api(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    return connect(STRINGClient(**kwargs), api)


async def _search(
    client: STRINGClient, query: str, **kwargs: Any
) -> PaginationEnvelope[InteractionSearchCandidate]:
    result = await client.search_proteins(query, **kwargs)
    assert isinstance(result, PaginationEnvelope), result
    return result


async def _network(client: STRINGClient, **kwargs: Any) -> InteractionNetwork:
    result = await client.get_interactions(TP53, **kwargs)
    assert isinstance(result, InteractionNetwork), result
    return result


def _proteins(count: int, query: str = "kinase") -> list[dict[str, Any]]:
    return [
        {
            "queryItem": query,
            "stringId": f"9606.ENSP{n:011d}",
            "ncbiTaxonId": 9606,
            "preferredName": f"P{n}",
            "annotation": f"protein {n}",
        }
        for n in range(1, count + 1)
    ]


class TestSearch:
    async def test_match_is_returned_as_a_curie(self):
        result = await _search(_client(STRING_SEARCH_TP53["response"]), "TP53")
        assert [c.model_dump() for c in result.items] == [
            {
                "id": TP53,
                "preferred_name": "TP53",
                "annotation": "Cellular tumor antigen p53",
                "taxon_id": 9606,
                "score": 1.0,
            }
        ]
        assert (result.pagination.total_count, result.pagination.cursor) == (1, None)

    @pytest.mark.parametrize("species,sent", [(None, "9606"), (10090, "10090")])
    async def test_request_names_the_query_and_species(self, species, sent):
        seen: list[httpx.Request] = []
        await _search(_client([], seen), "tumor protein p53", species=species)
        assert seen[0].url.path == "/api/json/resolve"
        assert dict(seen[0].url.params) == {
            "identifiers": "tumor protein p53",
            "species": sent,
            "format": "json",
        }

    async def test_client_species_is_the_default(self):
        seen: list[httpx.Request] = []
        await _search(_client([], seen, species=10116), "Tp53")
        assert seen[0].url.params["species"] == "10116"

    async def test_echoed_query_or_name_match_outranks_other_hits(self):
        rows = [{**row, "queryItem": item} for row, item in zip(_proteins(3), "xyz", strict=True)]
        rows[1]["queryItem"] = "KINASE"
        rows[2]["preferredName"] = "Kinase"
        result = await _search(_client(rows), "kinase")
        assert [c.score for c in result.items] == [0.8, 0.95, 0.9]

    async def test_scores_fall_with_position_and_stop_at_the_floor(self):
        scores = [
            c.score for c in (await _search(_client(_proteins(22)), "kinase", limit=50)).items
        ]
        assert scores[:3] == [1.0, 0.95, 0.9]
        assert scores[18:] == [0.1] * 4

    async def test_row_without_an_id_is_skipped(self):
        result = await _search(_client([{"preferredName": "?"}, *_proteins(1)]), "kinase")
        assert [c.preferred_name for c in result.items] == ["P1"]
        assert result.pagination.total_count == 1

    async def test_no_match_is_an_empty_page_not_an_error(self):
        result = await _search(_client([]), "zzqqxx")
        assert result.items == []
        assert (result.pagination.total_count, result.pagination.cursor) == (0, None)

    @pytest.mark.parametrize("query", ["", "a", "  a  "])
    async def test_short_query_is_refused_without_a_request(self, query):
        seen: list[httpx.Request] = []
        result = await _client(_proteins(1), seen).search_proteins(query)
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.AMBIGUOUS_QUERY
        assert result.error.invalid_input == query
        assert seen == []

    @pytest.mark.parametrize(
        "query,hits,refused", [("P5", 101, True), ("P5", 100, False), ("P53", 101, False)]
    )
    async def test_two_letter_query_with_over_100_hits_is_refused(self, query, hits, refused):
        result = await _client(_proteins(hits)).search_proteins(query)
        assert isinstance(result, ErrorEnvelope if refused else PaginationEnvelope)
        if isinstance(result, ErrorEnvelope):
            assert result.error.code == ErrorCode.AMBIGUOUS_QUERY
            assert "101" in result.error.message

    @pytest.mark.xfail(
        strict=True, raises=ValidationError, reason="T072: only human ENSP ids are accepted"
    )
    async def test_protein_of_another_species_is_returned(self):
        row = {
            "queryItem": "Trp53",
            "stringId": "10090.ENSMUSP00000104298",
            "ncbiTaxonId": 10090,
            "preferredName": "Trp53",
        }
        result = await _search(_client([row]), "Trp53", species=10090)
        assert [(c.id, c.taxon_id) for c in result.items] == [(MOUSE_TP53, 10090)]


class TestSearchPagination:
    async def test_following_the_cursor_visits_every_protein_once(self):
        client = _client(_proteins(5))
        pages, cursor = [], None
        for _ in range(3):
            page = await _search(client, "kinase", limit=2, cursor=cursor)
            pages.append([c.preferred_name for c in page.items])
            assert (page.pagination.total_count, page.pagination.page_size) == (5, 2)
            cursor = page.pagination.cursor
        assert pages == [["P1", "P2"], ["P3", "P4"], ["P5"]]
        assert cursor is None

    async def test_exactly_full_last_page_has_no_cursor(self):
        page = await _search(_client(_proteins(2)), "kinase", limit=2)
        assert page.pagination.cursor is None

    @pytest.mark.parametrize("asked,used", [(None, 10), (0, 1), (-5, 1), (100, 100), (500, 100)])
    async def test_limit_default_and_bounds(self, asked, used):
        kwargs = {} if asked is None else {"limit": asked}
        page = await _search(_client(_proteins(120)), "kinase", **kwargs)
        assert len(page.items) == page.pagination.page_size == used

    @pytest.mark.parametrize("cursor", ["not base64!", "bm90IGpzb24="])  # the second: "not json"
    async def test_unreadable_cursor_starts_from_the_first_page(self, cursor):
        page = await _search(_client(_proteins(3)), "kinase", limit=1, cursor=cursor)
        assert [c.preferred_name for c in page.items] == ["P1"]


class TestGetInteractions:
    async def test_request_names_the_protein_and_threshold(self):
        seen: list[httpx.Request] = []
        await _network(_client(NETWORK, seen), required_score=700, limit=5)
        assert seen[0].url.path == "/api/json/interaction_partners"
        assert dict(seen[0].url.params) == {
            "identifiers": "9606.ENSP00000269305",
            "species": "9606",
            "required_score": "700",
            "limit": "5",
            "format": "json",
        }

    async def test_defaults_are_medium_confidence_and_ten_rows(self):
        seen: list[httpx.Request] = []
        await _network(_client(NETWORK, seen))
        assert seen[0].url.params["required_score"] == "400"
        assert seen[0].url.params["limit"] == "10"

    async def test_network_describes_the_protein_that_was_asked_for(self):
        # TP53 is on side B here, and the first row does not mention it.
        network = await _network(_client(NETWORK), limit=7)
        assert (network.id, network.preferred_name, network.taxon_id) == (TP53, "TP53", 9606)
        assert network.network_image_url == (
            "https://string-db.org/api/highres_image/network"
            "?identifiers=9606.ENSP00000269305&species=9606&add_nodes=7"
        )

    async def test_name_is_found_when_the_protein_is_on_side_a(self):
        network = await _network(
            _client([_edge("SIRT1", "MAPK1", 0.4), _edge("TP53", "AURKA", 0.9)])
        )
        assert network.preferred_name == "TP53"

    async def test_each_evidence_channel_keeps_its_own_score(self):
        channels = {
            "nscore": 0.1,
            "fscore": 0.2,
            "pscore": 0.3,
            "ascore": 0.4,
            "escore": 0.5,
            "dscore": 0.6,
            "tscore": 0.7,
        }
        network = await _network(_client([_edge("SIRT1", "TP53", 0.98, **channels)]))
        assert [i.model_dump() for i in network.interactions] == [
            {
                "string_id_a": "9606.ENSP00000212015",
                "string_id_b": "9606.ENSP00000269305",
                "preferred_name_a": "SIRT1",
                "preferred_name_b": "TP53",
                "taxon_id": 9606,
                "score": 0.98,
                "evidence": channels,
            }
        ]

    async def test_answer_is_cut_to_the_limit(self):
        network = await _network(_client(NETWORK), limit=3)
        assert network.interaction_count == len(network.interactions) == 3

    @pytest.mark.parametrize(
        "asked,used", [(-1, 1), (0, 1), (1, 1), (10_000, 10_000), (10_001, 10_000)]
    )
    async def test_limit_is_kept_within_bounds(self, asked, used):
        seen: list[httpx.Request] = []
        network = await _network(_client(NETWORK, seen), limit=asked)
        assert seen[0].url.params["limit"] == str(used)
        assert network.interaction_count == min(used, len(NETWORK))

    async def test_nothing_above_the_threshold_is_not_found(self):
        # STRING answers [] for a known protein with no link above the threshold.
        result = await _client([]).get_interactions(TP53, required_score=1000)
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
        assert result.error.invalid_input == TP53
        assert "required_score" in result.error.recovery_hint

    @pytest.mark.parametrize(
        "raw",
        [
            "TP53",
            "9606.ENSP00000269305",
            "STRING:TP53",
            "STRING:ENSP00000269305",
            "string:9606.ENSP00000269305",
            "STRING:9606.ENSG00000141510",
            "STRING:9606.ENSP00000269305 ",
        ],
    )
    async def test_raw_string_is_refused_without_a_request(self, raw):
        seen: list[httpx.Request] = []
        result = await _client(NETWORK, seen).get_interactions(raw)
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
        assert result.error.invalid_input == raw
        assert "search_proteins" in result.error.recovery_hint
        assert seen == []

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="STRING answers 404 for an unknown protein; the client reports UPSTREAM_ERROR",
    )
    async def test_unknown_protein_is_not_found(self):
        # Status and body seen live on 2026-12-29 (body shortened). Spec 006, US2/AC5.
        body = [{"Error": "not found", "ErrorMessage": "STRING did not find a protein called ..."}]
        result = await _client(httpx.Response(404, json=body)).get_interactions(
            "STRING:9606.ENSP00000000000"
        )
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.ENTITY_NOT_FOUND

    async def test_limit_keeps_the_strongest_interactions(self):
        rows = [
            _edge("SIRT1", "TP53", 0.5),
            _edge("MAPK1", "TP53", 0.7),
            _edge("AURKA", "TP53", 0.9),
        ]
        network = await _network(_client(rows), limit=2)
        assert [i.score for i in network.interactions] == [0.9, 0.7]

    async def test_tied_interactions_stay_in_the_order_string_sent(self):
        rows = [
            _edge("TP53", "SIRT1", 0.9),
            _edge("TP53", "MAPK1", 0.999, escore=0.5),
            _edge("TP53", "AURKA", 0.999, escore=0.999),
        ]
        network = await _network(_client(rows), limit=2)
        assert [i.preferred_name_b for i in network.interactions] == ["MAPK1", "AURKA"]

    async def test_every_interaction_involves_the_protein_that_was_asked_for(self):
        def api(request: httpx.Request) -> httpx.Response:
            # /interaction_partners sends the protein asked for on side A, and leaves out the
            # links between partners (#31).
            partners = [_edge("TP53", name, 0.999) for name in ("SIRT1", "MAPK1", "AURKA")]
            partners_only = request.url.path.endswith("/interaction_partners")
            return httpx.Response(200, json=partners if partners_only else NETWORK)

        network = await _network(connect(STRINGClient(), api))
        assert network.interactions
        for i in network.interactions:
            assert "TP53" in (i.preferred_name_a, i.preferred_name_b)

    @pytest.mark.xfail(
        strict=True, raises=AssertionError, reason="T074: required_score=0 is replaced by 400"
    )
    async def test_threshold_of_zero_is_sent(self):
        seen: list[httpx.Request] = []
        await _network(_client(NETWORK, seen), required_score=0)
        assert seen[0].url.params["required_score"] == "0"

    @pytest.mark.xfail(
        strict=True, raises=AssertionError, reason="T072: only human ENSP ids are accepted"
    )
    async def test_species_is_taken_from_the_curie(self):
        seen: list[httpx.Request] = []
        await _client([], seen).get_interactions(MOUSE_TP53)
        assert [r.url.params["species"] for r in seen] == ["10090"]


Call = Callable[[STRINGClient], Awaitable[Any]]
BOTH_TOOLS = pytest.mark.parametrize(
    "call",
    [lambda c: c.search_proteins("TP53"), lambda c: c.get_interactions(TP53)],
    ids=["search_proteins", "get_interactions"],
)


@BOTH_TOOLS
class TestUpstreamFailures:
    @pytest.mark.parametrize(
        "answer,code,text",
        [
            (httpx.Response(400, text="bad input"), ErrorCode.UPSTREAM_ERROR, "400. bad input"),
            (httpx.Response(500), ErrorCode.UPSTREAM_ERROR, "500"),
            (httpx.Response(503), ErrorCode.UPSTREAM_ERROR, "503"),
            (httpx.Response(429), ErrorCode.RATE_LIMITED, "rate limit"),
            (httpx.ReadTimeout("slow"), ErrorCode.UPSTREAM_ERROR, "504. Request timeout"),
            (httpx.ConnectError("no route"), ErrorCode.UPSTREAM_ERROR, "502. no route"),
        ],
        ids=["400", "500", "503", "429", "timeout", "no-connection"],
    )
    async def test_failure_becomes_an_error_envelope(self, call: Call, answer, code, text):
        result = await call(_client(answer))
        assert isinstance(result, ErrorEnvelope)
        assert result.success is False
        assert result.error.code == code
        assert text in result.error.message

    @pytest.mark.parametrize(
        "answer", [httpx.Response(429), httpx.Response(500), httpx.ReadTimeout("slow")]
    )
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="T071: STRING errors name HGNC")
    async def test_error_names_the_right_source(self, call: Call, answer):
        result = await call(_client(answer))
        assert isinstance(result, ErrorEnvelope)
        assert "STRING" in result.error.message
        assert "HGNC" not in result.error.message + result.error.recovery_hint


class TestRateLimit:
    """What the client does today. AGE-698 moves this to the base client and changes it:

    ADR-007 §2(c) adds jitter to the waits.
    """

    @pytest.mark.parametrize("refusals", [0, 1], ids=["first-try", "after-a-429"])
    async def test_concurrent_requests_take_turns(self, clock: FakeClock, refusals: int):
        api = SlowApi(clock, [], refusals)
        client = connect(STRINGClient(), api)
        pages = await asyncio.gather(*(client.search_proteins(q) for q in ["TP53", "MDM2", "ATM"]))
        assert all(isinstance(page, PaginationEnvelope) for page in pages)
        assert len(api.started) == 3 * (1 + refusals)
        assert api.most_at_once == 1
        assert min(api.gaps) == 1.0

    @pytest.mark.parametrize("status", [429, 503])
    async def test_throttled_request_is_retried(self, clock: FakeClock, status: int):
        answers = iter([httpx.Response(status), httpx.Response(200, json=NETWORK)])
        seen: list[httpx.Request] = []

        def api(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return next(answers)

        await _network(connect(STRINGClient(), api), required_score=700)
        assert clock.sleeps == [1]
        assert seen[0].url == seen[1].url

    async def test_retries_back_off_and_stop_after_three(self, clock: FakeClock):
        seen: list[httpx.Request] = []
        await _client(httpx.Response(429), seen).get_interactions(TP53)
        assert len(seen) == 4
        assert clock.sleeps == [1, 2, 4]

    async def test_retry_after_seconds_take_precedence(self, clock: FakeClock):
        answers = iter(
            [
                httpx.Response(429, headers={"Retry-After": "7"}),
                httpx.Response(200, json=NETWORK),
            ]
        )
        await _network(connect(STRINGClient(), lambda _: next(answers)))
        assert clock.sleeps == [7]

    async def test_server_error_is_not_retried(self, clock: FakeClock):
        seen: list[httpx.Request] = []
        await _client(httpx.Response(500), seen).get_interactions(TP53)
        assert len(seen) == 1
        assert clock.sleeps == []

    @pytest.mark.xfail(
        strict=True,
        raises=ValueError,
        reason="ADR-007 §2(c): an HTTP-date in Retry-After raises ValueError",
    )
    async def test_retry_after_may_be_a_date(self, clock: FakeClock):
        when = datetime.now(UTC) + timedelta(seconds=30)
        answers = iter(
            [
                httpx.Response(429, headers={"Retry-After": format_datetime(when, usegmt=True)}),
                httpx.Response(200, json=NETWORK),
            ]
        )
        await _network(connect(STRINGClient(), lambda _: next(answers)))
        assert 20 <= clock.sleeps[0] <= 31


class TestNetworkImageUrl:
    def test_defaults(self):
        assert STRINGClient().get_network_image_url("TP53") == (
            "https://string-db.org/api/highres_image/network"
            "?identifiers=TP53&species=9606&add_nodes=10&network_flavor=confidence"
        )

    def test_several_proteins_and_options(self):
        url = STRINGClient().get_network_image_url(
            ["Trp53", "Mdm2"], species=10090, add_nodes=0, network_flavor="evidence"
        )
        params = httpx.URL(url).params
        assert params["identifiers"].splitlines() == ["Trp53", "Mdm2"]
        assert (params["species"], params["add_nodes"]) == ("10090", "0")
        assert params["network_flavor"] == "evidence"


async def test_leaving_the_context_closes_the_connection():
    async with _client([]) as client:
        http = client._client
        assert http is not None and not http.is_closed
    assert http.is_closed
