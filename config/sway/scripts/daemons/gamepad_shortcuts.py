#!/usr/bin/env python3
"""Atajos de teclado para el mando en modo PlayStation.

Escucha el dispositivo evdev del mando (sin capturarlo) y traduce:
- Home + D-pad izquierda -> workspace anterior
- Home + D-pad derecha   -> workspace siguiente
- Home + D-pad arriba    -> subir volumen
- Home + D-pad abajo     -> bajar volumen
- Home + Círculo         -> cerrar la ventana enfocada
"""

from __future__ import annotations

import argparse
import fcntl
import os
import select
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
LOCK_FILE = STATE_HOME / "sway-gamepad.lock"

SWAYMSG = shutil.which("swaymsg") or "/run/current-system/sw/bin/swaymsg"
WPCTL = shutil.which("wpctl") or "/run/current-system/sw/bin/wpctl"
OSD_CLIENT = Path(__file__).resolve().parent.parent / "helpers/osd-client.sh"
SWAYOSD_CLIENT = (
    str(OSD_CLIENT) if OSD_CLIENT.exists() else shutil.which("swayosd-client")
)
INPUT_DIR = Path("/dev/input")
SYSFS_INPUT = Path("/sys/class/input")

EV_KEY = 1
EV_ABS = 3
BTN_EAST = 305
BTN_MODE = 316
ABS_HAT0X = 16
ABS_HAT0Y = 17

INPUT_EVENT = struct.Struct("qqHHi")
ACTION_COOLDOWN = 0.25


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


def capability_bits(path: Path) -> set[int]:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return set()
    words = text.split()
    bits: set[int] = set()
    count = len(words)
    for index, word in enumerate(words):
        try:
            value = int(word, 16)
        except ValueError:
            continue
        base = (count - 1 - index) * 64
        for bit in range(64):
            if value & (1 << bit):
                bits.add(base + bit)
    return bits


def event_device_name(path: Path) -> str:
    try:
        return (SYSFS_INPUT / path.name / "device" / "name").read_text(
            encoding="utf-8"
        ).strip()
    except OSError:
        return ""


def is_gamepad(path: Path) -> bool:
    name = event_device_name(path).lower()
    if "motion sensors" in name or "touchpad" in name:
        return False
    device_dir = SYSFS_INPUT / path.name / "device" / "capabilities"
    keys = capability_bits(device_dir / "key")
    axes = capability_bits(device_dir / "abs")
    if BTN_MODE not in keys or ABS_HAT0X not in axes:
        return False
    if "wireless controller" in name or "gamesir" in name or "dualshock" in name or "dualsense" in name:
        return True
    events = capability_bits(device_dir / "ev")
    return EV_KEY in events and EV_ABS in events


def find_gamepad_event() -> Path | None:
    try:
        candidates = sorted(INPUT_DIR.glob("event*"))
    except OSError:
        return None
    for path in candidates:
        if is_gamepad(path):
            return path
    return None


def sway_command(log: Logger, *args: str) -> None:
    result = run_command([SWAYMSG, *args])
    if result.returncode != 0:
        log.warning(
            f"swaymsg {' '.join(args)} falló: "
            f"{(result.stderr or result.stdout).strip()}"
        )
        return
    log.debug(f"swaymsg {' '.join(args)}")


def change_volume(log: Logger, up: bool) -> None:
    if SWAYOSD_CLIENT:
        result = run_command(
            [SWAYOSD_CLIENT, "--output-volume", "raise" if up else "lower"]
        )
        if result.returncode != 0:
            log.warning(
                f"swayosd-client falló: {(result.stderr or result.stdout).strip()}"
            )
            return
        log.debug("volumen " + ("subido" if up else "bajado"))
        return

    command = [WPCTL, "set-volume"]
    if up:
        command.append("-l")
        command.append("1")
    command.extend(["@DEFAULT_AUDIO_SINK@", "5%+" if up else "5%-"])
    result = run_command(command)
    if result.returncode != 0:
        log.warning(
            f"wpctl set-volume falló: {(result.stderr or result.stdout).strip()}"
        )
        return
    log.debug("volumen " + ("subido" if up else "bajado"))


def handle_event(
    event_type: int,
    code: int,
    value: int,
    state: dict[str, object],
    log: Logger,
) -> None:
    if event_type == EV_KEY:
        if code == BTN_MODE:
            state["home_down"] = value != 0
            log.debug(f"Home {'down' if value else 'up'}")
            return
        if code == BTN_EAST and value == 1 and state["home_down"]:
            now = time.monotonic()
            if now - float(state["last_action"]) >= ACTION_COOLDOWN:
                state["last_action"] = now
                log.info("Home + Círculo -> cerrar ventana enfocada")
                sway_command(log, "kill")
            return

    if event_type == EV_ABS and code == ABS_HAT0X:
        previous = state["hat_x"]
        state["hat_x"] = value
        if not state["home_down"] or value == 0 or value == previous:
            return
        now = time.monotonic()
        if now - float(state["last_action"]) < ACTION_COOLDOWN:
            return
        state["last_action"] = now
        if value < 0:
            log.info("Home + D-pad izquierda -> workspace anterior")
            sway_command(log, "workspace", "prev_on_output")
        else:
            log.info("Home + D-pad derecha -> workspace siguiente")
            sway_command(log, "workspace", "next_on_output")
        return

    if event_type == EV_ABS and code == ABS_HAT0Y:
        previous = state["hat_y"]
        state["hat_y"] = value
        if not state["home_down"] or value == 0 or value == previous:
            return
        now = time.monotonic()
        if now - float(state["last_action"]) < ACTION_COOLDOWN:
            return
        state["last_action"] = now
        if value < 0:
            log.info("Home + D-pad arriba -> subir volumen")
            change_volume(log, True)
        else:
            log.info("Home + D-pad abajo -> bajar volumen")
            change_volume(log, False)


def run(verbose: bool) -> int:
    log = Logger(verbose)
    fd: int | None = None
    device: Path | None = None
    state: dict[str, object] = {
        "home_down": False,
        "hat_x": 0,
        "hat_y": 0,
        "last_action": 0.0,
    }
    buffer = bytearray()
    last_open_error: str | None = None

    try:
        while True:
            if fd is None:
                found = find_gamepad_event()
                if found is None:
                    time.sleep(1.0)
                    continue
                try:
                    fd = os.open(found, os.O_RDONLY | os.O_NONBLOCK)
                except OSError as error:
                    message = str(error)
                    if message != last_open_error:
                        log.warning(f"no se pudo abrir {found}: {message}")
                        last_open_error = message
                    time.sleep(1.0)
                    continue
                device = found
                last_open_error = None
                buffer.clear()
                state["home_down"] = False
                state["hat_x"] = 0
                state["hat_y"] = 0
                log.info(f"mando detectado: {device}")

            try:
                ready, _, _ = select.select([fd], [], [], 1.0)
            except (OSError, ValueError):
                os.close(fd)
                fd = None
                continue

            if not ready:
                continue

            try:
                chunk = os.read(fd, INPUT_EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError as error:
                log.info(f"mando desconectado ({error})")
                os.close(fd)
                fd = None
                continue

            if not chunk:
                log.info(f"mando desconectado: {device}")
                os.close(fd)
                fd = None
                continue

            buffer.extend(chunk)
            while len(buffer) >= INPUT_EVENT.size:
                raw = bytes(buffer[: INPUT_EVENT.size])
                del buffer[: INPUT_EVENT.size]
                _sec, _usec, event_type, code, value = INPUT_EVENT.unpack(raw)
                handle_event(event_type, code, value, state, log)
    except KeyboardInterrupt:
        pass
    finally:
        if fd is not None:
            os.close(fd)

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="mostrar detalles")
    args = parser.parse_args()
    log = Logger(args.verbose)

    if not Path(SWAYMSG).exists():
        log.warning(f"no se encontró swaymsg ({SWAYMSG})")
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
        return run(args.verbose)
    finally:
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()


if __name__ == "__main__":
    sys.exit(main())
