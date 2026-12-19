# Dome Keeper mod tools

Use one editor installation and recovered game project to develop independent Dome Keeper mods. Each checkout lives in `mods/<folder>/` and owns its source, tests, Workshop listing, release builds and Git history. The tooling repository ignores `mods/`.

## Get started

Use Git, Python 3.9+ and GNU Make. On Windows, use native Windows Python. Run commands from the tooling root.

```sh
make setup
make template MOD=DomeKeeper-newmod
make test MOD=DomeKeeper-newmod
make prepare MOD=DomeKeeper-newmod
```

`make setup` checks GitHub for the latest stable Dome Keeper Godot editor and GDRETools for your OS on every run. It verifies tool downloads against GitHub’s SHA-256 digests and caches the tools in `.local/tools/`. To install just the tools, run `python3 tools/toolchain.py`.

Install a mod-enabled build of Dome Keeper in Steam before the first setup. Setup finds the game package in your Steam libraries, recovers it into `.local/game-project/`, and imports it with the custom editor. Preview, smoke and sync use that directory automatically. Later setup runs reuse the imported project. [Dome Keeper recovery guide](https://github.com/DomeKeeperMods/Docs/wiki/Getting-Started)

If Steam discovery misses your installation, run `make setup GAME_PCK="/path/to/Dome Keeper.pck"`. To use a different recovery, set `GAME_PROJECT` to its absolute path for setup and subsequent commands. An empty external destination creates a fresh recovery. An existing recovered project can be imported in place.

To bring an existing mod into a fresh tooling checkout, clone it under `mods/`. For example, clone Tethered with `git clone https://github.com/LouisT/DomeKeeper-Tethered.git mods/DomeKeeper-Tethered`. Run Git commands for a mod inside its folder, or use `git -C mods/DomeKeeper-Tethered status`.

## Select and run a mod

`MOD` is the checkout folder name. The loader ID and ZIP name come from the selected mod's manifest. With one installed mod you can omit `MOD`. With several, pass it explicitly or set it in your environment. Inside a generated mod or the migrated Tethered checkout, the local Makefile selects that mod automatically.

| Command from the tooling root | Result |
| --- | --- |
| `make setup` | Update the tools and prepare an imported game project on macOS, Windows x86-64 or Linux x86-64. |
| `make template MOD=DomeKeeper-newmod` | Initialize a new mod repository with a working entry point, manifest, tests, Workshop listing and preview image. |
| `make test MOD=DomeKeeper-Tethered` | Run the mod's `tests/core.gd` in a disposable Godot project. |
| `make package MOD=DomeKeeper-Tethered` | Write the versioned ZIP in the mod's `dist/` directory. |
| `make sync MOD=DomeKeeper-Tethered` | Copy the selected mod's source to `GAME_PROJECT/mods-unpacked/<namespace>-<name>/`. |
| `make preview MOD=DomeKeeper-DomeWeaponIDs COUNT=1` | Launch a solo Relic Hunt. Use 2, 3 or 4 for split-screen. The default is 2. |
| `make smoke MOD=DomeKeeper-Tethered SMOKE=rejoin` | Run a packaged game test. The default is `local`. Each mod supplies its own scenarios. |
| `make online MOD=DomeKeeper-Tethered` | Build a ZIP to share and launch the installed game through Steam. |
| `make prepare MOD=DomeKeeper-Tethered` | Stage the ZIP, preview and upload VDF in the mod's `dist/workshop/`. |
| `make workshop-tags MOD=DomeKeeper-Tethered` | Preview adding the manifest tags to the existing Workshop item. |
| `make publish MOD=DomeKeeper-Tethered STEAM_LOGIN=your_login` | Upload the selected listing with SteamCMD. Set `CHANGE_NOTE` for a custom release note. |

When changing the shared tools, run `python3 -m unittest discover -s tests` at the tooling root to check template creation and multi-mod packaging, sync and Workshop staging.

## Develop a new mod

`make template MOD=DomeKeeper-newmod` creates `mods/DomeKeeper-newmod/` with the loader ID `DomeKeeper-newmod`. Use `NAMESPACE=YourName` to set the author namespace at creation. Edit the manifest to set the author, project URL and version before releasing. New manifests include the Workshop tag `v5` by default.

```text
mods/DomeKeeper-newmod/
├── .git/
├── Makefile
├── README.md
├── src/
│   ├── manifest.json
│   └── mod_main.gd
├── tests/
│   ├── core.gd
│   └── local_smoke.gd
└── workshop/
    ├── item.vdf
    └── preview.png
```

Place runtime scripts, scenes and assets in `src/`. The standalone suite runs with `tests/` mounted beside those resources, so a test can preload `../mod_main.gd`. Add `tests/<scenario>_smoke.gd` to register another `SMOKE=<scenario>` probe. The game autoloads it for that run. A successful probe prints `MOD_TEST PASS <detail>` and exits with code 0. A failing probe can print `MOD_TEST FAIL <detail>` and exit with code 1.

An optional `tests/preview.gd` is loaded as an autoload for interactive previews only. Use it to set up a playable test scenario without changing the mod ZIP. Set `PREVIEW_EDITOR_SETTINGS` in `tests/smoke_options.py` for preview-specific editor settings; the runner restores the original settings when it exits. A mod may declare `MIXED_GAME_SCENARIOS` there to use the shared roster fixture. If it also supplies `tests/roster_fixture/main.tscn`, the runner starts that scene instead, with that directory staged beside the shared `mixed_game.gd`. A script extending `../mixed_game.gd` can override `configure_loadout(loadout)` to customize the stock fixture.

Mod-specific arguments live in `tests/smoke_options.py`: use `add_arguments(parser)` to register flags and `game_arguments(parser, args)` to validate and translate them into game arguments. With Make, pass flags through `MOD_ARGS='--example value'` or use a mod-supported environment assignment after `--`, such as `make preview MOD=YourMod -- EXAMPLE=value`. GNU Make exports command-line assignments automatically; the mod decides what to read. When running `tools/smoke.py` directly, pass mod flags normally. ModTools does not maintain a list of mod-specific flags or environment names.

Replace the 512 × 512 Workshop preview and edit the title, description and visibility in `workshop/item.vdf`. New templates start with a private listing and item ID 0. Inspect `make prepare` output before using `make publish`. Install SteamCMD or set `STEAMCMD` to its executable and enter credentials at its prompt. Commit the item ID saved to the mod's VDF after the first upload so later releases update the same item.


### Workshop tags without re-uploading

Put the desired regular tags in `extra.godot.tags` in the mod's `src/manifest.json`, for example `"tags": ["v5"]`. Start the desktop Steam client, sign in as the Workshop item owner, and use the Steam-enabled Dome Keeper editor installed by `make setup`.

```sh
make workshop-tags MOD=DomeKeeper-Tethered
make workshop-tags MOD=DomeKeeper-DomeWeaponIDs
```

These commands only fetch and show the live and proposed tags. To submit a tag-only update after checking the dry run, repeat the relevant command with `APPLY=1`. The command reads the existing item ID from `workshop/item.vdf`, requires the signed-in account to own it, and preserves existing tags. It does not create a listing, upload content or a preview image, or change visibility. A private item stays private. If Steam reports an uncertain result, run the dry run again before retrying.
