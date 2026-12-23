# Lightyear Frontier Archipelago

Lightyear Frontier Archipelago is a multiplayer randomizer for Lightyear
Frontier. Deliveries, quests, and discoveries you complete send items to other
players. You receive new building blueprints in return.

This is experimental. Some story progress and rules are not verified yet, so a
seed may need manual fixes. Most testing is on Linux/Proton. Windows support is
implemented but has not been tested in game yet.

## Before you start

You need:

- Lightyear Frontier 1.0 on Windows or Linux/Proton, with UE4SS installed.
- A release bundle for your platform from
  [Releases](https://github.com/RealEphemeralEuphoria/lightyear-frontier-archipelago/releases).
  It includes everything the game needs, so you do not need Python.
- A new save, plus the server address and player name from your host. Use the
  same version as your host.

Back up your save first. The default save folders are:

```text
Windows: %LOCALAPPDATA%\FarMech\Saved\SaveGames\
Proton:  ~/.steam/steam/steamapps/compatdata/1677110/pfx/drive_c/users/steamuser/AppData/Local/FarMech/Saved/SaveGames/
```

If your save is somewhere else, set `LIGHTYEAR_SAVE_DIR` to the folder.

## Install and play

Download `lightyear-linux-x64.tar.gz` or `lightyear-windows-x64.zip` from
[Releases](https://github.com/RealEphemeralEuphoria/lightyear-frontier-archipelago/releases)
and extract it. Then:

1. Start the game, create a new world, and save once. Close the game.
2. Run `./lightyear install` on Linux/Proton, or run `install.bat` on Windows
   from the extracted folder. This installs the game mods and the hidden
   Archipelago client. It does not need your server or save details.
3. Launch the game normally from Steam. Keep your existing UE4SS launch option
   unchanged.
4. Open the pause menu with `Escape`. Click the Archipelago panel and enter the
   server address, player name, and password from your host.
5. Press Enter to move between fields or connect. Click outside the panel to
   give keyboard control back to the pause menu.

The game remembers your connection for that world after the first successful
connect, and later launches connect for you. If a saved connection fails, the
panel shows the old details and the error so you can fix them.

During play, the panel pops up briefly to show new chat and item messages. You
can type chat only while the pause menu is open. Type `/help` in the panel for
chat commands. The client closes when the game closes.

For an AI-assisted setup prompt, see [AI_SETUP.md](AI_SETUP.md).

## Create a seed

Skip this section if someone else is making the multiworld. You only need this
when you are the host.

You need two files:

1. **Game file.** Run `./lightyear build`. This writes
   `dist/lightyear_frontier.apworld`. Give that file to the person running the
   Archipelago generator. The included runtime can run this command. A source
   checkout without it needs Python 3.10 or newer.
2. **Player settings file.** Copy
   [Lightyear-Playtest.yaml](examples/Lightyear-Playtest.yaml), change `name`
   to the player's name, and adjust the settings under
   `Lightyear Frontier Prototype:`. Send the YAML to the person generating the
   seed.

The example defaults add 134 checks. To include all 112 artifacts and every
quest objective, set `artifact_checks: all_candidates`,
`artifact_check_count: 112`, and `quest_check_granularity: all_objectives`.

### Player settings

Boolean settings accept `true` or `false`.

| Setting | Choices | Default | What it does |
| --- | --- | --- | --- |
| `delivery_checks` | true or false | `true` | Add delivery checks from the selected pool. |
| `delivery_pool` | `observed`, `first_per_group`, `standard`, `candidates` | `first_per_group` | `observed` uses the first three Wheat deliveries. `first_per_group` uses the first delivery for each of 15 colony groups. `standard` uses all 150 colony deliveries. `candidates` uses 165 deliveries, including Earth and orbital deliveries. |
| `milestone_checks` | true or false | `true` | Add delivery milestone checks. |
| `milestone_pool` | `observed`, `candidates` | `candidates` | `observed` uses two verified milestones. `candidates` uses all 13 milestones. |
| `quest_objective_checks` | true or false | `true` | Add four early delivery and building objectives. |
| `observed_quest_events` | true or false | `true` | Add 12 opening and tutorial objectives. Some callback IDs are inferred. |
| `completed_quest_checks` | true or false | `true` | Add candidate mandatory objectives, mostly checked when quests save complete. Rules are unverified. |
| `quest_check_granularity` | `one_per_quest`, `all_objectives` | `one_per_quest` | Include one objective per quest or every supported objective. |
| `endgame_quest_checks` | true or false | `true` | Add late story quests, including Save Earth deliveries. |
| `item_discovery_checks` | `off`, `progression`, `all`, `all_candidates` | `off` | Add non-crop discovery checks. `all_candidates` includes unverified IDs. |
| `item_discovery_count` | 0 to 260 | `260` | Maximum non-crop discovery checks from the chosen pool. |
| `crop_discovery_checks` | true or false | `false` | Add first discoveries of 12 normal crops. |
| `mutated_crop_discovery_checks` | true or false | `false` | Add first discoveries of 12 mutated crops. Five IDs are unobserved. |
| `artifact_checks` | `off`, `observed`, `all_candidates` | `observed` | `observed` uses 40 save-matched artifacts. `all_candidates` uses all 112 mapped artifacts, including 72 inferred IDs. |
| `artifact_check_count` | 0 to 112 | `20` | Maximum artifacts from the chosen pool. |
| `region_restore_checks` | true or false | `false` | Add saved region-health checks. Restoration logic is incomplete. |
| `research_delivery_checks` | true or false | `false` | Add candidate research checks from saved chip unlocks. Reward provenance is unverified. |
| `construct_reward_scope` | `tested`, `milestone_candidates` | `milestone_candidates` | `tested` uses two tested blueprints. `milestone_candidates` uses all 58 milestone blueprints. |
| `mech_upgrade_shuffle` | true or false | `false` | Shuffle milestone chips and mech modules. Unverified in game. |
| `recipe_shuffle` | true or false | `false` | Shuffle milestone recipes. The gate can leave an early unlock window. |
| `progression_pacing` | `guided`, `balanced`, `chaos` | `guided` | `guided` keeps three early tools local. `balanced` places one early blueprint. `chaos` adds no early preference. |
| `unverified_check_progression` | true or false | `false` | Allow progression items on checks with incomplete rules. With this off, those checks hold filler only. |
| `delivery_goal` | `milestone_2`, `milestone_4`, `milestone_8`, `milestone_13`, `save_earth` | `save_earth` | Complete a delivery milestone or the Save Earth story goal. |

## Running from source

If you downloaded the source code instead of a release bundle, build the
included runtime once:

```sh
python scripts/package_runtime.py --platform linux-x64   # or windows-x64 / all
```

Then use the same install commands as above.

## Uninstall

Close the game. When you installed, the installer printed a path to a manifest
file. Run one of these commands with that path:

```sh
./lightyear uninstall --undo /path/to/manifest.json
```

On Windows, run `install.bat --undo <manifest>`. This puts the original mod
files back. It does not remove UE4SS. You can delete the `runtime` folder after
uninstalling if no other install uses it.

## Notes

- Leave recipe shuffle off for now. The game can unlock a recipe before its
  Archipelago item arrives, so the player can use it early.
- Filler items are resource bundles. Wood, Stone, and Plant Fiber bundles give
  10. Copper Ore, Tin Ore, Clay, Wheat, and Plant Oil give 5. Copper Wire gives 3.
  Older prototype seeds may contain Test Tokens with no effect.
- Resource delivery works in a solo Lightyear world. Shared worlds are untested.
- Larger discovery pools include checks without complete access rules, so
  full-accessibility generation can warn about them.

## AI disclosure

AI tools wrote parts of this project, including code, tests, and documentation.
