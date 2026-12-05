# Party photo sharing (prototypes for Q2 and Q10)

Photos are always saved on the NUC first (`KIDSAR_PHOTO_DIR`, D10). Where they are *shared* is
still open (ARCHITECTURE §13, Q2 and Q10), so both candidates are built behind one switch in
`/etc/kidsar/kidsar.env`:

| `KIDSAR_PHOTO_SHARE` | What parents get | Needs |
|---|---|---|
| `none` (default) | Nothing; the TV says "¡Foto guardada!" | nothing |
| `drive` | QR to the photo in a Google Drive folder, any phone, any network | internet + one Google sign-in (below) |
| `lan` | QR to `http://<NUC IP>:8001/p/<id>`, a photos-only page on the NUC | phone on the home Wi-Fi |
| `drive,lan` | Drive; if the upload fails (no internet), the NUC page instead | both |

Restart after a change: `sudo systemctl restart kidsar`. Check what is active:
`curl localhost:8000/api/photo/share`.

Code: `backend/kidsar/sharing/` (`drive.py`, `lan.py`, the switch in `__init__.py`). Tests:
`backend/tests/test_sharing.py` (Drive is mocked; no Google account is used in tests).

## Home Wi-Fi page (`lan`)

- A second, tiny server on port 8001 (`KIDSAR_PHOTO_LAN_PORT`) bound to the LAN
  (`KIDSAR_PHOTO_LAN_HOST=0.0.0.0`). It serves only `/p/<id>` (page with a "Descargar foto" button)
  and `/p/<id>.jpg`. No gallery, no API, no video: the game itself stays on 127.0.0.1:8000 (D6).
- Photo ids are random 12-character tokens, so a link cannot be guessed; anyone on the Wi-Fi who
  is *shown* a link can open that one photo.
- The QR uses the NUC's LAN address, detected per photo. If detection picks the wrong interface,
  set `KIDSAR_PHOTO_LAN_URL=http://192.168.1.50:8001` (better still, give the NUC a fixed address
  in the router).
- If the NUC has a firewall on: `sudo ufw allow 8001/tcp`.
- Guests must be on the same Wi-Fi as the NUC. Some routers isolate guest networks from the main
  one: test with a phone on the network the guests will use.

## Google Drive (`drive`)

Each photo is uploaded to one folder in your Drive and shared as "anyone with the link can view".
The QR holds that link. The app asks only for the `drive.file` permission, so it can see the
folder and files it created and nothing else in your Drive.

A personal Google account is needed (not a service account: since 2024 those have no Drive
storage of their own, so uploads fail with "Service Accounts do not have storage quota").

One-time setup (about 10 minutes):

1. **Google Cloud project:** at <https://console.cloud.google.com>, create a project (e.g.
   "kidsar fiesta"), then *APIs & Services → Library → Google Drive API → Enable*.
2. **Consent screen:** *Google Auth Platform → Branding*: app name, your email. *Audience*: External,
   and add your own Google account as a test user.
3. **Client:** *Clients → Create client → Desktop app*. Download the JSON
   (`client_secret_….json`) and copy it to the NUC.
4. **On the NUC** (as the user that runs kidsar):
   ```bash
   ~/kidsar/venv-game/bin/pip install -e '<repo>/backend[drive]'
   ~/kidsar/venv-game/bin/python -m kidsar.sharing.drive auth --client-secrets ~/client_secret.json
   ```
   A browser opens for the Google sign-in (use `--no-browser` to get a URL to open elsewhere on
   the same machine). It creates the folder "Fiesta Antonio y Alex" and saves the sign-in and
   folder id to `~/.config/kidsar/drive.json` (readable only by you). Running `auth` again keeps
   the same folder.
5. **Try it:** `python -m kidsar.sharing.drive test` uploads a yellow test image and prints its link.
6. Set `KIDSAR_PHOTO_SHARE=drive,lan` (or `drive`) and restart kidsar.

Things to know:

- **Sign-in lifetime:** while the consent screen is in "Testing", Google expires the sign-in after
  about 7 days. Run step 4 again within the week before the party (or publish the app, if the
  console allows it for your account; `drive.file` does not need Google's review).
- **Slow internet:** each Drive call times out after 15 s; with `drive,lan` the photo then gets
  the NUC link. The TV waits up to 20 s for a link before showing "¡Foto guardada!".
- **If Drive is not set up** (missing `drive.json`, missing `[drive]` extra), kidsar logs an error
  at start and runs without Drive; it never stops the game.
- **After the party:** the files stay in your Drive until you delete the folder. Deleting it
  breaks the parents' links.
