"""playaudit local web UI.

    python ui/server.py            # then open http://127.0.0.1:8765

* Emulator panel: list/create/start/stop AVDs, live screen mirror (click = tap, drag = swipe),
  Back/Home/Recents, text input, install & launch the build under test.
* Audit runner: upload or pick an .apk/.aab, choose config + mode, run main.py as a job, live log.
* Violations report: every finding with severity, fix, and the screenshot(s) where it happened,
  with the exact spot highlighted.

Standard library only. Binds to 127.0.0.1; POST requests need the X-Playaudit header and a
localhost Host header, so other web pages cannot drive the emulator or start jobs.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from auditor.coverage import (  # noqa: E402
    applicable_questions, feature_profile, load_answers_file, load_policy_map, normalise_answers, write_checklist,
)
from auditor.policy_engine import OllamaClient  # noqa: E402
from scanner.common import find_executable, load_config, load_json, write_json  # noqa: E402
from scanner.static_audit import _bundletool_cmd, extract_facts, prepare_apk  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"
WORKSPACE = Path(os.environ.get("PLAYAUDIT_WORKSPACE", ROOT / "ui_workspace")).resolve()
JOBS_DIR = WORKSPACE / "jobs"
UPLOADS_DIR = WORKSPACE / "uploads"
CONFIGS_DIR = WORKSPACE / "configs"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
SIDECAR_SUFFIXES = (".data_safety.json", ".listing.json", ".checklist.json")
LISTING_FIELDS = ("title", "short_description", "full_description", "developer_name")
IMAGE_SIGNATURES = {".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".webp": b"RIFF"}
MAX_SCREENS = 40
IS_WINDOWS = os.name == "nt"


def _no_window() -> dict[str, Any]:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WINDOWS else {}


# ======================================================================================
# Android SDK helpers
# ======================================================================================
def sdk_root() -> Path | None:
    for var in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        if os.environ.get(var) and Path(os.environ[var]).exists():
            return Path(os.environ[var])
    guesses = [Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk", Path.home() / "Android" / "Sdk",
               Path.home() / "Library" / "Android" / "sdk"]
    return next((g for g in guesses if g.exists()), None)


def tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    sdk = sdk_root()
    if not sdk:
        return None
    exe = ".exe" if IS_WINDOWS else ""
    candidates = {
        "adb": [sdk / "platform-tools" / f"adb{exe}"],
        "emulator": [sdk / "emulator" / f"emulator{exe}"],
        "avdmanager": sorted(sdk.glob(f"cmdline-tools/*/bin/avdmanager{'.bat' if IS_WINDOWS else ''}"), reverse=True),
    }.get(name, [])
    return next((str(c) for c in candidates if c.exists()), None)


def run(cmd: list[str], timeout: float = 60, binary: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, text=not binary, **_no_window())


def avd_home() -> Path:
    return Path(os.environ.get("ANDROID_AVD_HOME", Path.home() / ".android" / "avd"))


def _read_ini(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def list_avds() -> list[dict[str, Any]]:
    sdk = sdk_root()
    avds = []
    for ini in sorted(avd_home().glob("*.ini")):
        meta = _read_ini(ini)
        avd_dir = Path(meta.get("path", "")) if meta.get("path") else avd_home() / f"{ini.stem}.avd"
        cfg = _read_ini(avd_dir / "config.ini")
        sysdir = cfg.get("image.sysdir.1", "").replace("\\", "/").strip("/")
        image_ok = bool(sdk and sysdir and (sdk / sysdir).exists())
        avds.append({
            "name": ini.stem, "target": meta.get("target", cfg.get("target", "")),
            "abi": cfg.get("abi.type", ""), "tag": cfg.get("tag.id", ""),
            "play_store": cfg.get("PlayStore.enabled", "false") == "true",
            "screen": f"{cfg.get('hw.lcd.width', '?')}x{cfg.get('hw.lcd.height', '?')}",
            "image": sysdir, "image_installed": image_ok,
        })
    return avds


def list_system_images() -> list[dict[str, str]]:
    sdk = sdk_root()
    if not sdk or not (sdk / "system-images").exists():
        return []
    images = []
    for props in sorted((sdk / "system-images").glob("*/*/*/source.properties")):
        api, tag, abi = props.parent.relative_to(sdk / "system-images").parts
        images.append({"id": f"system-images;{api};{tag};{abi}", "api": api, "tag": tag, "abi": abi,
                       "sysdir": f"system-images/{api}/{tag}/{abi}/"})
    return images


def create_avd(name: str, image_id: str, device: str = "pixel_6") -> str:
    if not NAME_RE.match(name):
        raise ValueError("AVD name may contain letters, digits, '_', '.', '-' (max 64 chars)")
    image = next((i for i in list_system_images() if i["id"] == image_id), None)
    if not image:
        raise ValueError(f"System image {image_id} is not installed. Install it in Android Studio > SDK Manager.")
    if any(a["name"] == name for a in list_avds()):
        raise ValueError(f"An AVD named {name} already exists")
    avdmanager = tool("avdmanager")
    if avdmanager:
        proc = subprocess.run([avdmanager, "create", "avd", "-n", name, "-k", image_id, "-d", device],
                              input="no\n", capture_output=True, text=True, timeout=120, **_no_window())
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
        return f"Created {name} with avdmanager"
    # No cmdline-tools: write the same files avdmanager writes.
    avd_dir = avd_home() / f"{name}.avd"
    avd_dir.mkdir(parents=True, exist_ok=False)
    target = image["api"]
    (avd_home() / f"{name}.ini").write_text(
        f"avd.ini.encoding=UTF-8\npath={avd_dir}\npath.rel=avd/{name}.avd\ntarget={target}\n", encoding="utf-8")
    playstore = "playstore" in image["tag"]
    config = {
        "AvdId": name, "avd.ini.displayname": name, "avd.ini.encoding": "UTF-8",
        "abi.type": image["abi"], "hw.cpu.arch": image["abi"].replace("arm64-v8a", "arm64"),
        "image.sysdir.1": image["sysdir"].replace("/", os.sep), "tag.id": image["tag"], "tag.ids": image["tag"],
        "target": target, "PlayStore.enabled": str(playstore).lower(),
        "hw.device.name": device, "hw.lcd.width": "1080", "hw.lcd.height": "2400", "hw.lcd.density": "420",
        "hw.ramSize": "2048", "disk.dataPartition.size": "6G", "hw.keyboard": "yes", "hw.gpu.enabled": "yes",
        "hw.gpu.mode": "auto", "fastboot.forceColdBoot": "no", "showDeviceFrame": "no",
    }
    (avd_dir / "config.ini").write_text("".join(f"{k}={v}\n" for k, v in config.items()), encoding="utf-8")
    return f"Created {name} (config written directly; avdmanager not installed)"


EMULATORS: dict[str, subprocess.Popen] = {}


def start_avd(name: str, writable_system: bool = False, wipe: bool = False) -> str:
    emulator = tool("emulator")
    if not emulator:
        raise RuntimeError("Android Emulator not installed (SDK Manager > SDK Tools > Android Emulator)")
    avd = next((a for a in list_avds() if a["name"] == name), None)
    if not avd:
        raise ValueError(f"Unknown AVD {name}")
    if not avd["image_installed"]:
        raise RuntimeError(f"System image '{avd['image']}' for {name} is not installed. Open Android Studio > "
                           "SDK Manager > SDK Platforms, tick 'Show Package Details' and install it.")
    proc = EMULATORS.get(name)
    if proc and proc.poll() is None:
        return f"{name} is already starting/running"
    cmd = [emulator, "-avd", name, "-no-boot-anim"]
    if writable_system:
        cmd.append("-writable-system")
    if wipe:
        cmd.append("-wipe-data")
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    log = open(WORKSPACE / f"emulator_{name}.log", "w", encoding="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if IS_WINDOWS else 0
    EMULATORS[name] = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    return f"Starting {name}... the screen appears here once it boots (30-90 s)"


def adb(serial: str | None, *args: str, timeout: float = 60, binary: bool = False) -> subprocess.CompletedProcess:
    exe = tool("adb")
    if not exe:
        raise RuntimeError("adb not found (install Android SDK Platform-Tools)")
    cmd = [exe] + (["-s", serial] if serial else []) + list(args)
    return run(cmd, timeout=timeout, binary=binary)


def list_devices() -> list[dict[str, Any]]:
    if not tool("adb"):
        return []
    out = adb(None, "devices", "-l", timeout=20).stdout
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        dev = {"serial": serial, "state": state, "model": info.get("model", ""),
               "emulator": serial.startswith("emulator-"), "booted": False, "avd": ""}
        if state == "device":
            try:
                dev["booted"] = adb(serial, "shell", "getprop", "sys.boot_completed", timeout=8).stdout.strip() == "1"
                if dev["emulator"]:
                    dev["avd"] = (adb(serial, "emu", "avd", "name", timeout=8).stdout.splitlines() or [""])[0].strip()
            except subprocess.TimeoutExpired:
                pass
        devices.append(dev)
    return devices


KEYCODES = {"back": "4", "home": "3", "recents": "187", "power": "26", "volume_up": "24", "volume_down": "25",
            "enter": "66", "delete": "67"}


def device_input(serial: str, payload: dict[str, Any]) -> None:
    kind = payload.get("type")
    if kind == "tap":
        adb(serial, "shell", "input", "tap", str(int(payload["x"])), str(int(payload["y"])), timeout=15)
    elif kind == "swipe":
        adb(serial, "shell", "input", "swipe", *[str(int(payload[k])) for k in ("x1", "y1", "x2", "y2")],
            str(int(payload.get("ms", 250))), timeout=15)
    elif kind == "key":
        code = KEYCODES.get(str(payload.get("key")))
        if not code:
            raise ValueError("unknown key")
        adb(serial, "shell", "input", "keyevent", code, timeout=15)
    elif kind == "text":
        text = str(payload.get("text", ""))[:500]
        escaped = re.sub(r"([\\\"'`$&|;<>()*?!#~{}\[\]])", r"\\\1", text).replace(" ", "%s")
        adb(serial, "shell", "input", "text", escaped, timeout=15)
    else:
        raise ValueError("unknown input type")


def install_and_launch(serial: str, target: str, launch: bool = True) -> str:
    target_path = resolve_target(target)
    apk = prepare_apk(target_path, WORKSPACE / "install_tmp")
    proc = adb(serial, "install", "-r", "-g", str(apk), timeout=600)
    if proc.returncode != 0 or "Failure" in proc.stdout:
        raise RuntimeError((proc.stderr or proc.stdout).strip())
    from scanner.common import load_rules

    package = extract_facts(apk, load_rules())["manifest"]["package"]
    if launch:
        adb(serial, "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1", timeout=30)
    return f"Installed {package}" + (" and launched it" if launch else "")


# ======================================================================================
# Files, configs, uploads
# ======================================================================================
def resolve_target(target: str) -> Path:
    p = Path(target)
    if not p.is_absolute():
        p = (UPLOADS_DIR / target) if (UPLOADS_DIR / target).exists() else (ROOT / target)
    if not p.exists() or p.suffix.lower() not in (".apk", ".aab"):
        raise ValueError(f"Not an existing .apk/.aab: {target}")
    return p.resolve()


def list_configs() -> list[dict[str, str]]:
    items = [{"name": f"examples/{p.name}", "path": str(p)} for p in sorted((ROOT / "examples").glob("*app_config*.json"))]
    if CONFIGS_DIR.exists():
        items += [{"name": f"saved/{p.name}", "path": str(p)} for p in sorted(CONFIGS_DIR.glob("*.json"))
                  if not p.name.endswith(SIDECAR_SUFFIXES)]
    return items


def checked_config_path(path: str) -> Path:
    p = Path(path).resolve()
    if not (p.is_relative_to(ROOT / "examples") or p.is_relative_to(CONFIGS_DIR)) or not p.is_file():
        raise ValueError("config must be one of the listed files")
    return p


def read_config_pair(path: str) -> dict[str, Any]:
    p = checked_config_path(path)
    cfg_text = p.read_text(encoding="utf-8")
    cfg = json.loads(cfg_text)
    ds_text = ""
    ds_name = cfg.get("data_safety_file")
    if ds_name:
        ds_path = (p.parent / ds_name).resolve()
        if ds_path.exists() and (ds_path.is_relative_to(ROOT) or ds_path.is_relative_to(WORKSPACE)):
            ds_text = ds_path.read_text(encoding="utf-8")
    return {"path": str(p), "config": cfg_text, "data_safety": ds_text}


def save_config_pair(name: str, config_text: str, data_safety_text: str) -> str:
    if not NAME_RE.match(name):
        raise ValueError("Config name may contain letters, digits, '_', '.', '-'")
    name = name.removesuffix(".json")
    if f"{name}.json".endswith(SIDECAR_SUFFIXES):
        raise ValueError("Config name must not end with .listing, .checklist or .data_safety")
    cfg = json.loads(config_text)
    CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
    if data_safety_text.strip():
        json.loads(data_safety_text)
        ds_file = f"{name}.data_safety.json"
        (CONFIGS_DIR / ds_file).write_text(data_safety_text, encoding="utf-8")
        cfg["data_safety_file"] = ds_file
    else:
        cfg["data_safety_file"] = ""
    out = CONFIGS_DIR / f"{name}.json"
    out.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return str(out)


def safe_upload_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_.\-]", "_", Path(name).name)[:100]
    if Path(base).suffix.lower() not in (".apk", ".aab"):
        raise ValueError("Only .apk and .aab files can be uploaded")
    return base


# ======================================================================================
# Per-app inputs kept next to a config: checklist answers, store listing, screenshots
# ======================================================================================
def app_key(config_path: str) -> str:
    """Name under which an app's checklist, listing and screenshots are stored (the config's file name)."""
    stem = checked_config_path(config_path).stem
    if not NAME_RE.match(stem):
        raise ValueError("config file name may contain letters, digits, '_', '.', '-'")
    return stem


def sidecar(config_path: str, kind: str) -> Path:
    return CONFIGS_DIR / f"{app_key(config_path)}.{kind}.json"


def screens_dir(config_path: str) -> Path:
    return CONFIGS_DIR / f"{app_key(config_path)}.screens"


def list_screens(config_path: str) -> list[dict[str, Any]]:
    folder = screens_dir(config_path)
    if not folder.is_dir():
        return []
    return [{"name": f.name, "path": str(f), "size": f.stat().st_size} for f in sorted(folder.iterdir())
            if f.suffix.lower() in IMAGE_SIGNATURES]


def read_listing(config_path: str) -> dict[str, Any] | None:
    path = sidecar(config_path, "listing")
    return load_json(path) if path.exists() else None


def save_listing(config_path: str, data: dict[str, Any]) -> dict[str, Any]:
    listing: dict[str, Any] = {f: str(data.get(f) or "")[:20000] for f in LISTING_FIELDS}
    for flag in ("contains_ads", "in_app_purchases"):
        if isinstance(data.get(flag), bool):
            listing[flag] = data[flag]
    path = sidecar(config_path, "listing")
    if not any(listing[f].strip() for f in LISTING_FIELDS) and len(listing) == len(LISTING_FIELDS):
        path.unlink(missing_ok=True)   # an empty form means "no listing": do not run listing checks on blanks
        return {"saved": False}
    write_json(path, listing)
    return {"saved": True, "path": str(path)}


def _checklist_inputs(config_path: str, features: dict[str, Any] | None = None,
                      answers: dict[str, Any] | None = None) -> tuple[dict, dict, dict, dict]:
    """(policy map, config with features merged, feature profile, answers) for an app."""
    cfg = load_config(checked_config_path(config_path))
    pmap = load_policy_map()
    saved_features: dict[str, Any] = {}
    saved_answers: dict[str, str] = {}
    path = sidecar(config_path, "checklist")
    if path.exists():
        saved_features, saved_answers = load_answers_file(path)
    if features is not None:   # a save from the UI replaces what was stored
        saved_features = {k: v for k, v in features.items() if isinstance(v, bool) and k in pmap.get("features", {})}
        saved_answers = normalise_answers(answers)
    cfg["features"] = {**(cfg.get("features") or {}), **saved_features}
    all_answers = {**normalise_answers(cfg.get("policy_answers")), **saved_answers}
    profile = feature_profile(pmap, cfg, None, read_listing(config_path))
    return pmap, cfg, profile, all_answers


def checklist_state(config_path: str) -> dict[str, Any]:
    pmap, _cfg, profile, answers = _checklist_inputs(config_path)
    return _checklist_payload(config_path, pmap, profile, answers)


def save_checklist(config_path: str, features: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    pmap, _cfg, profile, all_answers = _checklist_inputs(config_path, features or {}, answers or {})
    CONFIGS_DIR.mkdir(parents=True, exist_ok=True)
    write_checklist(sidecar(config_path, "checklist"), pmap, profile, all_answers)
    return _checklist_payload(config_path, pmap, profile, all_answers)


def _checklist_payload(config_path: str, pmap: dict[str, Any], profile: dict[str, Any],
                       answers: dict[str, str]) -> dict[str, Any]:
    where = {pol["id"]: (area["title"], pol.get("url", "")) for area in pmap.get("areas", [])
             for pol in area.get("policies", [])}
    questions = []
    for q in applicable_questions(pmap, profile):
        area, url = where.get(q["policy_id"], ("", ""))
        questions.append({"id": q["id"], "policy": q["policy"], "policy_id": q["policy_id"], "area": area, "url": url,
                          "text": q["text"], "ok": q.get("ok", "yes"), "fix": q.get("fix", ""),
                          "severity": q.get("severity", "WARN"), "answer": answers.get(q["id"], ""),
                          "depends_on": [profile[n]["label"] for n in q["depends_on"] if n in profile]})
    return {
        "app": app_key(config_path), "features": profile, "questions": questions,
        "answered": sum(1 for q in questions if q["answer"]), "total": len(questions),
        "listing": read_listing(config_path) or {}, "screens": list_screens(config_path),
        "limits": load_json(ROOT / "policies" / "google_play_rules.json").get("listing", {}).get("limits", {}),
        "map_last_verified": pmap.get("last_verified") or "",
    }


def safe_screen_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_.\-]", "_", Path(name).name)[:80]
    if Path(base).suffix.lower() not in IMAGE_SIGNATURES:
        raise ValueError("Screenshots must be .png, .jpg or .webp")
    return base


# ======================================================================================
# Audit jobs
# ======================================================================================
class Job:
    def __init__(self, params: dict[str, Any]) -> None:
        self.id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        self.params = params
        self.out_dir = JOBS_DIR / self.id
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.log: list[str] = []
        self.status = "running"
        self.exit_code: int | None = None
        self.started = time.time()
        self.ended: float | None = None
        self.proc: subprocess.Popen | None = None

    def command(self) -> list[str]:
        p = self.params
        cmd = [sys.executable, str(ROOT / "main.py")]
        mode = p.get("mode", "static")
        if mode not in ("static", "dynamic", "full", "policy"):
            raise ValueError("unknown mode")
        if p.get("target") and mode != "policy":
            cmd.append(str(resolve_target(p["target"])))
        cmd += ["--mode", mode, "--out", str(self.out_dir)]
        if p.get("config"):
            cmd += ["--config", str(checked_config_path(p["config"]))]
            for kind, flag in (("checklist", "--answers"), ("listing", "--listing")):
                if sidecar(p["config"], kind).exists():
                    cmd += [flag, str(sidecar(p["config"], kind))]
            if list_screens(p["config"]):
                cmd += ["--screens", str(screens_dir(p["config"]))]
        if p.get("ai") in ("ollama", "claude") and not p.get("no_llm"):
            cmd += ["--ai", p["ai"]]
        elif p.get("ai") == "off":
            cmd.append("--no-llm")
        if p.get("serial"):
            cmd += ["--serial", p["serial"]]
        if p.get("proxy") in ("launch", "external", "off"):
            cmd += ["--proxy", p["proxy"]]
        if p.get("no_llm"):
            cmd.append("--no-llm")
        if p.get("game_mode") == "on":
            cmd.append("--game-mode")
        elif p.get("game_mode") == "off":
            cmd.append("--no-game-mode")
        if p.get("skip_install"):
            cmd.append("--skip-install")
        return cmd

    def start(self) -> None:
        cmd = self.command()
        self.log.append("$ " + " ".join(f'"{c}"' if " " in c else c for c in cmd))
        env = dict(os.environ, PYTHONIOENCODING="utf-8", NO_COLOR="1", COLUMNS="110", TERM="dumb",
                   PYTHONUNBUFFERED="1")
        self.proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", env=env, **_no_window())
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            self.log.append(line.rstrip("\n"))
            if len(self.log) > 5000:
                del self.log[1:1000]
        self.exit_code = self.proc.wait()
        self.ended = time.time()
        if self.status != "cancelled":
            self.status = {0: "done", 1: "done", 2: "done"}.get(self.exit_code, "error")
        self.save_meta()

    def cancel(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.status = "cancelled"
            if IS_WINDOWS:  # kill the whole tree (main.py + mitmdump)
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], capture_output=True,
                               **_no_window())
            else:
                self.proc.kill()
            if self.params.get("mode") in ("dynamic", "full") and self.params.get("serial"):
                try:  # a killed crawl cannot restore the emulator proxy itself
                    adb(self.params["serial"], "shell", "settings", "put", "global", "http_proxy", ":0", timeout=15)
                except Exception:
                    pass
            self.log.append("[cancelled by user; emulator proxy reset]")

    def meta(self) -> dict[str, Any]:
        report = self.report_summary()
        return {"id": self.id, "status": self.status, "exit_code": self.exit_code, "params": self.params,
                "started": self.started, "ended": self.ended, **report}

    def report_summary(self) -> dict[str, Any]:
        path = self.out_dir / "compliance_report.json"
        if not path.exists():
            return {"verdict": None, "counts": None, "package": None}
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
            return {"verdict": r.get("verdict"), "counts": r.get("counts"),
                    "package": (r.get("app") or {}).get("package_name")}
        except (OSError, ValueError):
            return {"verdict": None, "counts": None, "package": None}

    def save_meta(self) -> None:
        meta = self.meta()
        meta["log_tail"] = self.log[-400:]
        (self.out_dir / "job.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


JOBS: dict[str, Job] = {}


def list_jobs() -> list[dict[str, Any]]:
    seen = {j.id for j in JOBS.values()}
    items = [j.meta() for j in JOBS.values()]
    if JOBS_DIR.exists():
        for meta_file in JOBS_DIR.glob("*/job.json"):
            if meta_file.parent.name not in seen:
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    meta.pop("log_tail", None)
                    items.append(meta)
                except (OSError, ValueError):
                    pass
    return sorted(items, key=lambda m: m.get("started") or 0, reverse=True)[:100]


def job_detail(job_id: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", job_id):
        raise ValueError("bad job id")
    job = JOBS.get(job_id)
    out_dir = JOBS_DIR / job_id
    if job:
        detail = job.meta()
        detail["log"] = job.log[-1500:]
    elif (out_dir / "job.json").exists():
        detail = json.loads((out_dir / "job.json").read_text(encoding="utf-8"))
        detail["log"] = detail.pop("log_tail", [])
    else:
        raise FileNotFoundError(job_id)
    report_path = out_dir / "compliance_report.json"
    detail["report"] = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    events_path = out_dir / "runtime_events.json"
    if events_path.exists():
        ev = json.loads(events_path.read_text(encoding="utf-8"))
        detail["screens"] = ev.get("screens", [])
        detail["screen_size"] = ev.get("screen_size")
    return detail


def tool_status() -> dict[str, Any]:
    client = OllamaClient("http://localhost:11434")
    ollama_up = client.available()
    return {
        "sdk_root": str(sdk_root() or ""),
        "adb": bool(tool("adb")), "emulator": bool(tool("emulator")), "avdmanager": bool(tool("avdmanager")),
        "mitmdump": bool(find_executable("mitmdump")), "bundletool": bool(_bundletool_cmd()),
        "anthropic": _has_module("anthropic"),
        "claude_key": bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")),
        "java": bool(shutil.which("java")),
        "ollama": ollama_up, "ollama_models": client._models or [] if ollama_up else [],
        "uiautomator2": _has_module("uiautomator2"),
    }


def _has_module(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


# ======================================================================================
# HTTP layer
# ======================================================================================
class Handler(BaseHTTPRequestHandler):
    server_version = "playaudit-ui"

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter console
        if "/api/screen" not in (self.path or ""):
            sys.stderr.write("[ui] " + (fmt % args) + "\n")

    # -- helpers ---------------------------------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, json.dumps(data, default=str).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, msg: str, status: int = 400) -> None:
        self._json({"error": msg}, status)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost", "[::1]")

    def _body(self, limit: int = 2_000_000) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > limit:
            raise ValueError("request too large")
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    # -- GET -------------------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._error("forbidden host", 403)
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path in ("/", "/index.html"):
                return self._static("index.html")
            if url.path.startswith("/static/"):
                return self._static(url.path[len("/static/"):])
            if url.path == "/api/status":
                return self._json(tool_status())
            if url.path == "/api/devices":
                return self._json({"devices": list_devices(), "avds": list_avds(),
                                   "images": list_system_images(),
                                   "starting": [n for n, p in EMULATORS.items() if p.poll() is None]})
            if url.path == "/api/screen":
                proc = adb(q.get("serial"), "exec-out", "screencap", "-p", timeout=15, binary=True)
                if proc.returncode != 0 or not proc.stdout.startswith(b"\x89PNG"):
                    return self._error("screen not available", 503)
                return self._send(200, proc.stdout, "image/png")
            if url.path == "/api/configs":
                return self._json({"configs": list_configs()})
            if url.path == "/api/config":
                return self._json(read_config_pair(q.get("path", "")))
            if url.path == "/api/checklist":
                return self._json(checklist_state(q.get("config", "")))
            if url.path == "/api/uploads":
                files = sorted(UPLOADS_DIR.glob("*")) if UPLOADS_DIR.exists() else []
                return self._json({"uploads": [{"name": f.name, "size": f.stat().st_size} for f in files
                                               if f.suffix.lower() in (".apk", ".aab")]})
            if url.path == "/api/jobs":
                return self._json({"jobs": list_jobs()})
            m = re.fullmatch(r"/api/jobs/([\w\-]+)", url.path)
            if m:
                return self._json(job_detail(m.group(1)))
            if url.path == "/api/file":
                return self._file(q.get("path", ""))
            if url.path == "/api/report.md":
                job = job_detail(q.get("job", ""))
                md = JOBS_DIR / job["id"] / "COMPLIANCE_REPORT.md"
                return self._send(200, md.read_bytes(), "text/markdown; charset=utf-8",
                                  {"Content-Disposition": f'attachment; filename="COMPLIANCE_REPORT_{job["id"]}.md"'})
            return self._error("not found", 404)
        except FileNotFoundError as exc:
            return self._error(f"not found: {exc}", 404)
        except (ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            return self._error(str(exc), 400)

    def _static(self, rel: str) -> None:
        p = (STATIC_DIR / rel).resolve()
        if not p.is_relative_to(STATIC_DIR) or not p.is_file():
            return self._error("not found", 404)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self._send(200, p.read_bytes(), ctype)

    def _file(self, path: str) -> None:
        p = Path(path).resolve()
        if not p.is_relative_to(WORKSPACE) or not p.is_file():
            return self._error("file not allowed", 403)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        self._send(200, p.read_bytes(), ctype)

    # -- POST ------------------------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        if not self._host_ok() or self.headers.get("X-Playaudit") != "1":
            return self._error("forbidden", 403)
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/api/upload":
                return self._upload(q.get("name", ""))
            if url.path == "/api/screens":
                return self._upload_screen(q.get("config", ""), q.get("name", ""))
            body = self._body()
            if url.path == "/api/checklist":
                return self._json(save_checklist(body["config"], body.get("features") or {}, body.get("answers") or {}))
            if url.path == "/api/listing":
                return self._json(save_listing(body["config"], body.get("listing") or {}))
            if url.path == "/api/screens/clear":
                for item in list_screens(body["config"]):   # only the screenshots uploaded for this app
                    Path(item["path"]).unlink(missing_ok=True)
                return self._json({"ok": True})
            if url.path == "/api/input":
                device_input(body["serial"], body)
                return self._json({"ok": True})
            if url.path == "/api/emulator/start":
                return self._json({"message": start_avd(body["name"], bool(body.get("writable_system")),
                                                        bool(body.get("wipe")))})
            if url.path == "/api/emulator/stop":
                adb(body["serial"], "emu", "kill", timeout=20)
                return self._json({"message": f"Stopping {body['serial']}"})
            if url.path == "/api/emulator/create":
                return self._json({"message": create_avd(body["name"], body["image"], body.get("device", "pixel_6"))})
            if url.path == "/api/install":
                return self._json({"message": install_and_launch(body["serial"], body["target"],
                                                                 bool(body.get("launch", True)))})
            if url.path == "/api/config":
                return self._json({"path": save_config_pair(body["name"], body["config"],
                                                            body.get("data_safety", ""))})
            if url.path == "/api/jobs":
                job = Job(body)
                job.command()  # validate inputs before starting
                job.start()
                JOBS[job.id] = job
                return self._json({"id": job.id})
            m = re.fullmatch(r"/api/jobs/([\w\-]+)/cancel", url.path)
            if m and m.group(1) in JOBS:
                JOBS[m.group(1)].cancel()
                return self._json({"ok": True})
            return self._error("not found", 404)
        except KeyError as exc:
            return self._error(f"missing field {exc}", 400)
        except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            return self._error(str(exc), 400)

    def _upload_screen(self, config_path: str, name: str) -> None:
        fname = safe_screen_name(name)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 15 * 1024 ** 2:
            raise ValueError("Screenshot is empty or larger than 15 MB")
        if len(list_screens(config_path)) >= MAX_SCREENS:
            raise ValueError(f"At most {MAX_SCREENS} screenshots per app; clear some first")
        data = self.rfile.read(length)
        if len(data) != length or not data.startswith(IMAGE_SIGNATURES[Path(fname).suffix.lower()]):
            raise ValueError(f"{fname} is not a valid image file")
        folder = screens_dir(config_path)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / fname).write_bytes(data)
        return self._json({"name": fname, "count": len(list_screens(config_path))})

    def _upload(self, name: str) -> None:
        fname = safe_upload_name(name)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 4 * 1024 ** 3:
            raise ValueError("empty or too large upload")
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = UPLOADS_DIR / (fname + ".part")
        remaining = length
        with open(tmp, "wb") as fh:
            while remaining:
                chunk = self.rfile.read(min(1 << 20, remaining))
                if not chunk:
                    break
                fh.write(chunk)
                remaining -= len(chunk)
        if remaining:
            tmp.unlink(missing_ok=True)
            raise ValueError("upload interrupted")
        os.replace(tmp, UPLOADS_DIR / fname)
        return self._json({"name": fname, "size": length})


def make_server(port: int = 8765) -> ThreadingHTTPServer:
    for d in (JOBS_DIR, UPLOADS_DIR, CONFIGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    import argparse
    import webbrowser

    ap = argparse.ArgumentParser(description="playaudit web UI")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    srv = make_server(args.port)
    url = f"http://127.0.0.1:{args.port}"
    print(f"playaudit UI running at {url}  (workspace: {WORKSPACE})  Ctrl+C to stop")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for job in JOBS.values():
            job.cancel()
        srv.server_close()


if __name__ == "__main__":
    main()
