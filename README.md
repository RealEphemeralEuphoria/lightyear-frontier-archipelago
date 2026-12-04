# Lightyear Frontier Archipelago

Connect Lightyear Frontier to an Archipelago multiworld. Complete deliveries,
quests, and other checks to send items to your friends; receive building
blueprints in return.

> **Experimental:** The full story and some progression rules have not been
> verified in a real run. A seed may need manual fixes. Leave recipe shuffle
> off: its unlock gate has a known timing issue.

## What you need

- Lightyear Frontier 1.0 on Linux with Proton, with UE4SS installed.
- Python 3, `venv`, and `pip`.
- A new world and a hosted Archipelago seed.
- The same APWorld version as your seed's host.

Back up your saves before starting. The default Steam save folder is:

```text
~/.steam/steam/steamapps/compatdata/1677110/pfx/drive_c/users/steamuser/AppData/Local/FarMech/Saved/SaveGames/
```

## Build the APWorld

From this repository:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/package_world.py
```

Give `dist/lightyear_frontier.apworld` to the person generating the multiworld,
or upload it to your tracker. The game is listed as **Lightyear Frontier
Prototype**. Use the matching YAML when generating the seed.

## Connect your game

1. Create a new world, save before making any deliveries, and close the game.
   Find its `World_N.sav` in the save folder above.
2. With the Archipelago server running, prepare the bridge. Replace the server,
   slot, and save path with yours:

   ```sh
   .venv/bin/python scripts/prepare_playtest.py \
     --server ws://HOST:38281 --slot SLOT --save /path/to/World_N.sav
   ```

   If the server has a password, set `AP_PASSWORD` in your environment first.
   Keep the undo manifest path printed by the command.
3. Launch Lightyear Frontier with UE4SS enabled and load the same world. Then
   start the client, using the same server, slot, and save path:

   ```sh
   .venv/bin/python client/run_experimental.py \
     --server ws://HOST:38281 --slot SLOT --save /path/to/World_N.sav
   ```

Keep the client running while you play. It requests a save after receiving an
unlock and every 30 seconds to send checks that rely on saved state. Set
`--checkpoint-seconds 0` to turn off periodic saves, or use `--manual-save` to
turn off all client-requested saves.

## Remove the bridge

Close the game, then use the manifest path printed during setup:

```sh
.venv/bin/python scripts/install_experimental_bridge.py --undo /path/to/manifest.json
```

## Current limitations

- Late-game logic, some checks, and the full-story goal still need live testing.
- Recipe shuffle can briefly expose a vanilla unlock before it is gated.
- **Test Token** is a filler item and has no in-game effect.
- The repository includes game-derived IDs and logic needed at runtime. It does
  not include game assets, saves, downloaded tools, seeds, or session logs.
