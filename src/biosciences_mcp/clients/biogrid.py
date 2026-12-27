"""BioGRID API client for genetic and protein interactions.

This client provides access to BioGRID's interaction database with rate limiting
and error handling following ADR-001 async-first architecture.
"""

import asyncio
import os
import time
from collections import Counter
from typing import Any

import httpx
from pydantic import ValidationError

from biosciences_mcp.clients.base import LifeSciencesClient
from biosciences_mcp.models.biogrid import (
    GENE_SYMBOL_PATTERN,
    BioGridCrossReferences,
    BioGridSearchCandidate,
    Gene,
    GeneticInteraction,
    InteractionResult,
)
from biosciences_mcp.models.envelopes import (
    ErrorCode,
    ErrorDetail,
    ErrorEnvelope,
    Pagination,
    PaginationEnvelope,
)

# BioGRID uses NCBI Gene symbols, which can differ from HGNC's: MT-CO1 is COX1.
NCBI_SYMBOL_HINT = (
    "BioGRID uses NCBI Gene symbols, so MT-CO1 is COX1. Find this gene's symbol with "
    "entrez search_genes, then call again with it."
)


def _safe_int(value: str | int | None) -> int | None:
    """Safely convert value to int, treating '-' and empty strings as None."""
    if value is None or value == "" or value == "-":
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


class BioGridClient(LifeSciencesClient):
    """Async client for BioGRID API with rate limiting and error handling.

    Rate limited to 2 requests/second per BioGRID best practices.
    Uses exponential backoff on 429/503 errors with Retry-After header support.
    """

    BASE_URL = "https://webservice.thebiogrid.org"
    RATE_LIMIT = 0.5  # 2 req/sec = 0.5 seconds between requests
    MAX_RETRIES = 3  # Maximum retry attempts on rate limiting/server errors

    def __init__(self, api_key: str | None = None):
        """Initialize BioGRID client with API key.

        Args:
            api_key: BioGRID API key. If None, reads from BIOGRID_API_KEY env var.

        Raises:
            ValueError: If API key is not provided or found in environment.
        """
        super().__init__(base_url="https://webservice.thebiogrid.org")
        self.api_key = api_key or os.getenv("BIOGRID_API_KEY")
        if not self.api_key:
            raise ValueError(
                "BIOGRID_API_KEY is required. Get a free key at https://webservice.thebiogrid.org/"
            )

        self._rate_limit_lock = asyncio.Lock()
        self._last_request_time = 0.0

    async def _rate_limited_get(self, url: str, params: dict) -> httpx.Response:
        """Make rate-limited GET request with exponential backoff.

        Implements proper rate limiting with the request inside the lock
        to prevent race conditions. Uses exponential backoff for 429/503 errors.

        Args:
            url: API endpoint URL
            params: Query parameters

        Returns:
            HTTP response from the API.
        """
        # Add API key to params
        params_with_key = {**params, "accesskey": self.api_key}

        # Initial request with rate limiting
        async with self._rate_limit_lock:
            elapsed = time.monotonic() - self._last_request_time
            if elapsed < self.RATE_LIMIT:
                await asyncio.sleep(self.RATE_LIMIT - elapsed)

            client = await self._get_client()
            response = await client.get(url, params=params_with_key)
            self._last_request_time = time.monotonic()

        # Exponential backoff on rate limit/server errors
        for attempt in range(self.MAX_RETRIES):
            if response.status_code not in (429, 503):
                break

            # Calculate backoff time - use Retry-After header if present (T056)
            retry_after = response.headers.get("Retry-After")
            wait_time = int(retry_after) if retry_after else (2**attempt)

            # Sleep OUTSIDE lock to allow other requests to proceed
            await asyncio.sleep(wait_time)

            # Retry with lock - re-check time boundary to prevent thundering herd
            async with self._rate_limit_lock:
                elapsed = time.monotonic() - self._last_request_time
                if elapsed < self.RATE_LIMIT:
                    await asyncio.sleep(self.RATE_LIMIT - elapsed)

                client = await self._get_client()
                response = await client.get(url, params=params_with_key)
                self._last_request_time = time.monotonic()

        return response

    @staticmethod
    def _http_error(status: int, invalid_input: str) -> ErrorEnvelope:
        """Describe an HTTP failure that is left after retries."""
        code, message, hint = {
            401: (
                ErrorCode.UPSTREAM_ERROR,
                "BioGRID API authentication failed",
                "Check BIOGRID_API_KEY is valid. Get free key at https://webservice.thebiogrid.org/",
            ),
            429: (
                ErrorCode.RATE_LIMITED,
                "BioGRID API rate limit exceeded after retries",
                "Wait 1 second before retrying. Rate limit: 2 req/sec",
            ),
            503: (
                ErrorCode.UPSTREAM_ERROR,
                "BioGRID API temporarily unavailable after retries",
                "Service is overloaded. Wait and retry in 30 seconds",
            ),
        }.get(
            status,
            (
                ErrorCode.UPSTREAM_ERROR,
                f"BioGRID API error: {status}",
                "Check BioGRID API status or try again later",
            ),
        )
        return ErrorEnvelope(
            error=ErrorDetail(
                code=code, message=message, recovery_hint=hint, invalid_input=invalid_input
            )
        )

    async def _query(
        self,
        symbol: str,
        organism: int,
        *,
        official_only: bool,
        exclude_other_species: bool,
        count: bool = False,
    ) -> httpx.Response:
        """Ask BioGRID for the interactions of a name, or how many there are.

        By default BioGRID also matches synonyms, so the rows can belong to several genes.
        """
        params = {
            "geneList": symbol,
            "taxId": organism,
            "interSpeciesExcluded": "true" if exclude_other_species else "false",
            "format": "count" if count else "json",
        }
        if official_only:
            params["searchNames"] = "true"
        response = await self._rate_limited_get(f"{self.BASE_URL}/interactions/", params)
        response.raise_for_status()
        return response

    @staticmethod
    def _find_genes(
        symbol: str, organism: int, rows: list[dict[str, Any]]
    ) -> list[tuple[Gene, int]]:
        """Find the genes a name refers to, with their number of rows, largest first.

        An official symbol wins over a synonym. Nothing is found if no row lists the name:
        a gene that is in every row is not proof, as it can be a partner of the real one.
        """
        official: Counter[Gene] = Counter()
        synonym: Counter[Gene] = Counter()
        taxa: set[int] = set()
        for row in rows:
            listed: dict[Gene, bool] = {}
            for side in "AB":
                taxon = _safe_int(row.get(f"ORGANISM_{side}"))
                if taxon is None:
                    continue
                taxa.add(taxon)
                other = [*(row.get(f"SYNONYMS_{side}") or "").split("|")]
                other.append(row.get(f"SYSTEMATIC_NAME_{side}") or "")
                gene = Gene((row.get(f"OFFICIAL_SYMBOL_{side}") or "").upper(), taxon)
                listed[gene] = symbol in {name.upper() for name in other}
            official.update(g for g in listed if g.symbol == symbol)
            synonym.update(g for g, is_listed in listed.items() if is_listed)

        # Another species can have a gene of this name, so look in the requested one first.
        # It can be absent: BioGRID reports yeast (4932) under its strain (559292).
        if organism in taxa:
            for matches in (official, synonym):
                for gene in [g for g in matches if g.organism_id != organism]:
                    del matches[gene]
        found = official or synonym
        if not found:
            return []
        home = found.most_common(1)[0][0].organism_id
        return sorted(
            ((g, n) for g, n in found.items() if g.organism_id == home),
            key=lambda item: (-item[1], item[0].symbol),
        )

    async def search_genes(
        self, query: str, organism: int = 9606, *, slim: bool = False
    ) -> PaginationEnvelope[BioGridSearchCandidate] | ErrorEnvelope:
        """Search for a gene in BioGRID using lightweight count query (Fuzzy Phase 1).

        Queries the BioGRID /interactions endpoint with format=count to confirm
        the gene exists in the database without fetching full interaction data.

        Args:
            query: Gene symbol to search (e.g., "TP53", "brca1")
            organism: NCBI Taxonomy ID (default: 9606 for Homo sapiens)
            slim: Token budgeting (Constitution Principle IV). No effect on
                search_genes since candidates are already minimal (~30 tokens).

        Returns:
            PaginationEnvelope with confirmed gene or ErrorEnvelope on error
        """
        # Fail-fast: query too short
        if len(query) < 2:
            return ErrorEnvelope(
                error=ErrorDetail(
                    code=ErrorCode.AMBIGUOUS_QUERY,
                    message="Query must be at least 2 characters",
                    recovery_hint="Provide at least 2 characters for gene symbol search",
                    invalid_input=query,
                )
            )

        # Normalize to uppercase
        symbol = query.upper()

        # Fail-fast: invalid format (prevents unnecessary API call)
        if not GENE_SYMBOL_PATTERN.match(symbol):
            return ErrorEnvelope(
                error=ErrorDetail(
                    code=ErrorCode.AMBIGUOUS_QUERY,
                    message=f"Invalid gene symbol format: {symbol}",
                    recovery_hint="Gene symbols must be alphanumeric with hyphens allowed",
                    invalid_input=query,
                )
            )

        # Query BioGRID API with format=count for lightweight existence check
        try:
            response = await self._query(
                symbol, organism, official_only=True, exclude_other_species=False, count=True
            )

            # format=count returns a single integer as text
            count = int(response.text.strip())
            found = [(symbol, count)] if count else []
            hint = "Verify gene symbol is correct. Use HGNC search_genes for official symbol resolution."

            if not found:  # The name may be an alias, of one gene or several
                response = await self._query(
                    symbol, organism, official_only=False, exclude_other_species=False
                )
                rows = list((response.json() or {}).values())
                found = [(g.symbol, n) for g, n in self._find_genes(symbol, organism, rows)]
                if rows:
                    hint = NCBI_SYMBOL_HINT

            if not found:
                return ErrorEnvelope(
                    error=ErrorDetail(
                        code=ErrorCode.ENTITY_NOT_FOUND,
                        message=f"Gene not found in BioGRID: {symbol}",
                        recovery_hint=hint,
                        invalid_input=query,
                    )
                )

            # Gene confirmed in BioGRID
            organism_names = {
                9606: "Homo sapiens",
                10090: "Mus musculus",
                7227: "Drosophila melanogaster",
            }
            candidates = [
                BioGridSearchCandidate(
                    symbol=name,
                    organism=organism_names.get(organism, f"Organism {organism}"),
                    taxon_id=organism,
                    interaction_count=n,
                )
                for name, n in found
            ]

            return PaginationEnvelope(
                items=candidates,
                pagination=Pagination(
                    cursor=None, total_count=len(candidates), page_size=len(candidates)
                ),
            )

        except httpx.HTTPStatusError as e:
            return self._http_error(e.response.status_code, query)
        except Exception as e:
            return ErrorEnvelope(
                error=ErrorDetail(
                    code=ErrorCode.UPSTREAM_ERROR,
                    message=f"Unexpected error: {e!r}",
                    recovery_hint="Check network connection and BioGRID API status",
                    invalid_input=query,
                )
            )

    @staticmethod
    def _parse_interaction(interaction_id: str, row: dict[str, Any]) -> GeneticInteraction:
        """Build an interaction from a BioGRID row, inventing nothing that is missing.

        Raises:
            ValidationError: If the row lacks information the model requires.
        """
        return GeneticInteraction.model_validate(
            {
                "biogrid_interaction_id": interaction_id,
                "symbol_a": (row.get("OFFICIAL_SYMBOL_A") or "").upper(),
                "symbol_b": (row.get("OFFICIAL_SYMBOL_B") or "").upper(),
                "experimental_system": row.get("EXPERIMENTAL_SYSTEM") or "",
                "experimental_system_type": (row.get("EXPERIMENTAL_SYSTEM_TYPE") or "").lower(),
                "pubmed_id": _safe_int(row.get("PUBMED_ID")),
                "throughput": row.get("THROUGHPUT") or None,
                "organism_a_id": _safe_int(row.get("ORGANISM_A")),
                "organism_b_id": _safe_int(row.get("ORGANISM_B")),
                "entrez_gene_a": _safe_int(row.get("ENTREZ_GENE_A")),
                "entrez_gene_b": _safe_int(row.get("ENTREZ_GENE_B")),
            }
        )

    async def _rows_for(
        self, symbol: str, organism: int, include_interspecies: bool
    ) -> list[tuple[str, dict[str, Any]]]:
        """Fetch the rows of the gene with this official symbol, or else of this alias."""
        exclude = not include_interspecies
        response = await self._query(
            symbol, organism, official_only=True, exclude_other_species=exclude
        )
        rows = response.json() or {}  # BioGRID sends [] when there are no rows
        if not rows and exclude:
            response = await self._query(
                symbol, organism, official_only=True, exclude_other_species=False, count=True
            )
            if int(response.text.strip()):
                return []  # The gene exists, so another gene's alias must not answer for it
        if not rows:
            response = await self._query(
                symbol, organism, official_only=False, exclude_other_species=exclude
            )
            rows = response.json() or {}
        return list(rows.items())

    @staticmethod
    def _not_one_gene(symbol: str, genes: list[str], invalid_input: str) -> ErrorEnvelope:
        """Explain that a name does not identify a single gene."""
        if genes:
            names = ", ".join(genes)
            message = f"{symbol} is a synonym of several genes: {names}"
            hint = f"Compare them with search_genes, then call again with one: {names}."
        else:
            message = f"BioGRID has rows for {symbol}, but they do not show which gene it is"
            hint = NCBI_SYMBOL_HINT
        return ErrorEnvelope(
            error=ErrorDetail(
                code=ErrorCode.UNRESOLVED_ENTITY,
                message=message,
                recovery_hint=hint,
                invalid_input=invalid_input,
            )
        )

    async def get_interactions(
        self,
        gene_symbol: str,
        organism: int = 9606,
        max_results: int = 10000,
        include_interspecies: bool = False,
        *,
        slim: bool = False,
    ) -> InteractionResult | dict[str, Any] | ErrorEnvelope:
        """Get genetic/protein interactions for a gene symbol (Strict Phase 2).

        Args:
            gene_symbol: Validated gene symbol
            organism: NCBI Taxonomy ID (default: 9606)
            max_results: Max interactions to return (default/max: 10000)
            include_interspecies: Include interspecies interactions (default: False)
            slim: Token budgeting (Constitution Principle IV). When True, returns one
                entry per partner with counts by type and method, plus totals.

        Returns:
            InteractionResult (full), slim dict, or ErrorEnvelope on error
        """
        # Normalize and validate
        symbol = gene_symbol.upper()
        if not GENE_SYMBOL_PATTERN.match(symbol):
            return ErrorEnvelope(
                error=ErrorDetail(
                    code=ErrorCode.AMBIGUOUS_QUERY,
                    message=f"Invalid gene symbol format: {symbol}",
                    recovery_hint="Use search_genes to validate gene symbol first",
                    invalid_input=gene_symbol,
                )
            )

        # Enforce max limit
        limit = min(max_results, 10000)

        try:
            rows = await self._rows_for(symbol, organism, include_interspecies)
            genes = [g for g, _ in self._find_genes(symbol, organism, [row for _, row in rows])]
            if rows and len(genes) != 1:
                return self._not_one_gene(symbol, [g.symbol for g in genes], gene_symbol)

            # Parse interactions
            interactions: list[GeneticInteraction] = []
            for interaction_id, row in rows[:limit]:
                try:
                    interactions.append(self._parse_interaction(interaction_id, row))
                except ValidationError as e:
                    return ErrorEnvelope.unreadable_record(
                        "BioGRID", f"interaction {interaction_id}", e, gene_symbol
                    )

            # Check if no interactions found
            if not interactions:
                hint = "Verify gene symbol is correct and has known interactions in BioGRID"
                if not include_interspecies:
                    hint = (
                        "Interactions with other species were left out. Retry with "
                        "include_interspecies=true to include them, or verify the gene symbol."
                    )
                return ErrorEnvelope(
                    error=ErrorDetail(
                        code=ErrorCode.ENTITY_NOT_FOUND,
                        message=f"No interactions found for gene: {symbol}",
                        recovery_hint=hint,
                        invalid_input=gene_symbol,
                    )
                )

            # Calculate counts
            physical_count = sum(
                1 for i in interactions if i.experimental_system_type == "physical"
            )
            genetic_count = sum(1 for i in interactions if i.experimental_system_type == "genetic")

            # Build cross-references (omit if None per Constitution)
            gene = genes[0]
            ids = {i.entrez_gene_a for i in interactions if i.gene_a == gene}
            ids |= {i.entrez_gene_b for i in interactions if i.gene_b == gene}
            ids.discard(None)
            cross_refs = BioGridCrossReferences(entrez=str(ids.pop()) if len(ids) == 1 else None)

            result = InteractionResult(
                query_gene=symbol,
                interactions=interactions,
                cross_references=cross_refs,
                physical_count=physical_count,
                genetic_count=genetic_count,
                total_count=len(interactions),
            )

            if slim:
                return result.to_slim(gene)

            return result

        except httpx.HTTPStatusError as e:
            return self._http_error(e.response.status_code, gene_symbol)
        except Exception as e:
            return ErrorEnvelope(
                error=ErrorDetail(
                    code=ErrorCode.UPSTREAM_ERROR,
                    message=f"Unexpected error: {e!r}",
                    recovery_hint="Check network connection and BioGRID API status",
                    invalid_input=gene_symbol,
                )
            )
