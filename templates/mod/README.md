# @NAME@

A Dome Keeper mod. Edit `src/mod_main.gd` to implement it and `src/manifest.json` to set its metadata and compatibility.

## Development

This mod’s Makefile includes the root Makefile from the shared tooling repository. That repository provides the commands for setup, tests, previews, packaging, and Steam Workshop releases. [DomeKeeper-ModTools on GitHub](https://github.com/LouisT/DomeKeeper-ModTools)

For a fresh checkout, clone the tooling repository and place this mod at `DomeKeeper-ModTools/mods/@FOLDER@/`. If you used `make template`, the mod is already in place. Run `make setup` from the tooling root to install the development tools. Each run checks for the latest stable releases for your OS and updates older installations.

From `mods/@FOLDER@/`, run commands such as `make test` directly. From the tooling root, select this mod with `MOD=@FOLDER@`.

```sh
make test MOD=@FOLDER@
make preview MOD=@FOLDER@
make smoke MOD=@FOLDER@
make package MOD=@FOLDER@
make prepare MOD=@FOLDER@
```

Add standalone checks to `tests/core.gd` and game scenarios to `tests/<scenario>_smoke.gd`. Preview and smoke use the game project that `make setup` recovers from your Steam installation and imports into the tooling root’s `.local/game-project/`. Use `GAME_PCK` at setup to specify a game package or set `GAME_PROJECT` to use an external recovery.

Before publishing, update the listing in `workshop/item.vdf` and replace the 512 × 512 placeholder in `workshop/preview.png`. The starter listing is private. Inspect the staged files in `dist/workshop/`, then run `make publish MOD=@FOLDER@ STEAM_LOGIN=YOUR_STEAM_LOGIN`. Commit the assigned Workshop ID in this repository.

The manifest includes the Workshop tag `v5`. Once the item has a Workshop ID, use `make workshop-tags MOD=@FOLDER@` to preview the live tag change, then add `APPLY=1` to apply it without re-uploading the mod.
