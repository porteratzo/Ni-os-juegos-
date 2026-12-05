#!/usr/bin/env bash
# Turn an Ubuntu 24.04 NUC into the Juegos appliance (ARCHITECTURE.md section 9, milestone M3).
#
# Run from a clone of this repo, as the user who will be logged in on the TV, with sudo:
#
#     sudo scripts/setup-nuc.sh --camera-ip 169.254.1.222
#
# It is safe to run again (after a `git pull`, or to change an option). What it does:
#   1. apt: redis-server (localhost only), git, python3-venv, curl; Chromium from snap if missing.
#   2. udev rule for Movidius/OAK USB devices (harmless with a PoE camera).
#   3. my_depthai (camera broker) at a pinned tag in <prefix>/my_depthai, in its own venv;
#      this repo's backend in a second venv (editable, so `git pull` + restart updates it).
#   4. /etc/kidsar/*.env + camera.json (kept if they already exist, so your edits survive).
#   5. systemd: camera-broker.service and kidsar.service, enabled at boot.
#   6. Kiosk: GDM autologin for the user and a login autostart that opens the game fullscreen.
#
# Full guide and test steps: docs/NUC_SETUP.md
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX=/opt/kidsar
MY_DEPTHAI_URL=https://github.com/porteratzo/my_depthai.git
# Must match the tep-shared pin in backend/pyproject.toml (my_depthai v0.2.0 uses tep-shared v0.3.0).
MY_DEPTHAI_REF=v0.2.0
KIOSK_USER="${SUDO_USER:-${USER:-$(id -un)}}"
CAMERA_IP=""
CAMERA_IFACE=""
DO_KIOSK=1
DO_AUTOLOGIN=1
RENDER_ONLY=""
UNINSTALL=0
ORIG_ARGS=("$@")

usage() {
    cat <<EOF
Usage: sudo $0 [options]

  --user NAME           user that runs the services and is logged in on the TV (default: ${KIOSK_USER:-?})
  --camera-ip IP        camera IP written into /etc/kidsar/camera.json (default: keep / 169.254.1.222)
  --camera-iface IFACE  network port the PoE camera is plugged into; gets a link-local
                        (169.254.x.x) address so the camera is reachable (NetworkManager)
  --prefix DIR          where venvs and my_depthai go (default: $PREFIX)
  --my-depthai-ref REF  my_depthai git tag/branch (default: $MY_DEPTHAI_REF)
  --no-kiosk            do not open the game on the TV at login
  --no-autologin        do not turn on automatic login
  --render-only DIR     only write the filled-in config/unit files into DIR (no root, no changes)
  --uninstall           stop and remove the services, autostart and autologin (keeps packages,
                        venvs and /etc/kidsar)
  -h, --help            this help
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --user) KIOSK_USER="$2"; shift 2 ;;
        --camera-ip) CAMERA_IP="$2"; shift 2 ;;
        --camera-iface) CAMERA_IFACE="$2"; shift 2 ;;
        --prefix) PREFIX="$2"; shift 2 ;;
        --my-depthai-ref) MY_DEPTHAI_REF="$2"; shift 2 ;;
        --no-kiosk) DO_KIOSK=0; shift ;;
        --no-autologin) DO_AUTOLOGIN=0; shift ;;
        --render-only) RENDER_ONLY="$2"; shift 2 ;;
        --uninstall) UNINSTALL=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

step() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ -n "$KIOSK_USER" ] || die "could not tell which user to set up; pass --user NAME"
[ "$KIOSK_USER" != root ] || die "run with sudo from your normal account, or pass --user NAME (not root)"

# --- templates ---------------------------------------------------------------------------------

render() {  # render SRC DST: fill in @USER@ @GROUP@ @PREFIX@ @REPO@
    sed -e "s|@USER@|${KIOSK_USER}|g" -e "s|@GROUP@|${KIOSK_GROUP}|g" \
        -e "s|@PREFIX@|${PREFIX}|g" -e "s|@REPO@|${REPO}|g" "$1" > "$2"
}

write_camera_json() {  # write_camera_json SRC DST [IP]
    python3 - "$1" "$2" "${3:-}" <<'PY'
import json, sys
src, dst, ip = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = json.load(open(src))
if ip:
    for cam in cfg.values():
        cam["id"] = ip
with open(dst, "w") as f:
    json.dump(cfg, f, indent=4)
    f.write("\n")
PY
}

if [ -n "$RENDER_ONLY" ]; then
    KIOSK_GROUP="$KIOSK_USER"
    mkdir -p "$RENDER_ONLY"
    for u in camera-broker.service kidsar.service kidsar-kiosk.desktop; do
        render "$REPO/deploy/$u" "$RENDER_ONLY/$u"
    done
    cp "$REPO/deploy/"{kidsar,camera-broker,kiosk}.env "$RENDER_ONLY/"
    if [ -f "$PREFIX/my_depthai/mydepthai/configs/defaults/game_720p30_config.json" ]; then
        write_camera_json "$PREFIX/my_depthai/mydepthai/configs/defaults/game_720p30_config.json" \
            "$RENDER_ONLY/camera.json" "$CAMERA_IP"
    fi
    echo "Rendered into $RENDER_ONLY:"; ls -1 "$RENDER_ONLY"
    exit 0
fi

[ "$(id -u)" -eq 0 ] || die "needs root: sudo $0 ${ORIG_ARGS[*]}"
id "$KIOSK_USER" >/dev/null 2>&1 || die "no such user: $KIOSK_USER"
KIOSK_GROUP="$(id -gn "$KIOSK_USER")"
KIOSK_HOME="$(getent passwd "$KIOSK_USER" | cut -d: -f6)"
AUTOSTART="$KIOSK_HOME/.config/autostart/kidsar-kiosk.desktop"
GDM_CONF=/etc/gdm3/custom.conf
as_user() { sudo -u "$KIOSK_USER" -H "$@"; }

set_gdm_autologin() {  # set_gdm_autologin true|false
    [ -f "$GDM_CONF" ] || { info "no $GDM_CONF (not GDM?); set up automatic login by hand"; return 1; }
    [ -f "$GDM_CONF.kidsar-backup" ] || cp "$GDM_CONF" "$GDM_CONF.kidsar-backup"
    python3 - "$GDM_CONF" "$1" "$KIOSK_USER" <<'PY'
import re, sys
path, enable, user = sys.argv[1], sys.argv[2] == "true", sys.argv[3]
lines = open(path).read().splitlines()
keys = {"AutomaticLoginEnable": "true" if enable else "false", "AutomaticLogin": user}
try:
    start = next(i for i, l in enumerate(lines) if l.strip() == "[daemon]")
except StopIteration:
    lines += ["", "[daemon]"]
    start = len(lines) - 1
end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
seen = set()
for i in range(start + 1, end):
    m = re.match(r"\s*#?\s*(AutomaticLoginEnable|AutomaticLogin)\s*=", lines[i])
    if m and m.group(1) not in seen:
        lines[i] = f"{m.group(1)}={keys[m.group(1)]}"
        seen.add(m.group(1))
for k in ("AutomaticLoginEnable", "AutomaticLogin"):
    if k not in seen:
        lines.insert(start + 1, f"{k}={keys[k]}")
open(path, "w").write("\n".join(lines) + "\n")
PY
}

if [ "$UNINSTALL" -eq 1 ]; then
    step "Removing the Juegos services, kiosk autostart and autologin"
    systemctl disable --now kidsar.service camera-broker.service 2>/dev/null || true
    rm -f /etc/systemd/system/kidsar.service /etc/systemd/system/camera-broker.service
    systemctl daemon-reload
    rm -f "$AUTOSTART"
    set_gdm_autologin false || true
    info "Done. Kept: apt packages, $PREFIX (venvs, my_depthai), /etc/kidsar, the udev rule."
    exit 0
fi

if ! grep -q 'VERSION_ID="24.04"' /etc/os-release 2>/dev/null; then
    info "warning: this was written for Ubuntu 24.04; continuing anyway"
fi

# --- 1. packages -------------------------------------------------------------------------------

step "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
# libgl1 + libglib2.0: OpenCV (opencv-python, pulled in by my_depthai) loads libGL.so.1 and
# libgthread at import. A desktop install has them already; a minimal/server install does not,
# and the broker then crash-loops with "ImportError: libGL.so.1".
apt-get install -y -q git curl python3 python3-venv python3-pip redis-server libusb-1.0-0 \
    libgl1 libglib2.0-0t64
if ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null \
    && ! command -v google-chrome >/dev/null && [ ! -x /snap/bin/chromium ]; then
    step "Installing Chromium (snap)"
    # Ubuntu Desktop ships snapd; a minimal/server install may not.
    if ! command -v snap >/dev/null; then
        apt-get install -y -q snapd
        snap wait system seed.loaded || true
    fi
    snap install chromium || die "could not install Chromium (snap install chromium); install a browser by hand and re-run"
fi

step "Redis: localhost only, start at boot"
REDIS_CONF=/etc/redis/redis.conf
if [ -f "$REDIS_CONF" ]; then
    # Only active (uncommented) lines; append if there are none.
    if grep -qE '^bind ' "$REDIS_CONF"; then
        sed -i -E 's/^bind .*/bind 127.0.0.1 -::1/' "$REDIS_CONF"
    else
        echo 'bind 127.0.0.1 -::1' >> "$REDIS_CONF"
    fi
    if grep -qE '^protected-mode ' "$REDIS_CONF"; then
        sed -i -E 's/^protected-mode .*/protected-mode yes/' "$REDIS_CONF"
    else
        echo 'protected-mode yes' >> "$REDIS_CONF"
    fi
fi
systemctl enable redis-server >/dev/null
systemctl restart redis-server
for _ in $(seq 1 10); do redis-cli ping >/dev/null 2>&1 && break; sleep 1; done
redis-cli ping >/dev/null 2>&1 || die "redis-server did not start (journalctl -u redis-server)"
info "redis-server is up"

# --- 2. udev -----------------------------------------------------------------------------------

step "udev rule for OAK/Movidius USB devices"
echo 'SUBSYSTEM=="usb", ATTRS{idVendor}=="03e7", MODE="0666"' > /etc/udev/rules.d/80-movidius.rules
udevadm control --reload-rules && udevadm trigger || true

# --- camera network port -----------------------------------------------------------------------

if [ -n "$CAMERA_IFACE" ]; then
    step "Camera network port $CAMERA_IFACE: link-local addressing"
    command -v nmcli >/dev/null || die "nmcli not found; configure $CAMERA_IFACE by hand"
    ip link show "$CAMERA_IFACE" >/dev/null 2>&1 || die "no network interface named $CAMERA_IFACE (see: ip link)"
    nmcli connection delete kidsar-camera >/dev/null 2>&1 || true
    nmcli connection add type ethernet ifname "$CAMERA_IFACE" con-name kidsar-camera \
        ipv4.method link-local ipv6.method disabled connection.autoconnect yes >/dev/null
    nmcli connection up kidsar-camera >/dev/null || info "could not bring up $CAMERA_IFACE yet (cable plugged in?)"
fi

# --- 3. Python: broker and game ----------------------------------------------------------------

step "Camera broker: my_depthai $MY_DEPTHAI_REF in $PREFIX"
install -d -o "$KIOSK_USER" -g "$KIOSK_GROUP" "$PREFIX" "$PREFIX/broker" "$PREFIX/broker/config"
if [ -d "$PREFIX/my_depthai/.git" ]; then
    as_user git -C "$PREFIX/my_depthai" fetch -q --tags origin
else
    as_user git clone -q "$MY_DEPTHAI_URL" "$PREFIX/my_depthai"
fi
as_user git -C "$PREFIX/my_depthai" -c advice.detachedHead=false checkout -q "$MY_DEPTHAI_REF"
[ -x "$PREFIX/venv-broker/bin/python" ] || as_user python3 -m venv "$PREFIX/venv-broker"
as_user "$PREFIX/venv-broker/bin/pip" install -q --upgrade pip
as_user "$PREFIX/venv-broker/bin/pip" install -q -e "$PREFIX/my_depthai"

step "Game: this repo ($REPO) in $PREFIX/venv-game"
[ -x "$PREFIX/venv-game/bin/python" ] || as_user python3 -m venv "$PREFIX/venv-game"
as_user "$PREFIX/venv-game/bin/pip" install -q --upgrade pip
as_user "$PREFIX/venv-game/bin/pip" install -q -e "$REPO/backend[redis,pose-openvino]"
if [ ! -f "$REPO/models/yolo11n-pose.onnx" ]; then
    info "NOTE: no pose model yet (models/yolo11n-pose.onnx), so the game shows video only."
    info "      Copy it from another machine, or build it once as $KIOSK_USER (no sudo, about 2 minutes):"
    info "      scripts/build-pose-model.sh && sudo systemctl restart kidsar"
fi

# --- 4. settings -------------------------------------------------------------------------------

step "Settings in /etc/kidsar"
install -d /etc/kidsar
for f in kidsar.env camera-broker.env kiosk.env; do
    if [ -f "/etc/kidsar/$f" ]; then
        info "kept your /etc/kidsar/$f (the shipped one is deploy/$f)"
    else
        install -m 644 "$REPO/deploy/$f" "/etc/kidsar/$f"
        info "wrote /etc/kidsar/$f"
    fi
done
GAME_CFG="$PREFIX/my_depthai/mydepthai/configs/defaults/game_720p30_config.json"
if [ ! -f /etc/kidsar/camera.json ]; then
    write_camera_json "$GAME_CFG" /etc/kidsar/camera.json "$CAMERA_IP"
    info "wrote /etc/kidsar/camera.json from my_depthai's game_720p30_config.json"
elif [ -n "$CAMERA_IP" ]; then
    write_camera_json /etc/kidsar/camera.json /etc/kidsar/camera.json "$CAMERA_IP"
    info "set camera IP in /etc/kidsar/camera.json"
else
    info "kept your /etc/kidsar/camera.json"
fi
info "camera IP: $(python3 -c 'import json;print(", ".join(c["id"] for c in json.load(open("/etc/kidsar/camera.json")).values()))')"

# --- 5. systemd --------------------------------------------------------------------------------

step "systemd services (start at boot)"
for u in camera-broker.service kidsar.service; do
    render "$REPO/deploy/$u" "/etc/systemd/system/$u"
done
systemctl daemon-reload
systemctl enable camera-broker.service kidsar.service >/dev/null
systemctl restart camera-broker.service kidsar.service
for _ in $(seq 1 20); do curl -fsS -m 2 http://localhost:8000/health >/dev/null 2>&1 && break; sleep 1; done
if curl -fsS -m 2 http://localhost:8000/health >/dev/null 2>&1; then
    info "game server answers: $(curl -fsS -m 2 http://localhost:8000/health)"
else
    info "game server not answering yet; check: journalctl -u kidsar -n 50"
fi
# The TV page gets its video over a WebSocket; check the upgrade works (101), not just /health.
WS_CODE="$(curl -s -o /dev/null -w '%{http_code}' -m 2 -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
    -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' \
    http://localhost:8000/ws/stream || true)"
if [ "$WS_CODE" = 101 ]; then
    info "video WebSocket works"
else
    info "WARNING: video WebSocket answered $WS_CODE, not 101 (TV will show no video); check: journalctl -u kidsar -n 50"
fi
# The broker keeps running while it retries the camera, so "active" here means it started; a
# crash at import (missing library, bad config) shows up as "activating" or "failed".
sleep 3
if systemctl is-active --quiet camera-broker.service \
    && [ "$(systemctl show -p NRestarts --value camera-broker.service)" = 0 ]; then
    info "camera broker is running (camera_offline stays true until the camera sends frames)"
else
    info "WARNING: camera broker is not running cleanly; check: journalctl -u camera-broker -n 50"
fi

# --- 6. kiosk ----------------------------------------------------------------------------------

if [ "$DO_KIOSK" -eq 1 ]; then
    step "Kiosk: open the game fullscreen when $KIOSK_USER logs in"
    as_user mkdir -p "$KIOSK_HOME/.config/autostart" "$KIOSK_HOME/.config/kidsar"
    render "$REPO/deploy/kidsar-kiosk.desktop" "$AUTOSTART"
    chown "$KIOSK_USER:$KIOSK_GROUP" "$AUTOSTART"
    chmod +x "$REPO/deploy/kiosk.sh"
    info "installed $AUTOSTART"
else
    rm -f "$AUTOSTART"
fi
if [ "$DO_AUTOLOGIN" -eq 1 ]; then
    if set_gdm_autologin true; then
        info "automatic login for $KIOSK_USER is on ($GDM_CONF)"
    fi
fi

step "Done"
cat <<EOF
    Reboot to test the whole boot path:  sudo reboot
    Status:   systemctl status redis-server camera-broker kidsar
    Logs:     journalctl -u camera-broker -u kidsar -f
    Frames:   curl localhost:8000/metrics      (fps near 30, camera_offline false)
    Settings: /etc/kidsar/  (then sudo systemctl restart camera-broker kidsar)
    Kiosk off: touch ~/.config/kidsar/no-kiosk  and press Alt+F4
    Guide:    docs/NUC_SETUP.md
EOF
