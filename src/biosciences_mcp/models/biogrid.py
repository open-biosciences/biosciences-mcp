"""BioGRID data models for genetic and protein interactions.

This module implements Pydantic models for BioGRID API responses following
ADR-001 Agentic Biolink schema and Constitution Principle III (Schema Determinism).

Token Budget:
- Full mode: ~100 tokens/interaction (all fields)
- Slim mode: one entry per partner, with evidence counts (spec 017)
"""

import re
from collections import Counter
from typing import Any, Literal, NamedTuple

from pydantic import Field, field_validator

from biosciences_mcp.models.base import OmitNoneModel

# Format of the gene symbol a caller may ask about. Symbols that BioGRID returns are not
# checked against it: they follow the conventions of many species (spec 016).
GENE_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9\-_@.]{0,29}$")


class Gene(NamedTuple):
    """A gene as BioGRID names it in a row."""

    symbol: str
    organism_id: int


class BioGridSearchCandidate(OmitNoneModel):
    """Gene search result confirmed to exist in BioGRID (Fuzzy Phase 1)."""

    symbol: str = Field(..., description="Official gene symbol (uppercase normalized)")
    organism: str = Field(..., description="Organism name")
    taxon_id: int = Field(..., description="NCBI Taxonomy ID", gt=0)
    interaction_count: int = Field(
        ..., description="Total interactions in BioGRID for this gene", ge=0
    )

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, v: str) -> str:
        """Require a value, in whatever format BioGRID uses (spec 016)."""
        if not v.strip():
            raise ValueError("must not be blank")
        return v


class GeneticInteraction(OmitNoneModel):
    """Single genetic or protein-protein interaction from BioGRID."""

    biogrid_interaction_id: int = Field(
        ..., description="Unique BioGRID interaction identifier", gt=0
    )
    symbol_a: str = Field(..., description="First gene; either one can be the queried gene")
    symbol_b: str = Field(..., description="Second gene")
    experimental_system: str = Field(..., description="Experimental method used")
    experimental_system_type: Literal["physical", "genetic"] = Field(
        ..., description="Interaction category"
    )
    pubmed_id: int | None = Field(None, description="PubMed ID for supporting publication", gt=0)
    throughput: str | None = Field(None, description="Study type classification")
    organism_a_id: int = Field(..., description="NCBI Taxonomy ID for gene A", gt=0)
    organism_b_id: int = Field(..., description="NCBI Taxonomy ID for gene B", gt=0)
    entrez_gene_a: int | None = Field(None, description="Entrez Gene ID for gene A", gt=0)
    entrez_gene_b: int | None = Field(None, description="Entrez Gene ID for gene B", gt=0)

    @field_validator("symbol_a", "symbol_b", "experimental_system")
    @classmethod
    def validate_present(cls, v: str) -> str:
        """Require a value, in whatever format BioGRID uses (spec 016)."""
        if not v.strip():
            raise ValueError("must not be blank")
        return v

    @property
    def gene_a(self) -> Gene:
        """The gene on side A."""
        return Gene(self.symbol_a, self.organism_a_id)

    @property
    def gene_b(self) -> Gene:
        """The gene on side B."""
        return Gene(self.symbol_b, self.organism_b_id)


class BioGridCrossReferences(OmitNoneModel):
    """Cross-database identifiers for BioGRID query gene.

    Per Constitution Principle III: Omit keys entirely if no reference exists.
    Never use null or empty string.
    """

    entrez: str | None = Field(None, description="Entrez Gene ID", pattern=r"^[0-9]+$")


class InteractionResult(OmitNoneModel):
    """Complete interaction network response from BioGRID."""

    query_gene: str = Field(..., description="Gene symbol queried")
    interactions: list[GeneticInteraction] = Field(..., description="List of interactions")
    cross_references: BioGridCrossReferences = Field(..., description="Cross-database identifiers")
    physical_count: int = Field(..., description="Number of physical interactions", ge=0)
    genetic_count: int = Field(..., description="Number of genetic interactions", ge=0)
    total_count: int = Field(..., description="Total interactions returned", ge=0)

    @field_validator("query_gene")
    @classmethod
    def validate_query_gene(cls, v: str) -> str:
        """Validate query gene symbol."""
        if not GENE_SYMBOL_PATTERN.match(v):
            raise ValueError(f"Invalid gene symbol format: {v}")
        return v

    @field_validator("total_count")
    @classmethod
    def validate_counts(cls, v: int, info) -> int:
        """Validate total_count equals physical_count + genetic_count and len(interactions)."""
        data = info.data
        if "physical_count" in data and "genetic_count" in data:
            expected = data["physical_count"] + data["genetic_count"]
            if v != expected:
                raise ValueError(
                    f"total_count ({v}) must equal physical_count + genetic_count ({expected})"
                )
        if "interactions" in data:
            actual_count = len(data["interactions"])
            if v != actual_count:
                raise ValueError(f"total_count ({v}) must equal len(interactions) ({actual_count})")
        return v

    def to_slim(self, gene: Gene) -> dict[str, Any]:
        """Group the interactions of the queried gene by partner (spec 017).

        Constitution Principle IV: Token budgeting for context-constrained agents.
        Omits interaction IDs, publications, throughput, Entrez IDs and cross_references.

        Args:
            gene: The queried gene as it appears in the rows. ``query_gene`` can be an alias.
        """
        evidence: dict[Gene, dict[str, Counter[str]]] = {}
        for i in self.interactions:
            partner = i.gene_b if i.gene_a == gene else i.gene_a
            methods = evidence.setdefault(partner, {"physical": Counter(), "genetic": Counter()})
            methods[i.experimental_system_type][i.experimental_system] += 1

        def order(partner: Gene) -> tuple[int, str, bool, int]:
            total = sum(m.total() for m in evidence[partner].values())
            other_species = partner.organism_id != gene.organism_id
            return -total, partner.symbol, other_species, partner.organism_id

        partners = []
        for partner in sorted(evidence, key=order):
            entry: dict[str, Any] = {"partner": partner.symbol}
            if partner.organism_id != gene.organism_id:
                entry["organism_id"] = partner.organism_id
            entry |= {kind: dict(m.most_common()) for kind, m in evidence[partner].items() if m}
            partners.append(entry)

        # An alias would otherwise look like a different gene from its own partner entry
        resolved = {} if gene.symbol == self.query_gene else {"official_symbol": gene.symbol}
        return {
            "query_gene": self.query_gene,
            **resolved,
            "partners": partners,
            "physical_count": self.physical_count,
            "genetic_count": self.genetic_count,
            "total_count": self.total_count,
        }
