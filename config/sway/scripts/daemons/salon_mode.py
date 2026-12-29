#!/usr/bin/env python3
"""Modo salón para un TV conectado por HDMI.

Vigila las salidas de Sway. Al conectar un TV (HDMI-A-*):
- deja activo solo el TV,
- oculta Waybar,
- redirige el audio al sink HDMI guardando el anterior,
- lanza Heronite en modo consola a pantalla completa.
Con una app de ~/.config/sway/salon/high-res-apps.conf abierta sube el TV a
4K UHD (3840x2160@30, scale 2). Al entrar en modo salón lanza los comandos de
~/.config/sway/salon/salon-autostart.conf. Al desconectarlo restaura la
pantalla interna, el audio y Waybar.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
STATE_DIR = STATE_HOME / "sway-salon"
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_HOME / "sway-salon.lock"
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
HIGH_RES_APPS_FILE = CONFIG_HOME / "sway/salon/high-res-apps.conf"
SALON_AUTOSTART_FILE = CONFIG_HOME / "sway/salon/salon-autostart.conf"

_high_res_cache: tuple[tuple[int, int] | None, list[str]] = (None, [])
_autostart_cache: tuple[tuple[int, int] | None, list[str]] = (None, [])

SWAYMSG = shutil.which("swaymsg") or "/run/current-system/sw/bin/swaymsg"
WPCTL = shutil.which("wpctl") or "/run/current-system/sw/bin/wpctl"
PW_DUMP = shutil.which("pw-dump") or "/run/current-system/sw/bin/pw-dump"
PGREP = shutil.which("pgrep") or "/run/current-system/sw/bin/pgrep"
PKILL = shutil.which("pkill") or "/run/current-system/sw/bin/pkill"

TV_PREFIX = "HDMI-A-"
INTERNAL_PREFIXES = ("eDP-", "LVDS-", "DSI-")
WAYBAR_NAMES = (".waybar-wrapped", "waybar")
SWAYBG_NAMES = (".swaybg-wrapped", "swaybg")
TV_MIN_REFRESH_MHZ = 59500
TV_PREFERRED_REFRESH_MHZ = 60000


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


def swaymsg(*args: str) -> subprocess.CompletedProcess:
    return run_command([SWAYMSG, *args])


def get_outputs() -> list[dict] | None:
    result = swaymsg("-t", "get_outputs")
    if result.returncode != 0:
        return None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, list) else None


def window_tree() -> dict | None:
    result = swaymsg("-t", "get_tree")
    if result.returncode != 0:
        return None
    try:
        tree = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return tree if isinstance(tree, dict) else None


def heronite_window_present() -> bool:
    tree = window_tree()
    if tree is None:
        return False

    stack = [tree]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        properties = node.get("window_properties") or {}
        if (
            node.get("app_id") == "app.heronite.Heronite"
            or properties.get("class") == "Heronite"
            or node.get("name") == "Heronite"
        ):
            return True
        stack.extend(node.get("nodes") or [])
        stack.extend(node.get("floating_nodes") or [])
    return False


def load_high_res_patterns() -> list[str]:
    global _high_res_cache
    try:
        stat = HIGH_RES_APPS_FILE.stat()
        signature: tuple[int, int] | None = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        signature = None
    if _high_res_cache[0] == signature:
        return list(_high_res_cache[1])

    patterns: list[str] = []
    if signature is not None:
        try:
            for raw in HIGH_RES_APPS_FILE.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                pattern = line.lower()
                if pattern not in patterns:
                    patterns.append(pattern)
        except OSError:
            patterns = []
    _high_res_cache = (signature, patterns)
    return list(patterns)


def load_autostart_commands() -> list[str]:
    global _autostart_cache
    try:
        stat = SALON_AUTOSTART_FILE.stat()
        signature: tuple[int, int] | None = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        signature = None
    if _autostart_cache[0] == signature:
        return list(_autostart_cache[1])

    commands: list[str] = []
    if signature is not None:
        try:
            for raw in SALON_AUTOSTART_FILE.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                commands.append(line)
        except OSError:
            commands = []
    _autostart_cache = (signature, commands)
    return list(commands)


def session_token() -> str:
    ppid = os.getppid()
    try:
        stat = Path(f"/proc/{ppid}/stat").read_text(encoding="utf-8")
        fields = stat.rsplit(")", 1)[1].split()
        starttime = fields[19] if len(fields) > 19 else "?"
        return f"{ppid}:{starttime}"
    except (OSError, IndexError):
        return str(ppid)


def launch_autostart(state: dict[str, Any], log: Logger) -> None:
    commands = load_autostart_commands()
    if not commands:
        return
    session = session_token()
    if state.get("autostart_session") == session:
        log.debug("autostart de salón ya lanzado en esta sesión")
        return
    for command in commands:
        try:
            process = subprocess.Popen(
                ["/bin/sh", "-c", command],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
        except OSError as error:
            log.warning(f"no se pudo lanzar autostart '{command}': {error}")
            continue
        threading.Thread(target=process.wait, daemon=True).start()
        log.info(f"autostart salón -> {command}")
    state["autostart_session"] = session


def high_res_window_present(log: Logger) -> str | None:
    patterns = load_high_res_patterns()
    if not patterns:
        return None
    tree = window_tree()
    if tree is None:
        return None

    stack = [tree]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        properties = node.get("window_properties") or {}
        text = " ".join(
            str(value or "")
            for value in (
                node.get("app_id"),
                properties.get("class"),
            )
        ).lower()
        for pattern in patterns:
            if pattern in text:
                log.debug(f"patrón de alta resolución en ventana: {pattern}")
                return pattern

        pid = node.get("pid")
        if isinstance(pid, int):
            try:
                cmdline = (
                    Path(f"/proc/{pid}/cmdline")
                    .read_bytes()
                    .replace(b"\0", b" ")
                    .decode("utf-8", "replace")
                    .lower()
                )
            except OSError:
                cmdline = ""
            for pattern in patterns:
                if pattern in cmdline:
                    log.debug(f"patrón de alta resolución en cmdline: {pattern}")
                    return pattern

        stack.extend(node.get("nodes") or [])
        stack.extend(node.get("floating_nodes") or [])
    return None


def find_tv(outputs: list[dict]) -> dict | None:
    for output in outputs:
        if isinstance(output, dict) and str(output.get("name") or "").startswith(TV_PREFIX):
            return output
    return None


def find_internal(outputs: list[dict]) -> dict | None:
    for prefix in INTERNAL_PREFIXES:
        for output in outputs:
            if not isinstance(output, dict):
                continue
            if str(output.get("name") or "").startswith(prefix):
                return output
    return None


def mode_string(output: dict | None) -> str | None:
    if not output:
        return None
    mode = output.get("current_mode") or {}
    width = mode.get("width")
    height = mode.get("height")
    if isinstance(width, int) and isinstance(height, int):
        return f"{width}x{height}"
    return None


def best_mode_string(output: dict | None) -> str | None:
    if not output:
        return None
    best: tuple[tuple[int, int], str] | None = None
    for mode in output.get("modes") or []:
        if not isinstance(mode, dict):
            continue
        width = mode.get("width")
        height = mode.get("height")
        refresh = mode.get("refresh") or 0
        if not isinstance(width, int) or not isinstance(height, int):
            continue
        key = (width * height, int(refresh) if isinstance(refresh, (int, float)) else 0)
        candidate = (key, f"{width}x{height}")
        if best is None or candidate[0] > best[0]:
            best = candidate
    return best[1] if best else None


def format_refresh(refresh_mhz: int) -> str:
    if refresh_mhz % 1000 == 0:
        return f"{refresh_mhz // 1000}Hz"
    return f"{refresh_mhz / 1000:.3f}".rstrip("0").rstrip(".") + "Hz"


def best_tv_mode(output: dict | None) -> tuple[str, int] | None:
    """Mayor resolución con al menos 60 Hz; a igual resolución, la más cercana a 60 Hz."""
    if not output:
        return None
    best: tuple[tuple[int, int], str, int] | None = None
    for mode in output.get("modes") or []:
        if not isinstance(mode, dict):
            continue
        width = mode.get("width")
        height = mode.get("height")
        refresh = mode.get("refresh") or 0
        if not isinstance(width, int) or not isinstance(height, int):
            continue
        if not isinstance(refresh, (int, float)):
            continue
        refresh_mhz = int(refresh)
        if refresh_mhz < TV_MIN_REFRESH_MHZ:
            continue
        key = (width * height, -abs(refresh_mhz - TV_PREFERRED_REFRESH_MHZ))
        candidate = (key, f"{width}x{height}@{format_refresh(refresh_mhz)}", width)
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None:
        return None
    return best[1], best[2]


def best_tv_high_mode(output: dict | None) -> tuple[str, int] | None:
    """Mayor resolución 16:9 disponible, aunque sea a menos de 60 Hz."""
    if not output:
        return None
    best: tuple[tuple[int, int, int], str, int] | None = None
    for mode in output.get("modes") or []:
        if not isinstance(mode, dict):
            continue
        width = mode.get("width")
        height = mode.get("height")
        refresh = mode.get("refresh") or 0
        if not isinstance(width, int) or not isinstance(height, int) or height <= 0:
            continue
        if not isinstance(refresh, (int, float)):
            continue
        aspect = width / height
        widescreen = int(abs(aspect - 16 / 9) < 0.02)
        key = (widescreen, width * height, int(refresh))
        candidate = (
            key,
            f"{width}x{height}@{format_refresh(int(refresh))}",
            width,
        )
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None:
        return None
    return best[1], best[2]


def scale_for_width(width: int) -> str:
    return "2" if width >= 3840 else "1"


def output_command(
    name: str,
    *parts: str,
    log: Logger,
    retries: int = 15,
    delay: float = 0.2,
) -> bool:
    last_error = ""
    for attempt in range(retries):
        result = swaymsg("output", name, *parts)
        if result.returncode == 0:
            return True
        last_error = (result.stderr or result.stdout).strip()
        if attempt + 1 < retries:
            time.sleep(delay)
    log.warning(f"no se pudo aplicar 'output {name} {' '.join(parts)}': {last_error}")
    return False


def apply_tv_mode(tv_name: str, high_res: bool, log: Logger) -> bool:
    outputs = get_outputs() or []
    tv = next(
        (
            output
            for output in outputs
            if isinstance(output, dict) and output.get("name") == tv_name
        ),
        None,
    )
    chosen = best_tv_high_mode(tv) if high_res else best_tv_mode(tv)
    if chosen is not None:
        mode, width = chosen
    else:
        mode = best_mode_string(tv)
        width = None
    if mode is None:
        log.warning(f"no se encontró modo para {tv_name}")
        return False
    output_command(tv_name, "mode", mode, log=log)
    output_command(tv_name, "pos", "0", "0", log=log)
    scale = scale_for_width(width) if width is not None else "1"
    output_command(tv_name, "scale", scale, log=log)
    log.info(f"modo de TV -> {mode} (scale {scale})")
    return True


def load_state() -> dict[str, Any]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict[str, Any]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(STATE_FILE)


def processes_running(names: tuple[str, ...]) -> bool:
    return any(
        run_command([PGREP, "-x", name], timeout=2).returncode == 0
        for name in names
    )


def stop_processes(names: tuple[str, ...]) -> bool:
    for name in names:
        run_command([PKILL, "-x", name], timeout=3)
    return not processes_running(names)


def waybar_running() -> bool:
    return processes_running(WAYBAR_NAMES)


def stop_waybar(log: Logger) -> bool:
    if not waybar_running():
        log.debug("Waybar no estaba en ejecución")
        return False
    if not stop_processes(WAYBAR_NAMES):
        log.warning("no se pudo detener Waybar")
        return False
    log.info("Waybar detenida")
    return True


def start_waybar(log: Logger) -> None:
    if waybar_running():
        log.debug("Waybar ya está en ejecución")
        return
    result = swaymsg("exec", "waybar")
    if result.returncode != 0:
        log.warning(f"no se pudo relanzar Waybar: {(result.stderr or result.stdout).strip()}")
        return
    log.info("Waybar relanzada")


def stop_swaybg(log: Logger) -> None:
    if not processes_running(SWAYBG_NAMES):
        return
    if not stop_processes(SWAYBG_NAMES):
        log.warning("no se pudo detener swaybg")
        return
    log.info("swaybg huérfano detenido")


def load_pw_dump() -> list[dict[str, Any]]:
    result = run_command([PW_DUMP], timeout=5)
    if result.returncode != 0:
        return []
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [obj for obj in data if isinstance(obj, dict)]


def list_sinks(data: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if data is None:
        data = load_pw_dump()

    sinks: list[dict[str, Any]] = []
    for obj in data:
        if not isinstance(obj, dict):
            continue
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if props.get("media.class") != "Audio/Sink":
            continue
        node_id = obj.get("id")
        if not isinstance(node_id, int):
            continue
        name = str(props.get("node.name") or "")
        description = str(props.get("node.description") or "")
        haystack = " ".join(
            str(props.get(key) or "")
            for key in (
                "node.name",
                "node.description",
                "alsa.name",
                "device.profile.description",
                "device.profile.name",
                "api.alsa.card.name",
            )
        ).lower()
        sinks.append(
            {
                "id": node_id,
                "name": name,
                "description": description,
                "hdmi": any(token in haystack for token in ("hdmi", "displayport")),
            }
        )
    return sinks


def parse_profile_classes(profile: dict[str, Any]) -> dict[str, set[int]]:
    classes = profile.get("classes")
    if not isinstance(classes, list) or not classes:
        return {}
    out: dict[str, set[int]] = {}
    for item in classes[1:]:
        if not isinstance(item, list) or len(item) < 4:
            continue
        class_name = item[0]
        devices = item[3]
        if isinstance(class_name, str) and isinstance(devices, list):
            out[class_name] = {d for d in devices if isinstance(d, int)}
    return out


def list_audio_devices(data: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if data is None:
        data = load_pw_dump()

    devices: list[dict[str, Any]] = []
    for obj in data:
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if props.get("media.class") != "Audio/Device":
            continue
        device_id = obj.get("id")
        if not isinstance(device_id, int):
            continue
        profiles = [
            profile
            for profile in (info.get("params") or {}).get("EnumProfile") or []
            if isinstance(profile, dict)
        ]
        has_hdmi = any(
            "hdmi" in str(profile.get("name") or "")
            and profile.get("available") == "yes"
            for profile in profiles
        )
        if not has_hdmi:
            continue
        devices.append(
            {
                "id": device_id,
                "name": str(props.get("device.name") or ""),
                "description": str(props.get("device.description") or ""),
                "profiles": profiles,
            }
        )
    return devices


def active_node_profile_devices(
    data: list[dict[str, Any]], device_id: int
) -> dict[str, set[int]]:
    active: dict[str, set[int]] = {}
    for obj in data:
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if props.get("device.id") != device_id:
            continue
        media_class = props.get("media.class")
        profile_device = props.get("card.profile.device")
        if media_class in ("Audio/Sink", "Audio/Source") and isinstance(profile_device, int):
            active.setdefault(media_class, set()).add(profile_device)
    return active


def current_profile(
    device: dict[str, Any], data: list[dict[str, Any]]
) -> dict[str, Any] | None:
    active = active_node_profile_devices(data, device["id"])
    if not active:
        return None
    for profile in device["profiles"]:
        classes = parse_profile_classes(profile)
        classes = {name: devs for name, devs in classes.items() if devs}
        if classes == active:
            return profile
    return None


def find_desktop_profile(
    device: dict[str, Any],
    *,
    preferred_name: str | None = None,
    has_input: bool = True,
) -> dict[str, Any] | None:
    available = [
        profile
        for profile in device["profiles"]
        if profile.get("available") == "yes"
        and "hdmi" not in str(profile.get("name") or "")
    ]
    if preferred_name:
        exact = next(
            (profile for profile in available if profile.get("name") == preferred_name),
            None,
        )
        if exact is not None:
            return exact
    preferred_names = []
    if has_input:
        preferred_names.append("output:analog-stereo+input:analog-stereo")
    preferred_names += ["output:analog-stereo", "input:analog-stereo"]
    for wanted in preferred_names:
        profile = next(
            (profile for profile in available if profile.get("name") == wanted),
            None,
        )
        if profile is not None:
            return profile
    if not available:
        return None
    return max(available, key=lambda profile: int(profile.get("priority") or 0))


def find_hdmi_profile(
    device: dict[str, Any], state: dict[str, Any]
) -> dict[str, Any] | None:
    available = [
        profile
        for profile in device["profiles"]
        if profile.get("available") == "yes"
        and "hdmi" in str(profile.get("name") or "")
    ]
    stereo = [
        profile
        for profile in available
        if "hdmi-stereo" in str(profile.get("name") or "")
    ]
    pool = stereo or available
    if not pool:
        return None
    desktop_profile = str(state.get("desktop_profile") or "")
    wants_input = "input:analog-stereo" in desktop_profile
    preferred = (
        "output:hdmi-stereo+input:analog-stereo"
        if wants_input
        else "output:hdmi-stereo"
    )
    exact = next(
        (profile for profile in pool if profile.get("name") == preferred),
        None,
    )
    if exact is not None:
        return exact
    return max(pool, key=lambda profile: int(profile.get("priority") or 0))


def capture_desktop_profile(
    state: dict[str, Any],
    log: Logger,
    data: list[dict[str, Any]] | None = None,
) -> bool:
    data = data if data is not None else load_pw_dump()
    devices = list_audio_devices(data)
    if not devices:
        return False
    device = devices[0]
    current = current_profile(device, data)
    if current is not None and "hdmi" not in str(current.get("name") or ""):
        name = str(current.get("name"))
        if name and state.get("desktop_profile") != name:
            state["desktop_profile"] = name
            log.debug(f"perfil de audio de escritorio guardado: {name}")
            return True
        return False
    if state.get("desktop_profile"):
        return False
    active = active_node_profile_devices(data, device["id"])
    profile = find_desktop_profile(
        device, has_input="Audio/Source" in active
    )
    if profile is None:
        return False
    name = str(profile.get("name") or "")
    if not name:
        return False
    state["desktop_profile"] = name
    log.debug(f"perfil de audio de escritorio inferido: {name}")
    return True


def set_card_profile(device_id: int, profile: dict[str, Any], log: Logger) -> bool:
    index = profile.get("index")
    if not isinstance(index, int):
        log.warning(f"perfil sin índice: {profile.get('name')}")
        return False
    result = run_command([WPCTL, "set-profile", str(device_id), str(index)])
    if result.returncode != 0:
        log.warning(
            f"no se pudo aplicar el perfil {profile.get('name')}: "
            f"{(result.stderr or result.stdout).strip()}"
        )
        return False
    return True


def default_sink_id() -> int | None:
    result = run_command([WPCTL, "status"], timeout=5)
    if result.returncode != 0:
        return None
    in_sinks = False
    for line in result.stdout.splitlines():
        stripped = line.strip(" │├─└")
        if stripped.startswith("Sinks:"):
            in_sinks = True
            continue
        if not in_sinks:
            continue
        if stripped.startswith(("Sources:", "Filters:", "Streams:", "Devices:")):
            break
        match = re.search(r"\*\s*(\d+)\.", stripped)
        if match:
            return int(match.group(1))
    return None


def capture_desktop_sink(state: dict[str, Any], log: Logger) -> bool:
    sinks = list_sinks()
    default_id = default_sink_id()
    default = next((sink for sink in sinks if sink["id"] == default_id), None)

    candidate: dict[str, Any] | None = None
    if default is not None and not default["hdmi"]:
        candidate = default
    elif not state.get("desktop_sink"):
        candidate = next(
            (
                sink
                for sink in sinks
                if not sink["hdmi"]
                and "analog" in f"{sink['name']} {sink['description']}".lower()
            ),
            None,
        )
        if candidate is None:
            candidate = next((sink for sink in sinks if not sink["hdmi"]), None)

    if candidate is None or not candidate["name"]:
        return False
    if state.get("desktop_sink") == candidate["name"]:
        return False
    state["desktop_sink"] = candidate["name"]
    log.debug(f"sink de escritorio guardado: {candidate['name']}")
    return True


def find_hdmi_sink() -> dict[str, Any] | None:
    sinks = [sink for sink in list_sinks() if sink["hdmi"]]
    if not sinks:
        return None
    for sink in sinks:
        text = f"{sink['name']} {sink['description']}".lower()
        if "hdmi" in text:
            return sink
    return sinks[0]


def wait_for_hdmi_sink(timeout: float = 5.0) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout
    while True:
        sink = find_hdmi_sink()
        if sink is not None:
            return sink
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.25)


def wait_for_desktop_sink(
    name: str | None, timeout: float = 5.0
) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout
    while True:
        sinks = list_sinks()
        if name:
            match = next((sink for sink in sinks if sink["name"] == name), None)
            if match is not None:
                return match
        fallback = next(
            (
                sink
                for sink in sinks
                if not sink["hdmi"]
                and "analog" in f"{sink['name']} {sink['description']}".lower()
            ),
            None,
        )
        if fallback is None:
            fallback = next((sink for sink in sinks if not sink["hdmi"]), None)
        if fallback is not None and time.monotonic() >= deadline:
            return fallback
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.25)


def switch_audio_to_hdmi(state: dict[str, Any], log: Logger) -> None:
    data = load_pw_dump()
    capture_desktop_sink(state, log)
    capture_desktop_profile(state, log, data)

    devices = list_audio_devices(data)
    sink = find_hdmi_sink()
    if sink is None:
        if not devices:
            log.warning("no se encontró dispositivo con perfiles HDMI; no se cambia el audio")
            return
        device = devices[0]
        profile = find_hdmi_profile(device, state)
        if profile is None:
            log.warning("no se encontró perfil HDMI disponible; no se cambia el audio")
            return
        current = current_profile(device, data)
        if current is None or current.get("name") != profile.get("name"):
            if not set_card_profile(device["id"], profile, log):
                return
            log.info(
                f"perfil de audio -> {profile.get('name')} "
                f"({profile.get('description')})"
            )
        sink = wait_for_hdmi_sink()

    if sink is None:
        log.warning("no se encontró sink HDMI; no se cambia el audio")
        return
    if default_sink_id() == sink["id"]:
        log.debug("el audio ya estaba en HDMI")
        return
    result = run_command([WPCTL, "set-default", str(sink["id"])])
    if result.returncode != 0:
        log.warning(f"no se pudo cambiar el audio a HDMI: {result.stderr.strip()}")
        return
    log.info(f"audio -> {sink['description'] or sink['name']} ({sink['id']})")


def restore_audio(state: dict[str, Any], log: Logger) -> None:
    data = load_pw_dump()
    devices = list_audio_devices(data)
    if devices:
        device = devices[0]
        preferred_name = (
            str(state.get("desktop_profile"))
            if isinstance(state.get("desktop_profile"), str)
            else None
        )
        profile = find_desktop_profile(
            device, preferred_name=preferred_name, has_input=True
        )
        current = current_profile(device, data)
        if (
            profile is not None
            and (current is None or current.get("name") != profile.get("name"))
        ):
            if set_card_profile(device["id"], profile, log):
                log.info(
                    f"perfil de audio restaurado -> {profile.get('name')} "
                    f"({profile.get('description')})"
                )

    name = state.get("desktop_sink")
    if not isinstance(name, str) or not name:
        log.debug("sin sink de escritorio guardado")
        return
    sink = wait_for_desktop_sink(name)
    if sink is None:
        log.warning(f"no se encontró el sink guardado {name}; no se restaura el audio")
        return
    if default_sink_id() == sink["id"]:
        log.debug("el audio ya estaba en el sink de escritorio")
        return
    result = run_command([WPCTL, "set-default", str(sink["id"])])
    if result.returncode != 0:
        log.warning(f"no se pudo restaurar el audio: {result.stderr.strip()}")
        return
    log.info(f"audio restaurado -> {sink['description'] or sink['name']} ({sink['id']})")


def find_heronite() -> str | None:
    user = os.environ.get("USER", "")
    candidates = [
        shutil.which("heronite-rs"),
        str(Path.home() / ".nix-profile/bin/heronite-rs"),
        "/run/current-system/sw/bin/heronite-rs",
        str(Path("/etc/profiles/per-user") / user / "bin/heronite-rs") if user else None,
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def launch_heronite(log: Logger) -> None:
    heronite = find_heronite()
    if heronite is None:
        log.warning("no se encontró heronite-rs; no se lanza el lanzador")
        return
    try:
        process = subprocess.Popen(
            [heronite, "--console", "--fullscreen"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError as error:
        log.warning(f"no se pudo lanzar Heronite: {error}")
        return
    threading.Thread(target=process.wait, daemon=True).start()
    log.info("Heronite lanzado en modo consola")


def enter_salon(
    tv_name: str,
    state: dict[str, Any],
    log: Logger,
    *,
    launch: bool,
    high_res: bool,
) -> None:
    outputs = get_outputs() or []

    internal = find_internal(outputs)
    internal_name = (
        str(internal.get("name"))
        if internal is not None and internal.get("name")
        else str(state.get("internal_output") or "eDP-1")
    )
    internal_mode = mode_string(internal)
    if internal_mode:
        state["internal_mode"] = internal_mode
    if internal is not None and isinstance(internal.get("scale"), (int, float)):
        state["internal_scale"] = internal["scale"]
    state["internal_output"] = internal_name

    if not output_command(tv_name, "enable", log=log):
        save_state(state)
        return

    apply_tv_mode(tv_name, high_res, log)

    if internal_name and internal_name != tv_name:
        output_command(internal_name, "disable", log=log)
    swaymsg("focus", "output", tv_name)

    stop_swaybg(log)

    if not state.get("waybar_stopped"):
        if stop_waybar(log):
            state["waybar_stopped"] = True
    elif waybar_running():
        stop_waybar(log)

    switch_audio_to_hdmi(state, log)
    launch_autostart(state, log)
    if launch:
        launch_heronite(log)

    state["in_salon"] = True
    save_state(state)


def exit_salon(state: dict[str, Any], log: Logger) -> None:
    internal_name = str(state.get("internal_output") or "eDP-1")
    outputs = get_outputs() or []
    internal = next(
        (
            output
            for output in outputs
            if isinstance(output, dict) and output.get("name") == internal_name
        ),
        None,
    )
    if internal is None:
        internal = find_internal(outputs)
        if internal is not None and internal.get("name"):
            internal_name = str(internal.get("name"))

    if output_command(internal_name, "enable", log=log):
        mode = state.get("internal_mode") or mode_string(internal)
        if mode:
            output_command(internal_name, "mode", str(mode), log=log)
        scale = state.get("internal_scale")
        if isinstance(scale, (int, float)):
            output_command(internal_name, "scale", str(scale), log=log)
        output_command(internal_name, "pos", "0", "0", log=log)
    swaymsg("focus", "output", internal_name)

    restore_audio(state, log)

    if state.get("waybar_stopped"):
        if waybar_running():
            log.debug("Waybar ya está en ejecución; no se relanza")
        else:
            start_waybar(log)
        state["waybar_stopped"] = False

    state.pop("autostart_session", None)
    state["in_salon"] = False
    save_state(state)


def sync(
    current_tv: str | None,
    high_res: bool,
    initial: bool,
    state: dict[str, Any],
    log: Logger,
) -> tuple[str | None, bool]:
    outputs = get_outputs()
    if outputs is None:
        log.debug("swaymsg -t get_outputs falló")
        return current_tv, high_res

    tv_output = find_tv(outputs)
    tv_name = str(tv_output.get("name")) if tv_output is not None and tv_output.get("name") else None

    if initial:
        stop_swaybg(log)

    if tv_name and tv_name != current_tv:
        launch = not heronite_window_present() if initial else True
        matched = high_res_window_present(log)
        high = matched is not None
        log.info(f"TV detectado: {tv_name}")
        if high:
            log.info(f"modo 4K activado por: {matched}")
        enter_salon(tv_name, state, log, launch=launch, high_res=high)
        return tv_name, high

    if not tv_name and current_tv is not None:
        log.info("TV desconectado")
        exit_salon(state, log)
        return None, False

    if tv_name and current_tv == tv_name:
        matched = high_res_window_present(log)
        high = matched is not None
        if high != high_res:
            if high:
                log.info(f"modo 4K activado por: {matched}")
            else:
                log.info("modo 4K desactivado; volviendo a 1080p60")
            apply_tv_mode(tv_name, high, log)
            return tv_name, high

    if initial:
        if not tv_name and state.get("in_salon"):
            log.info("estado de salón sin TV; restaurando escritorio")
            exit_salon(state, log)
            return None, False
        if not tv_name and not state.get("in_salon"):
            if capture_desktop_sink(state, log):
                save_state(state)

    return current_tv, high_res


def subscribe(state: dict[str, Any], log: Logger) -> int:
    process = subprocess.Popen(
        [SWAYMSG, "-m", "-r", "-t", "subscribe", '["output","window"]'],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if process.stdout is None:
        return 1

    current_tv, high_res = sync(None, False, True, state, log)
    decoder = json.JSONDecoder()
    buffer = ""

    try:
        for line in process.stdout:
            buffer += line
            while True:
                buffer = buffer.lstrip()
                if not buffer:
                    break
                try:
                    _event, index = decoder.raw_decode(buffer)
                except json.JSONDecodeError:
                    break
                buffer = buffer[index:]
                time.sleep(0.15)
                current_tv, high_res = sync(
                    current_tv, high_res, False, state, log
                )
    except KeyboardInterrupt:
        pass
    finally:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()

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
        state = load_state()
        return subscribe(state, log)
    finally:
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()


if __name__ == "__main__":
    sys.exit(main())
