#!/usr/bin/env python3
"""Mantiene el Picture-in-Picture de Zen flotante y en el workspace actual.

Sway no soporta ventanas "sticky": una flotante pertenece a un workspace. Este
daemon emula ese comportamiento moviendo el PiP al workspace enfocado cada vez
que cambia el foco, lo fuerza a flotante al aparecer o al fijarse su título y lo
dimensiona a un tercio del ancho del monitor en formato 16:9.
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
import time
from pathlib import Path

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
LOCK_FILE = STATE_HOME / "sway-pip-follow.lock"

SWAYMSG = shutil.which("swaymsg") or "/run/current-system/sw/bin/swaymsg"

APP_ID = "app.zen_browser.zen"
PIP_TITLE = re.compile(r"^Picture-in-Picture$")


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


def get_outputs() -> list[dict]:
    result = swaymsg("-t", "get_outputs")
    if result.returncode != 0:
        return []
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return []


def output_size(workspace_name: str) -> tuple[int, int] | None:
    for output in get_outputs():
        if output.get("current_workspace") != workspace_name:
            continue
        mode = output.get("current_mode") or {}
        rect = output.get("rect") or {}
        width = mode.get("width") or rect.get("width")
        height = mode.get("height") or rect.get("height")
        if isinstance(width, int) and isinstance(height, int):
            return width, height
    return None


def children(node: dict) -> list[dict]:
    return list(node.get("nodes", [])) + list(node.get("floating_nodes", []))


def walk(node: dict) -> list[dict]:
    nodes = [node]
    for child in children(node):
        nodes.extend(walk(child))
    return nodes


def is_pip(node: dict) -> bool:
    if node.get("type") not in ("con", "floating_con"):
        return False
    if node.get("app_id") != APP_ID:
        return False
    name = node.get("name") or ""
    return bool(PIP_TITLE.match(name))


def focused_workspace(tree: dict) -> dict | None:
    for node in walk(tree):
        if node.get("type") == "workspace" and node.get("focused"):
            return node
    return None


def workspace_of(node_id: int, tree: dict) -> str | None:
    def search(node: dict, workspace: str | None) -> str | None:
        if node.get("type") == "workspace":
            workspace = node.get("name")
        if node.get("id") == node_id:
            return workspace
        for child in children(node):
            found = search(child, workspace)
            if found is not None:
                return found
        return None

    return search(tree, None)


def follow(verbose: bool) -> None:
    tree = get_tree()
    if tree is None:
        return

    workspace = focused_workspace(tree)
    if workspace is None:
        return
    target = workspace.get("name")
    if not target or target == "__i3_scratch":
        return

    for node in walk(tree):
        if not is_pip(node):
            continue
        node_id = node.get("id")
        if not isinstance(node_id, int):
            continue

        if node.get("floating") not in ("auto_on", "user_on"):
            result = swaymsg(f"[con_id={node_id}]", "floating", "enable")
            if verbose and result.returncode != 0:
                print(f"error al flotar {node_id}: {result.stderr.strip()}", file=sys.stderr)

        if workspace_of(node_id, tree) == target:
            continue

        move = swaymsg(
            f"[con_id={node_id}]", "move", "container", "to", "workspace", target
        )
        if verbose:
            if move.returncode == 0:
                print(f"moviendo PiP {node_id} al workspace {target}", file=sys.stderr)
            else:
                print(f"error al mover {node_id}: {move.stderr.strip()}", file=sys.stderr)


def configure_pip(node_id: int, target: str, verbose: bool) -> None:
    # Espera a que la app fije su tamaño inicial antes de imponer el nuestro.
    time.sleep(0.2)

    tree = get_tree()
    if tree is None:
        return
    node = next((n for n in walk(tree) if n.get("id") == node_id), None)
    if node is None or not is_pip(node):
        return

    floating = swaymsg(f"[con_id={node_id}]", "floating", "enable")
    if verbose and floating.returncode != 0:
        print(f"error al flotar {node_id}: {floating.stderr.strip()}", file=sys.stderr)

    size = output_size(target)
    if size is not None:
        width = max(1, round(size[0] / 3))
        height = max(1, round(width * 9 / 16))
        resize = swaymsg(
            f"[con_id={node_id}]",
            "resize",
            "set",
            "width",
            str(width),
            "px",
            "height",
            str(height),
            "px",
        )
        if verbose:
            if resize.returncode == 0:
                print(f"PiP {node_id} -> {width}x{height}", file=sys.stderr)
            else:
                print(
                    f"error al redimensionar {node_id}: {resize.stderr.strip()}",
                    file=sys.stderr,
                )
        swaymsg(f"[con_id={node_id}]", "move", "position", "center")

    if workspace_of(node_id, tree) != target:
        swaymsg(f"[con_id={node_id}]", "move", "container", "to", "workspace", target)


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
    seen: set[int] = set()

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
                    if isinstance(container, dict):
                        if change in ("new", "title") and is_pip(container):
                            node_id = container.get("id")
                            if isinstance(node_id, int) and node_id not in seen:
                                seen.add(node_id)
                                tree = get_tree()
                                workspace = (
                                    focused_workspace(tree) if tree is not None else None
                                )
                                target = (
                                    workspace.get("name") if workspace is not None else None
                                )
                                if target and target != "__i3_scratch":
                                    configure_pip(node_id, target, verbose)
                                else:
                                    follow(verbose)
                            else:
                                follow(verbose)
                    elif isinstance(current, dict) and change == "focus":
                        follow(verbose)
                except Exception as error:  # noqa: BLE001
                    if verbose:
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
        # Reubica un PiP ya existente antes de empezar a escuchar eventos.
        follow(args.verbose)
        return subscribe(args.verbose)
    finally:
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()


if __name__ == "__main__":
    sys.exit(main())
