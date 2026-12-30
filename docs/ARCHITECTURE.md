# Niños Juegos: AR party game architecture (v2, camera service integrated)

A NUC plugged into a TV and a camera. The camera sees the kids, the NUC detects their bodies, and the TV shows the live video with AR costumes (6 cartoon pups and 6 heroes) drawn on top. For Antonio and Alex's party it also runs the show: kids pick a costume by stepping onto it on the floor, a countdown leads to a birthday animation, and a party photo is shared with parents through a QR code.

## 1. Goals and non-goals

**Goals**
- Live video on the TV with effects that follow the kids' bodies, at a smooth 30 fps and under ~150 ms end to end.
- Works offline on a single NUC. The one exception is party photos, which are uploaded on purpose so parents can download them (D10); the game keeps working if the internet is down.
- Kids pick their own costume by stepping onto it on the floor (D11). A grown-up runs the show from the NUC keyboard; a phone remote comes last.
- A birthday moment: countdown, then a "Feliz cumpleaños Antonio y Alex" animation, then a photo with a QR code to download it.
- Adding a new costume should be a small, self-contained folder (art plus a few lines of config), not a change to the core.
- Safe for kids: live video never leaves the house and is never recorded. Only the party photos are stored, in one private folder (D10).

**Non-goals (for v1)**
- Multiplayer over the internet, recording or sharing video clips, accounts for guests.
- Photorealistic 3D cloth simulation.

## 2. Confirmed inputs

1. **Camera:** Luxonis OAK, **RVC2, PoE**, run by the existing **`my_depthai` camera service** (DepthAI v3, see §2.1). It is already connected. We consume it as a black box over Redis and do not modify it for v1.
2. **NUC:** Intel NUC, Ubuntu 24.04, HDMI to the TV.
3. **Players:** 2 to 4 kids of mixed ages, so multi-person tracking with stable IDs is required from the start.
4. **Controls v1:** keyboard on the NUC. The phone remote is **decided: last** (after the party features and games, omar 2026-12-03); the control WebSocket stays in the design so it is cheap to add.
5. **Art:** the costume set is **6 Bluey and 6 Marvel characters** (omar, 2026-12-03). These are other people's characters and this repo is public, so their art stays out of git (D12): the repo ships original placeholder art, and the real character images live in a local, git-ignored folder on the NUC.

### 2.1 What the camera service actually provides (read from `my_depthai`)

| Fact | Detail | Consequence for this project |
|------|--------|------------------------------|
| Transport | `camera_broker.py` encodes each frame as JPEG and `XADD`s it to the Redis stream `camera_frames` (`MAXLEN ~ 100`). | Our `FrameSource` is a Redis consumer. No DepthAI code in this repo. |
| Message fields (wire format 1, see §2.3) | `camera_id`, `cam_type`, `output_type`, `timestamp` (UTC ISO string), `frame` (JPEG), `shape` (`h,w,c`), `encoding=jpeg`, `is_fallback` (`1`/`0`, optional). Defined by `shared.core.camera_stream` in `tep-shared`. | We filter by `camera_id` + `output_type`, and treat `is_fallback=1` as "camera offline". |
| Outputs | `preview` (NV12, default 300x300), `video` (BGR888p), `fullvideo` (NV12, 4K), `still` (trigger only; the broker skips it). Only `dai.node.Camera`: **no depth, no stereo, no on-device NN** today. | Pose runs on the NUC for v1. Depth and on-device pose become *camera service* features (M5), not assumptions. |
| Rate | Broker loop is rate-limited to `--fps` (default 5; the shipped config uses 3 fps at 4K for inspection). One loop publishes every camera and output serially. | **Must be reconfigured for games**: 1280x720 `video` at 30 fps, `--fps 30`, `--max-stream-length 10`. Needs a benchmark (§7), not an assumption; mind PoE bandwidth (§2.2 F1). |
| Resilience | Health monitor, reconnect with backoff, Redis reconnect, fallback "CAMERA OFFLINE" frames, management UI on `127.0.0.1:5002`. | We do not re-implement reconnect. We only react to `is_fallback` and to a stalled stream. |
| Timestamps | `timestamp` is stamped by the broker at publish time. Device capture time exists in per-frame metadata inside the library but is **not published**. | Latency measured from this field excludes camera exposure and USB time. Adding the device timestamp is a small camera-service change worth making (M1). |
| Stack | `depthai>=3,<4`, Python, Redis. **Confirmed PoE** (gigabit Ethernet, ~940 Mbit/s usable; config uses an IP address). | The link, not the NUC, may be the first bottleneck. See §2.2 bandwidth math. |

**Integration decision (D7): consume over Redis rather than import `CameraManager` directly.**
Redis already isolates the camera's flaky USB/PoE and XLink behaviour in its own process (the benchmark notes show a second XLink connection in one process fails and DepthAI can segfault), so a camera crash cannot take down the game. Cost: one extra copy, one JPEG encode and one decode per frame, roughly 5 to 10 ms at 720p. Fallback if the benchmark says that cost is too high: a `DirectOakCamera` adapter that imports `CameraManager` in-process, behind the same `FrameSource` interface. Nothing else changes.

**Change policy:** the changes below were approved on 2026-12-01 and are in `my_depthai` 0.2.0 (with `tep-shared` 0.3.0). Nothing in this repo depends on them: without them it runs degraded (older frames, no capture time).

Camera-service changes (approved, in `my_depthai` 0.2.0):
1. Config only: game profile `game_720p30_config.json` (`preview`, 1280x720 NV12, 30 fps) and broker flags `--fps 30 --maxlen 10`. See §2.2 for which output type to use over PoE.
2. Small code change: read the newest queued frame instead of the oldest, and pace broker ticks start-to-start (see §2.2, finding F2).
3. Small code change: publish the device capture timestamp in the message (optional `capture_timestamp` field).
4. Later: an optional second stream `camera_depth` (aligned depth) and on-device pose.

**Redis consumption contract (our side)**
- Reader uses `XREAD BLOCK` starting from `$` (new messages only) and **always keeps only the newest message in a batch**, discarding older ones. It never replays the backlog. This implements "always show the newest frame".
- If no message arrives for 1.0 s, or `is_fallback` is set, the display shows the "reconnecting" screen. Recovery is automatic.
- Redis binds to localhost only, no password needed for v1 (privacy rule D6).

### 2.2 Suitability assessment of `my_depthai` for this application

**Verdict: suitable as the camera layer, with three gaps to close before it can drive a 30 fps game. Not suitable as-is for the game's frame rate.** It was built for slow manufacturing inspection, and its strengths (robustness, isolation) matter more to us than its weaknesses, which are all configuration or small changes.

**Strengths for us**
- Self-healing: health monitor, reconnect with backoff, Redis reconnect, "CAMERA OFFLINE" fallback frames. A kids' appliance must recover without a keyboard.
- Process isolation through Redis (the repo's own notes say a second XLink connection in one process fails and DepthAI can segfault).
- Already has the right queue policy: non-blocking device queues of depth 4 that drop the oldest frame.
- Full camera control (exposure, ISO, focus, regions) which we need to lock exposure indoors. Management UI is loopback-only and token-protected.
- Broad test suite (21 test files, hardware-free mocks) and a benchmark script that runs each resolution in its own subprocess.
- DepthAI v3, which supports depth and on-device NN for later.

**Gaps and findings**

| # | Finding | Impact | Fix |
|---|---------|--------|------------------------|
| F1 | **PoE bandwidth.** The `video` output is requested as BGR888p (3 bytes/px). 1280x720x3x30 = ~83 MB/s = **~664 Mbit/s**, about 70% of gigabit and risky next to other traffic. 1080p30 BGR (~1.5 Gbit/s) is impossible. The `preview` output is NV12 (1.5 bytes/px): 720p30 = ~332 Mbit/s. | Wrong output type or size would silently cap fps. | Use `preview` at 1280x720 NV12 (size is configurable), or add an NV12 `video` variant. Confirm with `benchmark.py`/`benchmark_nv12.py`. Keep the camera on a dedicated NIC/switch port. |
| F2 | **Oldest-first read creates standing latency.** `run()` sleeps one frame interval and *then* does work, and only restarts the timer after the work (`last_frame_time` is set at the end). The effective rate is therefore below the camera fps, the depth-4 device queue fills, and `tryGet()` returns the *oldest* of 4 frames: up to ~4 frames (~130 ms at 30 fps) of added, constant delay. This alone would eat the whole latency budget. | Costumes would trail the kids by a visible margin. | Drain the queue and keep the newest frame (small change in `camera_manager`/`base_module`), and fix the timer to be start-to-start. |
| F3 | **Single serial loop.** One thread polls, converts (NV12 to BGR), JPEG-encodes and `XADD`s every camera and output in turn. Fine for one camera at 30 fps (~5-10 ms of work per frame at 720p); a second camera or output would cut the rate. | Limits us to one camera, one output for v1. | Accept for v1. If needed, one publisher thread per camera/output. |
| F4 | **Timestamp is publish time, not capture time.** Device metadata exists in memory but is not published. | We cannot measure or correct true latency. | Add the device capture timestamp to the message. |
| F5 | **Two JPEG hops** (JPEG in the broker, JPEG again in our WebSocket) cost ~10 ms and some quality. | Small. | v1: decode, run pose, re-encode. If the benchmark says it matters, forward the broker JPEG bytes unchanged when no server-side drawing is needed (the browser draws the effects, so this is likely possible). |
| F6 | **No depth, no NN, no pose** in the service (only `dai.node.Camera`). | Pose runs on the NUC. | Expected; later stream `camera_depth` / on-device pose (M5). |
| F7 | **Inspection-oriented defaults** (4K at 3 fps in the shipped config, 3-5 fps broker default). | Wrong out of the box. | Dedicated game profile (config only). |
| F8 | **Coupled to a monorepo `shared` package** (`ConfigLoader`, stream codec). | Resolved: the stream format now lives in the standalone `tep-shared` package and `my_depthai` is packaged (v0.1.3). | See §2.3. |

**Net latency budget implication:** with F2 fixed, the camera-side cost is about one frame interval (33 ms) plus transport. With F2 unfixed, add ~130 ms, so F2 is the single most important change.

### 2.3 Camera stream contract (`tep-shared`, wire format 1)

The Redis message is defined by `shared.core.camera_stream` in the standalone **`tep-shared`** package, the same module `my_depthai`'s broker uses to encode (`encode_frame_message`). It is pure Python, so the vision service depends on `tep-shared` only, not on `mydepthai` (which pulls in DepthAI and OpenCV and runs as its own process).

- **Pins:** `tep-shared @ v0.3.0` in `backend/pyproject.toml`, matching what `mydepthai v0.2.0` is built against. Bump both together. The format has a version, `WIRE_FORMAT_VERSION = 1`, which is not sent on the wire; our codec refuses to import if the pinned library reports another version.
- **Seam:** `backend/kidsar/capture/camera_stream_codec.py`, single function `decode(fields) -> CameraFrameMessage`. It calls the library's `decode_frame_message` and `parse_frame_timestamp`, then maps to our own dataclass. Nothing else in this repo reads raw Redis fields.
- **`CameraFrameMessage` (ours):** `camera_id`, `cam_type`, `output_type`, `width`, `height` (from `shape`), `jpeg`, `t_publish` (aware UTC), `t_capture` (device capture time, or `None`), `is_fallback`.
- **Stricter than the library:** the library never raises and fills defaults; we raise `ValueError` for no frame bytes, a missing or invalid timestamp, or a non-JPEG encoding, so the reader drops that message. A missing `is_fallback` means a real frame.
- **Contract test:** `tests/test_codec.py` decodes a fixture recorded from the library's encoder and messages built live by the pinned encoder, and fails if the field set changes.
- **Stream and tuning names:** stream name `camera_frames`, camera id and output type are settings in our `config.py` (`CAMERA_STREAM`, `CAMERA_ID`, `CAMERA_OUTPUT`), not constants.
- **Capture time:** `tep-shared` 0.3.0 adds the optional `capture_timestamp` field (still wire format 1) and `my_depthai` 0.2.0 sends it. The codec maps it to `t_capture`; `None` on fallback frames and older brokers, in which case latency falls back to publish time.

## 3. System overview

```
 Luxonis OAK camera (PoE, DepthAI v3)
     │
     ▼
┌─────────────────────────── NUC (one machine) ───────────────────────────┐
│  Camera service  (my_depthai, existing, separate process)               │
│  camera_broker.py ──JPEG──▶ Redis stream "camera_frames" (localhost)    │
│                                  │                                      │
│                                  ▼                                      │
│  Vision service (Python, this repo)                                     │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────┐  ┌────────────┐   │
│  │ RedisCamera │─▶│ Pose / person│─▶│ Tracker       │─▶│ Publisher  │   │
│  │ (FrameSource│  │ model (ONNX) │  │ (stable IDs,  │  │ (WebSocket)│   │
│  │  newest only│  └──────────────┘  │  smoothing)   │  └─────┬──────┘   │
│  └─────────────┘                    └───────────────┘        │          │
│                          frame JPEG + people JSON, same msg  │          │
│                                                              ▼          │
│  Display app (Chromium kiosk, fullscreen on the TV)  ◀───────┘          │
│  ┌──────────────────────────────────────────────────────────────┐       │
│  │ Canvas/WebGL: draw video, then run the active Effect on the  │       │
│  │ tracked people (hat on head, cape on shoulders, ...)         │       │
│  └──────────────────────────────────────────────────────────────┘       │
│                                                                         │
│  Control app (web page, opened from phone/tablet)  ──▶ same server      │
└─────────────────────────────────────────────────────────────────────────┘
        │ HDMI
        ▼
       TV
```

Four processes, one machine: the **camera service** (`my_depthai`, owns the device), the **vision service**, the **display app** (a web page shown fullscreen), and the **control app** (another web page, used from a phone). Redis is the only link between camera and vision.

## 4. Key decisions

| # | Decision | Why | Alternative rejected |
|---|----------|-----|----------------------|
| D1 | **Split perception (Python) from rendering (browser).** | Python has the best model runtimes (OpenVINO/ONNX) for the NUC's Intel GPU. The browser has the best tools for fast 2D/3D drawing, and art people already know them. A clean JSON boundary lets us swap either side. | All-in-one browser app with MediaPipe JS: simpler, but weak on multi-person tracking, harder to tune on a NUC, and locks us to one model stack. |
| D2 | **Video frame and body data travel in the same WebSocket message.** | The effect is always drawn on the exact frame it was computed from, so costumes never lag or drift against the video. | Sending video via WebRTC and landmarks separately: needs sync logic and adds complexity for no gain on localhost. |
| D3 | **Effects are plugins** (a folder with `manifest.json`, art, and an optional `effect.js`). | Kids' favourites come and go. Most costumes are just "attach this image to that body point", which needs no code. | Hard-coding each costume. |
| D4 | **Pose model: MediaPipe Pose or MoveNet, exported to ONNX/OpenVINO, behind a `PoseEstimator` interface.** | Both are small and fast on CPU/iGPU. The interface lets us benchmark and swap. | A heavy model (e.g. YOLO pose large): more accurate but risks missing the frame budget on a NUC. |
| D5 | **Pose first, segmentation later.** | Costumes (hats, capes, masks) only need keypoints. Background replacement and "player cut-out" games need a person mask, which we add as an optional second model. | Starting with segmentation: more costly, not needed for the first fun result. |
| D6 | **Local only, no persistence.** | Child privacy. The server binds to the LAN only and stores no frames. | n/a |
| D7 | **Consume the camera over Redis (existing `my_depthai` broker).** See §2.1. | Reuses a tested, self-healing service; process isolation from DepthAI crashes; zero changes to start. | Importing `CameraManager` in-process: ~5-10 ms faster, but a camera fault can crash the game. Kept as a documented fallback adapter. |
| D8 | **Pose at 15 fps with costumes gliding between results; video at 30 fps** (`KIDSAR_POSE_FPS=15`, `KIDSAR_POSE_GLIDE=1`, `kidsar/timing.py`). Picked by omar on 2026-12-03 from side-by-side renders of 10/15/20/30 fps, hold vs glide. | Looked as smooth as running the model on every frame, at half the CPU; even 2-frame cadence (20 fps into 30 gives an uneven 2-1-2-1 hold that reads as jitter). Model runs in its own thread so video never waits on it. | Every frame (30 fps): smoothest data but no CPU headroom (~21 fps achieved on a 4-core test machine). Hold without glide: visible hopping at 10-20 fps. |
| D9 | **Latest-frame-wins everywhere**: Redis reader, pipeline and WebSocket all drop stale frames. | Latency stays bounded when any stage is slow; a laggy costume is worse than a skipped frame. | Queues with back-pressure: smoother in theory, unbounded delay in practice. |
| D10 | **Party photos: composited in the browser, saved on the NUC, uploaded to a shared cloud folder, QR code links to the photo.** The display canvas already holds video + costumes + animation, so the photo is exactly what the kids saw. The NUC keeps a local copy first; the upload runs in the background and the QR appears once a link exists. Proposed: a Google Drive folder owned by omar, one unlisted "anyone with the link" file per photo. If the upload fails (no internet), the QR points to the NUC's own page on the home Wi-Fi instead. | Parents scan and download with no app and no account. A local copy means no photo is lost to a flaky connection. | Local-only gallery: private, but parents must join the home Wi-Fi. Email/WhatsApp: needs each parent's contact. |
| D11 | **Costume pick on the floor.** A key starts a countdown; character icons are drawn as an underlay on the floor area of the TV image (the mirrored camera view), in a grid of 6 tiles (one page = Bluey, another = Marvel; a key flips pages). When the countdown ends, each kid gets the costume of the tile under their feet (midpoint of the ankle keypoints; hips as fallback if ankles are hidden). | Uses the pose we already have, no extra hardware, and kids love stepping on things. 6 tiles fit a 720p floor; 12 would be too small to stand on. | 12 tiles at once (too small). Pointing with a hand (harder for little kids). |
| D12 | **Character art outside the repo.** Effects load art from `frontend/effects/<name>/` (placeholders, committed) or, if present, from a git-ignored `assets/private/<name>/` folder with the same file names. | Bluey and Marvel art belongs to their owners; a private party is fine, a public AGPL repo is not the place for it. | Committing the art: easy, but publishes it. |
| D13 | **Threads push to their own branch and open PRs without asking; merging, pushing to `main` and deleting data need omar's explicit go-ahead.** Approved by omar on 2026-12-04 (Q7, option B). | Keeps work moving while omar is away; a PR cannot change `main` until he merges it. | Pausing before every push or PR (safest, but stalls work while he is away). |
| D14 | **Floor calibration with ArUco tags.** At setup, 4 printed tags (OpenCV `DICT_4X4_50`, ids 0-3, ~15 cm) are laid at the corners of the play area and a calibrate action (`POST /api/floor/calibrate`; a key once Q6 is decided) runs a one-shot detection. Their centres give a homography between the camera image and the floor plane, saved to `/etc/kidsar/floor.json`; the tags can then be picked up. Floor tiles (D11) and floor games are defined in floor coordinates and drawn warped into the image, so they look painted on the floor with correct perspective, and a kid's feet (ankle keypoints) are mapped onto the floor through the same homography. Recalibrate if the camera moves. | ArUco is built into OpenCV (≥4.7, `cv2.aruco.ArucoDetector`), takes ~2 ms at 720p, and gives exact floor geometry with paper and tape. | Hand-dragging the floor area on screen (the fallback if no tags are printed). Depth-based floor plane fit (M10, needs the depth stream). |
| D15 | **Magic props with ArUco tags.** A tag (ids 10-29, ~10-15 cm, printed matte and glued on both sides) on a cardboard prop. The vision service detects tags every pose run (same frames, so they glide with the costumes, D8) and adds a `props` list to the stream header; the display draws the prop's art on the tag's 4 corners (a shield on the shield, Mjölnir on the hammer, a wand with sparkles). Each prop is owned by the kid whose wrist is nearest, so effects can react ("thunder when the hammer goes up"). Lost tags (fast swings blur them) are held for ~0.3 s and then fade. | Cheap, robust and fun: any cardboard shape becomes a character prop, and the costume art system (D3, D12) is reused for prop art. | Detecting real toys with a trained model: much more work and less reliable. |
| D16 | **Party date: February 1, 2027** (Q4). M4-M7 must be done and tried on the NUC by mid-January; the Drive sign-in (D17) is redone in the week before. Approved by omar on 2026-12-05. | omar's answer to Q4. | See Q4 in §13. |
| D17 | **Party photos go to a Google Drive folder owned by omar** (Q2, option A), one "anyone with the link" file per photo; `KIDSAR_PHOTO_SHARE=drive` is the NUC default. The Google sign-in expires after ~7 days while the app is in Testing: redo it in the week before the party (`docs/PHOTO_SHARING.md`). Approved by omar on 2026-12-05. | omar's answer to Q2. | See Q2 in §13. |
| D18 | **No photo downloads over the home Wi-Fi** (Q10, option C). The server stays on 127.0.0.1; the `lan` share mode stays in the code but is not used. If the internet is down, photos are still saved on the NUC and the TV says so (no QR). Approved by omar on 2026-12-05. | omar's answer to Q10. | See Q10 in §13. |
| D19 | **Party show keys** (Q6, option A), on by default: `C` costume pick, `Space`/`PageDown` flip the floor page during the pick, `B` birthday, `P` photo (D23), `J` games (D24), `F` calibrate floor, `Esc` back to live, `H` help. One table: `frontend/display/keymap.js`. Approved by omar on 2026-12-05. | omar's answer to Q6. | See Q6 in §13. |
| D20 | **The 12 characters** (Q1, option A): Bluey, Bingo, Bandit, Chilli, Muffin, Socks; Spider-Man, Iron Man, Captain America, Hulk, Thor, Black Panther. Floor page 1 = Bluey family, page 2 = Marvel. Approved by omar on 2026-12-05. | omar's answer to Q1. | See Q1 in §13. |
| D21 | **Character art: simple drawn art** (Q3, option B). The repo ships original costume pieces per slot (colours and shapes, no likenesses of the characters: the repo is public, D12); recognisable character images, if wanted, go in the git-ignored `assets/private/<name>/` folder with the same file names. Approved by omar on 2026-12-05. | omar's answer to Q3. | See Q3 in §13. |
| D22 | **Default pose model: YOLO26n-pose** (Q12, option A), NMS-free export. YOLO11n-pose stays selectable with `KIDSAR_POSE_MODEL`. Still to confirm before the party on a clip of the kids and on the NUC (backlog). Approved by omar on 2026-12-05. | omar's answer to Q12. | See Q12 in §13. |
| D23 | **Photo any time** (Q5, option B): `P` runs a 3-2-1 countdown and takes a photo (same save, upload and QR path as the birthday photo). Approved by omar on 2026-12-05. | omar's answer to Q5. | See Q5 in §13. |
| D24 | **Games at the party: balloons, poses, stars** (Q11, option A), after M4-M7. `J` starts the next game in that order, `Esc` stops it. Try each once with the kids before the party. Approved by omar on 2026-12-05. | omar's answer to Q11. | See Q11 in §13. |
| D25 | **Magic props: two, after the party features** (Q8, option A): a round shield and a hammer (D15, M8). Approved by omar on 2026-12-05. | omar's answer to Q8. | See Q8 in §13. |
| D26 | **Floor tags are picked up after calibrating** (Q9, option A); lay them again and press `F` if the camera moves. Approved by omar on 2026-12-05. | omar's answer to Q9. | See Q9 in §13. |
| D27 | **Neutral slot names in the repo** (omar, 2026-12-06): the 12 slots are `celeste`, `coral`, `nube`, `canela`, `lila`, `pecas` (pups) and `saltarin`, `robotin`, `capitan-sol`, `gigante-roca`, `guerrero-trueno`, `jaguar` (heroes), with matching labels. No character names in code, manifests or tests. Party-only character art still goes in `assets/private/<slot>/` (D12); an original, commercial-use set with the same slot names lives outside git too. Earlier rows (D20, Q1) keep their wording as history. |
| D28 | **Command cards use square tags, not QR codes** (Q13, option A): ArUco `DICT_4X4_50`, ids 30-49, ~17 cm, with a big picture and name on the card. Table: `backend/kidsar/tags/cards.py`; print with `scripts/print_cards.py`. Still to confirm with the real camera. Approved by omar on 2026-12-30. | A moving QR was only read within ~2 m in a 720p simulation; the tag was read at 3.4 m while moving, and the reader was already in the project. | See Q13 in §13. |
| D29 | ~~The rectangular birthday sign hangs behind the kids~~ (Q14, option A). **Replaced the same day by D33:** omar meant a picture frame, not a sign. | Kept as history. | See Q14 in §13. |
| D30 | **Four full backgrounds, drawn as original scenes** (Q15, option A): a sunny garden with party tables, a beach with sandcastles, a night city from a rooftop, a space base. No characters, props or places from the shows. Drawn 2026-12-30: `frontend/display/backgrounds/*.svg`, made by `scripts/make_party_art.py`; not shown in the game yet; they join the `N` key once the cut-out works. Go or no-go on January 17, after the cut-out is tried on the NUC. Approved by omar on 2026-12-30. | omar's answer to Q15. | See Q15 in §13. |
| D31 | **A card must be held for 1 second** (Q16, option A) while a ring fills, then leave the picture before it works again. During a countdown or a game only the stop card works. No unlock card; a grown-up keeps the cards. The birthday animation has no card, only `B`. Logic: `frontend/display/cards.js`. Approved by omar on 2026-12-30. | omar's answer to Q16. | See Q16 in §13. |
| D32 | **Keys for the new commands** (Q17, option A): `G` balloons, `O` poses, `E` stars, `L` birthday picture frame, `N` next background. `J` still goes to the next game. Approved by omar on 2026-12-30. | omar's answer to Q17. | See Q17 in §13. |
| D33 | **The birthday "rectangle" is a picture frame** (omar, 2026-12-30: "a rectangle around the edges with the centre cut out, but not so square, make it fun looking like a themed picture frame"). A border around the whole screen with an uneven inner edge and "Antonio y Alex" on a ribbon, in front of the video, so it needs no people cut-out. Three original designs in `frontend/display/frames/`: `puppies`, `heroes`, `cake`; choosing between them is D34. Code: `frontend/display/show/frame.js`. | omar's correction of Q14. | A sign along the top edge or behind the kids (D29). |
| D34 | **All three picture frames are background choices** (Q18; omar, 2026-12-30: "add them as choices for background"). `N` goes through puppies, superhero kids, cake, off; `L` turns the current one off and on; each frame has its own card (36, 41, 42), and showing it again turns it off. The game starts with `frame` in `party.json` (`puppies`; `off` for none). Photos show whatever is on, so off means no frame in photos; the birthday photo then keeps the names as a small title at the top. The four full scenes join `N` and get cards 37-40 once the cut-out works (D30). | omar's answer to Q18, plus a default and an off that also covers photos. | One fixed frame; a frame in every photo even when off. |
| D35 | **Extra art is imported as a pack** (omar, 2026-12-30: another agent makes more costumes, backgrounds and frames, "so we can simply import them into the app"). `scripts/import_art.py` checks a folder or zip and installs it into the git-ignored `assets/private/`; layout in `docs/ART_PACK.md`. It adds to the built-in art and never replaces it. The pack is treated as untrusted: nothing is unpacked to a path it chose, only PNG and JSON are read, pictures are saved again, and a manifest cannot name a script. One problem stops the whole import unless `--skip-bad`. Code: `backend/kidsar/art_pack.py`. | Art from outside should need no code change, and a broken file should show up before the party. | Copying files by hand into `assets/private/`. |

## 5. Components

### 5.1 Vision service (`backend/`, Python 3.12, FastAPI + uvicorn)

Runs a loop in a worker thread and exposes a small server.

| Module | Responsibility |
|--------|----------------|
| `capture/` | `FrameSource` interface: `latest() -> Frame(image, t_capture, camera_id, offline: bool)`. Implementations: **`RedisCamera`** (primary; consumes the `my_depthai` stream, §2.1), `DirectOakCamera` (fallback, imports `CameraManager`; only if the benchmark requires it), `UvcCamera` (generic webcam), `VideoFile` (replay a clip), `Synthetic` (moving dummy skeleton, so the UI can be built with no camera). |
| `vision/` | `PoseEstimator` interface returning per-person keypoints. Implementations: `OnnxPose` (real), `FakePose` (tests). Optional `Segmenter` later. |
| `tracking/` | Assigns a stable ID to each kid across frames, smooths keypoints (One-Euro filter) to stop jitter, drops people who leave. |
| `pipeline.py` | Runs capture → estimate → track; drops frames if inference falls behind (always show the newest frame, never queue). Reports timing per stage. |
| `server.py` | Serves the web apps, the WebSocket endpoints and a health/metrics endpoint. Holds shared state (active effect, settings). |
| `protocol.py` | Typed message schemas (single source of truth, see §6). |

### 5.2 Display app (`frontend/display/`, plain ES modules, no build step at first)

- Opens the WebSocket, decodes each frame (`createImageBitmap`), draws it mirrored, then calls the active effect's `draw()`.
- Fullscreen in Chromium kiosk mode; hides the cursor; shows a small "no camera / reconnecting" screen instead of crashing.
- Optional corner overlay with fps/latency for debugging (hidden by default).

### 5.3 Control app (`frontend/control/`)

- Mobile-friendly page: big buttons for costume choice, a "random" button, mirror on/off, quit game.
- Talks to the same server. No login; only reachable on the home network.

### 5.4 Effects (`frontend/effects/<name>/`)

```
effects/mario-cap/
  manifest.json   # name, thumbnail, anchors
  cap.png
  effect.js       # optional, for custom behaviour (sparkles, jump coins, ...)
```

A declarative `manifest.json` handles the common case: "attach `cap.png` to the head, scale by head size, rotate with shoulder tilt". Anything fancier exports `{ init(ctx), draw(ctx, people, t), dispose() }`.

Planned effect types, in build order:
1. **Attachments:** caps, masks, capes, capes tied to shoulders (sprite anchored to keypoints).
2. **Reactive effects:** coins when a kid jumps, power-up glow when both arms go up, fire when they punch.
3. **Games:** pop balloons with your hands, "floor is lava" (needs segmentation), dance-pose matching.

### 5.5 Party show (`frontend/display/show/`)

A small state machine in the display app (`show.js`), driven by keys once Q6 is decided (later by the phone). Built 2026-12-04; until Q6, start it from the browser console (`kidsar.show.pick()`, `.birthday()`, `.cancel()`) or with `?demo=pick` / `?demo=birthday`. Letters below are the Q6 proposal, not bound yet:

```
live ──C──▶ costume pick (countdown 5-4-3-2-1, floor tiles) ──▶ live, everyone dressed
live ──B──▶ birthday (countdown 3-2-1 ▶ "¡Feliz cumpleaños Antonio y Alex!" animation
               ▶ photo taken 5 s in ▶ QR code ~20 s, or "¡Foto guardada!" ~4 s) ──▶ live
Esc: back to live from anywhere
```

- **Countdown:** big numbers with a beep, shared by both flows.
- **Animation:** confetti, balloons and fireworks over the live video, title text bouncing in, 6 s. Drawn on the same canvas so it lands in the photo too. Just before the photo the title shrinks away and the picture frame (D33) comes in with the names, and balloons only rise along the sides, so faces stay clear. Names, message and timings are in `frontend/display/show/party.json`, not in code.
- **Photo:** the display canvas is snapshotted (`canvas.toBlob`, JPEG) and sent to `POST /api/photo`; the server saves it first (`kidsar/photos.py`, `KIDSAR_PHOTO_DIR`), then, if an uploader is configured, uploads in the background. The display polls `GET /api/photo/<id>` and draws the QR from `GET /api/photo/<id>/qr.svg` (made on the NUC, no network needed) once a share link exists. No uploader ships yet (Q2, Q10), so today the TV says "¡Foto guardada!".
- **Floor tiles:** the play area found by floor calibration (D14; without it, the bottom ~35% of the image; an on-screen adjuster is backlog B3) is split into 6 tiles in floor coordinates and drawn semi-transparent under the kids, warped to the floor's perspective. Each kid's tile is highlighted live while the countdown runs, so they can see what they will get.

### 5.6 Tags (`backend/kidsar/tags/`)

- `floor.py` (built): one-shot detection of the 4 corner tags in any order, sorted into a play-area quad, saved to `KIDSAR_FLOOR_FILE` and sent with every frame. The display builds the perspective mapping from the quad (`frontend/display/show/floor.js`), mirrored for the TV.
- `props.py`: per-frame tag detection, prop pose (4 corners, centre, angle, size), short hold when lost, nearest-wrist owner.
- `cards.py` (built, reading only): command cards in view (D28), read in their own thread `KIDSAR_CARD_FPS` times a second (0 = off) and sent as `cards` in the stream header. `frontend/display/cards.js` turns them into commands (D31).
- `scripts/print_cards.py` (built): printable A4 cards for the commands that exist today.
- `scripts/print_tags.py` (built, floor tags only): printable A4 PDF, one 15 cm tag per page. Prop tags (10-29) come with M8.

### 5.7 Games (`frontend/display/games/`)

Prototype built 2026-12-05 (M9, first part). Three cooperative games for small kids, placeholder art
drawn with canvas shapes (no image files, nothing copyrighted), sounds made with WebAudio (no files).
The costumes stay on while playing. Every game: 3-2-1 intro with its name and a one-line hint, a
60 s round with a shared score and a timer in the top right, then "¡Bravo! N globos" for 6 s and
back to live. Nobody loses: there is one team score, and missed targets just go away.

| Game | id | How it plays | Uses |
|------|----|--------------|------|
| ¡Revienta los globos! | `balloons` | Balloons float up; touch one with a hand to pop it. | wrists |
| ¡Copia la pose! | `poses` | A stick-figure card shows a pose (arms up, star, one hand up, hands on head, hands on hips); each kid who holds it 0.4 s gets stars around the head; next pose when everyone in view did it, or after 8 s. | shoulders, hips, wrists, nose; thresholds scale with each kid's torso, so they work for any height |
| ¡Pisa las estrellas! | `stars` | 3 stars on the floor; step on one to collect it, a new one appears away from the kids. | ankles mapped onto the floor (D14 calibration, else the bottom-35% fallback) |

- `games.js` is the runner (intro, play, result) and, like `show.js`, has no DOM, so the whole flow
  is unit-tested in Node (`frontend/tests/games.test.mjs`). Each game exposes `update(t, people,
  {aspect, map})` and `drawUnder`/`drawOver`; adding one is a new file plus a line in `GAMES`.
- A party show moment (costume pick, birthday) and a game never run together: starting one stops
  the other.
- Not bound to keys yet (Q6, Q11). Start with `?demo=balloons|poses|stars`, or
  `kidsar.games.start("balloons")` / `kidsar.games.stop()` in the browser console.
- Tested only on synthetic stick figures so far. Thresholds (hit margin, pose rules, star reach)
  need a check with real kids on the recorded clips or the NUC.

## 6. Interface contract (vision service ⇄ browser)

WebSocket `/ws/stream` binary message: `[4-byte big-endian header length][JSON header][JPEG bytes]`.

```jsonc
// header
{
  "v": 1,
  "frame_id": 1042,
  "t_capture_ms": 1731880000123,
  "width": 1280, "height": 720,
  "people": [
    {
      "id": 3,                       // stable track ID
      "score": 0.91,
      "bbox": [0.31, 0.10, 0.52, 0.95],         // normalized x0,y0,x1,y1
      "keypoints": [ { "x": 0.42, "y": 0.18, "c": 0.97 } /* ...17 or 33 points, normalized */ ]
    }
  ],
  "props": [ { "tag": 12, "kind": "hammer", "corners": [[0.41,0.30],[0.47,0.31],[0.46,0.37],[0.40,0.36]], "owner": 3 } ],  // D15
  "floor": { "quad": [[0.30,0.50],[0.75,0.50],[0.95,0.97],[0.08,0.97]] },  // D14: back-left, back-right, front-right, front-left (camera image); null if not calibrated
  "cards": [ { "tag": 31, "name": "photo", "corners": [[0.52,0.40],[0.56,0.40],[0.56,0.47],[0.52,0.47]] } ],  // D28: command cards in view (camera image)
  "camera_offline": false,           // true when the broker sent a fallback frame; no people then
  "timing_ms": { "redis_decode": 6, "pose": 14, "track": 1, "age_at_publish": 55 }
}
```

Keypoints use one fixed topology (COCO-17 as the common subset), with named indices exported to the frontend so effects say `K.NOSE`, `K.LEFT_SHOULDER` instead of numbers.

WebSocket `/ws/control` JSON messages: `set_effect`, `set_setting`, `state` (server → all clients, so phone and TV stay in sync).

Other endpoints: `GET /` (display), `GET /control`, `GET /health`, `GET /metrics`, `POST /api/photo` (JPEG body, returns `{id}`), `GET /api/photo/<id>` (`{status: saving|uploading|ready|local_only, url}`), `GET /photos/<id>` (local fallback download page).

## 7. Performance budget (target 30 fps, ≤150 ms glass-to-glass)

| Stage | Budget |
|-------|--------|
| Camera exposure + transport to NUC | ~40 ms (largely fixed by the camera) |
| Broker JPEG encode + Redis hop + our decode | ≤ 10 ms (720p; to be measured) |
| Pose inference (720p downscaled to model size) | ≤ 20 ms per run, at 15 runs/s (D8), in its own thread |
| Glide delay (video held so costumes can blend toward the next result) | ~67 ms = one model interval at 15 fps |
| Tracking + smoothing | ≤ 2 ms |
| JPEG encode + WebSocket (localhost) | ≤ 8 ms |
| Browser decode + draw effects | ≤ 10 ms |
| TV display | ~20–50 ms (turn on "Game Mode" on the TV) |

**Latency levers (D8).** Gliding costs one model interval of delay on the whole picture. If glass-to-glass feels laggy on the TV: raise the model rate (20 fps = 50 ms delay, needs ~2x the CPU of 10), turn glide off (`KIDSAR_POSE_GLIDE=0`, no delay, costumes hop), or retune the camera frame rate in the `my_depthai` game profile, since a higher camera fps shortens exposure + transport and the hold/glide steps (omar's note, 2026-12-03). Keep the model rate an even divisor of the camera rate (15 of 30, 20 of 60) so the cadence stays even.

Rules to keep this: capture at 720p, run the model on a smaller copy; always process the latest frame and drop the rest; inference on OpenVINO (Intel iGPU) if CPU is not enough; measure every stage and expose it in `/metrics`. **First task of M1 is a benchmark of the camera service at 720p/30** (reusing `benchmark.py` for the camera side, plus a Redis round-trip script here): achieved fps, stream-to-consumer latency, JPEG quality vs. size. Its result decides D7 (Redis vs direct) and the model choice.

## 8. Repository layout (proposed)

```
.
├── README.md
├── docs/
│   ├── ARCHITECTURE.md
│   └── ADDING_AN_EFFECT.md        (later)
├── backend/
│   ├── pyproject.toml
│   ├── kidsar/
│   │   ├── capture/  (redis_camera.py, synthetic.py, ...)  vision/  tracking/
│   │   ├── pipeline.py  server.py  protocol.py  config.py
│   └── tests/
├── frontend/
│   ├── display/        # TV page
│   ├── control/        # phone page
│   ├── shared/         # protocol decoding, keypoint names, drawing helpers
│   └── effects/        # one folder per costume/game
├── models/             # downloaded model files (git-ignored, fetched by a script)
├── deploy/
│   ├── camera-broker.service   # systemd: runs my_depthai broker (+ redis-server dependency)
│   ├── kidsar.service          # systemd: vision service, After=camera-broker.service
│   ├── kiosk.sh                # launch Chromium fullscreen on the TV (login autostart)
│   ├── kidsar-kiosk.desktop    # GNOME autostart entry that runs kiosk.sh
│   └── *.env                   # defaults copied to /etc/kidsar/
└── scripts/            # setup-nuc.sh, download-models.sh, benchmark.py
```

## 9. Deployment on the NUC

- Ubuntu 24.04, Python venv, install with one `scripts/setup-nuc.sh`. It installs `redis-server` (bound to 127.0.0.1), the Movidius udev rule, and `my_depthai` (pinned git ref, `pip install -e`).
- Start order: `redis-server` → `camera-broker` → `kidsar` (vision) → kiosk. Each unit restarts on failure; the vision service tolerates the camera being absent.
- `systemd` unit starts the vision service on boot; autologin + `kiosk.sh` opens Chromium fullscreen at `http://localhost:8000/` on the TV output.
- The phone opens `http://<nuc-name>.local:8000/control`.
- Updates: `git pull && systemctl restart kidsar`.
- Step-by-step install and test: [NUC_SETUP.md](NUC_SETUP.md).

## 10. Testing strategy

- **No hardware needed:** `Synthetic` camera + `FakePose` run the entire stack on any laptop and in CI.
- **Unit tests:** tracker (ID stability, smoothing), protocol encode/decode, effect manifest validation.
- **Recorded clips:** a few short videos of the kids (kept local, never committed) replayed through `VideoFile` to tune models and effects reproducibly.
- **On-device benchmark:** `scripts/benchmark.py` prints per-stage latency on the actual NUC.

## 11. Risks

| Risk | Mitigation |
|------|------------|
| Pose model misses small kids, kids close together, or partial bodies | Test with the real kids early; keep the `PoseEstimator` swappable; effects fall back gracefully when a keypoint is missing. |
| Jitter makes costumes shake | One-Euro filter in the tracker, tunable per effect. |
| A kid who leaves and comes back gets another kid's costume | Re-ID after the tracker (`kidsar/tracking/reid.py`): clothing-colour signature, gallery kept 10 min (`KIDSAR_REID_TTL_S`, 0 = off). Unsure matches get a new ID rather than someone else's. Fails for kids dressed alike; a small re-ID model (OSNet) is the next step, untested. |
| Latency feels laggy on the TV | Measure each stage, TV Game Mode, always drop stale frames. |
| Camera service tuned for inspection (3-5 fps, 4K) rather than games | Dedicated game config (720p/30), benchmark first (§7); keep `DirectOakCamera` as fallback. |
| Redis stream backlog makes video lag | Reader jumps to newest message, `MAXLEN` ~10, alert via `age_at_publish` in `/metrics`. |
| Broker publishes cameras serially in one loop, so a second camera could cut fps | One camera for v1; revisit before supporting two. |
| Camera auto-exposure/auto-framing fights us | Lock exposure and framing in camera settings; document the recommended setup. |
| Privacy | Live video local only and never recorded, bind to LAN. The only outbound call is the photo upload (D10), to one private folder; links are unlisted; photos deleted from the cloud after the party (e.g. 30 days). |
| Party Wi-Fi or internet is down | Photos are saved on the NUC first; the QR falls back to the NUC's own page; upload is retried later. |
| Kids crowd one tile, or feet are hidden | Tile picked from ankles, hips as fallback; a kid with no tile keeps their current costume; tiles are big (6 per page). |
| Prop tags blur or get covered during fast swings | Big tags (10-15 cm) on both sides, matte paper, short hold-and-fade; props are decoration, never required to play. |
| Floor calibration lost when someone bumps the camera | Calibration is one key press; the display shows a warning when the saved floor tags no longer line up (checked at start-up if tags are still visible). |
| Costume art quality (12 characters) | Placeholders first so the flow works; real art dropped into `assets/private/` without code changes. Tune offsets on a clip of the real kids. |

## 12. Proposed milestones

Updated 2026-12-03 (omar): party features come first, phone remote last.

1. **M0, skeleton:** done (PR #2).
2. **M1a, camera link + benchmark:** done (PR #3); NUC benchmark with the real camera still to run.
3. **M1b, pose + tracking:** YOLO11n-pose, tracker, 15 fps glide (PR #6).
4. **M2, costume system:** manifest-driven attachments, keyboard switching (PR #4, 5 placeholder costumes).
5. **M3, NUC appliance:** setup script, systemd units, kiosk (PR #5). Follow-up: install the `pose-openvino` extra and the pose model.
6. **M4, costume pack:** 6 Bluey + 6 Marvel costumes as effect folders, art loaded from `assets/private/` (D12), placeholders in git. Two pages of 6 for the picker.
7. **M5, floor calibration + costume picker:** first the ArUco floor calibration (D14, printable tags) with the on-screen fallback; then the picker: key starts a countdown, perspective-correct floor tiles, each kid gets the tile they stand on (D11, §5.5).
8. **M6, birthday moment:** shared countdown, "¡Feliz cumpleaños Antonio y Alex!" animation (confetti, balloons, fireworks), names in config.
9. **M7, party photo + QR:** snapshot at the end of the animation, save on the NUC, upload to the shared folder, QR on screen, local fallback (D10).
10. **M8, magic props:** ArUco props (D15): Captain America shield, Mjölnir, and more from the 12 characters; prop art on the tag, owner by nearest wrist, simple reactions (sparkles, thunder).
11. **M9, games:** reactive effects (coins on jump, glow with arms up), floor games using the calibrated floor (floor is lava, stepping stones), then segmentation games. Prototype of three games built 2026-12-05 (§5.7): balloons, copy the pose, floor stars.
12. **M10, camera-side upgrades (in `my_depthai`):** aligned depth stream, optional on-device pose.
13. **M11, phone remote:** control page and `/ws/control`; the same actions as the keys (costume pick, birthday, photo).

M4 to M7 are what the party needs, M8 props if time allows. M5 and M6 can be built in parallel (both need only the countdown); M7 needs M6; M8 needs only M1b and the art system, so it can start any time.

## 13. Decisions needed from you

How to answer: reply by number (e.g. "Q1 recommended, Q4 B"). A recommendation is not an approval;
rows stay `⬜` until you answer. Rules: `CLAUDE.md`, "Decision gate". Camera/NUC to-dos that used
to be listed here (PoE setup, NUC benchmark) moved to `docs/BACKLOG.md` (B1, B2).

| ID | Decision | Recommended | Status |
|----|----------|-------------|--------|
| Q1 | Which 12 characters (6 Bluey + 6 Marvel)? | A: the list below | ✅ approved — A (the proposed list) (D20) |
| Q2 | Where do party photos go? | A: Google Drive folder owned by omar | ✅ approved — A (Google Drive folder owned by omar) (D17) |
| Q3 | Who provides the character art? | Open, depends on your time | ✅ approved — B (simple drawn art) (D21) |
| Q4 | Party date (sizes the order and scope of M4 to M7) | n/a, a fact only you have | ✅ approved — February 1, 2027 (D16) |
| Q5 | Photo moment: end of birthday animation only, or also a "take photo" key? | B: both | ✅ approved — B (also a photo key any time) (D23) |
| Q6 | Keyboard keys for the party features | A: the proposal below | ✅ approved — A (proposed keys) (D19) |
| Q7 | Do threads stop before pushing or opening a PR? | B: stop only for merge, `main`, deletes | ✅ approved — B (D13) |
| Q8 | Which magic props, and are they needed for the party? | A: shield + Mjölnir, after the party features | ✅ approved — A (shield + hammer, after the party features) (D25) |
| Q9 | Floor tags: picked up after calibration, or left under a mat? | A: pick them up | ✅ approved — A (pick the tags up) (D26) |
| Q10 | Can parents' phones fetch photos from the NUC over the home Wi-Fi? | A: yes, photos only, separate port | ✅ approved — C (no local downloads) (D18) |
| Q11 | Which games go to the party, and how do they start? | A: all three, one key cycles them | ✅ approved — A (all three, one key cycles) (D24) |
| Q12 | Switch the default pose model to YOLO26n-pose? | A: switch now, confirm on a clip of the kids | ✅ approved — A (switch to YOLO26n-pose now) (D22) |
| Q13 | What is printed on the command cards: QR codes or square tags? | A: square tags with a big picture | ✅ approved — A (square tags) (D28) |
| Q14 | Where does the rectangular birthday sign go? | A: behind the kids, top edge as fallback | ✅ approved — A, then replaced by omar the same day: a picture frame (D33) |
| Q15 | Which 4 full backgrounds? | A: garden, beach, night city, space base (original scenes) | ✅ approved — A (the four suggested scenes) (D30) |
| Q16 | What stops a card from firing by accident? | A: hold 1 s, then the card must leave the picture | ✅ approved — A (hold for 1 second, no unlock card) (D31) |
| Q17 | Keys for the new commands | A: G, O, E, L, N | ✅ approved — A (G, O, E, L, N) (D32) |
| Q18 | Which birthday picture frame is used at the party? | A: puppies | ✅ approved — all three, as background choices (D34) |

### Q1. Which 12 characters?

- **Background:** M4 (costume pack) needs 6 Bluey + 6 Marvel costumes (decided 2026-12-03), two
  pages of 6 for the floor picker (D11). Which characters is still open.
- **Options:**
  - **A. Bluey:** Bluey, Bingo, Bandit, Chilli, Muffin, Socks. **Marvel:** Spider-Man, Iron Man,
    Captain America, Hulk, Thor, Black Panther. Each as a mask/head piece plus a body piece (cape,
    shield, ears + tail). Pros: the best-known characters, distinct silhouettes. Cons: may not match
    the kids' actual favourites.
  - **B. Your own list.** Pros: matches what Antonio and Alex like. Cons: needs your input first.
- **Recommendation:** A as the default, B if the kids have favourites not on it.
- **Status:** ✅ approved — A (the proposed list) (2026-12-05, recorded as D20)

### Q2. Where do party photos go?

- **Background:** M7 saves a photo at the end of the birthday animation and shows a QR code so
  parents download theirs (D10). The upload target is not chosen.
- **Options:**
  - **A. Google Drive folder owned by omar**, one unlisted "anyone with the link" file per photo.
    Pros: no app or account for parents. Cons: one-time Google sign-in on the NUC; needs internet.
  - **B. Google Photos shared album.** Pros: nice viewing. Cons: the API is more restrictive for
    per-photo links.
  - **C. Dropbox.** Pros: simple share links. Cons: another account to set up.
  - **D. Local only, on the home Wi-Fi.** Pros: most private, no setup. Cons: parents must join the
    Wi-Fi to download.
- **Prototype built (2026-12-05), off by default:** A and D are both coded behind
  `KIDSAR_PHOTO_SHARE` (`none` | `drive` | `lan` | `drive,lan`), so answering Q2/Q10 is a one-line
  config change. Drive is tested against a mocked client only; it needs your one-time Google setup
  (`docs/PHOTO_SHARING.md`). Found while building: the Google sign-in expires after ~7 days while
  the Google app is in "Testing", so it must be redone in the week before the party.
- **Recommendation:** A, with D as the automatic fallback when the upload fails (already in D10).
- **Status:** ✅ approved — A (Google Drive folder owned by omar) (2026-12-05, recorded as D17)

### Q3. Character art: who provides it?

- **Background:** The Bluey and Marvel art stays out of the repo either way (D12, loaded from
  `assets/private/`). Someone has to supply the images.
- **Options:**
  - **A. You pick downloads/fan art** and drop them in `assets/private/<name>/`. Pros: best
    likeness. Cons: your time to collect 12 sets.
  - **B. Drawn/generated simple art.** Pros: no collection work. Cons: weaker likeness.
- **Recommendation:** close call; A if you have the time, otherwise B.
- **Status:** ✅ approved — B (simple drawn art) (2026-12-05, recorded as D21)

### Q4. Party date

- **Background:** Sizes the order and scope of M4 to M7 (the party-critical milestones).
- **Options:** none, this is a fact only you have.
- **Recommendation:** n/a.
- **Status:** ✅ approved — February 1, 2027 (2026-12-05, recorded as D16)

### Q5. Photo moment

- **Background:** M7 takes one photo at the end of the birthday animation (M6).
- **Options:**
  - **A. Only at the end of the birthday animation.** Pros: simplest, one QR moment. Cons: one
    photo for the whole party.
  - **B. Also a "take photo" key anytime.** Pros: photos of every costume round. Cons: small extra
    work (same snapshot + QR path, new key).
- **Recommendation:** B, the extra cost is small because it reuses the M7 path.
- **Status:** ✅ approved — B (also a photo key any time) (2026-12-05, recorded as D23)

### Q6. Keys for the party features

- **Background:** v1 control is the keyboard (phone remote is last, M11). Keys `1`-`5`, arrows,
  `R` and `0` are already used for costumes (README).
- **Prototype built (2026-12-05), off by default:** the proposal is wired from one table,
  `frontend/display/keymap.js`, and switched on with `?keys=q6` in the TV URL. It adds `F` =
  calibrate the floor (D14) and `H` = show the key list on the TV. `P` waits for Q5. Show keys only
  act in the modes where they make sense (e.g. `B` does nothing mid-birthday), so a mis-press
  cannot restart the show.
- **Options:**
  - **A. Proposal:** `C` = costume pick, `B` = birthday, `P` = photo (if Q5 = B), `Space` /
    `PageDown` = flip costume page during the pick, `F` = calibrate floor, `Esc` = back to live,
    `H` = help on screen. Pros: mnemonic. Cons: `Space` today means "next costume" and a presenter
    clicker sends it, so its meaning changes during the pick (only then).
  - **B. Your own mapping.**
- **Recommendation:** A.
- **Status:** ✅ approved — A (proposed keys) (2026-12-05, recorded as D19)

### Q7. Stop before pushing or opening a PR?

- **Background:** `CLAUDE.md` said to stop the whole run for "push, PR", while project threads
  routinely push to their own branch and open a PR for review.
- **Options:**
  - **A. Keep it as written:** every thread pauses before it pushes or opens a PR. Pros: safest.
    Cons: work stalls while you are away.
  - **B. Stop only for merging, pushing to `main`, or deleting data.** Pros: threads keep opening
    PRs; you still approve every merge. Cons: more PRs to review.
- **Recommendation:** B, a PR cannot change `main` until you merge it.
- **Status:** ✅ approved — B (2026-12-04, recorded as D13)

### Q8. Magic props: which ones, and when?

- **Background:** D15 plans ArUco tags on cardboard props, drawn as character props (M8). Nothing is
  built yet; prop tags and art depend on the character list (Q1).
- **Options:**
  - **A. Two props, after the party features (M4-M7):** Captain America shield and Mjölnir. Pros:
    the two most recognizable props, cheap to make. Cons: other characters get none.
  - **B. One prop per Marvel character** (shield, Mjölnir, web shooter as a wrist tag, Black
    Panther claws, Iron Man repulsor glow, Hulk fists). Pros: everyone gets one. Cons: ~3x the art
    and tuning; wrist tags are small and blur.
  - **C. Skip props for the party** (backlog). Pros: focus on M4-M7. Cons: no props on the day.
- **Recommendation:** A; props are a bonus, and M4-M7 come first.
- **Status:** ✅ approved — A (shield + hammer, after the party features) (2026-12-05, recorded as D25)

### Q9. Floor tags after calibration

- **Background:** Floor calibration (D14, built: `POST /api/floor/calibrate`) only needs the 4 tags
  once; the play area is saved. If the camera is bumped, the saved area no longer matches the floor.
- **Options:**
  - **A. Pick them up after calibrating.** Pros: clean floor, nothing to trip on. Cons: if the
    camera moves, lay them again and recalibrate (one request, ~1 minute).
  - **B. Leave them under a play mat** (or taped at the corners) all party. Pros: recalibrate any
    time in a second; later a "camera moved" check could run automatically. Cons: tags must stay
    visible, so not under an opaque mat; kids may peel them.
- **Recommendation:** A, the camera is fixed for the party.
- **Status:** ✅ approved — A (pick the tags up) (2026-12-05, recorded as D26)

### Q10. Photo downloads over the home Wi-Fi

- **Background:** D10 plans a local fallback: if the cloud upload (Q2) fails, the QR points to the
  NUC itself. But the server listens only on 127.0.0.1 (`backend/kidsar/config.py`, `host`;
  `deploy/kidsar.env`), so phones cannot reach it. Built so far: photos are saved on the NUC and the
  TV says "¡Foto guardada!"; no QR appears until a share link exists.
- **Options:**
  - **A. A second, photos-only listener on the home network** (e.g. port 8001, serving only
    `/photos/<unguessable id>`), with the QR pointing to `http://<NUC IP>:8001/...`. Pros: works
    with no internet; the game and video stay on 127.0.0.1. Cons: guests must join the home Wi-Fi;
    anyone on that Wi-Fi with the link can open that photo.
  - **B. Bind the whole server to the LAN.** Pros: simplest. Cons: exposes the live video page on
    the Wi-Fi (against D6).
  - **C. Keep today's behavior: no local downloads,** cloud only (Q2). Pros: nothing exposed. Cons:
    no QR when the internet is down.
- **Prototype built (2026-12-05), off by default:** option A is `KIDSAR_PHOTO_SHARE=lan` (or
  `drive,lan` as the fallback): a photos-only server on port 8001 with a "Descargar foto" page; the
  game stays on 127.0.0.1. Setup and caveats (firewall, guest-network isolation):
  `docs/PHOTO_SHARING.md`.
- **Recommendation:** A, it keeps the live video private and still works offline.
- **Status:** ✅ approved — C (no local downloads) (2026-12-05, recorded as D18)

### Q11. Games at the party, and how they start

- **Background:** Three game prototypes exist (§5.7, `frontend/display/games/`): balloons, copy the
  pose, floor stars. They start only from the URL (`?demo=balloons`) or the browser console, because
  keys are still open (Q6). Rounds are 60 s (`GAME_CFG` in `games.js`), easy to change. None has been
  tried with real kids yet.
- **Options:**
  - **A. All three, one key cycles them:** `J` (juego) starts the next game, `Esc` stops it (adds
    to the Q6 proposal). Pros: one key to remember; variety for kids of different ages. Cons: the
    adult must press `J` up to three times to reach a given game.
  - **B. One key per game** (e.g. `G` balloons, `H` poses, `J` stars). Pros: direct. Cons: three more
    keys to remember on the day.
  - **C. Only balloons and poses** (skip floor stars). Pros: they need no floor calibration and
    work anywhere in the frame. Cons: drops the game that uses the floor work (D14).
  - **D. No games at the party** (keep them for later). Pros: all focus on M4-M7. Cons: the kids
    get costumes and the birthday moment only.
- **Recommendation:** A, after M4-M7 are done; balloons is the most likely hit with 3-6 year olds.
  Try each once with the kids before the party to tune thresholds.
- **Status:** ✅ approved — A (all three, one key cycles) (2026-12-05, recorded as D24)

### Q12. Default pose model: YOLO11n-pose or YOLO26n-pose?

- **Background:** The game runs YOLO11n-pose (`backend/kidsar/vision/models.py`, `DEFAULT_MODEL`).
  PR 16 added YOLO26n-pose support and a quality comparison (`docs/POSE_QUALITY.md`, cloud Xeon,
  not the NUC, no real children): COCO keypoint AP 51.9 vs 45.5; false people per 100 images 7.2 vs
  12.0; median ankle error 2.4% vs 3.7% of body height; jitter after the tracker p90 0.50 vs 0.64;
  CPU latency 20.6 vs 26.5 ms. Same license (AGPL-3.0, Ultralytics), so nothing changes there.
- **Options:**
  - **A. Switch the default now** (`fetch` and `DEFAULT_MODEL` point at YOLO26n; YOLO11n stays
    selectable with `KIDSAR_POSE_MODEL`). Pros: better on every measured number, including ankles,
    which the floor picker uses. Cons: not yet tried on the kids, the OAK image or the NUC GPU.
  - **B. Switch after a check on a clip of the kids** (`pose_compare video`) and `pose_bench` on the
    NUC. Pros: no surprise at the party. Cons: needs a recording and NUC time first.
  - **C. Keep YOLO11n-pose** (today's behavior). Pros: the setup everything was tuned on. Cons:
    leaves accuracy and speed on the table.
- **Recommendation:** A, then confirm with B's checks before the party; switching back is one setting.
- **Status:** ✅ approved — A (switch to YOLO26n-pose now) (2026-12-05, recorded as D22)

### Q13. What is printed on the command cards?

- **Background:** You asked for QR codes. The game already reads square tags (ArUco) to set up the floor (`backend/kidsar/tags/floor.py`). In a simulation at 720p with a 17 cm code, a moving QR was only read within about 2 m, and a still one up to about 3.4 m. The tag was read at 3.4 m even while moving.
- **Options:**
  - **A. Square tags that look like simple QR codes, with a big picture and name on the card.** Pros: work across the room and in kids' hands; reader already in the project. Cons: a phone can't scan them.
  - **B. Real QR codes.** Pros: exactly what you asked for. Cons: must be held still beyond about 2 m, and cost 4 to 5 times more computing.
- **Recommendation:** A. It feels the same to use and fails far less.
- **Status:** ✅ approved — A (square tags) (2026-12-30, recorded as D28)

### Q14. Where does the rectangular birthday sign go?

- **Background:** There is no sign today, only title text inside the birthday animation (`frontend/display/show/birthday.js`). Hanging it behind the kids needs the people cut-out; placing it in front does not.
- **Options:**
  - **A. Behind the kids, like a banner on the wall, with the top edge as fallback.** Pros: looks like a real party backdrop. Cons: depends on the cut-out working on the NUC.
  - **B. Always along the top edge, in front.** Pros: certain to work, no extra computing. Cons: looks like a frame, and can cover a tall adult's head.
- **Recommendation:** A. The top-edge version gets built first either way, so nothing is lost if the cut-out fails.
- **Status:** ✅ approved — A (2026-12-30, D29), then replaced by omar the same day with a picture frame (D33)

### Q15. Which 4 full backgrounds?

- **Background:** You asked for cartoony scenes in the style of the two costume families. I would draw original scenes rather than copy places from the shows, because the repo is public and the photos go to other families.
- **Options:**
  - **A. Two for the pups, two for the heroes:** a sunny garden with a big tree and party tables; a beach with sandcastles; a night city seen from a rooftop; a space base with planets. Pros: matches both costume pages, four clearly different looks. Cons: none are places the kids know by name.
  - **B. Your own list of 4 themes.** Pros: fits Antonio and Alex's tastes. Cons: needs your input by January 10.
- **Recommendation:** A.
- **Status:** ✅ approved — A (the four suggested scenes) (2026-12-30, recorded as D30)

### Q16. What stops a card from firing by accident?

- **Background:** Kids will grab the cards, and a card left on a table in view would keep triggering. Keys already ignore commands that make no sense at that moment (`WHEN` in `frontend/display/keymap.js`).
- **Options:**
  - **A. Hold for 1 second while a ring fills, then the card must leave the picture before it works again.** During a countdown or a game only the stop card works. Pros: simple, visible, one card is enough. Cons: a determined kid can still trigger commands.
  - **B. The same, plus a grown-up "unlock" card shown first.** Pros: kids can't run the show. Cons: two cards for every command.
- **Recommendation:** A, with the cards kept by a grown-up. The birthday animation stays on key B only, so nobody spoils it.
- **Status:** ✅ approved — A (hold for 1 second, no unlock card) (2026-12-30, recorded as D31)

### Q17. Which keys do the new commands get?

- **Background:** C, B, P, J, F, H, Esc, R, Space, the arrows, Page Up/Down and the numbers are taken. Per-game keys and background keys are new.
- **Options:**
  - **A. `G` balloons (globos), `O` poses, `E` stars (estrellas), `L` birthday sign (letrero), `N` next background (off, then scenes 1 to 4).** J still goes to the next game. Pros: nothing you know changes. Cons: reaching scene 4 takes four presses of N.
  - **B. Your own mapping.**
- **Recommendation:** A.
- **Status:** ✅ approved — A (G, O, E, L, N) (2026-12-30, recorded as D32)

### Q18. Which birthday picture frame is used at the party?

- **Background:** D33 has three frames (`frontend/display/frames/`). One is set in `frontend/display/show/party.json` (`frame`), today `puppies`.
- **Options:**
  - **A. Puppies.** Pros: soft colours, the widest open middle, two dogs in party hats. Cons: leaves out the superhero half of the costumes.
  - **B. Superhero kids.** Pros: comic look, matches the hero costumes. Cons: busiest border, zigzag edge is stronger next to faces.
  - **C. Cake and sweets.** Pros: birthday first, fits every costume. Cons: no characters.
- **Recommendation:** A. All three are close; changing later is one word in `party.json`.
- **Status:** ✅ approved — all three, switchable while the game runs (omar's own answer, 2026-12-30, recorded as D34)
