# Lightyear Frontier Archipelago

Connect Lightyear Frontier to an Archipelago multiworld. Complete deliveries,
quests, and other checks to send items to other players, and receive building
blueprints in return.

This integration is experimental. We have not verified the full story or some
progression rules in a real run, so a seed may need manual fixes. Testing has
mostly run on Linux/Proton. Windows support exists but is unverified in game.

## AI disclosure

AI tools wrote parts of this project, including code, tests, and documentation.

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

## Install and play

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

## Generate a seed

Skip this section if someone else is generating the multiworld. You need the
APWorld file and a YAML for each player.

### APWorld

The APWorld adds this game to Archipelago. Build it with:

```sh
./lightyear build
```

It writes `dist/lightyear_frontier.apworld`. Give that file to the person
generating the seed. The bundled runtime can run this command. Without the
runtime, you need Python 3.10 or newer.

### YAML

The YAML selects checks and options for one player. Copy
[Lightyear-Playtest.yaml](examples/Lightyear-Playtest.yaml). Change `name` to the
player's slot name and edit the options under `Lightyear Frontier Prototype:`.
Boolean options accept `true` or `false`.

The playtest defaults add 134 checks. To include all 112 artifacts and every
quest objective, set `artifact_checks: all_candidates`,
`artifact_check_count: 112`, and `quest_check_granularity: all_objectives`.

| Option | Values | Default | Effect |
| --- | --- | --- | --- |
| `delivery_checks` | boolean | `true` | Add delivery checks from the selected pool. |
| `delivery_pool` | `observed`, `first_per_group`, `standard`, `candidates` | `first_per_group` | `observed` uses the first three Wheat deliveries. `first_per_group` uses the first delivery for each of 15 colony groups. `standard` uses all 150 colony deliveries. `candidates` uses 165 deliveries, including Earth and orbital deliveries. |
| `milestone_checks` | boolean | `true` | Add delivery milestone checks. |
| `milestone_pool` | `observed`, `candidates` | `candidates` | `observed` uses two verified milestones. `candidates` uses all 13 milestones. |
| `quest_objective_checks` | boolean | `true` | Add four early delivery and building objectives. |
| `observed_quest_events` | boolean | `true` | Add 12 opening and tutorial objectives. Some callback IDs are inferred. |
| `completed_quest_checks` | boolean | `true` | Add candidate mandatory objectives, mostly checked when quests save complete. Rules are unverified. |
| `quest_check_granularity` | `one_per_quest`, `all_objectives` | `one_per_quest` | Include one objective per quest or every supported objective. |
| `endgame_quest_checks` | boolean | `true` | Add late story quests, including Save Earth deliveries. |
| `item_discovery_checks` | `off`, `progression`, `all`, `all_candidates` | `off` | Add non-crop discovery checks. `all_candidates` includes unverified IDs. |
| `item_discovery_count` | 0 to 260 | `260` | Maximum non-crop discovery checks from the chosen pool. |
| `crop_discovery_checks` | boolean | `false` | Add first discoveries of 12 normal crops. |
| `mutated_crop_discovery_checks` | boolean | `false` | Add first discoveries of 12 mutated crops. Five IDs are unobserved. |
| `artifact_checks` | `off`, `observed`, `all_candidates` | `observed` | `observed` uses 40 save-matched artifacts. `all_candidates` uses all 112 mapped artifacts, including 72 inferred IDs. |
| `artifact_check_count` | 0 to 112 | `20` | Maximum artifacts from the chosen pool. |
| `region_restore_checks` | boolean | `false` | Add saved region-health checks. Restoration logic is incomplete. |
| `research_delivery_checks` | boolean | `false` | Add candidate research checks from saved chip unlocks. Reward provenance is unverified. |
| `construct_reward_scope` | `tested`, `milestone_candidates` | `milestone_candidates` | `tested` uses two tested blueprints. `milestone_candidates` uses all 58 milestone blueprints. |
| `mech_upgrade_shuffle` | boolean | `false` | Shuffle milestone chips and mech modules. Unverified in game. |
| `recipe_shuffle` | boolean | `false` | Shuffle milestone recipes. The gate can leave an early unlock window. |
| `progression_pacing` | `guided`, `balanced`, `chaos` | `guided` | `guided` keeps three early tools local. `balanced` places one early blueprint. `chaos` adds no early preference. |
| `unverified_check_progression` | boolean | `false` | Allow progression items on checks with incomplete rules. With this off, those checks hold filler only. |
| `delivery_goal` | `milestone_2`, `milestone_4`, `milestone_8`, `milestone_13`, `save_earth` | `save_earth` | Complete a delivery milestone or the Save Earth story goal. |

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
