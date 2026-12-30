"""Unit tests for HGNCClient (no network). Spec 001, task T037.

Tests marked ``xfail(strict=True)`` record known defects that have their own open task.
Each one fails the suite once its defect is fixed, so the marker cannot outlive the bug.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from itertools import pairwise
from typing import Any

import httpx
import pytest

from biosciences_mcp.clients import hgnc as hgnc_module
from biosciences_mcp.clients.hgnc import HGNCClient
from biosciences_mcp.models.envelopes import ErrorCode, ErrorEnvelope, PaginationEnvelope
from biosciences_mcp.models.gene import Gene, SearchCandidate
from tests.contract.registry import check_cross_references
from tests.utils import FakeClock, SlowApi, connect

pytestmark = [pytest.mark.unit, pytest.mark.hgnc]

TP53 = {"hgnc_id": "HGNC:11998", "symbol": "TP53", "score": 9.0}
PURPL = {"hgnc_id": "HGNC:48995", "symbol": "PURPL", "score": 9.5}
MINIMAL_DOC = {"hgnc_id": "HGNC:1100", "symbol": "BRCA1", "name": "n", "status": "Approved"}


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    clock = FakeClock()
    clock.install(monkeypatch, hgnc_module)
    return clock


def _found(*docs: dict[str, Any], num_found: int | None = None) -> dict[str, Any]:
    """An HGNC response body holding ``docs``."""
    total = len(docs) if num_found is None else num_found
    return {
        "responseHeader": {"status": 0, "QTime": 1},
        "response": {"numFound": total, "start": 0, "docs": list(docs)},
    }


def _client(
    general: dict[str, Any] | httpx.Response | Exception,
    alias: dict[str, Any] | httpx.Response | Exception | None = None,
    seen: list[httpx.Request] | None = None,
) -> HGNCClient:
    """A client whose API gives one answer to alias searches and one to everything else."""

    def api(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        is_alias = request.url.path.startswith("/search/alias_symbol/")
        answer = (alias or _found()) if is_alias else general
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    return connect(HGNCClient(), api)


async def _search(client: HGNCClient, query: str, **kw: Any) -> PaginationEnvelope[SearchCandidate]:
    result = await client.search_genes(query, **kw)
    assert isinstance(result, PaginationEnvelope), result
    return result


def _numbered(count: int) -> list[dict[str, Any]]:
    return [
        {"hgnc_id": f"HGNC:{n}", "symbol": f"GENE{n}", "score": 1.0} for n in range(1, count + 1)
    ]


class TestSearchRanking:
    async def test_exact_symbol_is_ranked_first(self, mock_hgnc_search_response):
        result = await _search(_client(mock_hgnc_search_response), "brca1")
        assert [(c.id, c.symbol, c.score) for c in result.items] == [
            ("HGNC:1100", "BRCA1", 1.0),
            ("HGNC:25829", "ABRAXAS1", 0.95),
            ("HGNC:20691", "NBR2", 0.9),
        ]
        assert result.pagination.total_count == 3
        assert result.pagination.cursor is None

    async def test_symbol_with_lower_case_letters_is_an_exact_match(self):
        c9orf72 = {"hgnc_id": "HGNC:28337", "symbol": "C9orf72", "score": 9.0}
        result = await _search(_client(_found(PURPL, c9orf72)), "c9orf72")
        assert [(c.symbol, c.score) for c in result.items] == [("C9orf72", 1.0), ("PURPL", 0.95)]

    async def test_alias_match_is_ranked_first_and_listed_once(self):
        result = await _search(_client(_found(PURPL, TP53), alias=_found(TP53)), "p53")
        assert [(c.symbol, c.score) for c in result.items] == [("TP53", 1.0), ("PURPL", 0.95)]
        assert result.pagination.total_count == 2

    async def test_alias_match_missing_from_the_general_search_is_counted(self):
        result = await _search(_client(_found(PURPL), alias=_found(TP53)), "p53")
        assert [c.symbol for c in result.items] == ["TP53", "PURPL"]
        assert result.pagination.total_count == 2

    async def test_a_broad_search_does_not_compare_every_alias_match_with_every_gene(self):
        # "tumor protein p53" has 13,846 matches, and doing that froze the server for seconds.
        # Steps are counted because a time limit would be flaky: reads of a record, and hashes
        # and comparisons of an ID.
        steps = 0

        class CountedId(str):
            def __hash__(self) -> int:
                nonlocal steps
                steps += 1
                return super().__hash__()

            def __str__(self) -> str:
                return self  # str(id) would otherwise give a plain, uncounted copy

            def __eq__(self, other: object) -> bool:
                nonlocal steps
                steps += 1
                return super().__eq__(other)

        class CountedDoc(dict[str, Any]):
            def get(self, *args: Any) -> Any:
                nonlocal steps
                steps += 1
                return super().get(*args)

            def __getitem__(self, key: str) -> Any:
                nonlocal steps
                steps += 1
                return super().__getitem__(key)

        class Answer(httpx.Response):
            def json(self, **kwargs: Any) -> Any:
                docs = super().json(**kwargs)["response"]["docs"]
                counted = [CountedDoc(d, hgnc_id=CountedId(d["hgnc_id"])) for d in docs]
                return _found(*counted)

        docs = _numbered(1050)
        client = _client(
            Answer(200, json=_found(*docs[:1000])), alias=Answer(200, json=_found(*docs[950:]))
        )
        result = await _search(client, "gene")
        assert result.pagination.total_count == 1050
        assert 1100 <= steps <= 10 * 1100  # was over 100,000

    async def test_scores_fall_with_position_and_stop_at_the_floor(self):
        scores = [c.score for c in (await _search(_client(_found(*_numbered(25))), "gene")).items]
        assert scores[:3] == [0.95, 0.9, 0.85]
        assert scores[17:] == [0.1] * 8

    @pytest.mark.parametrize("failure", [httpx.Response(500), httpx.ConnectError("down")])
    async def test_search_survives_a_failed_alias_lookup(self, failure):
        result = await _search(_client(_found(TP53), alias=failure), "TP53")
        assert [c.symbol for c in result.items] == ["TP53"]

    async def test_no_match_is_an_empty_page_not_an_error(self):
        result = await _search(_client(_found()), "zzqqxx")
        assert result.items == []
        assert (result.pagination.total_count, result.pagination.cursor) == (0, None)

    @pytest.mark.parametrize("slim", [False, True])
    async def test_a_name_is_never_reported_as_blank(
        self, slim, mock_hgnc_search_response, mock_hgnc_fetch_response
    ):
        # Passes if the name is looked up or left out. The gene record is served in case.
        def api(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/fetch/"):
                return httpx.Response(200, json=mock_hgnc_fetch_response)
            return httpx.Response(200, json=mock_hgnc_search_response)

        result = await _search(connect(HGNCClient(), api), "BRCA1", slim=slim)
        assert result.items
        assert "" not in [getattr(c, "name", None) for c in result.items]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="T035: slim is never read")
    async def test_slim_returns_less_than_the_default(self, mock_hgnc_search_response):
        client = _client(mock_hgnc_search_response)
        full = (await _search(client, "BRCA1")).items[0].model_dump()
        slim = (await _search(client, "BRCA1", slim=True)).items[0].model_dump()
        assert slim["id"] == full["id"]
        assert len(slim) < len(full)


class TestSearchNames:
    """HGNC /search returns no names, so each one is looked up with its own /fetch request."""

    @staticmethod
    def _api(
        count: int, answers: dict[int, httpx.Response | Exception] | None = None
    ) -> tuple[HGNCClient, list[int]]:
        """A client for ``count`` genes, and the numbers of the genes it looks up.

        ``answers`` replaces the record of some of the genes.
        """
        fetched: list[int] = []

        def api(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.startswith("/search/alias_symbol/"):
                return httpx.Response(200, json=_found())
            if path.startswith("/search/"):
                return httpx.Response(200, json=_found(*_numbered(count)))
            number = int(path.removeprefix("/fetch/hgnc_id/"))
            fetched.append(number)
            answer = (answers or {}).get(number)
            if isinstance(answer, Exception):
                raise answer
            record = {"hgnc_id": f"HGNC:{number}", "name": f"gene number {number}"}
            return answer or httpx.Response(200, json=_found(record))

        return connect(HGNCClient(), api), fetched

    async def test_first_ten_of_each_page_are_named_and_the_rest_omit_it(self):
        client, fetched = self._api(24)
        cursor = None
        for start in (1, 13):
            fetched.clear()
            page = await _search(client, "gene", page_size=12, cursor=cursor)
            cursor = page.pagination.cursor
            rows = [c.model_dump() for c in page.items]
            assert [r.get("name") for r in rows[:10]] == [
                f"gene number {n}" for n in range(start, start + 10)
            ]
            assert ["name" in r for r in rows[10:]] == [False, False]
            assert fetched == list(range(start, start + 10))

    @pytest.mark.parametrize(
        "record",
        [
            _found(),
            _found({"hgnc_id": "HGNC:2"}),
            _found({"name": ""}),
            {"response": {"docs": [None]}},
            {"response": None},
            [],
            None,
            "<html>",
        ],
    )
    async def test_a_gene_without_a_name_does_not_stop_the_others(self, record):
        body = record if record == "<html>" else json.dumps(record)
        client, _ = self._api(3, {2: httpx.Response(200, text=body)})
        result = await _search(client, "gene")
        assert [c.name for c in result.items] == ["gene number 1", None, "gene number 3"]

    @pytest.mark.parametrize("failure", [429, 403, 500, httpx.ReadTimeout("slow")], ids=repr)
    async def test_a_failed_lookup_ends_the_lookups_but_not_the_search(
        self, failure, clock: FakeClock
    ):
        if isinstance(failure, int):
            failure = httpx.Response(failure, json=_found({"name": "from an error page"}))
        client, fetched = self._api(12, {2: failure})
        result = await _search(client, "gene")
        assert len(result.items) == 12
        assert result.items[1].name is None
        assert fetched.count(2) == 1
        assert len(fetched) < 10
        assert max(clock.sleeps) == 0.125  # no waiting to retry an optional name

    @staticmethod
    def _hanging_client(monkeypatch: pytest.MonkeyPatch) -> tuple[HGNCClient, asyncio.Event]:
        """A client whose lookup of gene 2 never ends, and an event set once it has begun."""
        monkeypatch.setattr(hgnc_module, "asyncio", asyncio)  # time limits need real time
        begun = asyncio.Event()

        async def api(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/fetch/hgnc_id/2":
                begun.set()
                await asyncio.sleep(60)
            if request.url.path.startswith("/fetch/"):
                return httpx.Response(200, json=_found({"name": "found"}))
            return httpx.Response(200, json=_found(*_numbered(3)))

        return connect(HGNCClient(), api), begun

    async def test_lookups_stop_after_the_time_limit(self, monkeypatch: pytest.MonkeyPatch):
        assert HGNCClient.NAMES_TIMEOUT == 5.0  # what the docs promise
        monkeypatch.setattr(HGNCClient, "NAMES_TIMEOUT", 1.5)
        client, _ = self._hanging_client(monkeypatch)
        async with asyncio.timeout(10):
            result = await _search(client, "gene")
        assert [c.name for c in result.items] == ["found", None, "found"]

    async def test_a_search_can_be_cancelled_during_the_lookups(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        client, begun = self._hanging_client(monkeypatch)
        search = asyncio.create_task(client.search_genes("gene"))
        await begun.wait()
        search.cancel()
        with pytest.raises(asyncio.CancelledError):
            await search

    async def test_lookups_keep_to_the_rate_limit(self, clock: FakeClock):
        api = SlowApi(clock, _found(*_numbered(12)))
        await _search(connect(HGNCClient(), api), "gene")
        assert len(api.started) == 12  # two searches and ten names
        assert min(api.gaps) == 0.125
        assert api.most_at_once == 3  # one at a time takes about twice as long

    async def test_a_name_is_looked_up_once(self):
        client, fetched = self._api(3)
        first = await _search(client, "gene")
        again = await _search(client, "gene")
        assert first.items == again.items
        assert again.items[2].name == "gene number 3"
        assert sorted(fetched) == [1, 2, 3]


class TestSearchRequests:
    async def test_alias_and_general_searches_are_sent(self):
        seen: list[httpx.Request] = []
        await _search(_client(_found(TP53), seen=seen), "p53")
        assert [str(r.url) for r in seen] == [
            "https://rest.genenames.org/search/alias_symbol/p53",
            "https://rest.genenames.org/search/p53",
            "https://rest.genenames.org/fetch/hgnc_id/11998",
        ]

    async def test_spaces_are_encoded(self):
        seen: list[httpx.Request] = []
        await _search(_client(_found(TP53), seen=seen), "tumor protein p53")
        assert seen[1].url.raw_path == b"/search/tumor%20protein%20p53"

    @pytest.mark.parametrize("query", ["", "a", "  a  "])
    async def test_short_query_is_refused_without_a_request(self, query):
        seen: list[httpx.Request] = []
        result = await _client(_found(TP53), seen=seen).search_genes(query)
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.AMBIGUOUS_QUERY
        assert result.error.invalid_input == query
        assert seen == []

    @pytest.mark.parametrize(
        "query,total,refused", [("TP", 101, True), ("TP", 100, False), ("TP5", 101, False)]
    )
    async def test_two_letter_query_with_over_100_hits_is_refused(self, query, total, refused):
        result = await _client(_found(TP53, num_found=total)).search_genes(query)
        assert isinstance(result, ErrorEnvelope if refused else PaginationEnvelope)
        if isinstance(result, ErrorEnvelope):
            assert result.error.code == ErrorCode.AMBIGUOUS_QUERY
            assert "101" in result.error.message

    @pytest.mark.xfail(
        strict=True, raises=AssertionError, reason="T036: a slash in the query reaches the URL path"
    )
    async def test_slash_separated_variants_are_both_searched(self):
        # Seen live on 2026-12-29: HGNC answers "TP53/P53" with a 400 and "TP53%2FP53" with a 404.
        genes = {"TP53": TP53, "P53": PURPL}

        def api(request: httpx.Request) -> httpx.Response:
            term = request.url.raw_path.decode().removeprefix("/search/")
            term = term.removeprefix("alias_symbol/")
            if term not in genes:
                return httpx.Response(404 if "%2F" in term.upper() else 400)
            return httpx.Response(200, json=_found(genes[term]))

        result = await connect(HGNCClient(), api).search_genes("TP53/P53")
        assert isinstance(result, PaginationEnvelope)
        assert {c.symbol for c in result.items} == {"TP53", "PURPL"}

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="T038: the hint does not state the minimum length",
    )
    async def test_short_query_hint_states_the_minimum_length(self):
        result = await _client(_found()).search_genes("a")
        assert isinstance(result, ErrorEnvelope)
        assert "2 characters" in result.error.recovery_hint


class TestSearchPagination:
    async def test_following_the_cursor_visits_every_gene_once(self):
        client = _client(_found(*_numbered(5)))
        pages, cursor = [], None
        for _ in range(3):
            page = await _search(client, "gene", page_size=2, cursor=cursor)
            pages.append([c.id for c in page.items])
            assert (page.pagination.total_count, page.pagination.page_size) == (5, 2)
            cursor = page.pagination.cursor
        assert pages == [["HGNC:1", "HGNC:2"], ["HGNC:3", "HGNC:4"], ["HGNC:5"]]
        assert cursor is None

    async def test_exactly_full_last_page_has_no_cursor(self):
        page = await _search(_client(_found(*_numbered(2))), "gene", page_size=2)
        assert page.pagination.cursor is None

    @pytest.mark.parametrize("asked,used", [(None, 50), (0, 1), (-5, 1), (100, 100), (500, 100)])
    async def test_page_size_default_and_limits(self, asked, used):
        kwargs = {} if asked is None else {"page_size": asked}
        page = await _search(_client(_found(*_numbered(120))), "gene", **kwargs)
        assert len(page.items) == page.pagination.page_size == used

    @pytest.mark.parametrize("cursor", ["not base64!", "bm90IGpzb24="])  # the second: "not json"
    async def test_unreadable_cursor_starts_from_the_first_page(self, cursor):
        page = await _search(_client(_found(*_numbered(3))), "gene", page_size=1, cursor=cursor)
        assert [c.id for c in page.items] == ["HGNC:1"]


class TestGetGene:
    async def test_record_is_mapped(self, mock_hgnc_fetch_response):
        seen: list[httpx.Request] = []
        gene = await _client(mock_hgnc_fetch_response, seen=seen).get_gene("HGNC:1100")
        assert [r.url.path for r in seen] == ["/fetch/hgnc_id/1100"]
        assert isinstance(gene, Gene)
        assert gene.model_dump() == {
            "id": "HGNC:1100",
            "symbol": "BRCA1",
            "name": "BRCA1 DNA repair associated",
            "status": "Approved",
            "locus_type": "gene with protein product",
            "locus_group": "protein-coding gene",
            "location": "17q21.31",
            "alias_symbols": ["RNF53", "BRCC1", "PPP1R53", "FANCS"],
            "alias_names": ["BRCA1/BRCA2-containing complex, subunit 1"],
            "prev_names": ["breast cancer 1, early onset", "breast cancer 1"],
            "cross_references": {
                "ensembl_gene": "ENSG00000012048",
                "uniprot": ["P38398"],
                "entrez": "672",
                "refseq": ["NM_007294"],
                "omim": "113705",
                "orphanet": "ORPHA:119068",
                "ucsc": "UCSC:uc002ict.4",
                "pubmed": ["PMID:1676470", "PMID:25472942"],
            },
        }

    async def test_cross_references_are_in_registry_form(self, mock_hgnc_fetch_response):
        gene = await _client(mock_hgnc_fetch_response).get_gene("HGNC:1100")
        assert isinstance(gene, Gene)
        assert check_cross_references(gene.cross_references.model_dump()) == []

    async def test_every_uniprot_accession_is_kept(self):
        # CDKN2A encodes two proteins, p16INK4a and p14ARF.
        doc = {**MINIMAL_DOC, "uniprot_ids": ["P42771", "Q8N726"], "prev_symbol": ["CDKN2", "MLM"]}
        gene = await _client(_found(doc)).get_gene("HGNC:1787")
        assert isinstance(gene, Gene)
        assert gene.cross_references.uniprot == ["P42771", "Q8N726"]
        assert gene.prev_symbols == ["CDKN2", "MLM"]

    async def test_absent_fields_are_omitted(self):
        gene = await _client(_found(MINIMAL_DOC)).get_gene("HGNC:1100")
        assert isinstance(gene, Gene)
        assert gene.model_dump() == {
            "id": "HGNC:1100",
            "symbol": "BRCA1",
            "name": "n",
            "status": "Approved",
            "cross_references": {},
        }

    @pytest.mark.parametrize(
        "raw,expected", [(["113705", "604370"], "113705"), ("113705", "113705"), ([], None)]
    )
    async def test_omim_is_a_single_id(self, raw, expected):
        gene = await _client(_found({**MINIMAL_DOC, "omim_id": raw})).get_gene("HGNC:1100")
        assert isinstance(gene, Gene)
        assert gene.cross_references.omim == expected

    @pytest.mark.parametrize(
        "raw", ["BRCA1", "1100", "hgnc:1100", "HGNC:", "HGNC:1100x", " HGNC:1100"]
    )
    async def test_raw_string_is_refused_without_a_request(self, raw):
        seen: list[httpx.Request] = []
        result = await _client(_found(MINIMAL_DOC), seen=seen).get_gene(raw)
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.UNRESOLVED_ENTITY
        assert result.error.invalid_input == raw
        assert "search_genes" in result.error.recovery_hint
        assert seen == []

    async def test_unknown_id_is_not_found(self):
        result = await _client(_found()).get_gene("HGNC:9999999")
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.ENTITY_NOT_FOUND
        assert result.error.invalid_input == "HGNC:9999999"


Call = Callable[[HGNCClient], Awaitable[Any]]
BOTH_TOOLS = pytest.mark.parametrize(
    "call",
    [lambda c: c.search_genes("BRCA1"), lambda c: c.get_gene("HGNC:1100")],
    ids=["search_genes", "get_gene"],
)


@BOTH_TOOLS
class TestUpstreamFailures:
    @pytest.mark.parametrize(
        "answer,code,text",
        [
            (httpx.Response(400, text="bad field"), ErrorCode.UPSTREAM_ERROR, "400. bad field"),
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

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="T039: a lasting 403 is reported as UPSTREAM_ERROR",
    )
    async def test_lasting_403_is_a_rate_limit(self, call: Call):
        # HGNC blocks clients that exceed its limit with a 403 (spec 001 research.md, Q3).
        result = await call(_client(httpx.Response(403)))
        assert isinstance(result, ErrorEnvelope)
        assert result.error.code == ErrorCode.RATE_LIMITED


class TestRateLimit:
    """What the client does today. AGE-698 moves this to the base client and changes it:

    ADR-007 §2(c) adds jitter to the waits and does not retry a 403.
    """

    @pytest.mark.parametrize("refusals", [0, 1], ids=["first-try", "after-a-429"])
    async def test_concurrent_requests_start_an_eighth_of_a_second_apart(
        self, clock: FakeClock, refusals: int
    ):
        api = SlowApi(clock, _found(MINIMAL_DOC), refusals)
        client = connect(HGNCClient(), api)
        genes = await asyncio.gather(*(client.get_gene(f"HGNC:{n}") for n in range(1, 5)))
        assert all(isinstance(gene, Gene) for gene in genes)
        assert len(api.started) == 4 * (1 + refusals)
        assert min(api.gaps) == 0.125

    async def test_no_more_requests_are_open_than_there_are_connections(self, clock: FakeClock):
        # Requests that queue for a connection after taking their turn leave in a burst.
        started: list[float] = []
        answer = asyncio.Event()

        async def api(request: httpx.Request) -> httpx.Response:
            started.append(clock.now)
            await answer.wait()
            return httpx.Response(200, json=_found(MINIMAL_DOC))

        client = connect(HGNCClient(), api)
        genes = asyncio.gather(*(client.get_gene(f"HGNC:{n}") for n in range(1, 16)))
        for _ in range(200):
            await asyncio.sleep(0)
        assert len(started) == client._max_connections == 10
        answer.set()
        await genes
        assert len(started) == 15
        assert min(b - a for a, b in pairwise(started)) == 0.125

    @pytest.mark.parametrize("status", [429, 403, 503])
    async def test_throttled_request_is_retried(self, clock: FakeClock, status: int):
        answers = iter([httpx.Response(status), httpx.Response(200, json=_found(MINIMAL_DOC))])
        result = await connect(HGNCClient(), lambda _: next(answers)).get_gene("HGNC:1100")
        assert isinstance(result, Gene)
        assert clock.sleeps == [1]

    async def test_retries_back_off_and_stop_after_three(self, clock: FakeClock):
        seen: list[httpx.Request] = []
        await _client(httpx.Response(429), seen=seen).get_gene("HGNC:1100")
        assert len(seen) == 4
        assert clock.sleeps == [1, 2, 4]

    async def test_retry_after_seconds_take_precedence(self, clock: FakeClock):
        answers = iter(
            [
                httpx.Response(429, headers={"Retry-After": "7"}),
                httpx.Response(200, json=_found(MINIMAL_DOC)),
            ]
        )
        await connect(HGNCClient(), lambda _: next(answers)).get_gene("HGNC:1100")
        assert clock.sleeps == [7]

    async def test_server_error_is_not_retried(self, clock: FakeClock):
        seen: list[httpx.Request] = []
        await _client(httpx.Response(500), seen=seen).get_gene("HGNC:1100")
        assert len(seen) == 1
        assert clock.sleeps == []

    @pytest.mark.xfail(
        strict=True, raises=ValueError, reason="T039: an HTTP-date in Retry-After raises ValueError"
    )
    async def test_retry_after_may_be_a_date(self, clock: FakeClock):
        when = datetime.now(UTC) + timedelta(seconds=30)
        answers = iter(
            [
                httpx.Response(429, headers={"Retry-After": format_datetime(when, usegmt=True)}),
                httpx.Response(200, json=_found(MINIMAL_DOC)),
            ]
        )
        result = await connect(HGNCClient(), lambda _: next(answers)).get_gene("HGNC:1100")
        assert isinstance(result, Gene)
        assert 20 <= clock.sleeps[0] <= 31


async def test_json_is_asked_for():
    # HGNC answers in XML unless JSON is asked for.
    async with HGNCClient() as client:
        assert (await client._get_client()).headers["Accept"] == "application/json"


async def test_leaving_the_context_closes_the_connection():
    async with _client(_found()) as client:
        http = client._client
        assert http is not None and not http.is_closed
    assert http.is_closed
