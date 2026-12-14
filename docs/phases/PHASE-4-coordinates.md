# Phase 4 — Coordinate model and data items

**Status:** in progress (contract side done 2026-12-14 with Phase 2b item 5; server-side item resolution and the COCO toy open)
**Builds on:** Phase 3
**Design sections:** §7, §8 (layer declaration, `screenToWorld`)

## Goal

Make every link point at a data item stored in Tiled, correctly at any zoom and pan.

## Scope

In:

- Layer declaration endpoint and table: Tiled URI, kind, shape, index-to-world transform, units, pyramid level, segmentation version.
- Event and trace fields for world coordinates, pointer footprint and layer URIs.
- Server-side item resolution: world to index per layer, label lookup within the footprint at level 0.
- COCO loader: a few hundred images and instance masks into Tiled as image and label arrays, with the class list as an ontology.
- Reference JS helper for a 2D view transform (used by the toy, not part of stem's scope).

Out: 3D rays, boxes and spheres (box tool arrives in Phase 5).

## Work items

- [x] Layer declaration endpoint and schema.
- [x] Event schema v1 with world coordinates and footprint (`locus`, contract 0.2).
- [ ] Item resolver against Tiled label arrays.
- [ ] COCO ingest script and COCO ontology.
- [x] 2D transform helper with round-trip test (`clients/js/view.js`, 1D and 2D).
- [x] Toy application: `toys/spectral-cube/` (map and spectrum) in place of the zoomable COCO image for the transform; the COCO toy stays for instance accuracy.

## Deliverable

Annotations whose targets are Tiled URIs plus object IDs, stable under zoom and pan.

## Toy application: Zoomable COCO image

`toys/phase4-coco-zoom/`: one COCO image with its mask layer togglable, zoom and pan, and a footprint ring drawn around the cursor. The tester points at objects and names them at different zoom levels. The resolved object outline flashes on screen.

## Test protocol

1. 10 images, 5 objects each, named at zoom 1x, 4x and 0.5x.
2. Automated round-trip test of the transform at 20 zoom and pan settings.
3. Compare resolved object IDs with the mask under the pointer.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Screen-to-world round trip | within 0.5 px at all settings |
| Instance accuracy at 1x | 90 % |
| Instance accuracy change between 0.5x and 4x | under 5 points |
| Every annotation target is a Tiled URI plus object ID | yes |
| Term accuracy on COCO classes | 90 % |

## Open questions

- Footprint tolerance radius in pixels.
- How to handle pointing at a boundary between two objects: keep both candidates or pick the larger overlap.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-14 | Done: layers (`PUT/GET /sessions/{id}/layers`), locus on events, traces and links, `view` events, `range`/`roi`/`joint` events, layer item grammars, `view.js`, conformance check (`GET /sessions/{id}/conformance`, `stem conform`) with the half-pixel round trip, spectral-cube toy and `scripts/e2e_spectral_cube.py`. Open: item resolution against Tiled label arrays (server reads labels under the footprint), COCO ingest and the instance-accuracy test | The viewer contract was needed first, for kaart, without breaking proef |
| 2026-12-14 | Scope gains spectral layers (`spectral_cube` with a channel-to-energy transform, `spectrum`), derived layers (source URI, region, reduction), an optional structured `target` beside `payload.item`, `range`, `roi` and `joint` events, and `view_group` for linked views; all optional additions to contract v0 (Phase 2b, item 5) | Map and spectrum viewers (kaart) as partner applications, without breaking proef |
