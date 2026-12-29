#!/usr/bin/env python3
"""Reproduce sonidos al conectar o desconectar la alimentación."""

from __future__ import annotations

import argparse
import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
LOCK_FILE = STATE_HOME / "sway-power-sounds.lock"
POWER_DIR = Path("/sys/class/power_supply")
POLL_INTERVAL = 1.0
SCRIPT_DIR = Path(__file__).resolve().parent
SOUND_SCRIPT = SCRIPT_DIR.parent / "helpers/ui-sound.sh"


class Logger:
    def __init__(self, verbose: bool) -> None:
        self.verbose = verbose

    def info(self, message: str) -> None:
        print(message, file=sys.stderr)

    def debug(self, message: str) -> None:
        if self.verbose:
            print(message, file=sys.stderr)


def read_value(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return None


def mains_online() -> bool | None:
    if not POWER_DIR.exists():
        return None

    states: list[bool] = []
    for entry in sorted(POWER_DIR.iterdir()):
        if read_value(entry / "type") not in ("Mains", "USB"):
            continue
        online = read_value(entry / "online")
        if online is None:
            continue
        states.append(online == "1")

    return any(states) if states else None


def play_sound(name: str, log: Logger) -> None:
    if not SOUND_SCRIPT.exists():
        return
    try:
        result = subprocess.run(
            [str(SOUND_SCRIPT), "--debounce", "power", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if result.returncode != 0:
            log.debug(f"ui-sound.sh terminó con {result.returncode}")
    except (OSError, subprocess.TimeoutExpired) as error:
        log.debug(f"no se pudo reproducir {name}: {error}")


def watch(log: Logger) -> None:
    previous = mains_online()
    log.debug(f"estado inicial de alimentación: {previous}")

    while True:
        time.sleep(POLL_INTERVAL)
        current = mains_online()
        if current is None:
            continue
        if previous is None:
            previous = current
            log.debug(f"estado inicial de alimentación: {previous}")
            continue
        if current == previous:
            continue

        name = "power-plug.oga" if current else "power-unplug.oga"
        log.info("alimentación " + ("conectada" if current else "desconectada"))
        play_sound(name, log)
        previous = current


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="mostrar detalles")
    args = parser.parse_args()
    log = Logger(args.verbose)

    STATE_HOME.mkdir(parents=True, exist_ok=True)
    lock_handle = LOCK_FILE.open("w")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.debug("ya hay una instancia en ejecución")
        lock_handle.close()
        return 0

    try:
        watch(log)
    except KeyboardInterrupt:
        pass
    finally:
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
