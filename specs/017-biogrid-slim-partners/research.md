# Research: BioGRID Slim Partners

All measurements were made against the live BioGRID API on 2026-12-27.

## R1. Slim format

Tokens for the list of interactions, human only:

| Query | Today | Both symbols per row | Partner, method, throughput, PubMed ID per row | Grouped by partner |
|---|---|---|---|---|
| RAD51 | 7,995 | 214% | 230% | 59% |
| TP53 | 76,448 | 209% | 224% | 61% |
| EGFR | 67,428 | 198% | 211% | 83% |

**Decision**: group by partner. **Rejected**: one entry per interaction, which costs about twice as much and answers the same question less directly.

For genes with few interactions per partner the grouped list can be larger than today's: APP goes from 33,765 to 39,565 tokens and TYMS from 1,426 to 1,771. Of 19 genes measured after the change, 17 shrank.

## R2. Names that belong to several genes

By default BioGRID matches official symbols, synonyms and systematic names.

| Query | Default rows | Official symbol only | Other rows belong to |
|---|---|---|---|
| FAS | 1,736 | 510 | mostly FASN |
| CAP1 | 870 | 274 | TRAF3, PRSS8 |
| MET | 862 | 561 | SLTM, RNMT |
| HTT | 542 | 480 | SLC6A4 |
| AR | 1,851 | 1,732 | AKR1B1, AREG |
| APC | 541 | 520 | PROC |
| CAT | 238 | 226 | GLYAT |

The last five came from a test of 41 well-known genes.

**Decision**: send `searchNames=true`, which matches official symbols only. **Rejected**: filtering the default response in the client. It gives the same rows but downloads the ones it discards.

Spec 007 says `searchNames` also matches synonyms. It does not: `HER2` gives 0 rows with it and 1,193 without.

## R3. Aliases

| Query | Genes that list it as a synonym |
|---|---|
| `HER2`, `P53` | ERBB2; TP53 |
| `MLL2` | KMT2D, KMT2B |
| `P21` | CDKN1A, TCEAL1, NSG1, H3F3AP6 |
| `P40` | MAPK1, RPSA, PSMD7, EBNA1BP2 and others |
| `MT-CO1` | None. COX1 is in every row |
| Mouse `MT-ND6` | None. ND5 is in every row, but the gene is ND6 |
| `7157` | None, and no gene is in every row |

**Decision**: one gene is used; several give an error that lists them. **Rejected**: picking the gene with the most interactions. It would usually be right for `P21` and is a coin toss for `P40`.

BioGRID can also return rows of a gene that does not list the name:

| Query | Listed for | Rows | Rows without that gene |
|---|---|---|---|
| `RAF` | ZHX2 | 2,532 | 2,445 (RAF1) |
| `CCDC32` | C15ORF57 | 1,013 | 989 |
| `HIF1` | HIF1A | 1,461 | 178 |

The gene must therefore be in every row. A name that no row lists is refused. **Rejected in review**: taking the gene in every row, which returned ND5's ID for mouse `MT-ND6`. BioGRID uses NCBI Gene symbols, so the error points to Entrez search. HGNC would not help: its own symbol is `MT-CO1`.

## R4. Species of the queried gene

BioGRID applies `taxId` to the queried gene. In 40,614 recorded rows, no row had only another species' version of it. Yeast is reported as strain 559292 for either 559292 or 4932, so the client compares partners with the species BioGRID reports.

A partner from another species can officially have the queried alias as its name. Human KIF4A has the alias KIF4 and one interaction with mouse `Kif4`. Only genes of the requested species are therefore considered.

BioGRID accepts a species ID in place of a strain only for the two yeasts, 4932 and 4896. Of the others tried, 562, 1423, 1773, 5476 and 5833 give an error. **Decision**: a fixed table of those two. **Rejected**: inferring the species from the rows, which let human FEN1 answer for a yeast alias.

## R5. Check against real aliases

45 aliases chosen at random (35 human, 10 yeast) and 14 known difficult names were queried live with other species included. 48 resolved, each to a gene that is in every row BioGRID returns for the alias, and search gave the same gene. The other 11 were refused.

Before the merge, 300 more random aliases (230 human, 40 yeast, 30 mouse) gave the same picture: 272 resolved, 8 were official symbols, 20 were refused, and none broke the rule. The resolved ones cover 109,024 rows.
