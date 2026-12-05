# Petiole anatomy ontology (0.1.0)

A GLOSSY vocabulary for voice annotation of petiole micro-CT, written with grapevine petioles in mind. It has 50 terms: 40 are cross-referenced to an outside ontology and 23 are marked core.

## Sources

- **Plant Ontology (PO)**, release 2026-01-09: 38 terms, including the petiole-specific ones (petiole, petiole epidermis, cortex, parenchyma, vascular system, vascular bundle and stomatal complex).
- **Gene Ontology (GO)**: starch grain (GO:0043036).
- **ChEBI**: calcium oxalate (CHEBI:60579), given as `related` on the crystal terms.

Every cross-reference was checked against EMBL-EBI's Ontology Lookup Service on 2026-12-05: label, parents and not obsolete.

## Local terms

Ten terms have no outside ID, and each carries a note saying why.

- **Crystals:** raphide, druse and unidentified calcium oxalate crystal. PO and GO have no crystal-form terms, so these sit under idioblast.
- **Tylosis:** has no PO or GO term.
- **Context:** background, mounting medium and unknown.
- **Artifacts:** crack, ring artifact and streak artifact.

## How each term is used

| Field | Role |
| --- | --- |
| `spoken` | Correct spellings people say. The first spoken form of each core term goes into the transcription prompt. |
| `misheard` | Forms Whisper produced or is likely to produce. These are used only for matching and never go into the prompt. |
| `core` | Puts the term into the prompt. Whisper's prompt holds about 224 tokens, so only common, resolvable terms are core. Set a fine cell type to core when a dataset resolves it. |
| `parents` | Local IDs, so a label can be rolled up, for example sieve tube element → sieve tube → phloem → vascular bundle. |

## Commands

```
glossy ontology validate ontologies/petiole-anatomy/0.1.0.yaml
glossy ontology prompt   ontologies/petiole-anatomy/0.1.0.yaml
glossy ontology match    ontologies/petiole-anatomy/0.1.0.yaml "label this as Flo-Am"
```

`validate` checks the following:

- schema
- unique IDs and cross-references
- known parents and no cycles
- every form belongs to one term only
- every local term has a note

## Changing it

Bump the version and add a new file; leave old versions in place, because stored links record `name@version`. When a new mishearing turns up in `glossy diagnose` or a benchmark, add it to `misheard`.
