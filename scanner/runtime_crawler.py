"""Emulator crawler for ad-placement behaviour (Better Ads Experiences / Disruptive ads).

Phases:
  1. Cold launch trap  - full-screen ad before the main UI renders (8 s watch).
  2. Navigation spam   - 6 automated taps; interstitial-per-action ratio.
  3. 15 s close rule   - for every full-screen ad: screenshot + UI tree at t=5 s and t=15 s,
                         find a close control, tap it, verify it closed (not Play Store).
  4. Exit hijack       - Back / Home must not trigger an interstitial.

Device access goes through `Device` (adb + uiautomator2). Decision logic lives in pure
functions (`classify_screen`, `find_close_button`, `evaluate_runtime`) so it is testable
without an emulator. The crawler accepts injectable `sleep`/`now` callables for the same reason.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

from scanner.common import finding, write_json

BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
AD_TEXT_RE = re.compile(r"(?i)\b(advertisement|sponsored|ad choices|adchoices|close ad|skip ad|install now)\b|^ad$")
REWARD_RE = re.compile(r"(?i)reward")
SURFACE_CLASSES = ("SurfaceView", "GLSurfaceView", "TextureView", "UnityPlayer", "GameActivity")
# Standard game-UI hotspots as (name, x_ratio, y_ratio), tapped in this order in game mode.
GAME_HOTSPOTS = [
    ("center_play_start", 0.50, 0.50),
    ("bottom_center", 0.50, 0.80),
    ("bottom_right_next_continue", 0.85, 0.85),
    ("top_right_settings_pause", 0.90, 0.10),
]
GAME_ENGINE_KEYWORDS = ("Unity", "Unreal")
UNSAFE_TAP_RE = re.compile(
    r"(?i)\b(buy|purchase|pay|subscribe|install|rate( us)?|share|privacy|log ?out|sign ?out|delete|remove|"
    r"uninstall|exit|quit|watch|reward)\b"
)


# --------------------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------------------
def parse_hierarchy(xml_text: str | None) -> list[dict[str, Any]]:
    """Flatten a uiautomator hierarchy dump into node dicts with integer bounds."""
    if not xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    nodes = []
    for el in root.iter("node"):
        m = BOUNDS_RE.match(el.get("bounds", ""))
        bounds = tuple(int(v) for v in m.groups()) if m else (0, 0, 0, 0)
        nodes.append({
            "class": el.get("class", ""),
            "package": el.get("package", ""),
            "text": el.get("text", "") or "",
            "desc": el.get("content-desc", "") or "",
            "resource_id": el.get("resource-id", "") or "",
            "clickable": el.get("clickable") == "true",
            "visible": el.get("visible-to-user", "true") != "false",
            "bounds": bounds,
        })
    return nodes


def _area(b: tuple[int, int, int, int]) -> int:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def is_ad_activity(activity: str | None, rules: dict[str, Any]) -> bool:
    if not activity:
        return False
    return any(activity == p or activity.endswith(p) or p in activity for p in rules["ad_activity_patterns"])


def classify_screen(package: str, activity: str, hierarchy_xml: str | None, screen_size: tuple[int, int],
                    app_package: str, rules: dict[str, Any]) -> dict[str, Any]:
    nodes = parse_hierarchy(hierarchy_xml)
    result = {"package": package, "activity": activity, "is_ad": False, "rewarded": False, "reason": "",
              "is_play_store": package in rules["play_store_packages"], "is_app_ui": False, "node_count": len(nodes)}
    texts = " ".join(f"{n['text']} {n['desc']} {n['resource_id']}" for n in nodes)
    if is_ad_activity(activity, rules):
        result.update(is_ad=True, reason="ad_activity")
    elif package == app_package and screen_size[0] and screen_size[1]:
        screen_area = screen_size[0] * screen_size[1]
        webviews = [n for n in nodes if n["class"].endswith("WebView") and _area(n["bounds"]) >= 0.9 * screen_area]
        ad_marked = any(AD_TEXT_RE.search(n["text"]) or AD_TEXT_RE.search(n["desc"])
                        or re.search(r"(?i)(^|[/_:])(ad|ads|interstitial|ad_?view)([/_]|$)", n["resource_id"])
                        for n in nodes)
        if webviews and ad_marked:
            result.update(is_ad=True, reason="fullscreen_webview_overlay")
    if result["is_ad"]:
        result["rewarded"] = bool(REWARD_RE.search(activity or "") or REWARD_RE.search(texts))
    elif package == app_package and (len(nodes) >= 3 or any(n["class"].endswith(SURFACE_CLASSES) for n in nodes)):
        # Game engines render on one SurfaceView, so a surface counts as rendered UI.
        result["is_app_ui"] = True
    return result


def is_game_engine(engines: list[str] | None) -> bool:
    return any(k in e for e in engines or [] for k in GAME_ENGINE_KEYWORDS)


def count_clickable(hierarchy_xml: str | None, app_package: str) -> int:
    return sum(1 for n in parse_hierarchy(hierarchy_xml)
               if n["clickable"] and n["visible"] and n["package"] == app_package and _area(n["bounds"]) > 0)


def hotspot_pixels(index: int, screen: tuple[int, int]) -> tuple[str, int, int]:
    name, rx, ry = GAME_HOTSPOTS[index % len(GAME_HOTSPOTS)]
    return name, int(round(screen[0] * rx)), int(round(screen[1] * ry))


def find_close_button(hierarchy_xml: str | None, rules: dict[str, Any]) -> dict[str, Any] | None:
    """Return the best close/dismiss/skip control in the UI tree, or None."""
    pattern = re.compile(rules["close_button_regex"])
    candidates = []
    for n in parse_hierarchy(hierarchy_xml):
        if not n["visible"] or _area(n["bounds"]) == 0:
            continue
        labels = [n["text"].strip(), n["desc"].strip(),
                  n["resource_id"].split("/")[-1].replace("_", " ").strip()]
        if any(lbl and pattern.search(lbl) for lbl in labels):
            score = (2 if n["clickable"] else 0) + (1 if "ImageButton" in n["class"] or "Button" in n["class"] else 0)
            candidates.append((score, n))
    if not candidates:
        return None
    candidates.sort(key=lambda c: -c[0])
    best = candidates[0][1]
    b = best["bounds"]
    return {**best, "center": ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)}


def _shot(path: str | None, caption: str, box: list[int] | tuple | None = None) -> dict[str, Any] | None:
    """One piece of visual evidence. `box` = [left, top, right, bottom] in device pixels to highlight."""
    if not path:
        return None
    entry: dict[str, Any] = {"path": path, "caption": caption}
    if box:
        entry["box"] = [int(v) for v in box]
    return entry


def _point_box(x: int, y: int, r: int = 45) -> list[int]:
    return [x - r, y - r, x + r, y + r]


def _shots(*items: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [i for i in items if i]


def evaluate_runtime(events: dict[str, Any], rules: dict[str, Any],
                     vision: dict[str, dict[str, Any]] | None = None,
                     config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Turn runtime_events.json into findings. `vision` maps screenshot path -> vision verdict.

    Every finding carries details.screenshots = [{path, caption, box?}] showing where it happened.
    """
    vision = vision or {}
    th = rules["thresholds"]
    out: list[dict[str, Any]] = []
    ads = events.get("ad_events", [])
    by_index = {a.get("index"): a for a in ads}
    deadline = f"t{th['close_button_deadline_seconds']}"

    def first_shot(ad: dict[str, Any] | None) -> str | None:
        if not ad:
            return None
        checks = ad.get("checks", {})
        return (checks.get("t5") or checks.get(deadline) or {}).get("screenshot")

    launch = events.get("launch", {})
    if launch.get("ad_before_main_ui"):
        launch_ad = next((a for a in ads if a.get("phase") == "launch"), None)
        main_ui = (f"main UI at {launch['main_ui_at']}s" if launch.get("main_ui_at") is not None
                   else "main UI had not rendered yet")
        out.append(finding("BAE-001", "runtime",
                           f"Full-screen ad ({launch.get('first_ad_activity')}) at "
                           f"t={launch.get('first_ad_at')}s before main UI ({main_ui})",
                           screenshot=launch.get("first_ad_screenshot"),
                           screenshots=_shots(_shot(launch.get("first_ad_screenshot") or first_shot(launch_ad),
                                                    "Interstitial shown before the app's main screen"))))

    no_ui = launch.get("main_ui_at") is None and launch.get("first_ad_at") is None and "main_ui_at" in launch
    if launch.get("app_in_foreground") is False or (no_ui and "app_in_foreground" in launch):
        why = ("the app was no longer in the foreground after launch (crash or immediate exit)"
               if launch.get("app_in_foreground") is False else "no app screen appeared in the launch window")
        out.append(finding("RUN-001", "runtime", f"After a cold start, {why}",
                           screenshots=_shots(_shot(launch.get("end_screenshot"), "Screen at the end of the launch check"))))

    nav = events.get("navigation", {})
    ratio = nav.get("ratio")
    if ratio is not None and nav.get("actions"):
        detail = f"{nav.get('interstitials')} interstitials in {nav.get('actions')} actions (ratio {ratio:.2f})"
        evidence: list[dict[str, Any] | None] = []
        for entry in nav.get("log", []):
            if entry.get("ad") is None or entry.get("rewarded"):
                continue
            box = _point_box(entry["x"], entry["y"]) if "x" in entry and "y" in entry else None
            evidence.append(_shot(entry.get("screenshot"), f"Action {entry['action']}: crawler tapped here "
                                  f"({entry.get('target') or entry.get('type')})", box))
            evidence.append(_shot(first_shot(by_index.get(entry["ad"])),
                                  f"Interstitial #{entry['ad']} appeared after action {entry['action']}"))
        rule = ("BAE-003" if ratio >= th["interstitial_ratio_block"]
                else "BAE-002" if ratio >= th["interstitial_ratio_warn"] else None)
        if rule:
            out.append(finding(rule, "runtime", detail, ratio=ratio, screenshots=_shots(*evidence)))

    kids = str((config or {}).get("target_audience") or "").lower() in ("kids", "mixed")
    for ad in ads:
        label = f"{ad.get('activity')} during {ad.get('phase')}"
        early = ad.get("checks", {}).get("t5")
        if kids and early and early.get("still_ad") and not early.get("close_button"):
            # Families ad format rule: interrupting ads, rewarded ones included, closeable after 5 s.
            out.append(finding("FAM-004", "runtime", f"{label}: no close control 5 s after the ad appeared",
                               screenshot=early.get("screenshot"),
                               screenshots=_shots(_shot(early.get("screenshot"), "5 s after the ad appeared: no close control"))))
        check = ad.get("checks", {}).get(deadline)
        if check and check.get("still_ad") and not ad.get("rewarded"):
            if not check.get("close_button"):
                v = vision.get(check.get("screenshot") or "", {})
                if v.get("close_button_visible") is True:
                    out.append(finding("BAE-008", "runtime", f"{label}: vision model saw a close control "
                                       f"({v.get('description', '')}) that the UI tree did not expose",
                                       screenshot=check.get("screenshot"), vision=v,
                                       screenshots=_shots(_shot(check.get("screenshot"),
                                                                f"{deadline[1:]} s: close control only visible "
                                                                f"to the vision model ({v.get('location', '')})"))))
                else:
                    extra = " (vision model confirms none visible)" if v.get("close_button_visible") is False else ""
                    out.append(finding("BAE-004", "runtime", f"{label}: no close control at "
                                       f"{th['close_button_deadline_seconds']}s{extra}",
                                       screenshot=check.get("screenshot"), vision=v or None,
                                       screenshots=_shots(
                                           _shot((ad.get("checks", {}).get("t5") or {}).get("screenshot"),
                                                 "5 s after the ad appeared"),
                                           _shot(check.get("screenshot"),
                                                 f"{deadline[1:]} s after the ad appeared: no close control"))))
        if ad.get("tap_result") in ("play_store", "still_open"):
            close = (check or {}).get("close_button") or {}
            tapped = _shot((check or {}).get("screenshot"), "Close control the crawler tapped", close.get("bounds"))
            if ad.get("tap_result") == "play_store":
                out.append(finding("BAE-005", "runtime", f"{label}: tapping close opened Google Play",
                                   screenshot=ad.get("after_tap_screenshot"),
                                   screenshots=_shots(tapped, _shot(ad.get("after_tap_screenshot"),
                                                                    "Result: Google Play opened"))))
            elif not ad.get("rewarded"):
                out.append(finding("BAE-007", "runtime", f"{label}: ad still showing after tapping close",
                                   screenshot=ad.get("after_tap_screenshot"),
                                   screenshots=_shots(tapped, _shot(ad.get("after_tap_screenshot"),
                                                                    "Result: ad still on screen"))))

    ex = events.get("exit", {})
    if ex.get("back_hijack"):
        back_ad = by_index.get(ex.get("back_ad_index")) or next((a for a in ads if a.get("phase") == "exit_back"), None)
        out.append(finding("BAE-006", "runtime", f"Interstitial appeared after BACK ({ex.get('back_ad_activity')})",
                           screenshots=_shots(_shot(first_shot(back_ad), "Ad shown when the user pressed BACK to leave"))))
    if ex.get("home_hijack"):
        out.append(finding("BAE-006", "runtime", f"Ad/app returned to foreground after HOME ({ex.get('home_ad_activity')})",
                           screenshots=_shots(_shot(ex.get("home_screenshot"), "Screen after the user pressed HOME"))))
    return out


# --------------------------------------------------------------------------------------
# Device wrapper (adb + uiautomator2)
# --------------------------------------------------------------------------------------
class Device:
    def __init__(self, serial: str | None = None) -> None:
        self.adb_path = shutil.which("adb")
        if not self.adb_path:
            raise RuntimeError("adb not found on PATH. Install Android SDK platform-tools.")
        self.serial = serial or self._first_device()
        try:
            import uiautomator2 as u2  # type: ignore
        except ImportError as exc:
            raise RuntimeError("uiautomator2 is not installed: pip install uiautomator2") from exc
        self.d = u2.connect(self.serial)

    def _first_device(self) -> str:
        out = subprocess.run([self.adb_path, "devices"], capture_output=True, text=True, timeout=30).stdout
        devices = [ln.split()[0] for ln in out.splitlines()[1:] if ln.strip().endswith("device")]
        if not devices:
            raise RuntimeError("No running emulator/device found (adb devices is empty).")
        return devices[0]

    def adb(self, *args: str, timeout: int = 120) -> str:
        proc = subprocess.run([self.adb_path, "-s", self.serial, *args], capture_output=True, text=True,
                              timeout=timeout)
        if proc.returncode != 0:
            raise RuntimeError(f"adb {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
        return proc.stdout

    def install(self, apk: str, grant: bool = True) -> None:
        self.adb("install", "-r", *(["-g"] if grant else []), str(apk), timeout=600)

    def launch(self, package: str) -> None:
        self.adb("shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")

    def stop(self, package: str) -> None:
        self.adb("shell", "am", "force-stop", package)

    def foreground(self) -> tuple[str, str]:
        try:
            cur = self.d.app_current()
            pkg, act = cur.get("package", ""), cur.get("activity", "")
            if act.startswith("."):
                act = pkg + act
            return pkg, act
        except Exception:
            out = self.adb("shell", "dumpsys", "activity", "activities")
            m = re.search(r"(?:topResumedActivity|mResumedActivity)[=:].*?\s([\w.]+)/([\w.$]+)", out)
            if not m:
                return "", ""
            pkg, act = m.group(1), m.group(2)
            return pkg, pkg + act if act.startswith(".") else act

    def hierarchy(self) -> str:
        return self.d.dump_hierarchy()

    def screenshot(self, path: str) -> None:
        self.d.screenshot(path)

    def window_size(self) -> tuple[int, int]:
        w, h = self.d.window_size()
        return int(w), int(h)

    def tap(self, x: int, y: int) -> None:
        self.d.click(x, y)

    def press(self, key: str) -> None:
        self.d.press(key)

    def android_id(self) -> str:
        return self.adb("shell", "settings", "get", "secure", "android_id").strip()

    def set_proxy(self, host_port: str) -> None:
        self.adb("shell", "settings", "put", "global", "http_proxy", host_port)

    def clear_proxy(self) -> None:
        self.adb("shell", "settings", "put", "global", "http_proxy", ":0")


# --------------------------------------------------------------------------------------
# Crawler
# --------------------------------------------------------------------------------------
class RuntimeCrawler:
    def __init__(self, device: Any, app_package: str, rules: dict[str, Any], out_dir: str | Path,
                 sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.monotonic,
                 log: Callable[[str], None] = print, game_mode: bool = False,
                 vision_locator: Callable[[str], tuple[float, float, str] | None] | None = None) -> None:
        """`vision_locator(screenshot_path)` returns normalised (x, y, label) of the primary button, or None."""
        self.dev = device
        self.game_mode = game_mode
        self.vision_locator = vision_locator
        self._hotspot_i = 0
        self.pkg = app_package
        self.rules = rules
        self.out = Path(out_dir)
        self.shots = self.out / "screenshots"
        self.shots.mkdir(parents=True, exist_ok=True)
        self.sleep, self.now, self.log = sleep, now, log
        self.th = rules["thresholds"]
        self.screen = (0, 0)
        self.ad_events: list[dict[str, Any]] = []
        self.screens: list[dict[str, Any]] = []  # screenshot timeline (wall clock) for matching network flows
        self._shot_n = 0

    # -- state helpers -------------------------------------------------------------------
    def state(self) -> tuple[dict[str, Any], str]:
        pkg, act = self.dev.foreground()
        try:
            xml = self.dev.hierarchy()
        except Exception:
            xml = ""
        return classify_screen(pkg, act, xml, self.screen, self.pkg, self.rules), xml

    def snapshot(self, label: str) -> tuple[dict[str, Any], str, str]:
        self._shot_n += 1
        path = str(self.shots / f"{self._shot_n:03d}_{label}.png")
        try:
            self.dev.screenshot(path)
        except Exception as exc:
            self.log(f"screenshot failed: {exc}")
            path = ""
        st, xml = self.state()
        if xml:
            Path(path or str(self.shots / f"{self._shot_n:03d}_{label}.png")).with_suffix(".xml").write_text(
                xml, encoding="utf-8")
        if path:
            self.screens.append({"path": path, "label": label, "ts": round(time.time(), 3),
                                 "activity": st.get("activity"), "is_ad": st.get("is_ad")})
        return st, xml, path

    def wait_until(self, deadline: float) -> None:
        remaining = deadline - self.now()
        if remaining > 0:
            self.sleep(remaining)

    def ensure_app(self) -> None:
        st, _ = self.state()
        if st["package"] != self.pkg or st["is_ad"]:
            if st["is_ad"]:
                self.dev.press("back")
                self.sleep(1.5)
                st, _ = self.state()
            if st["package"] != self.pkg:
                self.dev.launch(self.pkg)
                self.sleep(4)

    # -- phase 3: ad handling --------------------------------------------------------------
    def handle_ad(self, phase: str, first: dict[str, Any], detected_at: float) -> dict[str, Any]:
        n = len(self.ad_events) + 1
        ev: dict[str, Any] = {"index": n, "phase": phase, "activity": first["activity"],
                              "detection": first["reason"], "rewarded": first["rewarded"], "checks": {},
                              "tap_result": None}
        self.log(f"  ad #{n} detected in {phase}: {first['activity']} ({first['reason']})")
        close = None
        for mark in (5, self.th["close_button_deadline_seconds"]):
            self.wait_until(detected_at + mark)
            st, xml, shot = self.snapshot(f"ad{n}_t{mark}")
            if not st["is_ad"]:
                ev["auto_dismissed_by"] = mark
                ev["checks"][f"t{mark}"] = {"screenshot": shot, "still_ad": False, "close_button": None}
                break
            ev["rewarded"] = ev["rewarded"] or st["rewarded"]
            close = find_close_button(xml, self.rules)
            ev["checks"][f"t{mark}"] = {
                "screenshot": shot, "still_ad": True,
                "close_button": {k: close[k] for k in ("text", "desc", "resource_id", "bounds", "center")}
                if close else None,
            }
        else:
            if close:
                self.dev.tap(*close["center"])
                self.sleep(2.5)
                after, _, shot = self.snapshot(f"ad{n}_after_close")
                ev["after_tap_screenshot"] = shot
                if after["is_play_store"]:
                    ev["tap_result"] = "play_store"
                    self.dev.press("back")
                    self.sleep(1.5)
                elif after["is_ad"]:
                    ev["tap_result"] = "still_open"
                else:
                    ev["tap_result"] = "closed"
            else:
                ev["tap_result"] = "no_button"
            if ev["tap_result"] in ("still_open", "no_button"):
                self.dev.press("back")
                self.sleep(1.5)
        self.ad_events.append(ev)
        self.ensure_app()
        return ev

    # -- phase 1 ---------------------------------------------------------------------------
    def phase_launch(self) -> dict[str, Any]:
        self.log("Phase 1: cold launch trap check")
        self.dev.stop(self.pkg)
        self.sleep(1)
        self.dev.launch(self.pkg)
        t0 = self.now()
        res: dict[str, Any] = {"main_ui_at": None, "ad_before_main_ui": False, "first_ad_at": None,
                               "first_ad_activity": None, "first_ad_screenshot": None}
        while self.now() - t0 < self.th["launch_watch_seconds"]:
            st, _ = self.state()
            elapsed = round(self.now() - t0, 2)
            if st["is_ad"]:
                res["first_ad_at"], res["first_ad_activity"] = elapsed, st["activity"]
                res["ad_before_main_ui"] = res["main_ui_at"] is None and not st["rewarded"]
                ev = self.handle_ad("launch", st, self.now())
                res["first_ad_screenshot"] = ev["checks"].get("t5", {}).get("screenshot")
                break
            if st["is_app_ui"] and res["main_ui_at"] is None:
                res["main_ui_at"] = elapsed
            self.sleep(0.5)
        st, _xml, shot = self.snapshot("launch_end")
        res["end_screenshot"] = shot
        res["app_in_foreground"] = st["package"] == self.pkg or st["is_ad"]
        return res

    # -- phase 2 ---------------------------------------------------------------------------
    def _pick_target(self, xml: str, visited: set[str]) -> dict[str, Any] | None:
        best = None
        for n in parse_hierarchy(xml):
            if not n["clickable"] or n["package"] != self.pkg or _area(n["bounds"]) == 0 or not n["visible"]:
                continue
            label = f"{n['text']} {n['desc']} {n['resource_id']}"
            if UNSAFE_TAP_RE.search(label):
                continue
            key = f"{n['resource_id']}|{n['text']}|{n['desc']}|{n['bounds']}"
            if key in visited:
                continue
            best = (key, n)
            break
        if not best:
            return None
        visited.add(best[0])
        return best[1]

    def _navigate_once(self, n: int, xml: str, visited: set[str], shot: str = "") -> dict[str, Any]:
        """One user action: UI-tree tap, else vision-guided tap, else game hotspot, else BACK."""
        clickable = count_clickable(xml, self.pkg)
        if clickable >= 2 or not (self.game_mode or self.vision_locator):
            target = self._pick_target(xml, visited)
            if target:
                b = target["bounds"]
                x, y = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
                self.dev.tap(x, y)
                return {"action": n, "type": "tap", "target": target["text"] or target["desc"]
                        or target["resource_id"] or target["class"], "x": x, "y": y}
        if clickable < 2 and self.vision_locator:
            if not shot:
                _, _, shot = self.snapshot(f"nav{n}_vision")
            located = None
            if shot:
                try:
                    located = self.vision_locator(shot)
                except Exception as exc:
                    self.log(f"  vision locator failed: {exc}")
            if located:
                x, y = int(round(located[0] * self.screen[0])), int(round(located[1] * self.screen[1]))
                self.dev.tap(x, y)
                return {"action": n, "type": "vision_tap", "target": located[2] if len(located) > 2 else "",
                        "x": x, "y": y, "clickable_nodes": clickable}
        if self.game_mode:
            name, x, y = hotspot_pixels(self._hotspot_i, self.screen)
            self._hotspot_i += 1
            self.dev.tap(x, y)
            self.sleep(0.8)  # short pause so transitions/ad waterfalls can start
            return {"action": n, "type": "grid_tap", "target": name, "x": x, "y": y, "clickable_nodes": clickable}
        self.dev.press("back")
        return {"action": n, "type": "back"}

    def phase_navigation(self) -> dict[str, Any]:
        actions = self.th["navigation_actions"]
        mode = "game-aware" if self.game_mode else "UI-tree"
        self.log(f"Phase 2: {actions} navigation actions ({mode})")
        self.ensure_app()
        visited: set[str] = set()
        log: list[dict[str, Any]] = []
        interstitials = 0
        for i in range(actions):
            _st, xml, shot = self.snapshot(f"nav{i + 1}")
            entry = self._navigate_once(i + 1, xml, visited, shot)
            entry["screenshot"] = shot
            ad_seen = None
            t_act = self.now()
            while self.now() - t_act < 4.0:
                self.sleep(1.0)
                st2, _ = self.state()
                if st2["is_ad"]:
                    ad_seen = self.handle_ad("navigation", st2, self.now())
                    break
                if st2["package"] != self.pkg:
                    break
            if ad_seen:
                entry["ad"] = ad_seen["index"]
                entry["rewarded"] = ad_seen["rewarded"]
                if not ad_seen["rewarded"]:
                    interstitials += 1
            log.append(entry)
            self.ensure_app()
        return {"actions": actions, "interstitials": interstitials,
                "ratio": round(interstitials / actions, 3) if actions else 0.0, "log": log}

    # -- phase 4 ---------------------------------------------------------------------------
    def phase_exit(self) -> dict[str, Any]:
        self.log("Phase 4: exit hijack check")
        self.ensure_app()
        res: dict[str, Any] = {"back_hijack": False, "home_hijack": False, "exited_via_back": False,
                               "back_ad_activity": None, "home_ad_activity": None}
        extra: dict[str, Any] = {}
        for _ in range(4):
            self.dev.press("back")
            self.sleep(2.0)
            st, _ = self.state()
            if st["is_ad"]:
                res["back_hijack"], res["back_ad_activity"] = True, st["activity"]
                extra["back_ad_index"] = self.handle_ad("exit_back", st, self.now())["index"]
                break
            if st["package"] != self.pkg:
                res["exited_via_back"] = True
                break
        self.dev.launch(self.pkg)
        self.sleep(5)
        st, _ = self.state()
        if st["is_ad"]:
            self.handle_ad("exit_relaunch", st, self.now())
        self.dev.press("home")
        t_home = self.now()
        left_app = False
        while self.now() - t_home < 5.0:
            self.sleep(1.0)
            st, _ = self.state()
            if st["package"] != self.pkg and not st["is_ad"]:
                left_app = True
                continue
            # An ad at any point, or the app pulling itself back after reaching the launcher.
            if st["is_ad"] or left_app:
                res["home_hijack"], res["home_ad_activity"] = True, st["activity"]
                extra["home_screenshot"] = self.snapshot("home_hijack")[2]
                break
        return {**res, **extra}

    def run(self) -> dict[str, Any]:
        self.screen = self.dev.window_size()
        started = time.time()
        launch = self.phase_launch()
        nav = self.phase_navigation()
        ex = self.phase_exit()
        try:
            self.dev.stop(self.pkg)
        except Exception:
            pass
        events = {"package": self.pkg, "screen_size": list(self.screen), "started_at": started,
                  "game_mode": self.game_mode, "vision_guided": self.vision_locator is not None,
                  "duration_s": round(time.time() - started, 1), "launch": launch, "navigation": nav,
                  "exit": ex, "ad_events": self.ad_events, "screens": self.screens}
        write_json(self.out / "runtime_events.json", events)
        return events


def run_dynamic_crawl(apk_path: str | Path | None, app_package: str, rules: dict[str, Any], out_dir: str | Path,
                      serial: str | None = None, proxy: str | None = None, grant: bool = True,
                      known_ids_path: str | Path | None = None, game_mode: bool = False,
                      vision_locator: Callable[[str], tuple[float, float, str] | None] | None = None
                      ) -> dict[str, Any]:
    """Install, route through the proxy, crawl, and restore proxy settings."""
    dev = Device(serial)
    if known_ids_path:
        try:
            write_json(known_ids_path, {"android_id": dev.android_id()})
        except Exception:
            pass
    if apk_path:
        print(f"Installing {apk_path} on {dev.serial} ...")
        dev.install(str(apk_path), grant=grant)
    if proxy:
        dev.set_proxy(proxy)
    try:
        return RuntimeCrawler(dev, app_package, rules, out_dir, game_mode=game_mode,
                              vision_locator=vision_locator).run()
    finally:
        if proxy:
            try:
                dev.clear_proxy()
            except Exception:
                pass
