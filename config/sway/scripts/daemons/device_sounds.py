#!/usr/bin/env python3
"""Reproduce sonidos al conectar o desconectar dispositivos USB."""

from __future__ import annotations

import argparse
import fcntl
import os
import shutil
import subprocess
import sys
from pathlib import Path

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
LOCK_FILE = STATE_HOME / "sway-device-sounds.lock"
UDEVADM = shutil.which("udevadm") or "/run/current-system/sw/bin/udevadm"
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


def play_sound(name: str, log: Logger) -> None:
    if not SOUND_SCRIPT.exists():
        return
    try:
        result = subprocess.run(
            [str(SOUND_SCRIPT), "--debounce", "device", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if result.returncode != 0:
            log.debug(f"ui-sound.sh terminó con {result.returncode}")
    except (OSError, subprocess.TimeoutExpired) as error:
        log.debug(f"no se pudo reproducir {name}: {error}")


def is_real_usb_device(props: dict[str, str]) -> bool:
    if props.get("DEVTYPE") != "usb_device":
        return False
    if props.get("ACTION") not in ("add", "remove"):
        return False
    if props.get("PRODUCT", "").startswith("1d6b/"):
        return False
    if props.get("ID_USB_DRIVER") == "hub":
        return False
    return True


def watch(log: Logger) -> None:
    command = [
        UDEVADM,
        "monitor",
        "--udev",
        "--subsystem-match=usb",
        "--property",
    ]
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    props: dict[str, str] = {}

    try:
        assert process.stdout is not None
        for raw_line in process.stdout:
            line = raw_line.strip()
            if line:
                if "=" in line:
                    key, value = line.split("=", 1)
                    props[key] = value
                continue

            if not props:
                continue
            current = props
            props = {}
            if not is_real_usb_device(current):
                continue

            action = current.get("ACTION")
            name = (
                "device-added.oga"
                if action == "add"
                else "device-removed.oga"
            )
            log.info(
                "dispositivo USB "
                + ("conectado" if action == "add" else "desconectado")
            )
            play_sound(name, log)
    except KeyboardInterrupt:
        pass
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="mostrar detalles")
    args = parser.parse_args()
    log = Logger(args.verbose)

    if not Path(UDEVADM).exists():
        log.info(f"no se encontró udevadm ({UDEVADM})")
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
