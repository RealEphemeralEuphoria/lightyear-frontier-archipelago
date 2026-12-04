# Lightyear Frontier Archipelago

Connect Lightyear Frontier to an Archipelago multiworld. Complete deliveries,
quests, and other checks to send items to your friends; receive building
blueprints in return.

> **Experimental:** The full story and some progression rules have not been
> verified in a real run, so a seed may need manual fixes. This is extremely experimental and vibe coded. It has only been tested on Linux at this time.

## What you need

- Lightyear Frontier 1.0 on Linux with Proton, with UE4SS installed.
- Python 3. The launcher sets up its own environment and dependency.
- A new world and a hosted Archipelago seed.
- The same APWorld version as your seed's host.

Back up your saves before starting. The default Steam save folder is:

```text
~/.steam/steam/steamapps/compatdata/1677110/pfx/drive_c/users/steamuser/AppData/Local/FarMech/Saved/SaveGames/
```

## Build the APWorld

From this repository:

```sh
./lightyear build
```

Give `dist/lightyear_frontier.apworld` to the person generating the multiworld,
or upload it to your tracker. The game is listed as **Lightyear Frontier
Prototype**. Use the matching YAML when generating the seed.

Start with [Lightyear-Curated.yaml](examples/Lightyear-Curated.yaml) for 134
checks: one objective per quest, milestone checks, first deliveries, and 20
artifacts. The comments explain how to add more discoveries, artifacts,
deliveries, or quest objectives. Change `name` to your slot name before
generating. The sample uses the experimental Save Earth goal.
These defaults differ from older prototype YAMLs. To retain every artifact and
quest objective when regenerating an older configuration, set
`artifact_check_count: 112` and `quest_check_granularity: all_objectives`.

## Connect your game

1. Create a new world, save before making any deliveries, and close the game.
   Find its `World_N.sav` in the save folder above.
2. With the Archipelago server running, install the scripts that connect the
   game to Archipelago. Replace the server, slot, and save path with yours:

   ```sh
   ./lightyear setup \
     --server ws://HOST:38281 --slot SLOT --save /path/to/World_N.sav
   ```

   If the server has a password, set `AP_PASSWORD` in your environment first.
   Keep the undo manifest path printed by the command.
3. Launch Lightyear Frontier with UE4SS enabled and load the same world. Then
   start the client, using the same server, slot, and save path:

   ```sh
   ./lightyear connect \
     --server ws://HOST:38281 --slot SLOT --save /path/to/World_N.sav
   ```

Keep the client running while you play. It requests a save after receiving an
unlock and every 30 seconds to send checks that rely on saved state. Set
`--checkpoint-seconds 0` to turn off periodic saves, or use `--manual-save` to
turn off all client-requested saves.

The first `setup` or `connect` run creates a local Python environment and
downloads the client dependency. If your system cannot create the environment,
install your distribution's Python venv package and try again.

## Uninstall

To remove this integration, close the game and use the manifest path printed
during setup. This restores the scripts and mod settings that setup changed;
it does not uninstall UE4SS.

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
