# AI-assisted setup

Copy this prompt for an AI assistant:

```text
Install Lightyear Frontier Archipelago in this repo. Read README.md. Use the
bundled Python runtime if present; do not ask me to install Python or run pip.
Do not change my Steam launch options. Back up my saves, and only touch UE4SS
mod files through the installer.
```

1. Close the game and back up your saves.
2. Download the release bundle for the platform from GitHub Releases and
   extract it, or use the source checkout and package the runtime with
   `python scripts/package_runtime.py --platform linux-x64` (or `windows-x64` /
   `all`).
3. Get the matching `.apworld`, or run `./lightyear build`.
4. Run `./lightyear install` on Linux/Proton or `install.bat` on Windows.
5. Launch from Steam, open the pause menu with `Escape`, and enter the server,
   slot, and password.
6. To uninstall, run `./lightyear uninstall --undo <manifest>` or
   `install.bat --undo <manifest>` with the manifest path from install.

Mac is unsupported. Windows is unverified in game.
