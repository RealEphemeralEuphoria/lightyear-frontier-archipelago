# Lightyear Frontier Archipelago

Connect Lightyear Frontier to an Archipelago multiworld. Complete deliveries,
quests, and other checks to send items to your friends; receive building
blueprints in return.

> **Experimental:** The full story and some progression rules have not been
> verified in a real run, so a seed may need manual fixes. Testing has primarily
> been on Linux/Proton; Windows support is implemented but not yet verified in game.

## What you need

- Lightyear Frontier 1.0 on Windows or Linux with Proton, with UE4SS installed.
- A release bundle containing the bundled sidecar Python runtime. Players do not
  need Python installed.
- A new world and a hosted Archipelago seed.
- The same APWorld version as your seed's host.

Back up your saves before starting. The default Steam save folders are:

```text
Windows: %LOCALAPPDATA%\FarMech\Saved\SaveGames\
Proton:  ~/.steam/steam/steamapps/compatdata/1677110/pfx/drive_c/users/steamuser/AppData/Local/FarMech/Saved/SaveGames/
```

Set `LIGHTYEAR_SAVE_DIR` to override the save folder on either platform.

## Build the APWorld

Building the APWorld or packaging the runtime from source requires Python 3.10
or newer for the developer machine.

From this repository:

```sh
./lightyear build
```

Give `dist/lightyear_frontier.apworld` to the person generating the multiworld,
or upload it to your tracker. The game is listed as **Lightyear Frontier
Prototype**. Use the matching YAML when generating the seed.

Start with [Lightyear-Playtest.yaml](examples/Lightyear-Playtest.yaml) for 134
checks: one objective per quest, milestone checks, first deliveries, and 20
artifacts. The comments explain how to add more discoveries, artifacts,
deliveries, or quest objectives. Change `name` to your slot name before
generating. The sample uses the experimental Save Earth goal.
These defaults differ from older prototype YAMLs. To retain all 112 artifacts
and every quest objective when regenerating an older configuration, set
`artifact_checks: all_candidates`, `artifact_check_count: 112`, and
`quest_check_granularity: all_objectives`.

## Connect your game

Create a new world and save once before making deliveries. Close the game, then
run the one-time installer:

```sh
./lightyear install
```

On Windows, run `install.bat` instead. The installer verifies the bundled
Python runtime (copying it from `dist/runtime/<platform>` to `runtime/<platform>`
when needed), runs an offline self-test, installs and enables the UE4SS mods
and the hidden client launcher, and needs no server, slot, or save arguments.
No system Python installation is required when using a release bundle.

For development checkouts without a bundled runtime, package one first:

```sh
python scripts/package_runtime.py --platform linux-x64   # or windows-x64 / all
```

The runtime archives and dependency versions are pinned and checksum-verified
in `scripts/package_runtime.py`; the GitHub workflow
`.github/workflows/package-runtime.yml` builds per-platform runtime artifacts,
publishes permission-preserving `lightyear-runtime-<platform>.tar.gz` archives,
and verifies offline install/undo from each extracted archive on native
runners. Extract that archive at the project root to create
`runtime/<platform>`.

Keep your existing UE4SS Steam launch option (for example
`WINEDLLOVERRIDES="dwmapi=n,b" %command% -d3d12`); the installer does not
change it. Launch Lightyear Frontier normally from Steam. The client starts
automatically with the game. Open the game pause menu with `Escape` to see the
in-game Archipelago panel. On first use, click the panel to interact with its
server, slot, and password fields; press Enter to move between fields or
connect. Click outside the panel to release keyboard input back to the pause
menu. The connection is saved for that world only after a successful connection,
and later launches connect automatically with those last known good values. If
a saved connection fails, the pause menu panel shows the saved values and an
error so you can check whether the room address changed.

When a new Archipelago event arrives, including lobby chat and item
send/receive, location, hint, and goal messages, the panel briefly appears for
display. It only accepts clicks and keyboard input while the game pause menu is
open: open the pause menu, click the chat panel to type a message, and press
Enter to send it. Click outside the panel to release keyboard input back to the
pause menu. Local commands such as `/help`, `/players`, `/status`, and `/quit`
work in the panel, and server commands start with `!`. It uses the Unreal HUD
inside the game; no terminal or external overlay is needed.

The client requests a save after receiving an unlock and periodically to send
checks that rely on saved state. The client exits when the game closes.

Developer diagnostics remain available through `./lightyear setup` and
`./lightyear connect`; they are not required for normal play.

## Uninstall

To remove this integration, close the game and use the manifest path printed
during install. On Windows run `install.bat --undo <manifest>`; otherwise use
`./lightyear uninstall --undo <manifest>`. This restores the scripts and mod
settings that install changed; it does not uninstall UE4SS. The copied
`runtime/` directory is managed separately and can be deleted after uninstall
if no other install uses it.

```sh
./lightyear uninstall --undo /path/to/manifest.json
```

## Options and items

- **Recipe shuffle:** Leave this off for now. It puts crafting recipes in the
  item pool, but the game can briefly unlock one before its Archipelago item
  arrives, allowing it to be used early.
- Filler items are resource bundles delivered to your shared inventory.
  Older prototype seeds may still contain Test Tokens, which have no effect.
  Wood, Stone, and Plant Fiber bundles contain 10 each; Copper Ore, Tin Ore,
  Clay, Wheat, and Plant Oil contain 5 each; Copper Wire contains 3.
- Resource delivery has been tested in a solo Lightyear world. Multiple players
  sharing the same Lightyear world have not yet been tested.
- The larger discovery pools contain some checks whose access rules are not
  yet established; full-accessibility generation can warn about them.
