#!/usr/bin/env python3
"""Gestiona workspaces sin huecos.

Mueve ventanas tiling nuevas al menor workspace libre y compacta la numeración
cuando un workspace queda vacío, renombrando los superiores para tapar huecos.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
LOCK_FILE = STATE_HOME / "sway-new-window.lock"
SALON_STATE_FILE = STATE_HOME / "sway-salon/state.json"

SWAYMSG = shutil.which("swaymsg") or "/run/current-system/sw/bin/swaymsg"


def run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True)


def salon_active() -> bool:
    try:
        data = json.loads(SALON_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("in_salon") is True


def swaymsg(*args: str) -> subprocess.CompletedProcess:
    return run([SWAYMSG, *args])


def get_tree() -> dict | None:
    result = swaymsg("-t", "get_tree")
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None


def focused_workspace_name() -> str | None:
    result = swaymsg("-t", "get_workspaces")
    if result.returncode != 0:
        return None
    try:
        workspaces = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(workspaces, list):
        return None
    for workspace in workspaces:
        if isinstance(workspace, dict) and workspace.get("focused"):
            return str(workspace.get("name"))
    return None


def children(node: dict) -> list[dict]:
    return list(node.get("nodes", [])) + list(node.get("floating_nodes", []))


def find_path(
    node: dict, container_id: int, path: list[dict] | None = None
) -> list[dict] | None:
    if path is None:
        path = []
    path = path + [node]

    if node.get("id") == container_id:
        return path

    for child in children(node):
        found = find_path(child, container_id, path)
        if found is not None:
            return found

    return None


def find_workspace(path: list[dict]) -> dict | None:
    for node in reversed(path):
        if node.get("type") == "workspace":
            return node
    return None


def path_is_floating(path: list[dict]) -> bool:
    for node in path:
        if node.get("type") == "floating_con":
            return True
        if node.get("floating") in ("auto_on", "user_on"):
            return True
    return False


def leaf_windows(node: dict) -> list[dict]:
    if node.get("type") in ("con", "floating_con"):
        if not node.get("nodes") and not node.get("floating_nodes"):
            return [node]

    leaves: list[dict] = []
    for child in children(node):
        leaves.extend(leaf_windows(child))
    return leaves


def workspace_nodes(node: dict) -> list[dict]:
    workspaces: list[dict] = []
    if node.get("type") == "workspace":
        workspaces.append(node)
    for child in children(node):
        workspaces.extend(workspace_nodes(child))
    return workspaces


def window_identity(node: dict) -> str | None:
    app_id = node.get("app_id")
    if isinstance(app_id, str) and app_id.strip():
        return app_id.strip().lower()
    properties = node.get("window_properties") or {}
    window_class = properties.get("class")
    if isinstance(window_class, str) and window_class.strip():
        return window_class.strip().lower()
    return None


def choose_target_workspace(tree: dict, current_workspace: dict) -> int | None:
    current_output = current_workspace.get("output")

    used: set[int] = set()
    for workspace in workspace_nodes(tree):
        if workspace.get("name") == "__i3_scratch":
            continue
        if current_output is not None and workspace.get("output") != current_output:
            continue
        num = workspace.get("num")
        if isinstance(num, int) and num > 0 and leaf_windows(workspace):
            used.add(num)

    target = 1
    while target in used:
        target += 1
    return target


def find_app_workspace(
    tree: dict, current_workspace: dict, identity: str, exclude_id: int | None
) -> dict | None:
    current_output = current_workspace.get("output")
    current_num = current_workspace.get("num")

    matches: list[dict] = []
    for workspace in workspace_nodes(tree):
        if workspace.get("name") == "__i3_scratch":
            continue
        if current_output is not None and workspace.get("output") != current_output:
            continue
        num = workspace.get("num")
        if not isinstance(num, int) or num <= 0:
            continue
        if any(
            leaf.get("id") != exclude_id and window_identity(leaf) == identity
            for leaf in leaf_windows(workspace)
        ):
            if num == current_num:
                return workspace
            matches.append(workspace)

    if not matches:
        return None
    return min(matches, key=lambda ws: ws.get("num"))


def find_heronite_workspace(tree: dict) -> dict | None:
    for workspace in workspace_nodes(tree):
        for leaf in leaf_windows(workspace):
            app_id = leaf.get("app_id")
            properties = leaf.get("window_properties") or {}
            if (
                app_id == "app.heronite.Heronite"
                or properties.get("class") == "Heronite"
                or leaf.get("name") == "Heronite"
            ):
                return workspace
    return None


def handle_window_closed(container: dict, verbose: bool) -> None:
    if not salon_active():
        return

    container_id = container.get("id")
    for _ in range(6):
        time.sleep(0.12)
        focused = focused_workspace_name()
        if focused is None:
            continue
        tree = get_tree()
        if tree is None:
            continue
        focused_ws = next(
            (
                ws
                for ws in workspace_nodes(tree)
                if str(ws.get("name")) == focused
            ),
            None,
        )
        if focused_ws is None:
            continue
        leaves = leaf_windows(focused_ws)
        if any(leaf.get("id") == container_id for leaf in leaves):
            continue
        if leaves:
            return
        heronite_ws = find_heronite_workspace(tree)
        if heronite_ws is None:
            return
        target = str(heronite_ws.get("name"))
        if target == focused:
            return
        result = swaymsg("workspace", target)
        if result.returncode != 0:
            if verbose:
                print(
                    f"error al volver a workspace {target}: {result.stderr.strip()}",
                    file=sys.stderr,
                )
            return
        if verbose:
            name = container.get("name") or container.get("id")
            print(
                f"ventana {name} cerrada; workspace {focused} vacío; volviendo a {target}",
                file=sys.stderr,
            )
        return


def handle_workspace_empty(workspace: dict, verbose: bool) -> None:
    num = workspace.get("num")
    output = workspace.get("output")
    if not isinstance(num, int) or num <= 0:
        return

    tree = get_tree()
    if tree is None:
        return

    sources: list[tuple[int, str]] = []
    for ws in workspace_nodes(tree):
        if ws.get("name") == "__i3_scratch":
            continue
        if output is not None and ws.get("output") != output:
            continue
        n = ws.get("num")
        if not isinstance(n, int) or n <= num:
            continue
        if not leaf_windows(ws):
            continue
        sources.append((n, ws.get("name")))

    sources.sort()
    target = num
    for n, name in sources:
        if target < n:
            result = None
            # Reintenta por si el hueco aún se está destruyendo.
            for _ in range(5):
                result = swaymsg("rename", "workspace", str(name), "to", str(target))
                if result.returncode == 0:
                    break
                time.sleep(0.02)
            if result is None or result.returncode != 0:
                if verbose:
                    stderr = "" if result is None else result.stderr.strip()
                    print(f"error al renombrar {name} -> {target}: {stderr}", file=sys.stderr)
                return
            if verbose:
                print(f"workspace {n} -> {target}", file=sys.stderr)
        target += 1


def handle_new_window(container: dict, verbose: bool) -> None:
    container_id = container.get("id")
    if not isinstance(container_id, int):
        return

    if container.get("type") != "con":
        return
    if container.get("floating") in ("auto_on", "user_on"):
        return
    if container.get("scratchpad_state") not in (None, "none"):
        return

    # Da un margen para que Sway/apps marquen diálogos o ventanas flotantes.
    time.sleep(0.2)

    tree = None
    path: list[dict] | None = None

    for _ in range(5):
        tree = get_tree()
        if tree is None:
            return
        path = find_path(tree, container_id)
        if path is not None:
            break
        time.sleep(0.05)

    if tree is None or path is None:
        return

    found = path[-1]
    workspace = find_workspace(path)
    if workspace is None:
        return

    if workspace.get("name") == "__i3_scratch":
        return
    if path_is_floating(path):
        return
    if found.get("scratchpad_state") not in (None, "none"):
        return

    properties = found.get("window_properties") or {}
    if properties.get("transient_for") not in (None, 0, "0", ""):
        return
    window_type = properties.get("window_type")
    if isinstance(window_type, str) and any(
        marker in window_type.lower() for marker in ("dialog", "utility", "popup")
    ):
        return

    leaves = leaf_windows(workspace)
    if len(leaves) <= 1:
        return

    if any(
        leaf.get("fullscreen_mode") not in (0, None)
        for leaf in leaves
        if leaf.get("id") != container_id
    ):
        return

    identity = window_identity(found)
    app_workspace = (
        find_app_workspace(tree, workspace, identity, container_id)
        if identity is not None
        else None
    )
    if app_workspace is not None:
        target = app_workspace.get("num")
        if target == workspace.get("num"):
            if verbose:
                print(
                    f"{container_id} ya coexiste con {identity} en workspace {target}",
                    file=sys.stderr,
                )
            return
    else:
        target = choose_target_workspace(tree, workspace)
    if not isinstance(target, int):
        return

    if verbose:
        print(
            f"moviendo {container_id} de workspace {workspace.get('num')} a {target}",
            file=sys.stderr,
        )

    move = swaymsg(
        f"[con_id={container_id}] move container to workspace number {target}"
    )
    if move.returncode != 0:
        if verbose:
            print(f"error al mover: {move.stderr.strip()}", file=sys.stderr)
        return

    focus = swaymsg(f"workspace number {target}")
    if focus.returncode != 0 and verbose:
        print(f"error al enfocar: {focus.stderr.strip()}", file=sys.stderr)


def subscribe(verbose: bool) -> int:
    process = subprocess.Popen(
        [SWAYMSG, "-m", "-r", "-t", "subscribe", '["window","workspace"]'],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )

    if process.stdout is None:
        return 1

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
                    event, index = decoder.raw_decode(buffer)
                except json.JSONDecodeError:
                    break
                buffer = buffer[index:]

                change = event.get("change")
                container = event.get("container")
                current = event.get("current")
                try:
                    if change == "new" and isinstance(container, dict):
                        handle_new_window(container, verbose)
                    elif change == "close" and isinstance(container, dict):
                        handle_window_closed(container, verbose)
                    elif change == "empty" and isinstance(current, dict):
                        handle_workspace_empty(current, verbose)
                except Exception as error:  # noqa: BLE001
                    print(f"error manejando evento: {error}", file=sys.stderr)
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

    if not Path(SWAYMSG).exists():
        print(f"error: no se encontró swaymsg ({SWAYMSG})", file=sys.stderr)
        return 1

    STATE_HOME.mkdir(parents=True, exist_ok=True)
    lock_handle = LOCK_FILE.open("w")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if args.verbose:
            print("ya hay una instancia en ejecución", file=sys.stderr)
        return 0

    try:
        return subscribe(args.verbose)
    finally:
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()


if __name__ == "__main__":
    sys.exit(main())
