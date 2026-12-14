# Phase 6 — Contract and conformance

**Status:** planned
**Builds on:** Phase 5
**Design sections:** §8, §11

## Goal

Freeze the application contract as a versioned specification with JSON Schemas and a conformance suite, so applications other than the toys can join.

## Scope

In:

- Contract specification document (session protocol, layer declaration, event schema, query and command interface, conformance levels).
- JSON Schemas for every record and event type, versioned.
- Client registration with declared level; level and last conformance result stored per session.
- Conformance suite: schema validation, replay of view states against declared transforms, round-trip test, level checks.
- Export to W3C Web Annotation and RO-Crate with PROV-O provenance; export filter on conformance level.
- Decision on wire format (OpenTelemetry conventions or stem schema).

Out: new display features.

## Work items

- [ ] `schemas/` with versioned JSON Schemas and examples.
- [ ] Contract spec in `docs/contract/`.
- [ ] `POST /sessions/{id}/clients` with declared level.
- [ ] Conformance suite runnable as a CLI and as a session check.
- [ ] Web Annotation and RO-Crate exporters.
- [ ] Toy applications.

## Deliverable

Contract v1.0, schemas, conformance suite, and standards-based exports.

## Toy application: Good app vs broken app

`toys/phase6-conformance/`: the Phase 5 app run twice, once as is and once with deliberate faults (a wrong transform scale, missing layer URIs, an unsynced clock). The conformance suite reports level 2 for the first and names each fault in the second.

## Test protocol

1. Run the suite on both versions.
2. Export a Phase 5 session as Web Annotation and RO-Crate and validate both.
3. Filter an export by conformance level and check the broken app's annotations drop out.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Good app passes at level 2 | yes |
| Each injected fault detected and named | all |
| Web Annotation export validates | yes |
| RO-Crate export validates and carries PROV-O provenance | yes |
| Conformance-level filter removes the broken app's annotations | yes |

## Open questions

- Whether to align the RO-Crate profile with the LAMBDA profile family.
- Contract versioning policy.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-14 | Starts from `schemas/v0`, `docs/contract/v0.md`, the recorder and the conformance fixtures of Phase 2b; the versioning question is answered there (additive within v0, package minor follows the contract, removal at 1.0) | The contract was written down early to protect proef |
