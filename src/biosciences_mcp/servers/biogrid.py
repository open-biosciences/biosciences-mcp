"""BioGRID MCP Server for genetic and protein interaction queries.

This server exposes BioGRID API functionality via FastMCP protocol,
following ADR-001 Agentic Biolink schema and Fuzzy-to-Fact workflow.
"""

from typing import Any

from fastmcp import FastMCP

from biosciences_mcp.clients.biogrid import BioGridClient
from biosciences_mcp.models.biogrid import (
    BioGridSearchCandidate,
    InteractionResult,
)
from biosciences_mcp.models.envelopes import ErrorEnvelope, PaginationEnvelope

# Initialize FastMCP server
mcp = FastMCP("biogrid")

# Module-level singleton client (per ADR-004)
_client: BioGridClient | None = None


def get_client() -> BioGridClient:
    """Get or create singleton BioGridClient instance."""
    global _client
    if _client is None:
        _client = BioGridClient()
    return _client


@mcp.tool()
async def search_genes(
    query: str, organism: int = 9606, slim: bool = False
) -> PaginationEnvelope[BioGridSearchCandidate] | ErrorEnvelope:
    """Search for a gene in BioGRID and confirm it exists (Fuzzy Phase 1).

    Queries BioGRID to confirm the gene exists in the database and returns
    the interaction count. Use the confirmed symbol in get_interactions for
    strict lookup.

    Args:
        query: Gene symbol to search (e.g., "TP53", "brca1")
            An alias returns the official symbol of each gene it names: "HER2" gives ERBB2.
        organism: NCBI Taxonomy ID (default: 9606 for Homo sapiens)
            The count includes interactions with other species, which
            get_interactions leaves out by default.
        slim: Token budgeting (Constitution Principle IV). No behavior change
            since search candidates are already minimal (~30 tokens).

    Returns:
        PaginationEnvelope with confirmed gene and interaction_count, or ErrorEnvelope

    Examples:
        >>> search_genes("TP53")  # Confirmed in BioGRID with interaction count
        >>> search_genes("brca1")  # Normalized to "BRCA1", confirmed via API
        >>> search_genes("ZZZZZ99")  # ENTITY_NOT_FOUND: gene not in BioGRID

    Error Codes:
        - AMBIGUOUS_QUERY: Query too short or invalid format
        - ENTITY_NOT_FOUND: Gene not found in BioGRID database
        - UPSTREAM_ERROR: BioGRID API error (invalid key, timeout, etc.)
        - RATE_LIMITED: Rate limit exceeded (2 req/sec)
    """
    client = get_client()
    return await client.search_genes(query, organism, slim=slim)


@mcp.tool()
async def get_interactions(
    gene_symbol: str,
    organism: int = 9606,
    max_results: int = 10000,
    include_interspecies: bool = False,
    slim: bool = False,
) -> InteractionResult | dict[str, Any] | ErrorEnvelope:
    """Get genetic/protein interactions for a validated gene symbol (Strict Phase 2).

    Retrieves experimentally validated interactions from BioGRID with evidence types.
    Requires a validated gene symbol from search_genes tool.

    Args:
        gene_symbol: Validated gene symbol (uppercase, e.g., "TP53")
            Only this gene's interactions are returned, even if other genes have the
            name as a synonym. An alias works if it names one gene; slim mode then
            shows that gene as official_symbol.
        organism: NCBI Taxonomy ID (default: 9606 for Homo sapiens)
        max_results: Max interactions to return (default/max: 10000)
            This counts interactions, not partners, so a low limit makes slim counts partial.
        include_interspecies: Include interspecies interactions (default: False)
            Set to True for viral genes: most of their interactions are with host proteins.
        slim: Token budgeting (Constitution Principle IV). When True, returns one entry
            per partner, most interactions first: partner, organism_id if it is another
            species, and counts by method under physical and genetic. Default: False.

    Returns:
        InteractionResult (full), slim dict, or ErrorEnvelope on error

    Examples:
        >>> get_interactions("TP53")  # Full interaction records
        >>> get_interactions("TP53", slim=True)  # One entry per partner
        >>> get_interactions("MDM2", max_results=100)  # Limit results

    Error Codes:
        - AMBIGUOUS_QUERY: Invalid gene symbol format
        - UNRESOLVED_ENTITY: An alias of several genes (the error lists them), or a name
          that BioGRID does not explain
        - ENTITY_NOT_FOUND: No interactions found for gene
        - UPSTREAM_ERROR: BioGRID API error (invalid key, timeout, etc.)
        - RATE_LIMITED: Rate limit exceeded (2 req/sec)

    Note:
        Full mode includes experimental_system (e.g., "Affinity Capture-Western"),
        experimental_system_type ("physical" or "genetic"), PubMed ID, and throughput.
        Slim mode omits PubMed IDs and throughput; use full mode for evidence details.
    """
    client = get_client()
    return await client.get_interactions(
        gene_symbol, organism, max_results, include_interspecies, slim=slim
    )
