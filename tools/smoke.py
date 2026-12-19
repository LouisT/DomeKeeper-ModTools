"""Run the packaged mod against an imported, private Dome Keeper staging project."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from mod import MOD_ID, MOD_ROOT, package_path
from recovery import imported_project
from toolchain import editor_command
from workspace import GAME_PROJECT, WORKSPACE, recovery_path

KEEPERS = {"engineer": "keeper1", "assessor": "keeper2", "infiltrator": "keeper3", "beastmaster": "keeper4"}


# Override individual project settings and register the original bytes for restoration after the run
def replace_settings(file, settings, stack):
    original = file.read_bytes()
    updated = original.decode()
    for key, value in settings.items():
        # Match one complete setting name at the start of a line and treat its punctuation literally
        pattern = rf"^{re.escape(key)}\s*=.*$"
        if re.search(pattern, updated, re.M):
            updated = re.sub(pattern, f"{key} = {value}", updated, flags=re.M)
        else:
            updated += f"\n{key} = {value}\n"
    # Register cleanup before writing so even a partially applied override can be restored
    stack.callback(file.write_bytes, original)
    file.write_text(updated)


# Give a running game time to shut down before forcing its process to exit
def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


# Launch the chosen scenario against the packaged mod in an isolated game profile
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    tests = MOD_ROOT / "tests"
    # Derive the scenario names from the selected mod's smoke scripts
    probes = {path.name[:-len("_smoke.gd")]: path for path in tests.glob("*_smoke.gd")}
    parser.add_argument("project", nargs="?", type=Path, default=GAME_PROJECT)
    parser.add_argument("test", choices=["preview", *sorted(probes)])
    parser.add_argument("--players", type=int, choices=range(1, 9), default=2)
    parser.add_argument("--rendered", action="store_true", help="Open the game window and capture the local or lobby test")
    parser.add_argument("--keepers", nargs="+", choices=KEEPERS, help="Keeper for each player, host devices first")
    parser.add_argument("--map", choices=["small", "medium", "large", "huge"])
    # Load optional arguments and result markers from the mod's own test hooks
    options_path = tests / "smoke_options.py"
    options = runpy.run_path(str(options_path)) if options_path.is_file() else {}
    if "add_arguments" in options:
        options["add_arguments"](parser)
    markers = tuple(label + " " for label in options.get("RESULT_MARKERS", ("MOD_TEST",)))
    success = tuple(marker + "PASS " for marker in markers)
    # Read Make's exported values directly so paths and player counts work in native Windows shells
    argv = sys.argv[1:] or [os.environ.get("SMOKE", "local")]
    if argv == ["preview"]:
        argv += ["--players", os.environ.get("COUNT", "2")]
    # Parse exported flags as arguments without passing them through a shell recipe
    try:
        mod_args = shlex.split(os.environ.get("MOD_ARGS", ""))
    except ValueError as error:
        parser.error(f"invalid MOD_ARGS: {error}")
    args = parser.parse_args([*argv, *mod_args])
    interactive = args.test == "preview"
    # Reserve a one-player count for previews because automated scenarios select their own modes
    if args.players == 1 and not interactive:
        parser.error("Use --players 1 for a preview only.")
    if interactive and args.players > 4:
        parser.error("Local preview supports 1 to 4 players.")
    # Use native single-player settings for both the solo test and a one-player preview
    solo = args.test == "solo" or args.players == 1
    # Require one Keeper per player and a fixture that actually spawns them
    if args.keepers and (len(args.keepers) != args.players or args.test in ("title", "lobby")):
        parser.error("--keepers needs one class per player in a gameplay test.")
    keeper_ids = [KEEPERS[name] for name in args.keepers] if args.keepers else []
    # Give each local preview slot a different keeper unless an explicit roster was supplied
    if interactive and not args.keepers:
        keeper_ids = list(KEEPERS.values())[:args.players]
    # Reject player counts and map overrides the requested fixture cannot use
    if args.players > 2 and args.test not in ("preview", "lan"):
        parser.error("Use preview or lan for more than two players.")
    if args.map and (args.test != "lan" or args.players < 3):
        parser.error("The map override requires the LAN fixture with at least three players.")
    extra_args = options["game_arguments"](parser, args) if "game_arguments" in options else []
    # Stage the roster scene for extra devices, custom LAN classes or a mod that requests it
    mixed_game = (args.players > 2 or (keeper_ids and args.test == "lan")
                  or args.test in options.get("MIXED_GAME_SCENARIOS", ()))
    try:
        project = recovery_path(args.project)
    except ValueError as error:
        parser.error(str(error))
    if not imported_project(project):
        parser.error(f"No imported Dome Keeper project at {project}. Run make setup first.")
    archive = package_path(MOD_ROOT / "dist")
    if not archive.is_file():
        parser.error("Build the ZIP with python3 tools/mod.py package.")
    with ExitStack() as stack:
        # Lock the recovered project so concurrent runs cannot mix profiles or settings
        lock = project / ".domekeeper-smoke.lock"
        try:
            lock.touch(exist_ok=False)
        except FileExistsError:
            parser.exit(1, f"{project} is in use. Close its current preview or smoke test and try again.\n")
        stack.callback(lock.unlink)
        temp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="mod_smoke_", dir=project)))
        mods = temp / "mods"
        mods.mkdir()
        shutil.copy2(archive, mods)
        # Use the editor's local platform for previews and isolated fixtures
        if args.test in ("lan", "preview") or mixed_game:
            project_file = project / "project.godot"
            # Remove only the Steam feature and preserve the project's other custom features
            features = re.search(r'^_custom_features\s*=\s*"([^"]*)"', project_file.read_text(), re.M)
            if features and "steam" in features[1].split(","):
                kept = [name for name in features[1].split(",") if name != "steam"]
                replace_settings(project_file, {"_custom_features": '"' + ",".join(kept) + '"'}, stack)
        # Run optional preview setup interactively and the selected test probe in automated runs
        preview_setup = tests / "preview.gd"
        autoload = None
        if interactive and preview_setup.is_file():
            autoload = ("ModPreviewSetup", preview_setup)
        elif not interactive:
            autoload = ("ModSmoke", probes[args.test])
        if autoload:
            shutil.copy2(autoload[1], temp / "probe.gd")
            # Keep optional fixture support beside the staged probe for relative script inheritance
            support = tests / "smoke_support.gd"
            if support.is_file():
                shutil.copy2(support, temp / support.name)
        # Restore the user's exact override file or remove it on exit if this run created it
        override = project / "override.cfg"
        previous = override.read_bytes() if override.exists() else None
        if previous is None:
            stack.callback(override.unlink, missing_ok=True)
        else:
            stack.callback(override.write_bytes, previous)
        scene = 'run/main_scene="res://game/Game.tscn"\n' if interactive else ""
        # Load the roster fixture when the standard game scene cannot supply the requested setup
        if mixed_game:
            for name in ["mixed_game.gd", "mixed_game.tscn"]:
                shutil.copy2(WORKSPACE / "tools/fixtures" / name, temp / name)
            scene = f'run/main_scene="res://{temp.name}/mixed_game.tscn"\n'
            # Let a mod extend roster setup with its own entry scene
            fixture = tests / "roster_fixture"
            if (fixture / "main.tscn").is_file():
                shutil.copytree(fixture, temp / fixture.name)
                scene = f'run/main_scene="res://{temp.name}/{fixture.name}/main.tscn"\n'
        # Reuse the preview profile and isolate test saves from player saves and other runs
        with override.open("a") as config:
            profile = options.get("PREVIEW_PROFILE", f"{MOD_ID} Preview") if interactive else f"{MOD_ID} Test {temp.name}"
            config.write(f'\n[application]\nconfig/name="{profile}"\n')
            config.write('config/use_custom_user_dir=false\n' + scene)
            if autoload:
                config.write(f'\n[autoload]\n{autoload[0]}="*res://{temp.name}/probe.gd"\n')
        # The editor uses zero for a single player and a separate setting for the network mode
        editor_settings = {
            "custom_play_pressed": "true", "play_mode": {"title": 1, "lobby": 2}.get(args.test, 0), "game_mode": 0,
            "nmb_of_players": 0 if solo else 1,
            "multiplayer_mode": 0 if solo else (2 if args.test == "lan" else 1),
            "p1_keeper": f'"{keeper_ids[0]}"' if keeper_ids else '"keeper1"',
            "p2_keeper": f'"{keeper_ids[1]}"' if len(keeper_ids) > 1 else '"keeper1"',
        }
        # Allow each mod to customize the editor defaults for its interactive preview
        if interactive:
            editor_settings.update(options.get("PREVIEW_EDITOR_SETTINGS", {}))
        replace_settings(project / "addons/dome_editor_ext/dome_editor_conf.tres", editor_settings, stack)
        # Load only the staged mod archive so the test exercises what Workshop subscribers receive
        replace_settings(project / "addons/mod_loader/options/profiles/current.tres", {
            "enable_mods": "true", "load_from_unpacked": "false", "load_from_local": "true",
            "load_from_steam_workshop": "false",
        }, stack)
        # Open a window for previews and pixel checks and keep other tests headless
        display = ["--windowed", "--resolution", "960x540"] if interactive or args.rendered else ["--headless"]
        common = [editor_command(), *display, "--path", str(project),
                  f"--mods-path={mods}", f"--dk-mod-id={MOD_ID}", "--max-fps", "90", *extra_args]
        # Supply the player count to the fixture and preserve host-first Keeper order
        if mixed_game:
            common.append(f"--dk-players={args.players}")
        if keeper_ids:
            common.append("--dk-keepers=" + ",".join(keeper_ids))
        # Keep the interactive preview open until the game exits or the operator interrupts it
        if interactive:
            mode = "single-player" if solo else f"{args.players}-player split-screen"
            print(f"Launching {mode} preview. Close the game or press Ctrl-C here to stop.", flush=True)
            proc = subprocess.Popen(common, cwd=project)
            stack.callback(stop, proc)
            try:
                raise SystemExit(proc.wait())
            except KeyboardInterrupt:
                raise SystemExit(130)
        # Keep automated logs outside the temporary project so they survive cleanup
        logs = Path(tempfile.mkdtemp(prefix=f"{MOD_ID}-logs-"))
        print(f"Run logs: {logs}", flush=True)
        common += ["--quit-after", "12000"]
        if args.rendered and args.test in ["lobby", "local"]:
            common.append(f"--dk-capture={logs / (args.test + '.png')}")
        if args.map:
            common.append(f"--dk-map=regular-{args.map}")
        # Launch one process per LAN peer and keep their output in separate logs
        roles = ["server", "client"] if args.test == "lan" else ["local"]
        processes = []
        for role in roles:
            logfile = logs / f"{role}.log"
            output = stack.enter_context(logfile.open("wb"))
            command = common + ([f"--{role}"] if role != "local" else [])
            proc = subprocess.Popen(command, cwd=project, stdout=output, stderr=subprocess.STDOUT)
            stack.callback(stop, proc)
            processes.append((role, proc, logfile))
            # Wait for the host to start listening before launching the client
            if role == "server":
                deadline = time.monotonic() + 40
                while "Starting IP Server" not in logfile.read_text(errors="replace"):
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise SystemExit(f"Server startup failed. See {logfile}")
                    time.sleep(0.2)
        # Bound the run time and stop waiting if a role exits without its success marker
        deadline = time.monotonic() + 150
        pending = {role for role, _, _ in processes}
        while pending and time.monotonic() < deadline:
            for role, proc, log in processes:
                if role in pending and proc.poll() is not None:
                    pending.remove(role)
                    lines = log.read_text(errors="replace").splitlines()
                    # Stop waiting for other peers if this process failed or never reported success
                    if proc.returncode or not any(line.startswith(success) for line in lines):
                        deadline = 0
            if pending:
                time.sleep(0.2)
        failed = []
        # Check each role's own output so success on one peer cannot hide a failure on another
        for role, proc, log in processes:
            lines = [line for line in log.read_text(errors="replace").splitlines()
                     if line.startswith(markers)]
            print("\n".join(lines), flush=True)
            if proc.poll() != 0 or not any(line.startswith(success) for line in lines):
                failed.append(role)
        if failed:
            raise SystemExit(f"{', '.join(failed)} failed. See {logs}")


if __name__ == "__main__":
    main()
