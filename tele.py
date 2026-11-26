#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tele — Kit de limpieza y "remodelado" para Android TV (probado en Durabrand).

Conecta a la TV por ADB (WiFi), analiza qué trae instalado, quita la basura
de forma REVERSIBLE (con respaldo previo) y opcionalmente instala un launcher
ligero.

Uso rapido:
    ./tele doctor                 # revisa que todo este listo
    ./tele connect 192.168.1.50   # conecta a la TV
    ./tele info                   # datos del televisor
    ./tele scan                   # que apps/servicios tiene
    ./tele backup                 # guarda el estado original (SIEMPRE antes de tocar)
    ./tele debloat --dry-run      # muestra que se quitaria, sin tocar nada
    ./tele debloat                # quita la basura
    ./tele launcher --github spocky/miproja1
    ./tele boost                  # libera RAM (detiene Google Play Services)
    ./tele restore --last         # deshacer TODO lo hecho

Sin dependencias externas: solo Python 3 y adb (platform-tools).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from collections import namedtuple
from pathlib import Path

# --------------------------------------------------------------------------- #
# Constantes y rutas
# --------------------------------------------------------------------------- #

APP = "tele"
VERSION = "0.3.0"

ROOT = Path(__file__).resolve().parent
BACKUP_DIR = ROOT / "backups"
LOG_DIR = ROOT / "logs"
APK_DIR = ROOT / "apks"
BLOATLIST = ROOT / "bloatlist.txt"
PROTECTED = ROOT / "protected.txt"

# Categorias que se quitan por defecto (las "seguras").
DEFAULT_CATEGORIES = ["ads", "google", "aosp"]

RISK_ORDER = {"low": 0, "med": 1, "high": 2}

Result = namedtuple("Result", "out err rc")


# --------------------------------------------------------------------------- #
# Utilidades de salida / color
# --------------------------------------------------------------------------- #

def _color_enabled() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


_C = {"info": "36", "ok": "32", "warn": "33", "err": "31", "step": "34", "dim": "90"}
_ICON = {"info": "•", "ok": "✔", "warn": "⚠", "err": "✖", "step": "→", "dim": " "}


def logfile() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return LOG_DIR / f"tele-{dt.datetime.now():%Y%m%d}.log"


def log(msg: str = "", level: str = "info", quiet: bool = False) -> None:
    icon = _ICON.get(level, "•")
    line = f"{icon} {msg}" if msg else ""
    if not quiet:
        if _color_enabled() and level in _C:
            print(f"\033[{_C[level]}m{line}\033[0m")
        else:
            print(line)
    try:
        with logfile().open("a", encoding="utf-8") as fh:
            fh.write(f"{dt.datetime.now().isoformat(timespec='seconds')} [{level}] {msg}\n")
    except OSError:
        pass


def die(msg: str, code: int = 1):
    log(msg, "err")
    sys.exit(code)


def title(msg: str) -> None:
    bar = "─" * max(4, len(msg) + 2)
    log("", quiet=False)
    log(bar, "step")
    log(f" {msg}", "step")
    log(bar, "step")


def stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


# --------------------------------------------------------------------------- #
# Capa de ADB
# --------------------------------------------------------------------------- #

class AdbError(RuntimeError):
    pass


def adb_raw(args, serial: str | None = None, timeout: int = 180) -> Result:
    cmd = ["adb"]
    if serial:
        cmd += ["-s", serial]
    cmd += [str(a) for a in args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        die("No se encontro 'adb'. Instala platform-tools (apt install adb).")
    except subprocess.TimeoutExpired:
        raise AdbError(f"Tiempo agotado ejecutando: {' '.join(cmd)}")
    return Result(proc.stdout or "", proc.stderr or "", proc.returncode)


def sh(serial: str, cmd: str, timeout: int = 180, check: bool = False) -> str:
    """Ejecuta un comando dentro de la TV (adb shell)."""
    res = adb_raw(["shell", cmd], serial=serial, timeout=timeout)
    if check and res.rc != 0:
        raise AdbError((res.err or res.out).strip() or f"Fallo: {cmd}")
    return res.out


def list_devices() -> list[tuple[str, str]]:
    res = adb_raw(["devices"])
    devices = []
    for line in res.out.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


def resolve_device(explicit: str | None) -> str:
    if explicit:
        state = dict(list_devices()).get(explicit)
        if state is None:
            die(f"El dispositivo '{explicit}' no aparece. Corre 'tele devices' o 'tele connect'.")
        if state != "device":
            die(f"El dispositivo '{explicit}' esta en estado '{state}'. Revisa la TV.")
        return explicit

    ready = [s for s, st in list_devices() if st == "device"]
    if not ready:
        die("No hay ninguna TV conectada. Usa 'tele connect <ip>' primero.")
    if len(ready) > 1:
        die("Hay varios dispositivos. Indica cual con: tele --device <serial> <comando>")
    return ready[0]


# --------------------------------------------------------------------------- #
# Listas (bloatlist / protected)
# --------------------------------------------------------------------------- #

def load_bloatlist() -> list[dict]:
    if not BLOATLIST.exists():
        die(f"Falta el archivo {BLOATLIST.name}.")
    entries = []
    for raw in BLOATLIST.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        parts += [""] * (4 - len(parts))
        entries.append({
            "package": parts[0],
            "category": parts[1] or "vendor",
            "desc": parts[2],
            "risk": (parts[3] or "med").lower(),
        })
    return entries


def load_protected() -> set[str]:
    if not PROTECTED.exists():
        return set()
    out = set()
    for raw in PROTECTED.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        out.add(line.split("|")[0].strip())
    return out


# --------------------------------------------------------------------------- #
# Inventario de paquetes
# --------------------------------------------------------------------------- #

def _pm_list(serial: str, flag: str = "") -> set[str]:
    out = sh(serial, f"pm list packages {flag}".strip())
    pkgs = set()
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("package:"):
            continue
        val = line.split("package:", 1)[1].strip()
        # Android antiguo puede devolver "ruta=paquete"; nos quedamos con el paquete
        if "=" in val:
            val = val.rsplit("=", 1)[1]
        pkgs.add(val)
    return pkgs


def inventory(serial: str) -> dict:
    all_pkgs = _pm_list(serial, "")
    with_uninstalled = _pm_list(serial, "-u")
    enabled = _pm_list(serial, "-e")
    disabled = _pm_list(serial, "-d")
    # En Android 4.4, 'pm block' saca la app de TODAS las listas normales;
    # solo sigue apareciendo en '-u' (junto con lo desinstalado).
    hidden = with_uninstalled - all_pkgs
    return {
        "all": all_pkgs,
        "enabled": enabled,
        "disabled": disabled,
        "blocked": hidden,
        "thirdparty": _pm_list(serial, "-3"),
        "system": _pm_list(serial, "-s"),
        "removed": hidden,
    }


def device_props(serial: str) -> dict:
    out = sh(serial, "getprop")
    props = {}
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("[") or "]" not in line:
            continue
        key, _, val = line[1:].partition("]: [")
        props[key] = val.rstrip("]")
    return props


def android_sdk(serial: str) -> int:
    """Nivel de API de Android (19 = 4.4, 23 = 6.0, ...). 0 si no se pudo leer."""
    try:
        return int(sh(serial, "getprop ro.build.version.sdk").strip() or 0)
    except (ValueError, AdbError):
        return 0


def has_cmd(serial: str) -> bool:
    """¿Existe el binario 'cmd'? (Android 7.0+). En 4.4 NO existe."""
    try:
        return "cmd" in sh(serial, "ls /system/bin/cmd 2>/dev/null")
    except AdbError:
        return False


def is_ancient(sdk: int) -> bool:
    """Android 4.4 o anterior: sin 'cmd', sin 'install-existing', sin launchers modernos."""
    return 0 < sdk <= 19


# --------------------------------------------------------------------------- #
# Comandos
# --------------------------------------------------------------------------- #

def cmd_doctor(args) -> None:
    title("Diagnostico del entorno")
    ok = True

    adb_path = shutil.which("adb")
    if adb_path:
        log(f"adb encontrado: {adb_path}", "ok")
        ver = adb_raw(["version"]).out.splitlines()
        if ver:
            log(f"  {ver[0]}", "dim")
    else:
        log("adb NO encontrado. Instala platform-tools.", "err")
        ok = False

    for f in (BLOATLIST, PROTECTED, Path(__file__)):
        log(f"{f.name}: {'OK' if f.exists() else 'FALTA'}", "ok" if f.exists() else "err")
        ok = ok and f.exists()

    BACKUP_DIR.mkdir(exist_ok=True)
    LOG_DIR.mkdir(exist_ok=True)

    devs = list_devices()
    if devs:
        log("Dispositivos ADB detectados:", "info")
        for serial, state in devs:
            log(f"  {serial}  [{state}]", "dim")
    else:
        log("No hay dispositivos ADB conectados todavia (normal si aun no conectaste la TV).", "warn")

    log("")
    if ok:
        log("Todo listo. Siguiente paso: ./tele connect <IP-de-tu-TV>", "ok")
    else:
        log("Hay problemas que resolver arriba.", "err")


def cmd_devices(args) -> None:
    title("Dispositivos ADB")
    devs = list_devices()
    if not devs:
        log("Ninguno. Usa 'tele connect <ip>'.", "warn")
        return
    for serial, state in devs:
        log(f"{serial}  [{state}]", "ok" if state == "device" else "warn")


def cmd_connect(args) -> None:
    title(f"Conectando a {args.ip}")
    ports = [args.port] if args.port else ["5555"]
    for port in ports:
        target = f"{args.ip}:{port}"
        res = adb_raw(["connect", target])
        msg = (res.out + res.err).strip()
        log(msg or f"adb connect {target}", "info")
        if "connected" in msg.lower() and "unable" not in msg.lower():
            log(f"Conectado a {target}", "ok")
            return

    log("", quiet=False)
    log("No se pudo conectar. Checklist:", "warn")
    log("  1) TV y PC en el MISMO WiFi.", "dim")
    log("  2) En la TV: Ajustes > Informacion > toca 'Compilacion' 7 veces.", "dim")
    log("  3) Ajustes > Opciones de desarrollador > activa 'Depuracion por red'.", "dim")
    log("  4) Mira la IP y el PUERTO en esa pantalla y usa: tele connect IP --port PUERTO", "dim")
    log("  5) Si la TV pide emparejar (Android 11+): tele pair IP PUERTO CODIGO", "dim")


def cmd_pair(args) -> None:
    title(f"Emparejando {args.ip}:{args.port}")
    res = adb_raw(["pair", f"{args.ip}:{args.port}", args.code], timeout=90)
    msg = (res.out + res.err).strip()
    log(msg or "(sin salida)", "ok" if "successfully" in msg.lower() else "warn")
    if "successfully" in msg.lower():
        log("Emparejado. Ahora conecta con: tele connect IP --port PUERTO", "ok")


def cmd_disconnect(args) -> None:
    if args.ip:
        log(adb_raw(["disconnect", args.ip]).out.strip(), "info")
    else:
        log(adb_raw(["disconnect"]).out.strip(), "info")


def cmd_info(args) -> None:
    serial = resolve_device(args.device)
    title("Informacion del televisor")
    props = device_props(serial)
    keys = [
        ("ro.product.manufacturer", "Fabricante"),
        ("ro.product.model", "Modelo"),
        ("ro.product.device", "Dispositivo"),
        ("ro.build.version.release", "Android"),
        ("ro.build.version.sdk", "API level"),
        ("ro.product.cpu.abi", "Arquitectura"),
        ("ro.build.display.id", "Build"),
        ("ro.serialno", "Serie"),
    ]
    for key, label in keys:
        log(f"{label:<14}: {props.get(key, '?')}")

    size = sh(serial, "wm size").strip().replace("Physical size: ", "")
    density = sh(serial, "wm density").strip().replace("Physical density: ", "")
    log(f"{'Pantalla':<14}: {size}  ({density} dpi)")

    mem = sh(serial, "cat /proc/meminfo | grep MemTotal").strip()
    if mem:
        log(f"{'RAM':<14}: {mem.split(':', 1)[-1].strip()}")

    df = sh(serial, "df /data | tail -1").strip()
    if df:
        cols = df.split()
        if len(cols) >= 4:
            log(f"{'Almacen':<14}: {cols[1]} total, {cols[3]} libre")

    log(f"{'Serial ADB':<14}: {serial}", "dim")


def cmd_scan(args) -> None:
    serial = resolve_device(args.device)
    inv = inventory(serial)
    bloat = {e["package"]: e for e in load_bloatlist()}
    prot = load_protected()

    title("Escaneo de aplicaciones")

    cats: dict[str, list[str]] = {}
    for pkg in sorted(inv["all"]):
        entry = bloat.get(pkg)
        cat = entry["category"] if entry else ("terceros" if pkg in inv["thirdparty"] else "sistema-otros")
        cats.setdefault(cat, []).append(pkg)

    order = ["ads", "google", "aosp", "vendor", "streaming", "terceros", "sistema-otros"]
    labels = {
        "ads": "Publicidad / telemetria",
        "google": "Apps de Google sin usar",
        "aosp": "Apps de sistema AOSP",
        "vendor": "Del fabricante",
        "streaming": "Streaming preinstalado (opcional)",
        "terceros": "Apps instaladas por ti",
        "sistema-otros": "Otros servicios del sistema",
    }

    total = len(inv["all"])
    for cat in order + [c for c in cats if c not in order]:
        pkgs = cats.get(cat)
        if not pkgs:
            continue
        if cat == "sistema-otros" and not args.all:
            log(f"\n{labels.get(cat, cat)}: {len(pkgs)} (usa --all para verlos)", "dim")
            continue
        log(f"\n{labels.get(cat, cat)} ({len(pkgs)}):", "step")
        for pkg in pkgs:
            tags = []
            if pkg in prot:
                tags.append("PROTEGIDO")
            if pkg in inv["disabled"]:
                tags.append("desactivado")
            if pkg in inv["blocked"]:
                tags.append("bloqueado")
            if pkg in inv["removed"]:
                tags.append("ya quitado")
            e = bloat.get(pkg)
            desc = f"  # {e['desc']}" if e and e["desc"] else ""
            suffix = f"  [{', '.join(tags)}]" if tags else ""
            log(f"  {pkg}{suffix}{desc}", "dim")

    log("")
    log(f"Total instalado: {total} paquetes.", "ok")
    if inv["blocked"]:
        log(f"\nBloqueados / quitados ({len(inv['blocked'])}):", "step")
        for pkg in sorted(inv["blocked"]):
            e = bloat.get(pkg)
            desc = f"  # {e['desc']}" if e and e["desc"] else ""
            log(f"  {pkg}  [bloqueado]{desc}", "dim")
    log("Sugerencia: corre 'tele debloat --dry-run' para ver que se quitaria.", "info")


def _backup_payload(serial: str) -> dict:
    inv = inventory(serial)
    props = device_props(serial)
    return {
        "app": APP,
        "version": VERSION,
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "serial": serial,
        "model": props.get("ro.product.model", "?"),
        "android": props.get("ro.build.version.release", "?"),
        "packages": {
            "all": sorted(inv["all"]),
            "enabled": sorted(inv["enabled"]),
            "disabled": sorted(inv["disabled"]),
            "removed": sorted(inv["removed"]),
            "thirdparty": sorted(inv["thirdparty"]),
        },
    }


def cmd_backup(args) -> None:
    serial = resolve_device(args.device)
    title("Respaldo del estado actual")
    payload = _backup_payload(serial)
    BACKUP_DIR.mkdir(exist_ok=True)
    path = BACKUP_DIR / f"backup-{stamp()}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"Guardado: {path.relative_to(ROOT)}", "ok")
    log(f"  {len(payload['packages']['all'])} paquetes, {len(payload['packages']['disabled'])} desactivados.", "dim")


def action_for(mode: str, sdk: int) -> str:
    """Accion real segun el modo y la version de Android: uninstall | block | disable."""
    if mode == "aggressive":
        return "uninstall"
    return "block" if is_ancient(sdk) else "disable"


def _apply(serial: str, pkg: str, action: str, sdk: int = 0) -> tuple[bool, str]:
    """Ejecuta la accion sobre un paquete. Devuelve (exito, salida).

    En Android 4.4 'cmd package' no existe y 'pm disable' da error de permisos
    desde shell, pero 'pm block' SI funciona y es reversible con 'pm unblock'.
    """
    if action == "uninstall":
        cmds = [f"pm uninstall --user 0 {pkg}"]
        if sdk == 0 or sdk >= 21:
            cmds.append(f"cmd package uninstall --user 0 {pkg}")
        cmds.append(f"pm uninstall {pkg}")  # requiere root en apps de sistema
        return _try_cmds(serial, cmds, ("success",))
    if action == "block":
        good, out = _try_cmds(serial, [f"pm block --user 0 {pkg}", f"pm block {pkg}"], ("blocked",))
        if good:
            sh(serial, f"am force-stop {pkg}")  # libera RAM al instante
        return good, out
    return _try_cmds(serial, [f"pm disable-user --user 0 {pkg}", f"pm disable {pkg}"],
                     ("new state", "disabled"))


def _try_cmds(serial: str, cmds: list[str], needles: tuple[str, ...]) -> tuple[bool, str]:
    """Prueba varios comandos y considera exito si la salida contiene alguna senal."""
    last = ""
    for c in cmds:
        out = sh(serial, c).strip()
        last = out
        low = out.lower()
        if any(n in low for n in needles) and "error" not in low and "exception" not in low:
            return True, out
    return False, last


def cmd_debloat(args) -> None:
    serial = resolve_device(args.device)
    entries = load_bloatlist()
    prot = load_protected()
    inv = inventory(serial)
    sdk = android_sdk(serial)
    if not sdk and not has_cmd(serial):
        sdk = 19  # sin 'cmd' => muy antiguo

    cats = set(args.categories.split(",")) if args.categories else set(DEFAULT_CATEGORIES)
    includes = set(x.strip() for x in args.include.split(",")) if args.include else set()
    excludes = set(x.strip() for x in args.exclude.split(",")) if args.exclude else set()
    max_risk = RISK_ORDER.get(args.max_risk, 2)

    targets = []
    skipped_protected = []
    skipped_user = []
    for e in entries:
        pkg = e["package"]
        if pkg not in inv["all"]:
            continue
        if e["category"] not in cats and pkg not in includes:
            continue
        if pkg in excludes:
            continue
        if RISK_ORDER.get(e["risk"], 1) > max_risk:
            continue
        if pkg in prot:
            skipped_protected.append(pkg)
            continue
        if pkg in inv["thirdparty"] and pkg not in includes:
            skipped_user.append(pkg)
            continue
        targets.append(e)

    mode = args.mode
    if is_ancient(sdk) and mode == "aggressive" and not args.force:
        log(f"Android {sdk} (4.4 o anterior) detectado.", "warn")
        log("En esta version 'desinstalar' NO se puede restaurar facilmente", "warn")
        log("(no existe 'cmd package install-existing'). Cambiando a modo", "warn")
        log("CONSERVADOR (desactivar), que si es 100% reversible.", "warn")
        log("Si de verdad quieres desinstalar, agrega --force.", "dim")
        mode = "conservative"
    action = action_for(mode, sdk)
    verb = {"uninstall": "DESINSTALAR", "block": "BLOQUEAR", "disable": "DESACTIVAR"}[action]

    title(f"Limpieza ({'simulacion' if args.dry_run else 'real'}) — {verb}")
    if not targets:
        log("No hay nada que quitar con esos filtros. Todo limpio. 🎉", "ok")
        return

    log(f"Se van a {verb} {len(targets)} paquetes:", "step")
    for e in targets:
        log(f"  [{e['category']}/{e['risk']}] {e['package']}  # {e['desc']}", "dim")
    if skipped_protected:
        log(f"\nOmitidos por protegidos: {len(skipped_protected)}", "warn")
    if skipped_user:
        log(f"Omitidos por ser apps que instalaste tu: {len(skipped_user)} "
            f"({', '.join(sorted(skipped_user))})", "warn")
        log("  (agregalos con --include si de verdad quieres bloquearlos)", "dim")

    if args.dry_run:
        log("\nSimulacion: no se toco nada. Quita --dry-run para aplicarlo.", "warn")
        return

    if not (args.yes or confirm(f"\n¿Aplicar cambios a {len(targets)} paquetes?")):
        log("Cancelado.", "warn")
        return

    if not args.no_backup:
        log("\nRespaldo de seguridad antes de tocar...", "step")
        payload = _backup_payload(serial)
        bpath = BACKUP_DIR / f"backup-{stamp()}.json"
        bpath.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        log(f"Respaldo: {bpath.relative_to(ROOT)}", "ok")

    session = {"timestamp": dt.datetime.now().isoformat(timespec="seconds"),
               "serial": serial, "mode": mode, "action": action, "results": []}
    ok_count = 0
    for e in targets:
        pkg = e["package"]
        try:
            good, out = _apply(serial, pkg, action, sdk)
        except AdbError as exc:
            good, out = False, str(exc)
        if good:
            ok_count += 1
            log(f"{verb.lower()}: {pkg}", "ok")
        else:
            log(f"fallo: {pkg}  ({out.splitlines()[-1] if out else 'sin salida'})", "warn")
        session["results"].append({"package": pkg, "category": e["category"],
                                   "action": action, "ok": good, "output": out})

    BACKUP_DIR.mkdir(exist_ok=True)
    spath = BACKUP_DIR / f"session-{stamp()}.json"
    spath.write_text(json.dumps(session, indent=2, ensure_ascii=False), encoding="utf-8")

    log("")
    log(f"Listo: {ok_count}/{len(targets)} aplicados.", "ok")
    log(f"Registro: {spath.relative_to(ROOT)}", "dim")
    log("Para deshacer: tele restore --last", "info")


def cmd_restore(args) -> None:
    serial = resolve_device(args.device)
    sessions = sorted(BACKUP_DIR.glob("session-*.json")) if BACKUP_DIR.exists() else []
    if args.file:
        path = Path(args.file)
    elif sessions:
        path = sessions[-1]
    else:
        die("No hay sesiones que restaurar en backups/.", 2)

    if not path.exists():
        die(f"No existe {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    title(f"Restaurando desde {path.name}")

    sdk = android_sdk(serial)
    if is_ancient(sdk):
        log("Android antiguo: la restauracion de apps DESINSTALADAS puede no ser", "warn")
        log("posible sin root. Las DESACTIVADAS si se recuperan siempre.", "warn")

    done = 0
    total = len(data.get("results", []))
    for item in data.get("results", []):
        pkg = item["package"]
        if item["action"] == "uninstall":
            good, out = _try_cmds(serial, [
                f"cmd package install-existing {pkg}",
                f"pm install-existing {pkg}",
            ], ("installed",))
        elif item["action"] == "block":
            good, out = _try_cmds(serial, [
                f"pm unblock {pkg}",
                f"pm unblock --user 0 {pkg}",
            ], ("blocked state: false",))
        else:
            good, out = _try_cmds(serial, [
                f"pm enable {pkg}",
                f"pm enable --user 0 {pkg}",
            ], ("enabled",))
        if good:
            done += 1
            log(f"restaurado: {pkg}", "ok")
        else:
            log(f"no se pudo restaurar: {pkg}  ({out.splitlines()[-1] if out else 'sin salida'})", "warn")

    log("")
    log(f"Restaurados {done}/{total}.", "ok")
    log("Reinicia la TV para asegurar: tele reboot", "info")


def cmd_reboot(args) -> None:
    serial = resolve_device(args.device)
    log("Reiniciando la TV...", "step")
    sh(serial, "reboot")
    log("Enviado. La TV se reiniciara en unos segundos.", "ok")


# --------------------------------------------------------------------------- #
# Launcher
# --------------------------------------------------------------------------- #

KNOWN_LAUNCHERS = {
    "projectivy": {
        "package": "com.spocky.projengmenu",
        "github": "spocky/miproja1",
        "desc": "Projectivy Launcher — ligero, sin anuncios, activo. Recomendado.",
    },
    "flauncher": {
        "package": "me.efesser.flauncher",
        "github": None,
        "desc": "FLauncher — open source. Requiere desactivar el launcher de stock.",
    },
}


def _download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"Descargando {url}", "step")
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP}/{VERSION}"})
    with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as fh:
        shutil.copyfileobj(r, fh)
    log(f"Guardado en {dest.relative_to(ROOT)} ({dest.stat().st_size // 1024} KB)", "ok")
    return dest


def _github_latest_apk(repo: str) -> str:
    api = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(api, headers={"User-Agent": APP, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    assets = [a for a in data.get("assets", []) if a["name"].lower().endswith(".apk")]
    if not assets:
        raise AdbError(f"La ultima release de {repo} no tiene APK adjunto.")
    assets.sort(key=lambda a: ("universal" not in a["name"].lower()))
    return assets[0]["browser_download_url"]


def _home_components(serial: str) -> list[str]:
    out = sh(serial, "cmd package query-activities --brief -a android.intent.action.MAIN "
                    "-c android.intent.category.HOME")
    comps = []
    for line in out.splitlines():
        line = line.strip()
        if "/" in line and " " not in line:
            comps.append(line)
    if not comps:
        out = sh(serial, "cmd package resolve-activity --brief -a android.intent.action.MAIN "
                         "-c android.intent.category.HOME")
        for line in out.splitlines():
            line = line.strip()
            if "/" in line and " " not in line:
                comps.append(line)
    return comps


def cmd_launcher(args) -> None:
    if args.list:
        title("Launchers ligeros recomendados")
        for name, info in KNOWN_LAUNCHERS.items():
            log(f"{name}: {info['desc']}", "info")
            log(f"  paquete: {info['package']}", "dim")
            if info["github"]:
                log(f"  instalar: tele launcher --github {info['github']}", "dim")
        log("\nProjectivy es la mejor opcion para una TV lenta.", "ok")
        return

    serial = resolve_device(args.device)
    sdk = android_sdk(serial)
    if not sdk and not has_cmd(serial):
        sdk = 19

    if is_ancient(sdk) and not args.revert:
        log(f"Tu TV corre Android {sdk} (4.4 o anterior).", "warn")
        log("Projectivy y FLauncher necesitan Android 6.0+ y NO se instalaran.", "warn")
        log("Casi ningun launcher moderno funciona en 4.4. Opciones:", "warn")
        log("  - Instalar un launcher viejo: tele launcher --apk <archivo.apk>", "dim")
        log("  - Mejor a largo plazo: un dispositivo externo (Fire Stick / TV box).", "dim")
        if not args.force:
            log("Continuo solo si agregas --force. Abortando.", "warn")
            return

    if args.revert:
        title("Volviendo al launcher original")
        stock = [
            "com.google.android.tvlauncher",
            "com.google.android.apps.tv.launcherx",
            "com.android.tv.launcher",
            "com.android.launcher3",
            "com.android.launcher",
        ]
        reactivated = False
        for p in stock:
            good, _ = _try_cmds(serial, [f"pm enable {p}", f"pm enable --user 0 {p}"], ("enabled",))
            if good:
                log(f"Launcher de stock reactivado: {p}", "ok")
                reactivated = True
        comps = [c for c in _home_components(serial)
                 if not any(k["package"] in c for k in KNOWN_LAUNCHERS.values())]
        if comps and has_cmd(serial):
            out = sh(serial, f"cmd package set-home-activity {comps[0]}").strip()
            log(f"Launcher de inicio: {comps[0]}  {out}", "ok")
            reactivated = True
        if not reactivated:
            log("No pude cambiar el launcher automaticamente en esta version.", "warn")
            log("Revisa en la TV: Ajustes > Aplicaciones > launcher > Habilitar.", "dim")
        return

    apk: Path | None = None
    if args.apk:
        apk = Path(args.apk).expanduser()
        if not apk.exists():
            die(f"No existe el APK: {apk}")
    elif args.url:
        apk = _download(args.url, APK_DIR / os.path.basename(args.url.split("?")[0]))
    elif args.github:
        try:
            url = _github_latest_apk(args.github)
        except Exception as exc:  # noqa: BLE001
            die(f"No pude obtener la release: {exc}")
        apk = _download(url, APK_DIR / os.path.basename(url.split("?")[0]))

    if apk:
        title(f"Instalando {apk.name}")
        res = adb_raw(["install", "-r", str(apk)], serial=serial, timeout=300)
        out = (res.out + res.err).strip()
        log(out.splitlines()[-1] if out else "(sin salida)", "ok" if "success" in out.lower() else "err")
        if "success" not in out.lower():
            die("La instalacion fallo. ¿APK compatible con Android TV / tu arquitectura?")

    pkg = args.package
    if not pkg and apk:
        # intenta adivinar el paquete por nombre de archivo
        for name, info in KNOWN_LAUNCHERS.items():
            if name in apk.name.lower():
                pkg = info["package"]
                break
    if not pkg:
        pkg = args.package
    if not pkg:
        die("Indica el paquete con --package, o usa --github/--url de un launcher conocido.")

    title(f"Estableciendo {pkg} como pantalla de inicio")
    comps = [c for c in _home_components(serial) if c.startswith(pkg)]
    if not comps:
        log("No encontre la actividad HOME de ese paquete.", "warn")
        log("Abre el launcher una vez en la TV y reintenta, o usa --force.", "dim")
        if not args.force:
            return
    comp = comps[0] if comps else f"{pkg}/.MainActivity"

    out = sh(serial, f"cmd package set-home-activity {comp}").strip()
    if "error" in out.lower() or "exception" in out.lower():
        log(f"set-home-activity fallo ({out}). Probando metodo alternativo...", "warn")
        stock = [c for c in _home_components(serial)
                 if not any(k["package"] in c for k in KNOWN_LAUNCHERS.values())]
        for c in stock:
            sh(serial, f"pm disable-user --user 0 {c.split('/')[0]}")
            log(f"Launcher de stock desactivado: {c.split('/')[0]}", "warn")
    else:
        log(f"Listo. Pantalla de inicio = {comp}  {out}", "ok")
    log("Reinicia la TV para ver el cambio: tele reboot", "info")
    log("Si algo sale mal, recupera con: tele launcher --revert", "info")


# --------------------------------------------------------------------------- #
# Ajustes de rendimiento
# --------------------------------------------------------------------------- #

ANIM_KEYS = ["window_animation_scale", "transition_animation_scale", "animator_duration_scale"]


def cmd_tune(args) -> None:
    serial = resolve_device(args.device)
    scale = "1" if args.restore else args.scale
    title(f"Ajustando animaciones a {scale}")
    for key in ANIM_KEYS:
        sh(serial, f"settings put global {key} {scale}")
        log(f"{key} = {scale}", "ok")
    if not args.restore:
        log("Animaciones reducidas: la TV se sentira mas rapida.", "ok")
    else:
        log("Animaciones restauradas al valor normal.", "ok")


# --------------------------------------------------------------------------- #
# Boost de RAM
# --------------------------------------------------------------------------- #

# En Android 4.4 estos paquetes NO se pueden bloquear ni desactivar (la TV lo
# rechaza desde shell, sin root), pero comen mucha RAM. 'am force-stop' los
# libera al instante; vuelven a arrancar solos al reiniciar la TV, por eso
# existe este comando (pensado para correrlo despues de cada reinicio).
BOOST_STOP = ["com.google.android.gms"]
# Paquetes que conviene re-bloquear por si un reinicio solto el bloqueo.
BOOST_REBLOCK = ["com.google.android.gsf", "com.android.vending"]


def _memfree_mb(serial: str) -> int:
    for line in sh(serial, "cat /proc/meminfo").splitlines():
        if line.startswith("MemFree:"):
            try:
                return int(line.split()[1]) // 1024
            except (ValueError, IndexError):
                break
    return 0


def cmd_boost(args) -> None:
    serial = resolve_device(args.device)
    title("Boost de RAM")

    before = _memfree_mb(serial)
    log(f"RAM libre antes: {before} MB", "dim")

    if not args.no_reblock:
        for pkg in BOOST_REBLOCK:
            good, _ = _try_cmds(serial, [f"pm block --user 0 {pkg}", f"pm block {pkg}"],
                                ("blocked state: true",))
            log(f"{'bloqueado' if good else 'sin cambios'}: {pkg}", "ok" if good else "dim")

    targets = [args.package] if args.package else BOOST_STOP
    for pkg in targets:
        sh(serial, f"am force-stop {pkg}")
        log(f"detenido: {pkg}", "ok")

    time.sleep(2)
    after = _memfree_mb(serial)
    delta = after - before
    log("")
    log(f"RAM libre ahora: {after} MB  ({delta:+d} MB)", "ok")
    log("Google Play Services vuelve solo al reiniciar la TV:", "info")
    log("corre 'tele boost' otra vez cuando eso pase.", "dim")


# --------------------------------------------------------------------------- #
# Reporte
# --------------------------------------------------------------------------- #

def cmd_report(args) -> None:
    serial = resolve_device(args.device)
    inv = inventory(serial)
    props = device_props(serial)
    bloat = {e["package"]: e for e in load_bloatlist()}
    prot = load_protected()

    removable = [e for e in bloat.values() if e["package"] in inv["all"] and e["package"] not in prot]

    title("Reporte")
    lines = [
        f"# Reporte de la TV ({dt.datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"- Modelo: {props.get('ro.product.model', '?')}",
        f"- Fabricante: {props.get('ro.product.manufacturer', '?')}",
        f"- Android: {props.get('ro.build.version.release', '?')} (API {props.get('ro.build.version.sdk', '?')})",
        f"- Arquitectura: {props.get('ro.product.cpu.abi', '?')}",
        f"- Paquetes instalados: {len(inv['all'])}",
        f"- Ya quitados: {len(inv['removed'])}",
        f"- Candidatos a limpieza: {len(removable)}",
        "",
        "## Candidatos a limpieza",
        "",
    ]
    for e in sorted(removable, key=lambda x: (x["category"], x["package"])):
        lines.append(f"- [{e['category']}/{e['risk']}] `{e['package']}` — {e['desc']}")

    out = ROOT / f"reporte-{stamp()}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    log(f"Reporte guardado: {out.relative_to(ROOT)}", "ok")


# --------------------------------------------------------------------------- #
# Interaccion
# --------------------------------------------------------------------------- #

def confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(f"{prompt} [s/N] ").strip().lower() in ("s", "si", "sí", "y", "yes")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tele",
        description="Kit de limpieza y remodelado para Android TV (Durabrand).",
    )
    p.add_argument("--device", help="serial o IP del dispositivo (si hay varios conectados)")
    p.add_argument("--version", action="version", version=f"{APP} {VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="revisa el entorno").set_defaults(func=cmd_doctor)
    sub.add_parser("devices", help="lista dispositivos ADB").set_defaults(func=cmd_devices)

    c = sub.add_parser("connect", help="conecta a la TV por red")
    c.add_argument("ip")
    c.add_argument("--port", default=None, help="puerto de depuracion (por defecto 5555)")
    c.set_defaults(func=cmd_connect)

    pr = sub.add_parser("pair", help="empareja (Android 11+)")
    pr.add_argument("ip")
    pr.add_argument("port")
    pr.add_argument("code")
    pr.set_defaults(func=cmd_pair)

    d = sub.add_parser("disconnect", help="desconecta")
    d.add_argument("ip", nargs="?")
    d.set_defaults(func=cmd_disconnect)

    sub.add_parser("info", help="datos del televisor").set_defaults(func=cmd_info)

    s = sub.add_parser("scan", help="escanea apps instaladas")
    s.add_argument("--all", action="store_true", help="muestra tambien los servicios del sistema")
    s.set_defaults(func=cmd_scan)

    sub.add_parser("backup", help="respalda el estado actual").set_defaults(func=cmd_backup)

    db = sub.add_parser("debloat", help="quita la basura (reversible)")
    db.add_argument("--mode", choices=["aggressive", "conservative"], default="aggressive",
                    help="aggressive=desinstalar, conservative=desactivar")
    db.add_argument("--categories", help=f"categorias separadas por coma (def: {','.join(DEFAULT_CATEGORIES)})")
    db.add_argument("--include", help="paquetes extra a incluir, separados por coma")
    db.add_argument("--exclude", help="paquetes a excluir, separados por coma")
    db.add_argument("--max-risk", choices=["low", "med", "high"], default="high")
    db.add_argument("--dry-run", action="store_true", help="solo muestra, no aplica")
    db.add_argument("--yes", action="store_true", help="no preguntar")
    db.add_argument("--force", action="store_true", help="ignora advertencias")
    db.add_argument("--no-backup", action="store_true", help="no respaldar antes")
    db.set_defaults(func=cmd_debloat)

    r = sub.add_parser("restore", help="deshace la ultima limpieza")
    r.add_argument("--file", help="sesion especifica a restaurar")
    r.add_argument("--last", action="store_true", help="usa la ultima (por defecto)")
    r.set_defaults(func=cmd_restore)

    sub.add_parser("reboot", help="reinicia la TV").set_defaults(func=cmd_reboot)

    l = sub.add_parser("launcher", help="instala/cambia el launcher")
    l.add_argument("--list", action="store_true", help="muestra launchers recomendados")
    l.add_argument("--apk", help="ruta a un APK local")
    l.add_argument("--url", help="URL directa de un APK")
    l.add_argument("--github", help="repo GitHub (ej: spocky/miproja1)")
    l.add_argument("--package", help="paquete del launcher a establecer")
    l.add_argument("--force", action="store_true")
    l.add_argument("--revert", action="store_true", help="vuelve al launcher original")
    l.set_defaults(func=cmd_launcher)

    t = sub.add_parser("tune", help="ajustes de rendimiento (animaciones)")
    t.add_argument("--scale", default="0.5", help="escala de animacion (def: 0.5)")
    t.add_argument("--restore", action="store_true", help="vuelve al valor normal")
    t.set_defaults(func=cmd_tune)

    b = sub.add_parser("boost", help="libera RAM (detiene Google Play Services)")
    b.add_argument("--package", help="paquete a detener (def: com.google.android.gms)")
    b.add_argument("--no-reblock", action="store_true", help="no re-bloquear gsf/Store")
    b.set_defaults(func=cmd_boost)

    sub.add_parser("report", help="genera un reporte en Markdown").set_defaults(func=cmd_report)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    BACKUP_DIR.mkdir(exist_ok=True)
    LOG_DIR.mkdir(exist_ok=True)
    try:
        args.func(args)
    except AdbError as exc:
        die(str(exc))
    except KeyboardInterrupt:
        log("\nInterrumpido por el usuario.", "warn")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
