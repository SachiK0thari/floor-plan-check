# Rule verification record

This file records who has checked the rule files under `rules/` against their source text, and what each check found. The `verified_by` line in each rule file points here.

## Status

**Six of the seven ADA rules are author-verified, each with stated limits.** Sachi Kothari checked them against the 2010 ADA Standards on ada.gov and the stored snapshot on 2026-12-10. The full record, with the checklist, notes and follow-ups for each rule, is [signoffs/ada_2010.yaml](signoffs/ada_2010.yaml).

| Rule file | Section | Author decision | Limits accepted (also in the rule's `verified_by`) |
|---|---|---|---|
| `door_clear_width.yaml` | 404.2.3 | Signed with limits | A pass assumes nothing projects into the clear width below 34 in, opening depth is taken as wall thickness, and for a pair of doors the modelled leaf is assumed to be the active one. |
| `scoping_room_doors.yaml` | 206.5.2 | Signed with limits | Every room is in scope, so a room exempt under 203 can show a group fail; 206.5.3 and 206.5.4 are not applied, so lodging and dwelling units are not covered; a group pass covers only the door checks that run. |
| `scoping_entrances.yaml` | 206.4.1 | Signed with limits | Every exterior door counts as a public entrance and each door counts on its own, so the 60 percent share can be off either way; entrance doors are not confirmed to be on an accessible route; a group pass covers only the door checks that run. |
| `accessible_route.yaml` | 206.2.4 | Signed with limits | A fail can be reported for a room that is exempt or not otherwise connected by a circulation path; the route check considers only door clear width, so corridors, level changes and maneuvering are not checked. |
| `toilet_room_turning_space.yaml` | 603.2.1 | Signed with limits | Knee and toe clearance under modelled fixtures is not credited and the 213.2 exceptions are not applied, so a room that complies, or need not, can show a fail; only rooms typed bathroom are checked. |
| `walking_surface_clear_width.yaml` | 403.5.1 | Signed with limits, after a hold | Every corridor is selected, not only those on an accessible route, so a service corridor can fail; 180 degree turns, passing spaces and protruding objects are not checked. First held so that `proves: both` became `fail_only`, because a pass ignored 180 degree turns (403.5.2), passing spaces (403.5.3) and protruding objects (307.5); signed on re-review the same day. |
| `door_maneuvering_clearance.yaml` | 404.2.4.1 | Not reviewed | Waits on decision 12 (the open discrepancy below) and decision 6 (double-leaf doors). |

The rule still unsigned keeps `verified_by: "Not author-verified. ..."`. Its `status: verified` means only that every value and quote is machine-matched to the snapshot.

| Check | Date | Done by | Method |
|---|---|---|---|
| First | 2026-11-05 | Claude Code (model not recorded) | Read each value from the ada.gov text. Every quote is matched to the stored snapshot by `quote_problems` in the test suite. |
| Second | 2026-11-22 | Claude Opus, run as a separate agent | Read all seven rule files and the snapshot [rules/sources/ada_2010/2010-ada-standards.txt](../rules/sources/ada_2010/2010-ada-standards.txt). It was not shown the first check's conclusions, was told not to rely on memory of the standard, and changed no files. |
| Third | 2026-12-10 | Sachi Kothari (author) | Reviewed six rules one at a time, re-reviewing the walking-surface rule after its change, against ada.gov and the snapshot, with a five-item checklist per rule and a recorded decision. Discussed on a review page where a language model answered questions and looked up the stored text; the decisions are the author's. |

The first two checks were done by language models. They are evidence for the author's check, not a replacement for it.

The second check covered, for every rule: section numbers, each value and unit, each quote (found verbatim under the cited section), the meaning of the rule against the section, and internal consistency.

## Result of the second check

No value, unit, section number or quote mismatch was found in any file.

| Rule file | Sections, values, units, quotes | Meaning |
|---|---|---|
| `door_clear_width.yaml` | Confirmed | Notes |
| `door_maneuvering_clearance.yaml` | Confirmed | **Discrepancy (open)** |
| `toilet_room_turning_space.yaml` | Confirmed | Notes |
| `walking_surface_clear_width.yaml` | Confirmed | Notes |
| `accessible_route.yaml` | Confirmed | Notes |
| `scoping_entrances.yaml` | Confirmed | Notes |
| `scoping_room_doors.yaml` | Confirmed | Notes |

Snapshot line numbers are given in brackets.

## Open discrepancy

**`door_maneuvering_clearance.yaml`: a `fail` is reported as proof, but it is not.** The rule checks only the front-approach rows of Table 404.2.4.1 and declares `proves: fail_only`, so a `fail` stands. The side-approach rows need less clearance perpendicular to the door: 48 in for a latch-side pull [1352] and 42 in for a latch-side or hinge-side push [1351, 1353], against 60 in and 48 in from the front [1347, 1348]. A door with 48 to 59 in on the pull side therefore fails this check and may still comply. The rule's own `other-approach` exception says so, but the verdict is not softened.

This was confirmed against the snapshot table after the second check reported it. It needs a decision: either establish the approach direction, or report a front-approach failure as `borderline` or `unknown`.

## Notes that could change a verdict

These are the second model's observations. The author reviewed them in the third check: each is either accepted as a stated limit in the table above or listed as a follow-up in [signoffs/ada_2010.yaml](signoffs/ada_2010.yaml). The double-leaf note on the maneuvering rule is still open.

- **`walking_surface_clear_width.yaml`**
  - The rule declared `proves: both`, but a 36 in corridor with a 180-degree turn would pass, while 403.5.2 requires 42 in approaching the turn and 48 in at it [1320]. Fixed on 2026-12-10: the rule now declares `proves: fail_only`.
  - The filter selects every corridor. The source applies only to walking surfaces that are part of an accessible route [1310].
  - The employee work area exception to 403.5 is not mentioned [1315].
- **`accessible_route.yaml`**
  - The paraphrase drops "which are otherwise connected by a circulation path" [496]. A room with no circulation connection should be not applicable, not a failure.
  - The exceptions paraphrase leaves out conditions on the courtroom and mezzanine exceptions and does not name the fixed-seating exception [498–500].
- **`scoping_entrances.yaml`**
  - The source counts entrances; the rule counts exterior doors. An entrance with two doors, one compliant, could be miscounted [565].
  - The two exceptions to 206.4 (altered entrances, qualified historic buildings) are not mentioned [546–547].
  - The requirement that entrance doors be on an accessible route is not encoded [545].
- **`scoping_room_doors.yaml`**
  - General exceptions that take a space out of scope, such as machinery spaces (203.5), are not recorded [435].
  - 206.5.3 (transient lodging) and 206.5.4 (residential dwelling units) are not mentioned [567–569].
- **`door_maneuvering_clearance.yaml`**
  - There is no double-leaf handling, although 404.2.2 applies 404.2.4 to one active leaf [1335].

## Notes with no effect on a verdict

- **`door_clear_width.yaml`**
  - Exception 2 to 404.2.3 (closers and stops at 78 in minimum) and the projection limits in the body of 404.2.3 are not mentioned [1336, 1339].
  - The paraphrase drops "swinging doors" and "open 90 degrees" from the measurement method [1336].
  - "The pair is not measured together" is an inference from 404.2.2, consistent with the source but not stated in it [1335].
- **`toilet_room_turning_space.yaml`**
  - The T-shape dimensions agree with each other (12 + 36 + 12 = 60 and 36 + 24 = 60).
  - The narrower knee and toe clearance limit for the T-shape in 304.3.2 is not recorded [1207].
  - The scoping-exceptions paraphrase merges two of the four exceptions to 213.2 and drops the conditions on the first [675–678].
- **All files:** the shared `effective_date` of 2012-03-15 is supported by the snapshot [42, 88].
