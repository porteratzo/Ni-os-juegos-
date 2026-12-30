# Party-day runbook

One page for the day of the party. Print it and keep it next to the NUC.
Install details live in [NUC_SETUP.md](NUC_SETUP.md); this page assumes the NUC was set up and tested
(NUC_SETUP §2) before the party.

**TBD** marks something that depends on an open decision in `docs/ARCHITECTURE.md` §13. Update this
page when that decision is made.

## What to have on hand

- [ ] NUC, power brick, HDMI cable, TV remote
- [ ] OAK camera, PoE injector or switch, 2 Ethernet cables, gaffer tape for the cables
- [ ] USB keyboard (wireless is easier) and, optionally, a presenter clicker
- [ ] 4 floor tags printed at 100% on matte paper (`python scripts/print_tags.py`, ids 0-3, ~15 cm),
      plus tape
- [ ] A phone with SSH to the NUC, or a laptop (for calibration and fixes; see "Getting a terminal")
- [ ] Party date confirmed: **TBD (Q4)**

## The day before (about 30 minutes)

1. Update the game and restart it: `cd ~/Ni-os-juegos- && git pull && sudo systemctl restart kidsar`.
2. Check the costume art is in place. Placeholders are committed; the party costumes load from
   `assets/private/<slot>/` (D12, D27), e.g. `assets/private/celeste/`.
   The party set is `original-rich` (six dog breeds and the redrawn heroes): copy its 12 slot folders from
   the project's shared `juegos-party/costumes/original-rich/` into `assets/private/`, replacing any
   earlier set, then reload the TV page.
3. Run the whole show once, start to finish (sections below), with an adult standing in.
4. Check the photo folder has room: `df -h ~/.local/share/kidsar/photos`.

## Setup on the day (about 20 minutes, before the guests arrive)

1. **Place the camera** high and centred, angled down so it sees the whole play area, feet included.
   Tape the cables down. Once calibrated, **do not move the camera**.
2. **Turn on the TV, then the NUC.** With no keyboard input the TV goes from boot to the game in about
   a minute. TV settings: overscan off ("Just scan" / "Screen fit"), Game Mode on.
3. **Check the camera.** The live video should appear. If the TV says "Buscando la cámara…" for more
   than a minute, see "If something breaks".
4. **Calibrate the floor** (needed for the costume picker tiles):
   1. Lay the 4 tags flat at the corners of the play area, any order, all visible to the camera.
   2. From a terminal: `curl -X POST http://localhost:8000/api/floor/calibrate`
   3. `"ok": true` means it worked. A 422 error lists the tags it found: move or flatten the missing
      ones, check nobody is standing on them, and run it again.
   4. The play area is saved to `~/.local/share/kidsar/floor.json`. Picking the tags up afterwards vs
      leaving them taped down all party: **TBD (Q9)**; recommended is to pick them up.
5. **Quick check:** stand in the play area. A costume should follow you, and `curl localhost:8000/metrics`
   should show `fps` near 30 and `camera_offline: false`.

## During the party

### Costumes (keys work today)

| Key | Does |
|---|---|
| `1`-`5` | pick that costume for everyone |
| `→`, `Space`, `PageDown` | next costume (a presenter clicker works) |
| `←`, `PageUp` | previous costume |
| `R` | random costume |
| `0` | no costume |

### Floor costume picker and birthday animation

- **Keys: TBD (Q6, backlog B4).** The show is built but not bound to keys yet. Proposed: `C` costume
  pick, `B` birthday, `P` photo, `Space` flip costume page, `Esc` back to live.
- **Until keys exist,** the only way to start them is from the browser itself: open
  `http://localhost:8000/?demo=pick` or `?demo=birthday`, or run `kidsar.show.pick()`,
  `kidsar.show.birthday()` or `kidsar.show.cancel()` in the browser console. In kiosk mode that
  means leaving kiosk mode first, which is not something to do in front of the kids. Bind the keys
  before the party.
- **Floor costume picker:** a 5-second countdown with 6 costume tiles on the floor. Each kid's tile
  lights up as they stand on it; when the countdown ends, each kid wears their tile's costume. Two
  pages of 6 (pups, heroes); flipping pages is also a key, **TBD (Q6)**. Pressing a costume key
  afterwards dresses everyone the same again.
- **Birthday:** countdown 3-2-1, "¡Feliz cumpleaños Antonio y Alex!" with confetti, balloons and
  fireworks for 6 s, and the photo is taken 5 s in. Gather everyone in the play area facing the TV
  before starting. Text and timings: `frontend/display/show/party.json`.

### Photos

- Each birthday run saves one photo on the NUC in `~/.local/share/kidsar/photos`, and the TV says
  "¡Foto guardada!".
- **QR code for parents: TBD (Q2, Q10).** No upload target is chosen, so no QR appears yet. Until
  one is, share the photos after the party by copying that folder (USB stick or `scp`).
- Photos at other moments ("take photo" key): **TBD (Q5)**.

## If something breaks

| Symptom | Fix |
|---|---|
| "Buscando la cámara…" stays up | Check the camera's Ethernet and PoE lights. Unplug and replug the camera: video returns by itself. Then `sudo systemctl restart camera-broker`. Logs: `journalctl -u camera-broker -n 30`. |
| Video frozen or page blank | Press `Alt+F4`: the browser reopens in 3 s. If not, `sudo systemctl restart kidsar`. |
| Costumes jump between kids or flicker | Too many kids or kids too close to the camera. Ask them to step back into the play area. |
| Costumes slow or laggy | `curl localhost:8000/metrics`. If `fps` is far below 30, restart: `sudo systemctl restart camera-broker kidsar`. |
| Picker tiles in the wrong place | The camera moved. Lay the tags again and recalibrate (setup step 4, about a minute). |
| Desktop or login screen instead of the game | Reboot the NUC. Fixes: NUC_SETUP "Troubleshooting". |
| Picture cut off at the edges | TV overscan: set "Just scan" / "Screen fit". |
| Nothing works and guests are waiting | `sudo reboot` and wait a minute. Each service restarts by itself. |

### Getting a terminal

- **Best:** SSH from a phone or laptop on the home Wi-Fi. It does not disturb the TV.
- **On the NUC:** `Ctrl+Alt+F3` for a text console (`Ctrl+Alt+F2` or `F1` to go back to the TV), or
  `Alt+F4` and, within 3 seconds, `Ctrl+Alt+T` for a desktop terminal.
- To stay out of kiosk mode: `touch ~/.config/kidsar/no-kiosk`; to go back: `rm` it and log in again.

## After the party

1. Copy the photos off the NUC: `~/.local/share/kidsar/photos`. Share them with parents (until Q2 is
   decided, by hand).
2. Delete them from the NUC once copied, if you want (child privacy, D6). Nothing else is stored:
   the game keeps no video.
3. Shut down: `sudo poweroff`.
