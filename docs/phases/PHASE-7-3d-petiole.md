# Phase 7 — 3D and petiole micro-CT

**Status:** planned
**Builds on:** Phase 6
**Design sections:** §7 (rays, spheres), §9 worked example, §11

## Goal

Annotate segmented 3D volumes by voice, starting with grapevine petiole micro-CT, and produce the first scientific grounded dataset.

## Scope

In:

- Ray events and pick hits; server-side ray-through-label-volume resolution.
- Sphere and 3D box events; segment-set resolution.
- Multiscale volumes and label volumes in Tiled with segmentation versions.
- Re-resolution when a segmentation version changes.
- Petiole tissue ontology (term list agreed with domain experts).
- Questions from DESIGN §15 settled for 3D: whether a label applies to all instances of a class or only those in the selection.

Out: logbook and beamline use.

## Work items

- [ ] Ray and sphere event types (contract minor version).
- [ ] Ray and sphere resolvers over Tiled label volumes.
- [ ] Petiole volume and segmentation ingest.
- [ ] Petiole ontology.
- [ ] Segmentation-version change and re-resolution.
- [ ] Toy application.

## Deliverable

A petiole annotation session exported as a dataset of segment sets with terms, words and provenance.

## Toy application: Petiole volume annotator

`toys/phase7-petiole/`: a Three.js view of a petiole volume with its segmentation, slice planes, a sphere tool and segment picking. The tester walks through the volume naming tissues ("these are xylem vessels", "this is phloem, probably"). Annotated segments are coloured by term.

## Test protocol

1. A domain expert annotates a held-out volume where a reference labelling exists.
2. Swap in a revised segmentation and re-resolve.
3. Export and inspect the dataset.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Segment-level agreement with the reference labelling | 85 % |
| Segments labelled per minute versus click-and-type baseline | at least 3x |
| Re-resolution after segmentation change keeps all utterance links | yes |
| Export loads into the MS-JEPA / tomojepa training pipeline | yes |

## Open questions

- Which petiole volumes and reference labels to use.
- Baseline measurement for click-and-type annotation speed.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
