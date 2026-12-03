#!/usr/bin/env bash
# Open the game fullscreen on the TV (Chromium kiosk mode) and keep it open.
#
# Started at login by ~/.config/autostart/kidsar-kiosk.desktop (installed by scripts/setup-nuc.sh).
# Can also be run by hand from a desktop terminal: deploy/kiosk.sh
#
# To get out of kiosk mode: press Alt+F4 and, within 3 seconds, Ctrl+Alt+T for a terminal; or
# create the file below (over SSH, or from a text console with Ctrl+Alt+F3) and press Alt+F4:
#     touch ~/.config/kidsar/no-kiosk        # rm it to turn kiosk mode back on
set -u

NO_KIOSK_FLAG="${HOME}/.config/kidsar/no-kiosk"
KIOSK_URL="http://localhost:8000/"
KIOSK_WAIT_S=120
# shellcheck source=/dev/null
[ -r /etc/kidsar/kiosk.env ] && . /etc/kidsar/kiosk.env

log() { echo "kiosk: $*" >&2; logger -t kidsar-kiosk -- "$*" 2>/dev/null || true; }

find_browser() {
    local b
    for b in chromium chromium-browser google-chrome google-chrome-stable /snap/bin/chromium; do
        if command -v "$b" >/dev/null 2>&1; then command -v "$b"; return 0; fi
    done
    return 1
}

# A party appliance: never blank the screen, lock it, or pop up notifications over the game.
desktop_settings() {
    command -v gsettings >/dev/null 2>&1 || return 0
    gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null
    gsettings set org.gnome.desktop.screensaver lock-enabled false 2>/dev/null
    gsettings set org.gnome.desktop.screensaver idle-activation-enabled false 2>/dev/null
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing' 2>/dev/null
    gsettings set org.gnome.settings-daemon.plugins.power idle-dim false 2>/dev/null
    gsettings set org.gnome.desktop.notifications show-banners false 2>/dev/null
    return 0
}

wait_for_server() {
    local health="${KIOSK_URL%/}/health" i
    for ((i = 0; i < KIOSK_WAIT_S; i++)); do
        if curl -fsS -m 2 "$health" >/dev/null 2>&1; then return 0; fi
        sleep 1
    done
    log "game server not answering at $health after ${KIOSK_WAIT_S}s; opening the page anyway"
    return 1
}

main() {
    if [ -e "$NO_KIOSK_FLAG" ]; then log "$NO_KIOSK_FLAG exists; kiosk mode is off"; exit 0; fi
    local browser
    if ! browser="$(find_browser)"; then log "no Chromium found (sudo snap install chromium)"; exit 1; fi
    desktop_settings
    wait_for_server

    while [ ! -e "$NO_KIOSK_FLAG" ]; do
        log "opening $KIOSK_URL with $browser"
        # --incognito: no "restore pages?" bubble after a power cut; nothing is stored anyway.
        "$browser" \
            --kiosk "$KIOSK_URL" \
            --start-fullscreen \
            --incognito \
            --noerrdialogs \
            --disable-infobars \
            --no-first-run \
            --no-default-browser-check \
            --disable-session-crashed-bubble \
            --disable-translate \
            --disable-features=Translate,TranslateUI \
            --disable-pinch \
            --overscroll-history-navigation=0 \
            --autoplay-policy=no-user-gesture-required \
            --check-for-update-interval=31536000 \
            --password-store=basic \
            --ozone-platform-hint=auto
        log "browser exited ($?); reopening in 3 s (touch $NO_KIOSK_FLAG to stop)"
        sleep 3
    done
    log "$NO_KIOSK_FLAG exists; kiosk mode is off"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main "$@"; fi
