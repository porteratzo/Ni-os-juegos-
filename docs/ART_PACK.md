# Importing an art pack

Extra costumes, picture frames and backgrounds made elsewhere go into the game with one command (D35):

```bash
python scripts/import_art.py party-pack.zip            # or the folder; on the NUC use /opt/kidsar/venv-game/bin/python
python scripts/import_art.py party-pack.zip --check    # only say what is wrong
python scripts/import_art.py party-pack.zip --skip-bad # import the good items, leave out the rest
python scripts/import_art.py --remove                  # delete everything imported before
```

If any file is wrong, the command names it, says why, and imports nothing. Then reload the TV page. The art
is stored in the git-ignored `assets/private/`, so it never reaches the public repo. Importing the same id
again replaces it; the game's own art is never replaced.

## What is in a pack

```
party-pack/
  pack.json              {"costumes": [{"id": "dragon", "name": "Dragón"}], "frames": [...], "backgrounds": [...]}
  costumes/<id>/         torso.png 416x494, head.png and head_back.png 616x638, hand.png 211x299,
                         foot.png 220x242, thumb.png 420x420, manifest.json, optional cape.png 600x700
  frames/<id>.png        1920x1080
  backgrounds/<id>.png   1920x1080, no transparency
```

- **Ids** are 2 to 31 lowercase letters, digits or dashes, start with a letter, and differ from the game's own.
  **Names** are what the TV shows, up to 30 characters.
- **Sizes** are exact. A bigger picture of the same shape is shrunk; anything else is refused. 20 MB per file.
- **Costume pieces** need a transparent background. In `head.png` the face hole must be open, at least
  x 238-378, y 335-435. `manifest.json` works as in `docs/ADDING_A_COSTUME.md`, without `script`; list the
  cape first.
- **Frames** are transparent at x 300-1620, y 220-820, with a blank, straight, light ribbon over x 380-1540,
  y 35-145, where the game writes the names.

## Where it shows up

- **Costumes** come after the 12 party costumes: on the next floor pages, in the arrow keys, and in the random
  costumes. The number keys do not change.
- **Frames** come after the three built-in ones on the `N` key. They have no printed card.
- **Backgrounds** are stored but not shown until the people cut-out works (D30).
