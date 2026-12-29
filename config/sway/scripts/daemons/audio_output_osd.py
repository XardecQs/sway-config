#!/usr/bin/env python3
"""Muestra un OSD cuando cambia el sink de audio predeterminado.

Vigila el sink por defecto de PipeWire con wpctl y, al cambiar, muestra la
salida actual mediante swayosd-client.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
LOCK_FILE = STATE_HOME / "sway-audio-osd.lock"

WPCTL = shutil.which("wpctl") or "/run/current-system/sw/bin/wpctl"
OSD_CLIENT = Path(__file__).resolve().parent.parent / "helpers/osd-client.sh"
SWAYOSD_CLIENT = (
    str(OSD_CLIENT)
    if OSD_CLIENT.exists()
    else shutil.which("swayosd-client") or "/run/current-system/sw/bin/swayosd-client"
)
POLL_INTERVAL = 1.0

PROPERTY_LINE = re.compile(r'^\s*\*?\s*([\w.-]+)\s*=\s*"(.*)"\s*$')


class Logger:
    def __init__(self, verbose: bool) -> None:
        self.verbose = verbose

    def info(self, message: str) -> None:
        print(message, file=sys.stderr)

    def warning(self, message: str) -> None:
        print(message, file=sys.stderr)

    def debug(self, message: str) -> None:
        if self.verbose:
            print(message, file=sys.stderr)


def run_command(command: list[str], timeout: float = 5) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(command, 1, "", str(error))


def default_sink() -> tuple[str, str] | None:
    result = run_command([WPCTL, "inspect", "@DEFAULT_AUDIO_SINK@"], timeout=3)
    if result.returncode != 0:
        return None

    props: dict[str, str] = {}
    for line in result.stdout.splitlines():
        match = PROPERTY_LINE.match(line)
        if match:
            props[match.group(1)] = match.group(2)

    name = props.get("node.name", "")
    description = (
        props.get("node.description")
        or props.get("node.nick")
        or props.get("device.description")
        or name
    )
    if not name and not description:
        return None
    return name or description, description or name


def show_output_osd(description: str, log: Logger) -> None:
    result = run_command(
        [
            SWAYOSD_CLIENT,
            "--custom-message",
            f"Salida: {description}",
            "--custom-icon",
            "audio-card",
        ]
    )
    if result.returncode != 0:
        log.warning(
            f"swayosd-client falló: {(result.stderr or result.stdout).strip()}"
        )


def watch(log: Logger) -> None:
    previous = default_sink()
    log.debug(f"sink inicial: {previous}")

    while True:
        time.sleep(POLL_INTERVAL)
        current = default_sink()
        if current is None:
            continue
        if previous is None:
            previous = current
            log.debug(f"sink inicial: {previous}")
            continue
        if current[0] == previous[0]:
            continue

        log.info(f"salida de audio cambiada: {previous[1]} -> {current[1]}")
        show_output_osd(current[1], log)
        previous = current


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="mostrar detalles")
    args = parser.parse_args()
    log = Logger(args.verbose)

    if not Path(WPCTL).exists():
        log.warning(f"no se encontró wpctl ({WPCTL})")
        return 1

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
