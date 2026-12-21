# Lightyear Frontier Archipelago

Connect Lightyear Frontier to an Archipelago multiworld. Complete deliveries,
quests, and other checks to send items to other players, and receive building
blueprints in return.

This integration is experimental. We have not verified the full story or some
progression rules in a real run, so a seed may need manual fixes. Testing has
mostly run on Linux/Proton. Windows support exists but is unverified in game.

## Requirements

- Lightyear Frontier 1.0 on Windows or Linux/Proton with UE4SS installed.
- A release bundle with the bundled Python runtime. Players do not need Python.
- A new world and a hosted seed with the same APWorld version as its host.

Back up your saves first. Default save folders:

```text
Windows: %LOCALAPPDATA%\FarMech\Saved\SaveGames\
Proton:  ~/.steam/steam/steamapps/compatdata/1677110/pfx/drive_c/users/steamuser/AppData/Local/FarMech/Saved/SaveGames/
```

Set `LIGHTYEAR_SAVE_DIR` to override this path.

## Build the APWorld

Building the APWorld or packaging the runtime needs Python 3.10 or newer.

```sh
./lightyear build
```

Give `dist/lightyear_frontier.apworld` to the seed host. Use the matching YAML,
such as [Lightyear-Playtest.yaml](examples/Lightyear-Playtest.yaml). Change
`name` to your slot name. The playtest YAML adds 134 checks. To keep all 112
artifacts and every quest objective in an older config, set
`artifact_checks: all_candidates`, `artifact_check_count: 112`, and
`quest_check_granularity: all_objectives`.

## Install

Create a new world, save once, and close the game. Then run:

```sh
./lightyear install
```

On Windows, run `install.bat`. The installer checks the bundled runtime, copies
it to `runtime/<platform>` if needed, runs a self-test, and installs the UE4SS
mods and launcher. It needs no server, slot, or save arguments.

For a source checkout without a bundled runtime:

```sh
python scripts/package_runtime.py --platform linux-x64   # or windows-x64 / all
```

Keep your existing UE4SS Steam launch option unchanged, then launch the game
from Steam. The client starts with the game. Open the pause menu with `Escape`
to use the Archipelago panel.

On first use, click the panel to edit server, slot, and password. Press Enter to
move fields or connect. Click outside the panel to release keyboard input. The
client saves the connection for that world only after a successful connection.
Later launches connect automatically. If a saved connection fails, the panel
shows the saved values and an error.

New lobby events briefly show the panel for reading. Input works only while the
pause menu is open. Local commands are `/help`, `/players`, `/status`, and
`/quit`. Server commands start with `!`. The client requests saves after
unlocks and periodically, and exits when the game closes.

For an AI-assisted setup prompt, see [AI_SETUP.md](AI_SETUP.md).

## Uninstall

Close the game and run one of these with the manifest path printed by the
installer:

```sh
./lightyear uninstall --undo /path/to/manifest.json
```

On Windows, run `install.bat --undo <manifest>`. This restores the mod scripts
and settings but leaves UE4SS installed. The copied `runtime/` directory is
managed separately and can be deleted if no other install uses it.

## Notes

- Leave recipe shuffle off for now. The game can unlock a recipe before its
  Archipelago item arrives, so the player can use it early.
- Filler items are resource bundles. Wood, Stone, and Plant Fiber bundles give
  10. Copper Ore, Tin Ore, Clay, Wheat, and Plant Oil give 5. Copper Wire gives 3.
  Older prototype seeds may contain Test Tokens with no effect.
- Resource delivery works in a solo Lightyear world. Shared worlds are untested.
- Larger discovery pools include checks without complete access rules, so
  full-accessibility generation can warn about them.
