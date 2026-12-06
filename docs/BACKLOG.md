# Backlog

Things to do later. "Backlog" means log it here, not fix it (see `CLAUDE.md`).
New entries go at the top of **Open** with the next sequential ID. When an item is done, move it
to **Done** with the PR or date.

## Open

- **B7** Confirm YOLO26n-pose (D22) before the party: `pose_compare video` on a clip of the kids and
  `pose_bench` on the NUC. Switch back with `KIDSAR_POSE_MODEL` if it does worse on them.
- **B8** Week of Jan 25, 2027: redo the Google Drive sign-in on the NUC (D17, expires after ~7 days
  while the Google app is in Testing), then take one test photo and scan its QR.
- **B6** Flaky backend test: `tests/test_floor.py::test_calibrate_endpoint_saves_and_streams_the_floor`
  failed once in a full `pytest` run on a busy machine and passed on 4 reruns. Suspect: the
  WebSocket frame read right after calibrating can be one published before it (`floor` still null).
- **B5** Tune the game thresholds (balloon hit margin, pose rules, star reach) on real kids: a
  recorded clip through `KIDSAR_SOURCE=video`, or the NUC. So far only synthetic skeletons were used
  (`frontend/display/games/`).
- **B4** Party show keys: bind costume pick, birthday, page flip and cancel once Q6 is decided
  (`frontend/display/main.js`, where `window.kidsar` is set). Blocked on Q6.
- **B3** On-screen adjuster for the floor area when no tags are printed (plan D14/§5.5 fallback).
  Today the uncalibrated fallback is a fixed bottom-35% area (`frontend/display/show/floor.js`).
- **B2** Run the M1a benchmark on the NUC with the real camera (`scripts/camera_benchmark.py`, see
  README "With the real camera"). Moved from ARCHITECTURE.md §13 (was item 8).
- **B1** Set up the PoE switch/NIC for the RVC2 PoE camera on the NUC. Sizes M10 (on-device pose and
  depth). Moved from ARCHITECTURE.md §13 (was item 7).

## Done

- **B9** (PR #18, 2026-12-06) A kid facing away got the front of the head piece. Now a `back_image`
  is drawn when the face points drop out, and the face anchor sits on the head centre. Same PR:
  costumes at the frame edge no longer flicker (presence filter with appear delay, grace and fade).
