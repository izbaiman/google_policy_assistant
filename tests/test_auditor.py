"""Pytest suite: runs fully offline, no emulator, no mitmproxy, no Ollama required."""
from __future__ import annotations

import json
import struct
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import main as cli  # noqa: E402
from auditor.policy_engine import (  # noqa: E402
    OllamaClient, compile_report, render_markdown, verdict_for, write_reports,
)
from scanner.common import load_config, load_data_safety, load_rules  # noqa: E402
from scanner.proxy_addon import analyze_capture, analyze_request, detect_data_types, extract_params  # noqa: E402
from scanner.runtime_crawler import (  # noqa: E402
    RuntimeCrawler, classify_screen, evaluate_runtime, find_close_button,
)
from scanner.static_audit import (  # noqa: E402
    analyze_static, build_facts, dex_strings, extract_facts, parse_axml, summarize_manifest,
)

ANDROID_NS = "http://schemas.android.com/apk/res/android"
RES_IDS = {"name": 0x01010003, "minSdkVersion": 0x0101020C, "targetSdkVersion": 0x01010270,
           "debuggable": 0x0101000F, "foregroundServiceType": 0x01010599, "permission": 0x01010006}


# ======================================================================================
# Fixture builders
# ======================================================================================
def build_axml(root, utf8: bool = True, blank_attr_names: bool = False) -> bytes:
    """Minimal Android binary-XML encoder. root = (tag, [(name, value)], [children])."""
    attr_names: list[str] = []
    others: list[str] = [ANDROID_NS]

    def collect(node):
        tag, attrs, children = node
        others.append(tag)
        for name, value in attrs:
            if name in RES_IDS and name not in attr_names:
                attr_names.append(name)
            elif name not in RES_IDS:
                others.append(name)
            if isinstance(value, str):
                others.append(value)
        for c in children:
            collect(c)

    collect(root)
    pool = [("" if blank_attr_names else n) for n in attr_names]
    for s in others:
        if s not in pool:
            pool.append(s)

    def idx(s, is_attr=False):
        if is_attr and s in attr_names:
            return attr_names.index(s)
        return pool.index(s, len(attr_names)) if s in pool[len(attr_names):] else pool.index(s)

    data = b""
    offsets = []
    for s in pool:
        offsets.append(len(data))
        if utf8:
            b = s.encode("utf-8")
            data += bytes([len(s), len(b)]) + b + b"\x00"
        else:
            data += struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\x00\x00"
    data += b"\x00" * (-len(data) % 4)
    header_size = 28
    strings_start = header_size + 4 * len(pool)
    sp = struct.pack("<HHIIIIII", 0x0001, header_size, strings_start + len(data), len(pool), 0,
                     0x100 if utf8 else 0, strings_start, 0)
    sp += struct.pack(f"<{len(pool)}I", *offsets) + data
    rm = struct.pack("<HHI", 0x0180, 8, 8 + 4 * len(attr_names)) + struct.pack(
        f"<{len(attr_names)}I", *[RES_IDS[n] for n in attr_names])

    body = b""

    def emit(node):
        nonlocal body
        tag, attrs, children = node
        abytes = b""
        for name, value in attrs:
            ns = idx(ANDROID_NS) if name in RES_IDS or name == "name" else 0xFFFFFFFF
            if name == "package" or name not in RES_IDS:
                ns = 0xFFFFFFFF
            n_idx = idx(name, is_attr=True)
            if isinstance(value, bool):
                raw, typ, dat = 0xFFFFFFFF, 0x12, 0xFFFFFFFF if value else 0
            elif isinstance(value, int):
                raw, typ, dat = 0xFFFFFFFF, 0x10, value
            else:
                raw, typ, dat = idx(value), 0x03, idx(value)
            abytes += struct.pack("<IIIHBBI", ns, n_idx, raw, 8, 0, typ, dat)
        ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, idx(tag), 20, 20, len(attrs), 0, 0, 0)
        body += struct.pack("<HHIII", 0x0102, 16, 16 + len(ext) + len(abytes), 1, 0xFFFFFFFF) + ext + abytes
        for c in children:
            emit(c)
        body += struct.pack("<HHIIIII", 0x0103, 16, 24, 1, 0xFFFFFFFF, 0xFFFFFFFF, idx(tag))

    emit(root)
    content = sp + rm + body
    return struct.pack("<HHI", 0x0003, 8, 8 + len(content)) + content


def build_dex(strings: list[str]) -> bytes:
    strings = sorted(set(strings))
    ids_off = 0x70
    data_off = ids_off + 4 * len(strings)
    data, offsets = b"", []
    for s in strings:
        offsets.append(data_off + len(data))
        enc = s.encode("utf-8")
        data += bytes([len(s)]) + enc + b"\x00"  # all test strings < 128 chars
    header = bytearray(0x70)
    header[0:8] = b"dex\n035\x00"
    struct.pack_into("<II", header, 0x38, len(strings), ids_off)
    return bytes(header) + struct.pack(f"<{len(strings)}I", *offsets) + data


def kids_manifest_tree(target_sdk=33):
    return ("manifest", [("package", "com.example.kidsgame"), ("versionName", "1.0")], [
        ("uses-sdk", [("minSdkVersion", 24), ("targetSdkVersion", target_sdk)], []),
        ("uses-permission", [("name", "android.permission.INTERNET")], []),
        ("uses-permission", [("name", "android.permission.ACCESS_FINE_LOCATION")], []),
        ("uses-permission", [("name", "android.permission.ACCESS_BACKGROUND_LOCATION")], []),
        ("uses-permission", [("name", "com.google.android.gms.permission.AD_ID")], []),
        ("uses-permission", [("name", "android.permission.FOREGROUND_SERVICE_DATA_SYNC")], []),
        ("uses-permission", [("name", "android.permission.READ_PHONE_STATE")], []),
        ("application", [("debuggable", False)], [
            ("activity", [("name", "com.unity3d.player.UnityPlayerActivity")], []),
            ("activity", [("name", "com.google.android.gms.ads.AdActivity")], []),
            ("service", [("name", ".SyncService"), ("foregroundServiceType", 1)], []),
        ]),
    ])


KIDS_DEX_STRINGS = [
    "Lcom/google/android/gms/ads/MobileAds;",
    "Lcom/facebook/ads/InterstitialAd;",
    "Lcom/unity3d/player/UnityPlayer;",
    "Ldalvik/system/DexClassLoader;",
    "Landroid/telephony/TelephonyManager;",
    "getDeviceId",
    "getAdvertisingIdInfo",
    "onCreate",
]


DEVICE_ID_API = "Landroid/telephony/TelephonyManager;->getDeviceId"


@pytest.fixture
def rules():
    return load_rules()


@pytest.fixture
def kids_config():
    return load_config(ROOT / "examples" / "sample_app_config.json")


@pytest.fixture
def data_safety(kids_config):
    return load_data_safety(kids_config)


@pytest.fixture
def kids_apk(tmp_path):
    apk = tmp_path / "kidsgame.apk"
    with zipfile.ZipFile(apk, "w") as zf:
        zf.writestr("AndroidManifest.xml", build_axml(kids_manifest_tree()))
        zf.writestr("classes.dex", build_dex(KIDS_DEX_STRINGS))
        zf.writestr("classes2.dex", build_dex(["Lcom/appsflyer/AppsFlyerLib;"]))
        zf.writestr("lib/arm64-v8a/libil2cpp.so", b"\x7fELF")
        zf.writestr("lib/arm64-v8a/libunity.so", b"\x7fELF")
        zf.writestr("assets/bin/Data/Managed/Metadata/global-metadata.dat", b"\x00MaxSdkCallbacks\x00")
    return apk


# ======================================================================================
# Static scanner
# ======================================================================================
@pytest.mark.parametrize("utf8", [True, False])
def test_axml_parser_reads_merged_manifest(utf8):
    summary = summarize_manifest(parse_axml(build_axml(kids_manifest_tree(), utf8=utf8)))
    assert summary["package"] == "com.example.kidsgame"
    assert summary["min_sdk"] == 24 and summary["target_sdk"] == 33
    assert "com.google.android.gms.permission.AD_ID" in summary["permissions"]
    assert summary["debuggable"] is False
    assert summary["services"] == [{"name": "com.example.kidsgame.SyncService",
                                    "foreground_service_types": ["dataSync"]}]


def test_axml_parser_uses_resource_ids_when_names_are_stripped():
    summary = summarize_manifest(parse_axml(build_axml(kids_manifest_tree(36), blank_attr_names=True)))
    assert summary["target_sdk"] == 36
    assert "android.permission.ACCESS_FINE_LOCATION" in summary["permissions"]


def test_dex_string_table_reader():
    assert set(dex_strings(build_dex(KIDS_DEX_STRINGS))) == set(KIDS_DEX_STRINGS)
    assert dex_strings(b"not a dex") == []


def test_extract_facts_detects_sdks_engines_and_apis(kids_apk, rules):
    facts = extract_facts(kids_apk, rules)
    names = {s["name"] for s in facts["sdks"]}
    assert {"Google Mobile Ads (AdMob)", "Meta Audience Network", "AppsFlyer", "AppLovin MAX"} <= names
    applovin = next(s for s in facts["sdks"] if s["name"] == "AppLovin MAX")
    assert applovin["evidence"].startswith("il2cpp-metadata")
    assert "Unity (IL2CPP)" in facts["engines"]
    assert {DEVICE_ID_API, "Ldalvik/system/DexClassLoader;", "getAdvertisingIdInfo"} <= set(facts["sensitive_apis"])


def test_static_kids_app_findings(kids_apk, rules, kids_config, data_safety):
    facts = extract_facts(kids_apk, rules)
    ids = [f["rule_id"] for f in analyze_static(facts, kids_config, rules, data_safety)]
    for expected in ("TECH-001", "PERM-001", "PERM-006", "SDK-001", "SDK-002", "API-001", "API-002", "DS-002"):
        assert expected in ids, expected
    sdk001 = [f for f in analyze_static(facts, kids_config, rules, data_safety) if f["rule_id"] == "SDK-001"]
    # AdMob is on Google's Families self-certified list; AppLovin and Meta are not (checked 2026-12-11).
    assert sorted(f["details"]["sdk"] for f in sdk001) == ["AppLovin MAX", "Meta Audience Network"]


def test_static_clean_general_app_has_no_findings(rules):
    manifest = {"package": "com.example.clean", "min_sdk": 24, "target_sdk": 36,
                "permissions": ["android.permission.INTERNET"], "debuggable": False,
                "uses_cleartext_traffic": False, "activities": ["com.example.clean.Main"], "services": [],
                "receivers": [], "providers": [], "meta_data": {}}
    facts = build_facts(manifest, ["Lcom/example/clean/Main;"], [], rules)
    cfg = load_config(None)
    assert analyze_static(facts, cfg, rules, {"data_types": {}}) == []


def test_api004_aaid_without_permission(rules):
    manifest = {"package": "p", "min_sdk": 24, "target_sdk": 36, "permissions": [], "debuggable": False,
                "uses_cleartext_traffic": None, "activities": [], "services": [], "receivers": [],
                "providers": [], "meta_data": {}}
    facts = build_facts(manifest, ["getAdvertisingIdInfo"], [], rules)
    assert [f["rule_id"] for f in analyze_static(facts, load_config(None), rules)] == ["API-004"]


# ======================================================================================
# Network / proxy addon
# ======================================================================================
AAID = "38400000-8cf0-11bd-b23e-10b96e40000d"


def test_detects_identifiers_location_email_phone():
    params, text = extract_params(
        f"https://api.tracker.io/v1/e?gaid={AAID}&lat=37.42199&lon=-122.08405",
        json.dumps({"user": {"email": "kid@example.com", "phone_number": "+1 650 555 0100"}}),
        "application/json")
    types = {h["type"] for h in detect_data_types(params, text)}
    assert types == {"device_or_other_ids", "precise_location", "email_address", "phone_number"}


def test_zero_aaid_and_coarse_location():
    params, text = extract_params(f"https://x.io/?adid=00000000-0000-0000-0000-000000000000&lat=37.4&lng=-122.1",
                                  None)
    hits = detect_data_types(params, text)
    assert [h["type"] for h in hits] == ["approximate_location"]


def test_known_android_id_found_in_opaque_body():
    hits = detect_data_types([], "payload|9774d56d682e549c|end", {"android_id": "9774d56d682e549c"})
    assert hits and hits[0]["signal"] == "known_android_id"


def test_ad_request_param_inspection(rules):
    rec = analyze_request(f"https://googleads.g.doubleclick.net/mads/gma?rdid={AAID}&max_ad_content_rating=MA",
                          "GET", {}, None, rules)
    assert rec["ad_network"] == "Google Ads"
    assert rec["ad_params"] == {"child_directed_flag": None, "child_directed": False, "max_ad_content_rating": "MA"}


def test_capture_kids_violations(rules, kids_config, data_safety):
    flows = [
        analyze_request(f"https://googleads.g.doubleclick.net/mads/gma?rdid={AAID}&max_ad_content_rating=MA",
                        "GET", {}, None, rules),
        analyze_request("https://events.unityads.unity3d.com/v1/events", "POST",
                        {"Content-Type": "application/json"},
                        json.dumps({"device": {"lat": 51.507351, "lon": -0.127758}, "coppa": False}), rules),
        analyze_request("http://api.example.com/score", "POST",
                        {"Content-Type": "application/x-www-form-urlencoded"}, "email=parent%40mail.com", rules),
    ]
    findings = analyze_capture({"flows": flows}, kids_config, rules, data_safety)
    ids = sorted({f["rule_id"] for f in findings})
    assert ids == ["ADS-001", "ADS-002", "DS-001", "DS-005", "FAM-001", "FAM-002"]
    ds001 = {f["details"]["data_type"] for f in findings if f["rule_id"] == "DS-001"}
    assert ds001 == {"precise_location", "email_address"}


def test_capture_compliant_kids_traffic(rules, kids_config, data_safety):
    flows = [analyze_request("https://googleads.g.doubleclick.net/mads/gma?tfcd=1&max_ad_content_rating=G",
                             "GET", {}, None, rules)]
    assert analyze_capture(flows, kids_config, rules, data_safety) == []


def test_undeclared_sharing_and_no_declaration(rules):
    cfg = load_config(None)
    flows = [analyze_request(f"https://t.appsflyer.com/api?advertiserId={AAID}", "GET", {}, None, rules)]
    ds = {"data_types": {"device_or_other_ids": {"collected": True, "shared": False}}}
    assert [f["rule_id"] for f in analyze_capture(flows, cfg, rules, ds)] == ["DS-004"]
    assert analyze_capture(flows, cfg, rules, None) == []  # no declaration -> no Data Safety verdicts


# ======================================================================================
# Runtime crawler logic
# ======================================================================================
def hierarchy(*nodes: str) -> str:
    return "<hierarchy rotation=\"0\">" + "".join(nodes) + "</hierarchy>"


def node(cls="android.widget.FrameLayout", pkg="com.example.kidsgame", text="", desc="", rid="",
         clickable=False, bounds="[0,0][1080,1920]"):
    return (f'<node class="{cls}" package="{pkg}" text="{text}" content-desc="{desc}" resource-id="{rid}" '
            f'clickable="{str(clickable).lower()}" bounds="{bounds}" />')


def test_classify_screen(rules):
    ad = classify_screen("com.example.kidsgame", "com.google.android.gms.ads.AdActivity", hierarchy(node()),
                         (1080, 1920), "com.example.kidsgame", rules)
    assert ad["is_ad"] and ad["reason"] == "ad_activity" and not ad["rewarded"]

    overlay = classify_screen("com.example.kidsgame", "com.example.kidsgame.Main",
                              hierarchy(node(cls="android.webkit.WebView"), node(text="Sponsored")),
                              (1080, 1920), "com.example.kidsgame", rules)
    assert overlay["is_ad"] and overlay["reason"] == "fullscreen_webview_overlay"

    rewarded = classify_screen("com.example.kidsgame", "com.unity3d.services.ads.adunit.AdUnitActivity",
                               hierarchy(node(text="Reward in 10s")), (1080, 1920), "com.example.kidsgame", rules)
    assert rewarded["rewarded"]

    ui = classify_screen("com.example.kidsgame", "com.example.kidsgame.Main",
                         hierarchy(node(), node(text="Play", clickable=True), node(text="Settings")),
                         (1080, 1920), "com.example.kidsgame", rules)
    assert ui["is_app_ui"] and not ui["is_ad"]

    store = classify_screen("com.android.vending", "com.google.android.finsky.activities.MainActivity",
                            hierarchy(node(pkg="com.android.vending")), (1080, 1920), "com.example.kidsgame", rules)
    assert store["is_play_store"]


def test_find_close_button(rules):
    xml = hierarchy(node(text="Install now", clickable=True, bounds="[100,1700][980,1850]"),
                    node(cls="android.widget.ImageButton", desc="Close Ad", clickable=True,
                         bounds="[990,40][1060,110]"))
    btn = find_close_button(xml, rules)
    assert btn["center"] == (1025, 75)
    assert find_close_button(hierarchy(node(text="×", bounds="[0,0][50,50]")), rules)["text"] == "×"
    assert find_close_button(hierarchy(node(text="Install now", clickable=True)), rules) is None
    assert find_close_button(hierarchy(node(rid="com.x:id/skip_button", bounds="[1,1][9,9]")), rules)


RUNTIME_EVENTS = {
    "package": "com.example.kidsgame",
    "launch": {"main_ui_at": None, "ad_before_main_ui": True, "first_ad_at": 1.5,
               "first_ad_activity": "com.google.android.gms.ads.AdActivity", "first_ad_screenshot": "s1.png"},
    "navigation": {"actions": 6, "interstitials": 4, "ratio": 0.667},
    "exit": {"back_hijack": True, "home_hijack": False, "back_ad_activity": "com.applovin.adview.AppLovinFullscreenActivity"},
    "ad_events": [
        {"index": 1, "phase": "launch", "activity": "com.google.android.gms.ads.AdActivity", "rewarded": False,
         "checks": {"t5": {"still_ad": True, "close_button": None, "screenshot": "a1_t5.png"},
                    "t15": {"still_ad": True, "close_button": None, "screenshot": "a1_t15.png"}},
         "tap_result": "no_button"},
        {"index": 2, "phase": "navigation", "activity": "com.applovin.adview.AppLovinFullscreenActivity",
         "rewarded": False,
         "checks": {"t15": {"still_ad": True, "close_button": {"center": [1000, 60]}, "screenshot": "a2_t15.png"}},
         "tap_result": "play_store", "after_tap_screenshot": "a2_after.png"},
        {"index": 3, "phase": "navigation", "activity": "com.unity3d.services.ads.adunit.AdUnitActivity",
         "rewarded": True, "checks": {"t15": {"still_ad": True, "close_button": None, "screenshot": "a3.png"}},
         "tap_result": "no_button"},
    ],
}


def test_evaluate_runtime(rules):
    ids = [f["rule_id"] for f in evaluate_runtime(RUNTIME_EVENTS, rules)]
    assert sorted(ids) == ["BAE-001", "BAE-003", "BAE-004", "BAE-005", "BAE-006"]  # rewarded ad #3 exempt


def test_vision_can_soften_missing_close_button(rules):
    vision = {"a1_t15.png": {"close_button_visible": True, "description": "X drawn in top-right"}}
    ids = [f["rule_id"] for f in evaluate_runtime(RUNTIME_EVENTS, rules, vision)]
    assert "BAE-008" in ids and "BAE-004" not in ids


def test_interstitial_ratio_warn_threshold(rules):
    ev = {"navigation": {"actions": 6, "interstitials": 2, "ratio": 0.334}}
    assert [f["rule_id"] for f in evaluate_runtime(ev, rules)] == []
    ev["navigation"]["ratio"] = 0.34
    assert [f["rule_id"] for f in evaluate_runtime(ev, rules)] == ["BAE-002"]


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += max(s, 0)


class FakeDevice:
    """Scripted emulator: launch interstitial, an ad after every 2nd tap, close button appears at 5 s."""
    PKG = "com.example.kidsgame"

    def __init__(self, clock):
        self.c = clock
        self.in_app = False
        self.ad = False
        self.ad_started = 0.0
        self.taps = 0
        self.launches = 0

    def _show_ad(self):
        self.ad, self.ad_started = True, self.c.t

    def launch(self, pkg):
        self.in_app = True
        self.launches += 1
        if self.launches == 1:
            self._show_ad()

    def stop(self, pkg):
        self.in_app = self.ad = False

    def foreground(self):
        if self.ad:
            return self.PKG, "com.google.android.gms.ads.AdActivity"
        if self.in_app:
            return self.PKG, self.PKG + ".MainActivity"
        return "com.android.launcher3", "com.android.launcher3.Launcher"

    def hierarchy(self):
        if self.ad:
            nodes = [node(cls="android.webkit.WebView")]
            if self.c.t - self.ad_started >= 5:
                nodes.append(node(cls="android.widget.ImageButton", desc="Close", clickable=True,
                                  bounds="[1000,20][1060,80]"))
            return hierarchy(*nodes)
        if self.in_app:
            return hierarchy(node(), *[node(cls="android.widget.Button", text=f"Level {i}", clickable=True,
                                            bounds=f"[100,{200 * i}][980,{200 * i + 150}]") for i in range(1, 9)])
        return hierarchy(node(pkg="com.android.launcher3"))

    def screenshot(self, path):
        Path(path).write_bytes(b"\x89PNG")

    def window_size(self):
        return 1080, 1920

    def tap(self, x, y):
        if self.ad:
            if self.c.t - self.ad_started >= 5 and 1000 <= x <= 1060 and 20 <= y <= 80:
                self.ad = False
            return
        if self.in_app:
            self.taps += 1
            if self.taps % 2 == 0:
                self._show_ad()

    def press(self, key):
        if key == "back":
            if self.ad:
                self.ad = False
            elif self.in_app:
                self.in_app = False
        elif key == "home":
            self.in_app = self.ad = False


def test_crawler_end_to_end_with_fake_device(tmp_path, rules):
    clock = Clock()
    crawler = RuntimeCrawler(FakeDevice(clock), FakeDevice.PKG, rules, tmp_path, sleep=clock.sleep,
                             now=clock.now, log=lambda _m: None)
    events = crawler.run()
    assert events["launch"]["ad_before_main_ui"] is True
    assert events["navigation"]["interstitials"] == 3 and events["navigation"]["ratio"] == 0.5
    assert all(ad["tap_result"] == "closed" for ad in events["ad_events"])
    assert events["ad_events"][0]["checks"]["t5"]["close_button"]["center"] == (1030, 50)
    assert events["exit"] == {"back_hijack": False, "home_hijack": False, "exited_via_back": True,
                              "back_ad_activity": None, "home_ad_activity": None}
    assert (tmp_path / "runtime_events.json").exists()
    ids = sorted(f["rule_id"] for f in evaluate_runtime(json.loads((tmp_path / "runtime_events.json").read_text()),
                                                        rules))
    assert ids == ["BAE-001", "BAE-003"]


# ======================================================================================
# Policy engine & reports
# ======================================================================================
class FakeOllama(OllamaClient):
    def __init__(self):
        super().__init__("http://fake")
        self.calls = []

    def available(self):
        self._models = ["llama3.1:latest", "llava:latest"]
        return True

    def generate(self, model, prompt, images=None, json_format=True, schema=None):
        self.calls.append(model)
        if images:
            return {"close_button_visible": False, "location": "none", "description": "no close control"}
        return {"findings": [{"index": 0, "remediation": "Do the thing.", "assessment": "Real risk."}],
                "summary": "Fix the blockers first."}


def test_compile_report_rule_only(rules, kids_config, data_safety, kids_apk, tmp_path):
    static = {"facts": extract_facts(kids_apk, rules), "findings": None}
    report = compile_report(kids_config, rules, data_safety, static,
                            {"flows": [analyze_request("https://googleads.g.doubleclick.net/mads/gma?x=1", "GET",
                                                       {}, None, rules)]},
                            RUNTIME_EVENTS, use_llm=False)
    assert report["verdict"] == "BLOCK"
    assert report["llm"]["mode"] == "rule-only"
    assert report["findings"][0]["severity"] == "BLOCK"
    severities = [f["severity"] for f in report["findings"]]
    assert severities == sorted(severities, key={"BLOCK": 0, "WARN": 1, "INFO": 2}.get)
    json_path, md_path = write_reports(report, tmp_path)
    assert json.loads(json_path.read_text(encoding="utf-8"))["verdict"] == "BLOCK"
    md = md_path.read_text(encoding="utf-8")
    assert "BLOCK" in md and "FAM-001" in md and "## Remediation" in md


def test_compile_report_with_ollama_is_deterministic(rules, kids_config, data_safety, tmp_path):
    shot = tmp_path / "a1_t15.png"
    shot.write_bytes(b"\x89PNG")
    events = json.loads(json.dumps(RUNTIME_EVENTS))
    events["ad_events"][0]["checks"]["t15"]["screenshot"] = str(shot)
    client = FakeOllama()
    with_ai = compile_report(kids_config, rules, data_safety, runtime_events=events, client=client)
    without = compile_report(kids_config, rules, data_safety, runtime_events=events, use_llm=False)
    assert with_ai["llm"]["mode"] == "ollama"
    assert client.calls == ["llava", "llama3.1"]
    assert with_ai["verdict"] == without["verdict"] == "BLOCK"
    assert [f["rule_id"] for f in with_ai["findings"]] == [f["rule_id"] for f in without["findings"]]
    assert with_ai["findings"][0]["ai_remediation"] == "Do the thing."
    assert with_ai["llm"]["summary"] == "Fix the blockers first."
    assert "AI suggestion" in render_markdown(with_ai)


def test_ollama_offline_falls_back(rules):
    cfg = load_config(None)
    cfg["ollama"]["url"] = "http://127.0.0.1:9"
    cfg["privacy_policy_url"] = "https://example.com/privacy"
    report = compile_report(cfg, rules, None, runtime_events={"navigation": {"actions": 6, "interstitials": 0,
                                                                            "ratio": 0.0}})
    assert report["llm"]["mode"] == "rule-only"
    assert any("not reachable" in n for n in report["llm"]["notes"])
    assert report["verdict"] == "PASS"


def test_missing_privacy_policy_blocks(rules, kids_config):
    kids_config["privacy_policy_url"] = ""
    report = compile_report(kids_config, rules, None, use_llm=False)
    assert [f["rule_id"] for f in report["findings"]] == ["DS-003"]


def test_verdict_for():
    assert verdict_for([]) == "PASS"
    assert verdict_for([{"severity": "WARN"}, {"severity": "INFO"}]) == "WARN"
    assert verdict_for([{"severity": "WARN"}, {"severity": "BLOCK"}]) == "BLOCK"


def test_cli_static_mode(kids_apk, tmp_path):
    out = tmp_path / "out"
    code = cli.main([str(kids_apk), "--mode", "static", "--config",
                     str(ROOT / "examples" / "sample_app_config.json"), "--out", str(out), "--no-llm"])
    assert code == 2
    report = json.loads((out / "compliance_report.json").read_text(encoding="utf-8"))
    assert report["static_summary"]["package"] == "com.example.kidsgame"
    assert (out / "COMPLIANCE_REPORT.md").exists()


def test_cli_replays_saved_dynamic_results(tmp_path):
    cap = tmp_path / "network_capture.json"
    cap.write_text(json.dumps({"flows": []}))
    ev = tmp_path / "runtime_events.json"
    ev.write_text(json.dumps(RUNTIME_EVENTS))
    code = cli.main(["--mode", "dynamic", "--config", str(ROOT / "examples" / "sample_app_config.json"),
                     "--capture", str(cap), "--runtime-events", str(ev), "--out", str(tmp_path / "o"), "--no-llm"])
    assert code == 2


def test_cli_missing_target_is_error(tmp_path):
    assert cli.main(["--mode", "static", "--out", str(tmp_path), "--no-llm"]) == 3


# ======================================================================================
# Upgrade tests: API 36, 16 KB pages, allowlist age, game-aware crawl, TLS pinning
# ======================================================================================
from datetime import date, timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from auditor.policy_engine import make_vision_tap_locator, parse_tap_answer  # noqa: E402
from scanner import proxy_addon  # noqa: E402
from scanner.proxy_addon import analyze_tls_failures, record_tls_failure, tls_domain  # noqa: E402
from scanner.runtime_crawler import hotspot_pixels, is_game_engine  # noqa: E402
from scanner.static_audit import allowlist_staleness, elf_load_alignment  # noqa: E402


def clean_manifest(target_sdk):
    return {"package": "com.example.clean", "min_sdk": 24, "target_sdk": target_sdk,
            "permissions": ["android.permission.INTERNET"], "debuggable": False, "uses_cleartext_traffic": None,
            "activities": [], "services": [], "receivers": [], "providers": [], "meta_data": {}}


def build_elf(align: int, bits: int = 64, machine: int = 0xB7) -> bytes:
    """ELF header + PT_LOAD and PT_DYNAMIC program headers."""
    ident = b"\x7fELF" + bytes([2 if bits == 64 else 1, 1, 1]) + b"\x00" * 9
    if bits == 64:
        hdr = ident + struct.pack("<HHIQQQIHHHHHH", 3, machine, 1, 0, 64, 0, 0, 64, 56, 2, 64, 0, 0)
        ph = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, 0x1000, 0x1000, align)
        ph += struct.pack("<IIQQQQQQ", 2, 6, 0x1000, 0x1000, 0x1000, 0x100, 0x100, 8)
    else:
        hdr = ident + struct.pack("<HHIIIIIHHHHHH", 3, machine, 1, 0, 52, 0, 0, 52, 32, 2, 40, 0, 0)
        ph = struct.pack("<IIIIIIII", 1, 0, 0, 0, 0x1000, 0x1000, 5, align)
        ph += struct.pack("<IIIIIIII", 2, 0x1000, 0x1000, 0x1000, 0x100, 0x100, 6, 4)
    return hdr + ph


# ---- (a) API 36 target SDK ----------------------------------------------------------------
@pytest.mark.parametrize("target,expected", [(33, ["TECH-001"]), (34, ["TECH-001"]), (35, ["TECH-001"]),
                                             (36, []), (37, [])])
def test_target_sdk_api36_enforcement(rules, target, expected):
    """API 36 has been required for new apps and updates since 31 August 2026."""
    facts = build_facts(clean_manifest(target), [], [], rules)
    ids = [f["rule_id"] for f in analyze_static(facts, load_config(None), rules)]
    assert ids == expected
    if expected:
        assert rules["rules"][expected[0]]["severity"] == "BLOCK"


def test_target_sdk_lower_floor_for_other_form_factors(rules):
    """Wear OS / TV builds: lowering the floor turns API 35 into a warning instead of a block."""
    rules = json.loads(json.dumps(rules))
    rules["thresholds"]["target_sdk_warn_floor"] = 35
    facts = build_facts(clean_manifest(35), [], [], rules)
    assert [f["rule_id"] for f in analyze_static(facts, load_config(None), rules)] == ["TECH-005"]
    assert rules["rules"]["TECH-005"]["severity"] == "WARN"


# ---- 16 KB page size ---------------------------------------------------------------------
def test_elf_alignment_parser():
    assert elf_load_alignment(build_elf(0x4000))["min_load_align"] == 16384
    info = elf_load_alignment(build_elf(0x1000, bits=32, machine=0x28))
    assert info == {"bits": 32, "machine": "arm", "load_aligns": [4096], "min_load_align": 4096}
    with pytest.raises(ValueError):
        elf_load_alignment(b"\x7fELF")


def test_16kb_page_alignment_in_apk(tmp_path, rules):
    apk = tmp_path / "native.apk"
    with zipfile.ZipFile(apk, "w") as zf:
        zf.writestr("AndroidManifest.xml", build_axml(kids_manifest_tree(36)))
        zf.writestr("lib/arm64-v8a/libil2cpp.so", build_elf(0x1000))           # 4 KB: fails
        zf.writestr("lib/arm64-v8a/libmain.so", build_elf(0x4000))             # 16 KB: ok
        zf.writestr("lib/x86_64/libil2cpp.so", build_elf(0x10000, machine=0x3E))  # 64 KB: ok
        zf.writestr("lib/armeabi-v7a/libil2cpp.so", build_elf(0x1000, bits=32, machine=0x28))  # 32-bit: exempt
        zf.writestr("lib/arm64-v8a/libjunk.so", b"not an elf")
    facts = extract_facts(apk, rules)
    by_path = {a["path"]: a for a in facts["native_alignment"]}
    assert by_path["lib/arm64-v8a/libil2cpp.so"]["ok"] is False
    assert by_path["lib/x86_64/libil2cpp.so"]["ok"] is True
    assert by_path["lib/arm64-v8a/libjunk.so"]["ok"] is None
    tech6 = [f for f in analyze_static(facts, load_config(None), rules) if f["rule_id"] == "TECH-006"]
    assert len(tech6) == 1
    assert tech6[0]["details"]["libraries"] == ["lib/arm64-v8a/libil2cpp.so"]
    assert "libil2cpp.so (arm64-v8a, 4 KB)" in tech6[0]["evidence"]
    assert rules["rules"]["TECH-006"]["severity"] == "BLOCK"


# ---- Families allowlist age --------------------------------------------------------------
def test_allowlist_staleness(rules, kids_config):
    today = date(2026, 12, 10)
    kids_config["families_sdk_allowlist_last_verified"] = ""
    assert allowlist_staleness(kids_config, rules, today)["rule_id"] == "SDK-004"
    kids_config["families_sdk_allowlist_last_verified"] = str(today - timedelta(days=30))
    assert allowlist_staleness(kids_config, rules, today) is None
    kids_config["families_sdk_allowlist_last_verified"] = str(today - timedelta(days=120))
    stale = allowlist_staleness(kids_config, rules, today)
    assert stale["details"]["age_days"] == 120
    # No config list -> the rulebook's date is used.
    cfg = load_config(None)
    cfg["target_audience"] = "kids"
    rb = json.loads(json.dumps(rules))
    rb["families_allowlist_meta"]["last_verified_date"] = str(today - timedelta(days=5))
    assert allowlist_staleness(cfg, rb, today) is None
    # General-audience apps do not get the warning.
    facts = build_facts(clean_manifest(36), [], [], rules)
    assert analyze_static(facts, load_config(None), rules, today=today) == []


# ---- (b) Game-aware crawl ----------------------------------------------------------------
class FakeGameDevice(FakeDevice):
    """Unity-style screen: one SurfaceView, no clickable nodes. Every 2nd tap shows an interstitial."""
    PKG = "com.example.unitygame"

    def __init__(self, clock):
        super().__init__(clock)
        self.app_taps: list[tuple[int, int]] = []

    def launch(self, pkg):
        self.in_app = True
        self.launches += 1

    def foreground(self):
        if self.ad:
            return self.PKG, "com.unity3d.services.ads.adunit.AdUnitActivity"
        if self.in_app:
            return self.PKG, "com.unity3d.player.UnityPlayerActivity"
        return "com.android.launcher3", "com.android.launcher3.Launcher"

    def hierarchy(self):
        if self.in_app and not self.ad:
            return hierarchy(node(pkg=self.PKG), node(cls="android.view.SurfaceView", pkg=self.PKG))
        return super().hierarchy()

    def tap(self, x, y):
        if self.in_app and not self.ad:
            self.app_taps.append((x, y))
        super().tap(x, y)


def make_game_crawler(tmp_path, rules, **kw):
    clock = Clock()
    dev = FakeGameDevice(clock)
    crawler = RuntimeCrawler(dev, FakeGameDevice.PKG, rules, tmp_path, sleep=clock.sleep, now=clock.now,
                             log=lambda _m: None, **kw)
    return crawler, dev


def test_game_mode_grid_taps_when_ui_tree_is_empty(tmp_path, rules):
    crawler, dev = make_game_crawler(tmp_path, rules, game_mode=True)
    events = crawler.run()
    nav = events["navigation"]
    assert [e["type"] for e in nav["log"]] == ["grid_tap"] * 6
    assert dev.app_taps[:4] == [(540, 960), (540, 1536), (918, 1632), (972, 192)]
    assert [e["target"] for e in nav["log"][:4]] == ["center_play_start", "bottom_center",
                                                     "bottom_right_next_continue", "top_right_settings_pause"]
    assert nav["interstitials"] == 3 and nav["ratio"] == 0.5
    assert events["launch"]["main_ui_at"] is not None  # SurfaceView counts as rendered UI
    assert events["game_mode"] is True


def test_without_game_mode_empty_tree_falls_back_to_back(tmp_path, rules):
    crawler, dev = make_game_crawler(tmp_path, rules)
    nav = crawler.run()["navigation"]
    assert {e["type"] for e in nav["log"]} == {"back"}
    assert dev.app_taps == []


def test_vision_guided_tap_fallback(tmp_path, rules):
    seen = []

    def locator(path):
        seen.append(path)
        return (0.5, 0.8, "Play")

    crawler, dev = make_game_crawler(tmp_path, rules, game_mode=True, vision_locator=locator)
    nav = crawler.run()["navigation"]
    assert nav["log"][0]["type"] == "vision_tap" and nav["log"][0]["target"] == "Play"
    assert dev.app_taps[0] == (540, 1536)
    assert seen and Path(seen[0]).exists()


def test_vision_returns_nothing_then_grid(tmp_path, rules):
    crawler, dev = make_game_crawler(tmp_path, rules, game_mode=True, vision_locator=lambda _p: None)
    nav = crawler.run()["navigation"]
    assert nav["log"][0]["type"] == "grid_tap"


def test_vision_answer_parsing_and_locator(tmp_path):
    assert parse_tap_answer({"found": True, "x": 0.25, "y": 0.75, "label": "Start"}) == (0.25, 0.75, "Start")
    assert parse_tap_answer({"x": 500, "y": 800}) == (0.5, 0.8, "")          # Qwen-VL 0..1000 scale
    assert parse_tap_answer({"bbox_2d": [400, 700, 600, 900]}) == (0.5, 0.8, "")
    assert parse_tap_answer({"found": False}) is None
    assert parse_tap_answer({"x": 4000, "y": 10}) is None
    assert parse_tap_answer("not json") is None

    class FakeVisionClient:
        def generate(self, model, prompt, images=None, json_format=True):
            assert model == "qwen3-vl:8b-instruct" and images
            return {"found": True, "x": 500, "y": 800, "label": "Continue"}

    shot = tmp_path / "s.png"
    shot.write_bytes(b"\x89PNG")
    locate = make_vision_tap_locator(FakeVisionClient(), "qwen3-vl:8b-instruct", log=lambda _m: None)
    assert locate(str(shot)) == (0.5, 0.8, "Continue")


def test_game_engine_detection_helpers():
    assert is_game_engine(["Unity (IL2CPP)"]) and is_game_engine(["Unreal Engine 5"])
    assert not is_game_engine(["Flutter"]) and not is_game_engine([])
    assert hotspot_pixels(4, (1000, 2000)) == ("center_play_start", 500, 1000)
    assert cli.parse_args(["x.apk", "--game-mode"]).game_mode is True
    assert cli.parse_args(["x.apk", "--no-game-mode"]).game_mode is False
    assert cli.parse_args(["x.apk"]).game_mode is None


# ---- (c) TLS pinning ---------------------------------------------------------------------
def test_tls_failures_recorded_and_reported(rules):
    store: dict = {}
    for host, side in [("graph.facebook.com", "client"), ("graph.facebook.com", "client"),
                       ("firebaseinstallations.googleapis.com", "client"), ("play.googleapis.com", "client"),
                       ("cdn.example.net", "server")]:
        record_tls_failure(store, host, side, "certificate rejected", rules)
    assert store["graph.facebook.com"]["count"] == 2
    assert store["graph.facebook.com"]["owner"] == "Facebook SDK"
    findings = analyze_tls_failures({"flows": [], "pinned_domains": list(store.values())}, rules)
    assert len(findings) == 1
    f = findings[0]
    assert f["rule_id"] == "NET-001" and rules["rules"]["NET-001"]["severity"] == "WARN"
    assert f["details"]["domains"] == ["firebaseinstallations.googleapis.com", "graph.facebook.com",
                                       "cdn.example.net"]          # play.googleapis.com ignored (system)
    assert "graph.facebook.com (Facebook SDK)" in f["evidence"]
    assert "cdn.example.net [server-side TLS error]" in f["evidence"]
    assert analyze_tls_failures({"flows": []}, rules) == []


def test_tls_hooks_write_pinned_domains(tmp_path, monkeypatch):
    out = tmp_path / "network_capture.json"
    monkeypatch.setenv("AUDIT_CAPTURE_OUT", str(out))
    for var in ("AUDIT_APP_CONFIG", "AUDIT_DATA_SAFETY", "AUDIT_RULES", "AUDIT_KNOWN_IDS"):
        monkeypatch.delenv(var, raising=False)
    addon = proxy_addon.AuditAddon()
    client_fail = SimpleNamespace(conn=SimpleNamespace(sni="graph.facebook.com", error="client rejected cert"),
                                  context=None)
    server_fail = SimpleNamespace(conn=SimpleNamespace(sni=None, error=None, address=None),
                                  context=SimpleNamespace(client=SimpleNamespace(sni=None),
                                                          server=SimpleNamespace(address=("203.0.113.7", 443))))
    assert tls_domain(client_fail) == ("graph.facebook.com", "client rejected cert")
    addon.tls_failed_client(client_fail)
    addon.tls_failed_client(client_fail)
    addon.tls_failed_server(server_fail)
    pinned = {p["domain"]: p for p in json.loads(out.read_text(encoding="utf-8"))["pinned_domains"]}
    assert pinned["graph.facebook.com"]["count"] == 2 and pinned["graph.facebook.com"]["sides"] == ["client"]
    assert pinned["203.0.113.7"]["sides"] == ["server"]


def test_pinned_traffic_warn_in_report(rules, tmp_path):
    cfg = load_config(None)
    cfg["privacy_policy_url"] = "https://example.com/privacy"
    capture = {"flows": [], "pinned_domains": [
        {"domain": "graph.facebook.com", "sides": ["client"], "count": 3, "owner": "Facebook SDK"}]}
    report = compile_report(cfg, rules, None, network_capture=capture, use_llm=False, mode="dynamic")
    assert report["verdict"] == "WARN"
    assert [f["rule_id"] for f in report["findings"]] == ["NET-001"]
    assert report["findings"][0]["title"] == "Uninspected pinned traffic"
    assert report["network_summary"]["pinned_domains"] == ["graph.facebook.com"]
    _, md = write_reports(report, tmp_path)
    assert "Uninspected (TLS interception failed): graph.facebook.com" in md.read_text(encoding="utf-8")

# ======================================================================================
# Screenshot evidence + web UI server
# ======================================================================================
import threading  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

from auditor.policy_engine import attach_network_screens  # noqa: E402


def test_runtime_findings_carry_screenshots_with_highlights(tmp_path, rules):
    clock = Clock()
    crawler = RuntimeCrawler(FakeDevice(clock), FakeDevice.PKG, rules, tmp_path, sleep=clock.sleep,
                             now=clock.now, log=lambda _m: None)
    events = crawler.run()
    findings = {f["rule_id"]: f for f in evaluate_runtime(events, rules)}
    launch_shots = findings["BAE-001"]["details"]["screenshots"]
    assert launch_shots and Path(launch_shots[0]["path"]).exists()
    spam = findings["BAE-003"]["details"]["screenshots"]
    taps = [s for s in spam if "crawler tapped here" in s["caption"]]
    ads = [s for s in spam if s["caption"].startswith("Interstitial #")]
    assert len(taps) == 3 and len(ads) == 3
    x1, y1, x2, y2 = taps[0]["box"]
    assert x1 < 540 < x2  # tap point of a 'Level' button is inside the highlight
    assert all(Path(s["path"]).exists() for s in spam)
    assert events["screens"] and all("ts" in s for s in events["screens"])


def test_close_tap_to_play_store_highlights_close_button(rules):
    events = {"ad_events": [{"index": 1, "phase": "navigation", "activity": "x.AdActivity", "rewarded": False,
                             "checks": {"t15": {"still_ad": True, "screenshot": "t15.png",
                                                "close_button": {"bounds": [990, 40, 1060, 110]}}},
                             "tap_result": "play_store", "after_tap_screenshot": "after.png"}]}
    f = evaluate_runtime(events, rules)[0]
    assert f["rule_id"] == "BAE-005"
    assert f["details"]["screenshots"] == [
        {"path": "t15.png", "caption": "Close control the crawler tapped", "box": [990, 40, 1060, 110]},
        {"path": "after.png", "caption": "Result: Google Play opened"}]


def test_network_findings_get_matching_screen():
    findings = [{"rule_id": "DS-001", "source": "network", "details": {"ts": 105.0, "host": "t.example"}},
                {"rule_id": "DS-001", "source": "network", "details": {"ts": 500.0, "host": "late.example"}},
                {"rule_id": "TECH-001", "source": "static", "details": {}}]
    screens = [{"path": "a.png", "ts": 100.0, "label": "nav1"}, {"path": "b.png", "ts": 104.0, "label": "nav2"},
               {"path": "c.png", "ts": 110.0, "label": "nav3"}]
    attach_network_screens(findings, {"screens": screens})
    shot = findings[0]["details"]["screenshots"][0]
    assert shot["path"] == "b.png" and "t.example" in shot["caption"] and "nav2" in shot["caption"]
    assert "screenshots" not in findings[1]["details"]  # 390 s gap: too far to attribute
    assert "screenshots" not in findings[2]["details"]


@pytest.fixture
def ui(tmp_path, monkeypatch):
    from ui import server as srv

    ws = tmp_path / "ws"
    for name, value in (("WORKSPACE", ws), ("JOBS_DIR", ws / "jobs"), ("UPLOADS_DIR", ws / "uploads"),
                        ("CONFIGS_DIR", ws / "configs")):
        monkeypatch.setattr(srv, name, value)
    httpd = srv.make_server(0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(path, data=None, headers=None, method=None, raw=False):
        hdrs = {"X-Playaudit": "1", **(headers or {})}
        body = data if isinstance(data, (bytes, type(None))) else json.dumps(data).encode()
        if body is not None and not isinstance(data, bytes):
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(base + path, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = resp.read()
                return resp.status, payload if raw else json.loads(payload)
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    yield srv, call, ws
    httpd.shutdown()
    httpd.server_close()


def test_ui_serves_page_and_status(ui):
    srv, call, _ = ui
    status, page = call("/", raw=True)
    assert status == 200 and b"Play Pre-Flight Auditor" in page
    status, js = call("/static/app.js", raw=True)
    assert status == 200 and b"renderFindings" in js
    status, data = call("/api/status")
    assert status == 200 and {"adb", "emulator", "mitmdump", "ollama"} <= set(data)
    status, data = call("/api/configs")
    assert any(c["name"] == "examples/sample_app_config.json" for c in data["configs"])


def test_ui_rejects_cross_site_requests(ui):
    srv, call, ws = ui
    # POST without the custom header (what a malicious web page could send) is refused.
    status, _ = call("/api/jobs", {"mode": "static"}, headers={"X-Playaudit": "0"})
    assert status == 403
    status, _ = call("/api/status", headers={"Host": "evil.example"})
    assert status == 403
    outside = ROOT / "README.md"
    status, _ = call(f"/api/file?path={urllib.request.quote(str(outside))}")
    assert status == 403
    status, data = call("/api/upload?name=evil.exe", b"MZ")
    assert status == 400 and "apk" in data["error"]


def test_ui_config_editor_round_trip(ui):
    srv, call, ws = ui
    cfg_path = str(ROOT / "examples" / "sample_app_config.json")
    status, pair = call(f"/api/config?path={urllib.request.quote(cfg_path)}")
    assert status == 200 and pair["data_safety"]
    status, saved = call("/api/config", {"name": "my_app", "config": pair["config"], "data_safety": pair["data_safety"]})
    assert status == 200
    status, again = call(f"/api/config?path={urllib.request.quote(saved['path'])}")
    assert json.loads(again["config"])["data_safety_file"] == "my_app.data_safety.json"
    assert json.loads(again["data_safety"]) == json.loads(pair["data_safety"])
    status, err = call("/api/config", {"name": "bad", "config": "{not json"})
    assert status == 400


def test_ui_runs_static_audit_job(ui, kids_apk):
    srv, call, ws = ui
    status, up = call("/api/upload?name=kidsgame.apk", kids_apk.read_bytes())
    assert status == 200 and up["name"] == "kidsgame.apk"
    status, job = call("/api/jobs", {"target": "kidsgame.apk", "mode": "static", "no_llm": True,
                                     "config": str(ROOT / "examples" / "sample_app_config.json")})
    assert status == 200
    deadline = time.time() + 60
    while time.time() < deadline:
        status, detail = call(f"/api/jobs/{job['id']}")
        if detail["status"] != "running":
            break
        time.sleep(0.3)
    assert detail["status"] == "done", detail["log"][-10:]
    assert detail["report"]["verdict"] == "BLOCK"
    status, jobs = call("/api/jobs")
    assert jobs["jobs"][0]["verdict"] == "BLOCK"
    status, md = call(f"/api/report.md?job={job['id']}", raw=True)
    assert status == 200 and b"Compliance Report" in md


# ======================================================================================
# Checks added after the first real-APK run (precise API matching, more permission
# policies, 16 KB zip alignment)
# ======================================================================================
from scanner.static_audit import dex_method_refs, pretty_api, stored_data_offset  # noqa: E402


def build_dex_with_methods(methods: list[tuple[str, str]], extra_strings: tuple[str, ...] = ()) -> bytes:
    """DEX with string_ids, type_ids and method_ids tables. methods = [(class descriptor, method name)]."""
    strings = sorted({s for pair in methods for s in pair} | set(extra_strings))
    classes = sorted({cls for cls, _ in methods})
    string_ids_off = 0x70
    type_ids_off = string_ids_off + 4 * len(strings)
    method_ids_off = type_ids_off + 4 * len(classes)
    data_off = method_ids_off + 8 * len(methods)
    data, offsets = b"", []
    for s in strings:
        offsets.append(data_off + len(data))
        data += bytes([len(s)]) + s.encode("utf-8") + b"\x00"
    header = bytearray(0x70)
    header[0:8] = b"dex\n035\x00"
    struct.pack_into("<II", header, 0x38, len(strings), string_ids_off)
    struct.pack_into("<II", header, 0x40, len(classes), type_ids_off)
    struct.pack_into("<II", header, 0x58, len(methods), method_ids_off)
    out = bytes(header) + struct.pack(f"<{len(strings)}I", *offsets)
    out += struct.pack(f"<{len(classes)}I", *[strings.index(c) for c in classes])
    for cls, name in methods:
        out += struct.pack("<HHI", classes.index(cls), 0, strings.index(name))
    return out + data


def manifest_with(permissions=(), services=(), target_sdk=36):
    m = clean_manifest(target_sdk)
    m["permissions"] = ["android.permission.INTERNET", *permissions]
    m["services"] = list(services)
    return m


def static_ids(manifest, rules, strings=(), method_refs=None):
    facts = build_facts(manifest, list(strings), [], rules, method_refs=method_refs)
    return [f["rule_id"] for f in analyze_static(facts, load_config(None), rules)]


# ---- precise sensitive-API matching -------------------------------------------------------
def test_dex_method_refs_reads_class_and_method():
    dex = build_dex_with_methods([("Landroid/view/KeyEvent;", "getDeviceId"),
                                  ("Landroid/telephony/TelephonyManager;", "getImei")])
    assert dex_method_refs(dex) == {"Landroid/view/KeyEvent;->getDeviceId",
                                    "Landroid/telephony/TelephonyManager;->getImei"}
    assert dex_method_refs(build_dex(["getDeviceId"])) is None   # no method table
    assert dex_method_refs(b"not a dex") is None
    assert pretty_api("Landroid/telephony/TelephonyManager;->getImei") == "android.telephony.TelephonyManager.getImei()"
    assert pretty_api("Ldalvik/system/DexClassLoader;") == "dalvik.system.DexClassLoader"


def test_input_event_get_device_id_is_not_a_device_identifier(tmp_path, rules):
    """KeyEvent/MotionEvent.getDeviceId() is a controller id; every game references it."""
    apk = tmp_path / "game.apk"
    tree = ("manifest", [("package", "com.example.game")], [
        ("uses-sdk", [("minSdkVersion", 24), ("targetSdkVersion", 36)], []),
        ("uses-permission", [("name", "android.permission.READ_PHONE_STATE")], []),
        ("application", [], []),
    ])
    with zipfile.ZipFile(apk, "w") as zf:
        zf.writestr("AndroidManifest.xml", build_axml(tree))
        # TelephonyManager is in the string table too, but no method of it is referenced.
        zf.writestr("classes.dex", build_dex_with_methods(
            [("Landroid/view/KeyEvent;", "getDeviceId"), ("Landroid/view/MotionEvent;", "getDeviceId")],
            extra_strings=("Landroid/telephony/TelephonyManager;",)))
    facts = extract_facts(apk, rules)
    assert facts["dex_method_ref_count"] == 2
    assert facts["sensitive_apis"] == {}
    assert "API-001" not in [f["rule_id"] for f in analyze_static(facts, load_config(None), rules)]


def test_device_identifier_api_needs_phone_state_permission(rules):
    refs = {"Landroid/telephony/TelephonyManager;->getImei", "Landroid/telephony/TelephonyManager;->getDeviceId"}
    # Reference only (for example AndroidX TelephonyManagerCompat): the call cannot succeed.
    assert static_ids(manifest_with(), rules, method_refs=refs) == []
    manifest = manifest_with(["android.permission.READ_PHONE_STATE"])
    facts = build_facts(manifest, [], [], rules, method_refs=refs)
    found = analyze_static(facts, load_config(None), rules)
    assert [f["rule_id"] for f in found] == ["API-001"]
    assert "android.telephony.TelephonyManager.getImei()" in found[0]["evidence"]
    assert "READ_PHONE_STATE" in found[0]["evidence"]


def test_installed_apps_api_matches_package_manager_only(rules):
    assert static_ids(manifest_with(), rules,
                      method_refs={"Lcom/example/Store;->getInstalledPackages"}) == []
    assert static_ids(manifest_with(), rules,
                      method_refs={"Landroid/content/pm/PackageManager;->getInstalledPackages"}) == ["API-003"]


def test_bare_signatures_in_a_custom_rulebook_still_match_strings(rules):
    rb = json.loads(json.dumps(rules))
    rb["sensitive_api_signatures"] = {"getDeviceId": "API-003"}
    assert static_ids(manifest_with(), rb, strings=["getDeviceId"], method_refs=set()) == ["API-003"]


# ---- additional permission policies -------------------------------------------------------
@pytest.mark.parametrize("permission,rule_id", [
    ("android.permission.MANAGE_EXTERNAL_STORAGE", "PERM-008"),
    ("android.permission.READ_MEDIA_IMAGES", "PERM-009"),
    ("android.permission.READ_MEDIA_VIDEO", "PERM-009"),
    ("android.permission.USE_EXACT_ALARM", "PERM-011"),
    ("android.permission.USE_FULL_SCREEN_INTENT", "PERM-012"),
])
def test_declaration_gated_permissions(rules, permission, rule_id):
    assert static_ids(manifest_with([permission]), rules) == [rule_id]
    assert rules["rules"][rule_id]["severity"] == "WARN"
    assert rules["rules"][rule_id]["remediation"]


def test_schedule_exact_alarm_alone_is_not_flagged(rules):
    assert static_ids(manifest_with(["android.permission.SCHEDULE_EXACT_ALARM"]), rules) == []


def test_media_and_all_files_permissions_imply_data_safety_types(rules):
    manifest = manifest_with(["android.permission.READ_MEDIA_VIDEO", "android.permission.MANAGE_EXTERNAL_STORAGE"])
    facts = build_facts(manifest, [], [], rules)
    undeclared = {f["details"]["data_type"] for f in analyze_static(facts, load_config(None), rules, {"data_types": {}})
                  if f["rule_id"] == "DS-002"}
    assert undeclared == {"videos", "files_and_docs"}


@pytest.mark.parametrize("blank_names", [False, True])
def test_accessibility_and_vpn_services_from_manifest(rules, blank_names):
    tree = ("manifest", [("package", "com.example.tool")], [
        ("uses-sdk", [("minSdkVersion", 24), ("targetSdkVersion", 36)], []),
        ("application", [], [
            ("service", [("name", ".ClickService"),
                         ("permission", "android.permission.BIND_ACCESSIBILITY_SERVICE")], []),
            ("service", [("name", ".TunnelService"), ("permission", "android.permission.BIND_VPN_SERVICE")], []),
            ("service", [("name", ".JobService"), ("permission", "android.permission.BIND_JOB_SERVICE")], []),
            ("service", [("name", ".PlainService")], []),
        ]),
    ])
    summary = summarize_manifest(parse_axml(build_axml(tree, blank_attr_names=blank_names)))
    assert summary["services"][0] == {"name": "com.example.tool.ClickService", "foreground_service_types": [],
                                      "permission": "android.permission.BIND_ACCESSIBILITY_SERVICE"}
    assert "permission" not in summary["services"][3]
    found = analyze_static(build_facts(summary, [], [], rules), load_config(None), rules)
    assert [(f["rule_id"], f["details"]["service"]) for f in found] == [
        ("PERM-010", "com.example.tool.ClickService"), ("PERM-013", "com.example.tool.TunnelService")]


# ---- 16 KB zip alignment ------------------------------------------------------------------
def write_stored_at(zf: zipfile.ZipFile, name: str, data: bytes, aligned: bool, page: int = 16384) -> None:
    """Write `name` uncompressed so its data starts on (or one byte past) a page boundary."""
    pad_name = f"pad_{len(zf.namelist())}.bin"
    data_start = zf.fp.tell() + 30 + len(pad_name) + 30 + len(name)
    pad = (-data_start) % page + (0 if aligned else 1)
    zf.writestr(zipfile.ZipInfo(pad_name), b"\x00" * pad, compress_type=zipfile.ZIP_STORED)
    zf.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_STORED)


def test_16kb_zip_alignment_of_uncompressed_libraries(tmp_path, rules):
    apk = tmp_path / "zipalign.apk"
    elf64, elf32 = build_elf(0x4000), build_elf(0x1000, bits=32, machine=0x28)
    with zipfile.ZipFile(apk, "w") as zf:
        zf.writestr("AndroidManifest.xml", build_axml(kids_manifest_tree(36)))
        write_stored_at(zf, "lib/arm64-v8a/libgood.so", elf64, aligned=True)
        write_stored_at(zf, "lib/arm64-v8a/libbad.so", elf64, aligned=False)
        write_stored_at(zf, "lib/x86_64/libjunk.so", b"not an elf", aligned=False)   # ABI decides when ELF is unreadable
        write_stored_at(zf, "lib/armeabi-v7a/libbad.so", elf32, aligned=False)       # 32-bit: exempt
        zf.writestr(zipfile.ZipInfo("lib/arm64-v8a/libpacked.so"), elf64 * 50, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(apk) as zf:
        offset = stored_data_offset(zf, zf.getinfo("lib/arm64-v8a/libgood.so"))
        assert offset % 16384 == 0
        zf.fp.seek(offset)
        assert zf.fp.read(4) == b"\x7fELF"
    facts = extract_facts(apk, rules)
    by_path = {a["path"]: a for a in facts["native_alignment"]}
    assert by_path["lib/arm64-v8a/libgood.so"]["zip_aligned"] is True
    assert by_path["lib/arm64-v8a/libbad.so"]["zip_aligned"] is False
    assert by_path["lib/arm64-v8a/libpacked.so"]["stored"] is False
    assert by_path["lib/arm64-v8a/libpacked.so"]["zip_aligned"] is None
    found = analyze_static(facts, load_config(None), rules)
    assert "TECH-006" not in [f["rule_id"] for f in found]   # ELF segments themselves are fine
    tech7 = [f for f in found if f["rule_id"] == "TECH-007"]
    assert len(tech7) == 1
    assert tech7[0]["details"]["libraries"] == ["lib/arm64-v8a/libbad.so", "lib/x86_64/libjunk.so"]
    assert rules["rules"]["TECH-007"]["severity"] == "BLOCK"
    report = compile_report(load_config(None), rules, static_result={"facts": facts, "findings": found}, use_llm=False)
    assert "4 .so stored uncompressed, 2 64-bit not aligned" in render_markdown(report)


def test_compressed_libraries_skip_zip_alignment(tmp_path, rules):
    apk = tmp_path / "packed.apk"
    with zipfile.ZipFile(apk, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AndroidManifest.xml", build_axml(kids_manifest_tree(36)))
        zf.writestr("lib/arm64-v8a/libmain.so", build_elf(0x4000) * 50)
    facts = extract_facts(apk, rules)
    assert [f["rule_id"] for f in analyze_static(facts, load_config(None), rules) if f["rule_id"].startswith("TECH")] == []
    report = compile_report(load_config(None), rules, static_result={"facts": facts, "findings": []}, use_llm=False)
    assert "all .so compressed" in render_markdown(report)
