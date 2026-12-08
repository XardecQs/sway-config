#!/usr/bin/env python3
"""Sincroniza identidad y dispositivos entre GSConnect y KDE Connect.

GSConnect (GNOME) es la fuente de verdad para la identidad TLS local.
La sincronización de dispositivos es add-only: nunca elimina ni reescribe
un dispositivo existente con un certificado distinto.
"""

from __future__ import annotations

import argparse
import ast
import configparser
import fcntl
import os
import shutil
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state"))

GS_DIR = CONFIG / "gsconnect"
KD_DIR = CONFIG / "kdeconnect"
STATE_DIR = STATE_HOME / "kdeconnect-sync"
BACKUP_DIR = STATE_DIR / "backups"
LOG_FILE = STATE_DIR / "last.log"
LOCK_FILE = STATE_DIR / "lock"

GS_PRIVATE = GS_DIR / "private.pem"
GS_CERT = GS_DIR / "certificate.pem"
KD_PRIVATE = KD_DIR / "privateKey.pem"
KD_CERT = KD_DIR / "certificate.pem"
KD_CONFIG = KD_DIR / "config"
KD_TRUSTED = KD_DIR / "trusted_devices"

GS_ROOT = "/org/gnome/shell/extensions/gsconnect"
GS_DEVICES = f"{GS_ROOT}/devices"
GS_DEVICE = f"{GS_ROOT}/device"

PROTOCOL_VERSION = 8
BACKUP_KEEP = 10

DCONF = os.environ.get("DCONF") or shutil.which("dconf") or "/run/current-system/sw/bin/dconf"


def ensure_dirs(dry_run: bool = False) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not dry_run:
        KD_DIR.mkdir(parents=True, exist_ok=True)
        try:
            KD_DIR.chmod(0o700)
        except OSError:
            pass


class Logger:
    def __init__(self, quiet: bool, verbose: bool) -> None:
        self.quiet = quiet
        self.verbose = verbose
        self.lines: list[str] = []

    def __call__(self, message: str, *, verbose_only: bool = False) -> None:
        if verbose_only and not self.verbose:
            return
        self.lines.append(message)
        if not self.quiet:
            print(message)

    def flush(self) -> None:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(f"# {stamp}\n")
            for line in self.lines:
                handle.write(f"{line}\n")
            handle.write("\n")


def run(
    command: list[str],
    *,
    check: bool = False,
    text: bool = True,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        check=check,
        capture_output=True,
        text=text,
        env=os.environ.copy(),
    )


def dconf_read(key: str) -> str | None:
    result = run([DCONF, "read", key])
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def dconf_write(key: str, value: str, dry_run: bool, log: Logger) -> bool:
    if dry_run:
        log(f"[dry-run] dconf write {key} {value}", verbose_only=True)
        return True
    result = run([DCONF, "write", key, value])
    if result.returncode != 0:
        log(f"error: dconf write {key}: {result.stderr.strip()}")
        return False
    return True


def parse_gvariant_string(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return value
    return parsed if isinstance(parsed, str) else None


def parse_gvariant_list(value: str | None) -> list[str]:
    if value is None or value.startswith("@as"):
        return []
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, str)]


def gv_string(value: str) -> str:
    return repr(value)


def gv_bool(value: bool) -> str:
    return "true" if value else "false"


def normalize_pem(pem: str) -> str:
    normalized = pem.replace("\r\n", "\n").replace("\r", "\n").strip()
    return normalized + "\n"


def same_pem(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return normalize_pem(left) == normalize_pem(right)


def gs_device_ids() -> list[str]:
    return parse_gvariant_list(dconf_read(GS_DEVICES))


def gs_device_value(device_id: str, key: str) -> str | None:
    return dconf_read(f"{GS_DEVICE}/{device_id}/{key}")


def gs_device_paired(device_id: str) -> bool:
    return gs_device_value(device_id, "paired") == "true"


def gs_device_cert(device_id: str) -> str | None:
    return parse_gvariant_string(gs_device_value(device_id, "certificate-pem"))


def gs_device_name(device_id: str) -> str | None:
    return parse_gvariant_string(gs_device_value(device_id, "name"))


def gs_device_type(device_id: str) -> str | None:
    return parse_gvariant_string(gs_device_value(device_id, "type"))


def gs_local_name() -> str:
    name = parse_gvariant_string(dconf_read(f"{GS_ROOT}/name"))
    return name or socket.gethostname()


def kd_trusted_read() -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    if KD_TRUSTED.exists():
        parser.read(KD_TRUSTED, encoding="utf-8")
    return parser


def ini_escape_value(value: str) -> str:
    escaped: list[str] = []
    for char in value:
        if char == "\\":
            escaped.append("\\\\")
        elif char == "\n":
            escaped.append("\\n")
        elif char == "\r":
            escaped.append("\\r")
        elif char == "\t":
            escaped.append("\\t")
        elif char == "\a":
            escaped.append("\\a")
        elif char == "\b":
            escaped.append("\\b")
        elif char == "\f":
            escaped.append("\\f")
        elif char == "\v":
            escaped.append("\\v")
        elif char == '"':
            escaped.append('\\"')
        else:
            escaped.append(char)

    result = "".join(escaped)
    needs_quotes = (
        any(char in value for char in ";,=")
        or result.startswith((" ", "\t"))
        or result.endswith((" ", "\t"))
    )
    return f'"{result}"' if needs_quotes else result


def ini_unescape_value(value: str) -> str:
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        value = value[1:-1]

    escapes = {
        "a": "\a",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "v": "\v",
        '"': '"',
        "?": "?",
        "'": "'",
        "\\": "\\",
    }

    result: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            code = value[index + 1]
            if code in escapes:
                result.append(escapes[code])
                index += 2
                continue
            if code == "x" and index + 3 < len(value):
                try:
                    result.append(chr(int(value[index + 2 : index + 4], 16)))
                    index += 4
                    continue
                except ValueError:
                    pass
        result.append(char)
        index += 1

    return "".join(result)


def kd_trusted_entries() -> dict[str, dict[str, str]]:
    parser = kd_trusted_read()
    entries: dict[str, dict[str, str]] = {}
    for section in parser.sections():
        entries[section] = {
            "name": ini_unescape_value(parser.get(section, "name", fallback="")).strip(),
            "type": ini_unescape_value(parser.get(section, "type", fallback="")).strip(),
            "certificate": ini_unescape_value(
                parser.get(section, "certificate", fallback="")
            ),
        }
    return entries


def kd_trusted_append(
    device_id: str,
    name: str,
    device_type: str,
    certificate: str,
    dry_run: bool,
    log: Logger,
) -> bool:
    section = (
        f"[{device_id}]\n"
        f"name={ini_escape_value(name)}\n"
        f"type={ini_escape_value(device_type)}\n"
        f"protocolVersion={PROTOCOL_VERSION}\n"
        f"certificate={ini_escape_value(normalize_pem(certificate))}\n"
    )

    if dry_run:
        log(f"[dry-run] añadir a trusted_devices: {device_id} ({name})", verbose_only=True)
        return True

    existing = KD_TRUSTED.read_text(encoding="utf-8") if KD_TRUSTED.exists() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    if existing:
        existing += "\n"

    temp = KD_TRUSTED.with_suffix(".tmp")
    temp.write_text(existing + section, encoding="utf-8")
    temp.chmod(0o600)
    temp.replace(KD_TRUSTED)
    log(f"kde: dispositivo añadido {device_id} ({name})")
    return True


def ensure_kd_config(name: str, dry_run: bool, log: Logger) -> None:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    if KD_CONFIG.exists():
        parser.read(KD_CONFIG, encoding="utf-8")

    if not parser.has_section("General"):
        parser.add_section("General")

    changed = False

    # QSettings distingue mayúsculas: elimina la variante que generó una
    # versión anterior de este script.
    if parser.has_option("General", "keyalgorithm"):
        parser.remove_option("General", "keyalgorithm")
        changed = True

    if parser.get("General", "name", fallback="") != name:
        parser.set("General", "name", name)
        changed = True
    if parser.get("General", "keyAlgorithm", fallback="") != "EC":
        parser.set("General", "keyAlgorithm", "EC")
        changed = True

    if not changed:
        return

    if dry_run:
        log("[dry-run] actualizar config de KDE Connect (name, keyAlgorithm=EC)", verbose_only=True)
        return

    temp = KD_CONFIG.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        parser.write(handle, space_around_delimiters=False)
    temp.chmod(0o600)
    temp.replace(KD_CONFIG)
    log("kde: config actualizada (name, keyAlgorithm=EC)")


def copy_identity(dry_run: bool, log: Logger) -> bool:
    if not GS_PRIVATE.exists() or not GS_CERT.exists():
        log("gsconnect: no hay claves locales; se omite la sincronización de identidad")
        return False

    gs_private = GS_PRIVATE.read_bytes()
    gs_cert = GS_CERT.read_bytes()

    identity_changed = False
    if KD_PRIVATE.exists() and KD_PRIVATE.read_bytes() != gs_private:
        identity_changed = True
    if KD_CERT.exists() and KD_CERT.read_bytes() != gs_cert:
        identity_changed = True

    if KD_PRIVATE.exists() and KD_CERT.exists() and not identity_changed:
        ensure_kd_config(gs_local_name(), dry_run, log)
        return True

    if dry_run:
        log("[dry-run] copiar identidad de GSConnect a KDE Connect", verbose_only=True)
        ensure_kd_config(gs_local_name(), dry_run, log)
        return True

    if KD_PRIVATE.exists() or KD_CERT.exists():
        backup_kde_keys(log)
    shutil.copyfile(GS_PRIVATE, KD_PRIVATE)
    shutil.copyfile(GS_CERT, KD_CERT)
    KD_PRIVATE.chmod(0o600)
    KD_CERT.chmod(0o600)
    ensure_kd_config(gs_local_name(), dry_run, log)
    log("kde: identidad copiada desde GSConnect")
    if identity_changed:
        log("aviso: reinicia KDE Connect para que use la nueva identidad")
    return True


def backup_kde_keys(log: Logger) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = BACKUP_DIR / f"{stamp}-kde-keys"
    target.mkdir(parents=True, exist_ok=False)
    for path in (KD_PRIVATE, KD_CERT):
        if path.exists():
            shutil.copy2(path, target / path.name)
    log(f"backup: claves de KDE Connect en {target}")


def backup_stores(log: Logger) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = BACKUP_DIR / stamp
    target.mkdir(parents=True, exist_ok=False)

    dump = run([DCONF, "dump", f"{GS_ROOT}/"])
    if dump.returncode == 0:
        (target / "gsconnect.dconf").write_text(dump.stdout, encoding="utf-8")

    if KD_TRUSTED.exists():
        shutil.copy2(KD_TRUSTED, target / "trusted_devices")

    backups = sorted(
        (path for path in BACKUP_DIR.iterdir() if path.is_dir()),
        key=lambda path: path.name,
    )
    for old in backups[:-BACKUP_KEEP]:
        shutil.rmtree(old, ignore_errors=True)

    log(f"backup: {target}")


def sync_gs_to_kde(dry_run: bool, log: Logger) -> None:
    entries = kd_trusted_entries()
    for device_id in gs_device_ids():
        if not gs_device_paired(device_id):
            continue
        certificate = gs_device_cert(device_id)
        if not certificate:
            log(f"gsconnect: {device_id} sin certificado; se omite")
            continue
        name = gs_device_name(device_id) or device_id
        device_type = gs_device_type(device_id) or "unknown"

        existing = entries.get(device_id)
        if existing is not None:
            if same_pem(existing.get("certificate"), certificate):
                log(f"kde: {device_id} ya existe", verbose_only=True)
            else:
                log(
                    f"conflicto: {device_id} existe en KDE Connect con otro certificado; se omite"
                )
            continue

        kd_trusted_append(device_id, name, device_type, certificate, dry_run, log)


def sync_kde_to_gs(dry_run: bool, log: Logger) -> None:
    entries = kd_trusted_entries()
    known = set(gs_device_ids())
    added: list[str] = []

    for device_id, entry in entries.items():
        certificate = entry.get("certificate", "")
        if not certificate:
            log(f"kde: {device_id} sin certificado; se omite")
            continue
        name = entry.get("name") or device_id
        device_type = entry.get("type") or "unknown"

        if device_id in known:
            stored = gs_device_cert(device_id)
            if same_pem(stored, certificate):
                log(f"gsconnect: {device_id} ya existe", verbose_only=True)
            else:
                log(
                    f"conflicto: {device_id} existe en GSConnect con otro certificado; se omite"
                )
            continue

        if dry_run:
            log(
                f"[dry-run] añadir a GSConnect: {device_id} ({name})",
                verbose_only=True,
            )
            added.append(device_id)
            continue

        base = f"{GS_DEVICE}/{device_id}"
        writes = {
            f"{base}/certificate-pem": gv_string(normalize_pem(certificate)),
            f"{base}/name": gv_string(name),
            f"{base}/type": gv_string(device_type),
            f"{base}/paired": gv_bool(True),
        }
        ok = all(dconf_write(key, value, dry_run, log) for key, value in writes.items())
        if ok:
            added.append(device_id)
            log(f"gsconnect: dispositivo añadido {device_id} ({name})")

    if dry_run or not added:
        return

    ids = gs_device_ids()
    for device_id in added:
        if device_id not in ids:
            ids.append(device_id)
    dconf_write(GS_DEVICES, gv_string(ids), dry_run, log)
    log("gsconnect: lista de dispositivos actualizada (se cargará al iniciar GNOME)")


def daemon_running(name: str, pattern: str | None = None) -> bool:
    pgrep = shutil.which("pgrep")
    if not pgrep:
        return False
    command = [pgrep, "-x", name] if pattern is None else [pgrep, "-f", pattern]
    return run(command).returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="no escribir cambios")
    parser.add_argument("--verbose", action="store_true", help="mostrar detalles")
    parser.add_argument("--quiet", action="store_true", help="no imprimir en stdout")
    args = parser.parse_args()

    ensure_dirs(args.dry_run)
    log = Logger(args.quiet, args.verbose)

    if not Path(DCONF).exists():
        log(f"error: no se encontró dconf ({DCONF})")
        log.flush()
        return 0

    lock_handle = LOCK_FILE.open("w")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("otra sincronización está en curso; se omite")
        log.flush()
        return 0

    try:
        if not GS_DIR.exists() and not KD_DIR.exists():
            log("no hay GSConnect ni KDE Connect; nada que sincronizar")
            return 0

        if not args.dry_run:
            backup_stores(log)

        copy_identity(args.dry_run, log)
        sync_gs_to_kde(args.dry_run, log)
        sync_kde_to_gs(args.dry_run, log)

        if daemon_running("kdeconnectd"):
            log("aviso: kdeconnectd está en ejecución; reinícialo para recargar trusted_devices")
        if daemon_running("gjs", "gsconnect@andyholmes.github.io"):
            log("aviso: GSConnect está en ejecución; los dispositivos nuevos se cargan al reiniciar GNOME")
    except Exception as error:  # noqa: BLE001
        log(f"error inesperado: {error}")
    finally:
        log.flush()
        fcntl.flock(lock_handle, fcntl.LOCK_UN)
        lock_handle.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
