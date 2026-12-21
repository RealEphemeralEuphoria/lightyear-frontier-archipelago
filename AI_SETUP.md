# AI-assisted setup

Use this guide if an AI assistant is helping you install or regenerate the
Lightyear Frontier Archipelago integration.

## Prompt to give an AI assistant

> You are helping me install Lightyear Frontier Archipelago in this repository.
> Read `README.md` first, then follow this file. Do not change my Steam launch
> options. Use the bundled Python runtime when present; do not ask me to
> install Python or run `pip` for a release install. Keep my saves backed up and
> do not edit game files outside the UE4SS mod directory managed by the
> installer.

## Setup steps

1. Confirm the game is closed.
2. Back up the Lightyear Frontier save folder shown in `README.md`.
3. Generate or obtain the matching `.apworld`:
   - Use the version supplied by the seed host, or run `./lightyear build`
     (requires Python 3.10+ on the build machine).
   - Users who only need to connect to an existing seed do not need to build
     the APWorld.
4. From the repository root, run the one-time installer:
   - Linux/Proton: `./lightyear install`
   - Windows: `install.bat`
5. Keep the existing UE4SS Steam launch option unchanged, then launch
   Lightyear Frontier normally from Steam.
6. Open the pause menu with `Escape` and use the in-game Archipelago panel.
   Enter the server, slot, and password for the seed. The connection is saved
   per world only after a successful connection.
7. To uninstall, close the game and run `./lightyear uninstall --undo <manifest>`
   on Linux or `install.bat --undo <manifest>` on Windows, using the manifest
   path printed by the installer.

## If the bundled runtime is missing

Release bundles include `runtime/<platform>/`. In a source checkout, package it
first:

```sh
python scripts/package_runtime.py --platform linux-x64   # or windows-x64 / all
```

Mac is not supported. Windows support is implemented but has not been verified
in-game yet.
