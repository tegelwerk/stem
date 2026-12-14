# Phase 3 — Ontology and extraction

**Status:** planned
**Builds on:** Phase 2
**Design sections:** §5, §9 steps 3 and 4

## Goal

Turn transcripts into ontology terms, qualifiers and commands, tied to the linked targets, using a vocabulary loaded from outside.

## Scope

In:

- Ontology configuration format (terms, aliases, commands, qualifiers, output schema) and `PUT/GET /ontologies/{name}/{version}`.
- Session ontology selection and session-scoped terms.
- Transcription prompt built from the ontology.
- Rule matching: exact and fuzzy alias matching, command patterns with typed slots.
- Soft matching through LiteLLM, constrained to the output schema; rejected outputs stored.
- Resolve step: draft annotations combining links and extractions.
- Command loop: commands pushed to the application, outcome logged as an event.
- Reprocessing endpoint for a new ontology or model version.

Out: data coordinates and Tiled data items (still the toy's own shape IDs).

## Work items

- [ ] Ontology configuration schema and registry in Tiled.
- [ ] Prompt builder.
- [ ] Rule and fuzzy matcher.
- [ ] LiteLLM client, schema-constrained calls, model name recorded.
- [ ] Extraction and Annotation draft records.
- [ ] Command dispatch over WebSocket and outcome events.
- [ ] `POST /sessions/{id}/reprocess`.
- [ ] Toy application.

## Deliverable

Spoken labels and commands become structured, versioned records tied to targets; the application acts on commands.

## Toy application: Shape labeller

`toys/phase3-shape-labeller/`: the Phase 2 canvas with an ontology of shape kinds and colours plus qualifiers. The tester labels shapes ("this is a hexagon, probably"), issues commands ("label this as triangle", "undo", "merge these two"), and the canvas updates. A side panel lists each annotation with its words, term, qualifier and method (rule or LLM).

## Test protocol

1. 40 scripted utterances using exact terms, 20 using paraphrases or synonyms not in the alias list, 10 commands.
2. Run with LLM soft matching off, then on.
3. Change the ontology version and reprocess the session.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Term accuracy, exact terms | 98 % |
| Term accuracy, paraphrases with LLM on | 85 % |
| Commands executed correctly | 95 % |
| LLM outputs violating the schema stored as rejected, not applied | all |
| Reprocessing adds a new version, old one intact | yes |
| Soft-matching model switchable in LiteLLM config without code change | yes |

## Inputs from earlier phases

- Phase 1 on the Mac: "phloem" was transcribed as "Flo-Am" in every run; the ontology-built prompt should fix domain terms like this, and the test protocol should include them.
- First vocabulary written ahead of the phase: `ontologies/petiole-anatomy/0.1.0.yaml` (50 terms, PO release 2026-01-09), with the file format, a validator, prompt builder and term matcher in `tegel_stem.ontology` and `stem ontology validate|prompt|match`. Registry, LLM extraction and commands are still to do.

## Open questions

- Which local model behind LiteLLM is good enough for soft matching.
- Format of the ontology file: YAML, LinkML, or JSON.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-14 | New result fields (terms, commands) are optional additions to `schemas/v0/links.schema.json` and `message.schema.json`; the proef guard (Phase 2b) must pass | proef reads the links message; contract v0 is additive only |
