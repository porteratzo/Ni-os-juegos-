# NUC setup (M3): boot straight into the game

The NUC turns on, logs in by itself, and shows the game fullscreen on the TV. No keyboard needed.

```
boot ─▶ redis-server ─▶ camera-broker (my_depthai) ─▶ kidsar (game server, :8000)
     └▶ automatic login ─▶ deploy/kiosk.sh ─▶ Chromium fullscreen at http://localhost:8000/
```

Each service restarts by itself if it crashes. The game keeps running without the camera and shows
"Buscando la cámara…" until frames arrive.

## 1. Install (once, about 10 minutes)

Needs Ubuntu 24.04 desktop (GNOME) with internet, the TV on HDMI, and the camera on its PoE port.

```bash
git clone https://github.com/porteratzo/Ni-os-juegos-.git ~/Ni-os-juegos-
cd ~/Ni-os-juegos-
ip link                       # find the network port the camera's PoE injector/switch is on, e.g. enp3s0
sudo scripts/setup-nuc.sh --camera-ip 169.254.1.222 --camera-iface enp3s0
```

- Run it from your normal account with `sudo`: that account runs the services and is logged in on the TV.
- `--camera-ip` is the camera's address (the RVC2 default is link-local, `169.254.x.x`).
- `--camera-iface` gives that port a link-local address so the NUC can reach the camera. Leave it out
  if the camera is on your normal network with DHCP.
- Running it again is safe. Your edits in `/etc/kidsar/` are kept.
- `scripts/setup-nuc.sh --help` lists every option (`--no-kiosk`, `--no-autologin`, `--uninstall`, ...).

What it installs:

| Where | What |
|---|---|
| apt / snap | `redis-server` (bound to 127.0.0.1), git, python3-venv, curl, `libgl1` (OpenCV), Chromium |
| `/etc/udev/rules.d/80-movidius.rules` | OAK USB permissions (harmless with PoE) |
| `/opt/kidsar/my_depthai` + `venv-broker` | camera broker, pinned to tag `v0.2.0` |
| `/opt/kidsar/venv-game` | this repo's backend, editable (a `git pull` updates it) |
| `/etc/kidsar/` | `kidsar.env`, `camera-broker.env`, `kiosk.env`, `camera.json` |
| `/etc/systemd/system/` | `camera-broker.service`, `kidsar.service` (from `deploy/`) |
| `~/.config/autostart/kidsar-kiosk.desktop` | opens the game at login |
| `/etc/gdm3/custom.conf` | automatic login (backup in `custom.conf.kidsar-backup`) |

At the end the script checks the game server, the video WebSocket and the camera broker, and
prints a `WARNING:` line for any that is not right.

### Pose model (once)

The model file `models/yolo11n-pose.onnx` is not in git. Until it exists the game shows video with
no people. Either copy it from another machine into `~/Ni-os-juegos-/models/`, or build it:

```bash
scripts/build-pose-model.sh          # as your normal user, no sudo; a few minutes
sudo systemctl restart kidsar
```

It builds in a throwaway venv in `/tmp` with CPU-only PyTorch, so the game's venv stays small
(installing the `export` extra into `venv-game` adds about 5 GB of CUDA libraries).

## 2. Test it

Do these in order; each step only needs the ones above it.

1. **Services are up** (right after the script):
   ```bash
   systemctl status redis-server camera-broker kidsar --no-pager
   curl localhost:8000/health        # {"ok":true,"camera_offline":false} once the camera streams
   ```
2. **Camera frames reach Redis** (broker side):
   ```bash
   journalctl -u camera-broker -n 30 --no-pager     # look for the camera connecting, no repeated errors
   redis-cli XINFO STREAM camera_frames | grep -A1 last-generated-id   # run twice: the id must change
   /opt/kidsar/venv-game/bin/python scripts/camera_benchmark.py --seconds 20   # fps near 30
   ```
   If `XLEN` stays 0: check the IP in `/etc/kidsar/camera.json`, `ping` it, and `ip addr` on the camera port.
3. **Game sees the camera:** `curl localhost:8000/metrics` shows `fps` near 30 and `camera_offline: false`.
4. **TV, without rebooting:** log out and back in (or run `deploy/kiosk.sh` from a desktop terminal).
   The game should fill the screen with no browser bars and no mouse pointer.
5. **Full boot:** `sudo reboot`. With no keyboard input, the TV should go from boot to the game
   (about a minute). Leave it 15 minutes: the screen must not blank or lock.
6. **Self-healing:**
   - Unplug the camera: the TV shows "Buscando la cámara…"; plug it back: video returns by itself.
   - `sudo systemctl kill kidsar`: the page recovers within a few seconds.
   - Press Alt+F4: Chromium closes and reopens after 3 seconds.

To try the TV path with no camera at all, set `KIDSAR_SOURCE=synthetic` in `/etc/kidsar/kidsar.env`
and `sudo systemctl restart kidsar` (walking stick figures with caps).

## 3. Everyday use

| Task | Command |
|---|---|
| Update the game | `cd ~/Ni-os-juegos- && git pull && sudo systemctl restart kidsar` (reload the TV page with F5 or Alt+F4) |
| Change settings | edit `/etc/kidsar/*.env` or `camera.json`, then `sudo systemctl restart camera-broker kidsar` |
| Logs | `journalctl -u camera-broker -u kidsar -f`, kiosk: `journalctl -t kidsar-kiosk` |
| Leave kiosk mode | `touch ~/.config/kidsar/no-kiosk`, then Alt+F4 (from SSH, or Ctrl+Alt+F3 for a text console) |
| Back to kiosk mode | `rm ~/.config/kidsar/no-kiosk` and log in again |
| Debug overlay on the TV | set `KIOSK_URL=http://localhost:8000/?debug` in `/etc/kidsar/kiosk.env`, log in again |
| Remove everything boot-related | `sudo scripts/setup-nuc.sh --uninstall` |

The game server listens on 127.0.0.1 only (privacy, ARCHITECTURE.md D6); the broker's management UI
stays on `127.0.0.1:5002`.

## Troubleshooting

- **Setup says `video WebSocket answered 404`:** the game venv has no WebSocket library
  (`journalctl -u kidsar` shows "No supported WebSocket library detected"). Re-run
  `sudo scripts/setup-nuc.sh` after a `git pull`; `websockets` is a core dependency since the
  install dry run.
- **Camera broker restarts in a loop with `ImportError: libGL.so.1`:** `sudo apt install libgl1`
  (setup installs it; only a hand-made install misses it).

- **Black screen / desktop instead of the game:** `journalctl -t kidsar-kiosk -b`. If it says no
  Chromium, run `sudo snap install chromium`.
- **TV picture cut off at the edges:** turn off overscan on the TV ("Just scan", "Screen fit" or
  "1:1"), and turn on Game Mode for lower latency.
- **Wrong screen** (laptop panel plus TV): make the TV the only or primary display in GNOME Settings
  > Displays; Chromium opens fullscreen on the primary one.
- **Login screen still appears:** check `AutomaticLoginEnable=true` under `[daemon]` in
  `/etc/gdm3/custom.conf`. Automatic login does not work for an account with an encrypted home folder.
