"""Prepare the Dome Keeper Workshop item or publish it with SteamCMD."""
import argparse
import os
import re
import shutil
import signal
import subprocess
import sys

from workshop import OUTPUT, UPLOAD, prepare, remember_id

# Match a success message that explicitly confirms publication, upload or update
SUCCESS = re.compile(rb"\bsuccess[.!][^\r\n]*(?:published|uploaded|updated)", re.I)


# Find the native SteamCMD program while allowing a custom installation outside PATH
def find_steamcmd():
    override = os.environ.get("STEAMCMD")
    candidates = [override] if override else ["steamcmd", "steamcmd.sh"]
    for candidate in candidates:
        executable = shutil.which(candidate)
        if executable:
            return executable
    raise ValueError("Install SteamCMD or set STEAMCMD to its executable path.")


# Keep login and Steam Guard interactive and require Steam to confirm the actual upload
def publish(steamcmd, login):
    command = [steamcmd, "+@ShutdownOnFailedCommand", "1", "+login", login,
               "+workshop_build_item", str(UPLOAD), "+quit"]
    confirmed = False
    tail = b""
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as steam:
        try:
            # Forward partial lines immediately because password prompts can lack a newline
            while chunk := steam.stdout.read1(8192):
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
                # Keep the previous chunk's tail so a confirmation can span two reads
                text = tail + chunk
                confirmed = confirmed or bool(SUCCESS.search(text))
                tail = text[-512:]
            result = steam.wait()
        finally:
            if steam.poll() is None:
                steam.terminate()
    # Steam can assign the item ID even when the manifest upload times out
    assigned = remember_id()
    if assigned == "0":
        raise ValueError("SteamCMD did not return an item ID. Check your Workshop items before retrying.")
    url = f"https://steamcommunity.com/sharedfiles/filedetails/?id={assigned}"
    if result or not confirmed:
        raise ValueError(f"SteamCMD did not confirm publication. Check {url} before retrying this item.")
    print(f"Published {url}")


# Default to local staging and take Make variable values directly from the environment
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    stage = commands.add_parser("prepare", help="build the local Workshop payload")
    upload = commands.add_parser("publish", help="stage and upload using an interactive Steam login")
    upload.add_argument("login", nargs="?", default=os.environ.get("STEAM_LOGIN"))
    for command in (stage, upload):
        command.add_argument("note", nargs="?", default=os.environ.get("CHANGE_NOTE", ""))
    argv = sys.argv[1:] or ["prepare"]
    args = parser.parse_args(argv)
    if args.action == "publish":
        if not args.login:
            parser.error("publish requires a Steam login argument or STEAM_LOGIN")
        steamcmd = find_steamcmd()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    # Reserve the staging directory for the entire prepare and publish sequence
    lock = OUTPUT / ".release-lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        sys.exit(f"Release in progress. If the previous process has stopped, remove {lock} and retry.")
    try:
        prepare(args.note)
        sys.stdout.flush()
        if args.action == "publish":
            publish(steamcmd, args.login)
    finally:
        lock.rmdir()


# Route normal termination through cleanup so an interrupted upload releases the staging lock
def stop(signum, frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
