# Phase 8 — Logbook client

**Status:** planned
**Builds on:** Phase 6 (Phase 7 not required)
**Design sections:** §5 (session terms, commands), §8 level 3, §11 (RO-Crate)

## Goal

Bring GLOSSY to the beamline: quick voice notes from a phone, filed against the active sample, with the active sample switched by voice.

## Scope

In:

- Phone-first capture page (PWA) as a level 3 partner application.
- Discussion page per end station and session, with an active sample.
- Sample aliases (colour plus animal) as session-scoped terms, unique per end station per week.
- Voice commands: "switch to amber otter", "undo".
- Notes filed into the run's RO-Crate.
- LLM pass for action items stored as linked records.

Out: routing action items to task systems.

## Work items

- [ ] Alias generator and word lists with sound-alikes removed.
- [ ] Discussion page with active-sample state, thread of notes, audio playback.
- [ ] Switch command with visible confirmation and undo.
- [ ] RO-Crate filing of notes.
- [ ] Action-item extraction.
- [ ] Toy application.

## Deliverable

A working beamline note-taking page whose notes land in the run's record.

## Toy application: Beamline discussion page

`toys/phase8-logbook/`: a phone page and a desktop page sharing one session with a mock run of 8 samples. Testers dictate notes, switch samples by voice and by tap, and check the thread and the exported crate.

## Test protocol

1. Two testers, 30 minutes, 8 samples, at least 40 notes and 10 voice switches, in a noisy room.
2. Export the run's RO-Crate.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Notes filed to the correct sample | 98 % |
| Voice sample switches recognised | 95 % |
| Notes recorded offline delivered after reconnect | all |
| RO-Crate validates and contains every note with audio | yes |

## Open questions

- Gloves and headset microphones: test on site.
- Retention and consent rules for audio recorded at a facility.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
