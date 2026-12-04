# Lightyear Frontier Archipelago

Experimental Archipelago integration for Lightyear Frontier 1.0 on Linux/Proton.
This is not yet a verified full-run release: late-game progression and some
checks remain unverified, and recipe shuffle has a known unlock timing gap.

The host needs the APWorld, while the player needs this project, Python,
`websockets`, UE4SS installed in the game, and a fresh world. The player should
back up their saves. The repository contains no game assets, saves, downloaded
tools, generated seed, or session logs. The small JSON catalogs contain runtime
IDs and logic derived from the game's data.

1. Install dependencies with `python3 -m venv .venv` and
   `.venv/bin/python -m pip install -r requirements.txt`.
2. Run `.venv/bin/python scripts/package_world.py`. Give the host the resulting
   `dist/lightyear_frontier.apworld` and use the same version for generation.
3. Generate and host the seed. Create a new game, save before any deliveries,
   and close the game. Find the resulting `World_N.sav` in the Proton prefix.
4. Prepare the bridges (use your server, slot and save path):

   ```sh
   .venv/bin/python scripts/prepare_playtest.py --server ws://HOST:38281 --slot SLOT --save /path/to/World_N.sav
   ```

   If a password is needed, set `AP_PASSWORD` in the environment. The command
   prints an undo manifest; preserve it to uninstall the bridge later.
5. Launch the same world with UE4SS enabled, then keep this client running:

   ```sh
   .venv/bin/python client/run_experimental.py --server ws://HOST:38281 --slot SLOT --save /path/to/World_N.sav
   ```

   Checks based on saved state are sent after automatic saves, normally every
   30 seconds. `--checkpoint-seconds 0` disables periodic saves;
   `--manual-save` disables all client-requested saves.
6. To uninstall, close the game and run `.venv/bin/python
   scripts/install_experimental_bridge.py --undo /path/to/manifest.json`.

The current filler item, Test Token, has no in-game effect. Keep recipe shuffle
off for now; milestone blueprint, check and goal logic are still experimental.
