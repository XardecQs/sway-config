#!/usr/bin/env python3
"""Mueve ventanas tiling nuevas a un workspace vacío y lo enfoca."""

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

SWAYMSG = shutil.which("swaymsg") or "/run/current-system/sw/bin/swaymsg"


def run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True)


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


def choose_target_workspace(tree: dict, current_workspace: dict) -> int | None:
    current_output = current_workspace.get("output")
    current_num = current_workspace.get("num")

    empty: list[int] = []
    numbers: list[int] = []

    for workspace in workspace_nodes(tree):
        if workspace.get("name") == "__i3_scratch":
            continue
        num = workspace.get("num")
        if isinstance(num, int):
            numbers.append(num)

        if num == current_num:
            continue
        if current_output is not None and workspace.get("output") != current_output:
            continue
        if leaf_windows(workspace):
            continue
        if isinstance(num, int):
            empty.append(num)

    if empty:
        return min(empty)

    if numbers:
        return max(numbers) + 1
    return 1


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

    target = choose_target_workspace(tree, workspace)
    if target is None:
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
        [SWAYMSG, "-m", "-r", "-t", "subscribe", '["window"]'],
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

                if event.get("change") != "new":
                    continue
                container = event.get("container")
                if isinstance(container, dict):
                    try:
                        handle_new_window(container, verbose)
                    except Exception as error:  # noqa: BLE001
                        if verbose:
                            print(f"error manejando ventana: {error}", file=sys.stderr)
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
