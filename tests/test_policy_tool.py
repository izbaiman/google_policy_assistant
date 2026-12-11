"""Tests for policy coverage, the checklist, store listing checks, AI review and the no-build mode."""
from __future__ import annotations

import base64
import json
import sys
import time
import types
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

# Shared fixtures and builders live in test_auditor.py; fixtures are picked up by name.
from test_auditor import (  # noqa: F401
    ROOT, RUNTIME_EVENTS, build_axml, build_elf, kids_config, kids_manifest_tree, rules, ui,
)

import main as cli
from auditor import ai_review
from auditor.ai_review import ClaudeReviewer, OllamaReviewer, ReviewError, make_reviewer, run_ai_review
from auditor.coverage import (
    applies, ask_interactively, build_coverage, checklist_findings, feature_profile, iter_policies, iter_questions,
    load_answers_file, load_policy_map, question_rules, write_checklist,
)
from auditor.policy_engine import OllamaClient, compile_report, enrich, render_markdown, verdict_for
from scanner.common import finding, load_config
from scanner.listing_audit import analyze_listing
from scanner.runtime_crawler import evaluate_runtime
from scanner.static_audit import analyze_static, extract_facts

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
ALL_SOURCES = {"static": True, "network": True, "runtime": True, "listing": True, "config": True,
               "ai_screens": True, "ai_listing": True}
MINI_MAP = {
    "map_version": "test", "last_verified": "2026-12-11",
    "features": {"ads": {"label": "The app shows ads"}, "kids": {"label": "The audience includes children"},
                 "iap": {"label": "The app sells digital goods"}},
    "areas": [{"id": "area", "title": "Area", "policies": [
        {"id": "P-ADS", "title": "Ads", "url": "https://example.com/ads", "when": ["ads"],
         "auto": {"static": ["SDK-001"], "runtime": ["BAE-001"]}, "ai": ["AI-001"],
         "questions": [{"id": "SELF-T-01", "text": "Are ads labelled?", "severity": "BLOCK", "fix": "Label them."}]},
        {"id": "P-IAP", "title": "Payments", "when": ["iap"],
         "questions": [{"id": "SELF-T-02", "text": "Do you use Play Billing?", "severity": "BLOCK", "fix": "Use it."}]},
        {"id": "P-ALL", "title": "Content", "questions": [
            {"id": "SELF-T-03", "text": "Is the app free of banned content?", "severity": "BLOCK", "fix": "Remove it."},
            {"id": "SELF-T-04", "text": "Does the app collect data from children?", "ok": "no", "when": ["kids"],
             "severity": "WARN", "fix": "Stop collecting it."}]},
    ]}],
}


# ======================================================================================
# The policy map itself
# ======================================================================================
def test_policy_map_matches_the_rulebook(rules):
    """Every policy must point at checks that exist, and every check must belong to a policy."""
    pmap = load_policy_map()
    features = set(pmap["features"])
    used, used_ai, questions = set(), set(), set()
    for _area, policy in iter_policies(pmap):
        assert policy["url"].startswith("https://"), policy["id"]
        assert set(policy.get("when") or []) <= features, policy["id"]
        assert policy.get("auto") or policy.get("ai") or policy.get("questions"), f"{policy['id']} checks nothing"
        for source, ids in (policy.get("auto") or {}).items():
            assert source in ("static", "network", "runtime", "listing", "config"), policy["id"]
            for rule_id in ids:
                assert rule_id in rules["rules"], f"{policy['id']} refers to unknown rule {rule_id}"
            used |= set(ids)
        for rule_id in policy.get("ai") or []:
            assert rules["rules"][rule_id]["severity"] == "REVIEW", rule_id
            used_ai.add(rule_id)
    for _policy, q in iter_questions(pmap):
        assert q["id"].startswith("SELF-") and q["id"] not in questions, q["id"]
        questions.add(q["id"])
        assert q.get("ok", "yes") in ("yes", "no") and q.get("severity", "WARN") in ("BLOCK", "WARN"), q["id"]
        assert q["text"].rstrip().endswith("?") and q.get("fix"), q["id"]
        assert set(q.get("when") or []) <= features, q["id"]
    assert used_ai == set(ai_review.SCREEN_CHECKS) | set(ai_review.LISTING_CHECKS)
    assert sorted(set(rules["rules"]) - used - used_ai) == []      # no rule is left outside the coverage table
    assert not questions & set(rules["rules"])


# ======================================================================================
# Feature profile and checklist
# ======================================================================================
def test_feature_profile_prefers_evidence_over_a_wrong_answer():
    facts = {"sdks": [{"name": "AdMob", "type": "ads"}], "manifest": {"permissions": []}}
    p = feature_profile(MINI_MAP, {"target_audience": "kids", "features": {"ads": False, "kids": False}}, facts)
    assert p["ads"]["value"] is True and "your answer said no" in p["ads"]["source"] and p["ads"]["declared"] is False
    assert p["kids"]["value"] is True and p["kids"]["derived"] is True      # audience comes from the config only
    assert p["iap"]["value"] is None and p["iap"]["source"] == "unknown"
    p = feature_profile(MINI_MAP, {"target_audience": "general"}, None, {"contains_ads": True, "in_app_purchases": False})
    assert (p["ads"]["value"], p["iap"]["value"], p["kids"]["value"]) == (True, False, False)
    assert p["ads"]["source"] == "store listing: contains_ads"
    p = feature_profile(MINI_MAP, {"features": {"ads": "no"}}, None, {"contains_ads": True})
    assert p["ads"]["value"] is False and p["ads"]["source"] == "your answer"


def test_applies_needs_every_feature():
    profile = {"ads": {"value": True}, "kids": {"value": None}, "iap": {"value": False}}
    assert applies(None, profile) == (True, [])
    assert applies(["ads"], profile) == (True, [])
    assert applies(["ads", "kids"], profile) == (None, ["kids"])
    assert applies(["kids", "iap"], profile) == (False, [])


def test_checklist_file_round_trip(tmp_path):
    profile = feature_profile(MINI_MAP, {"target_audience": "kids", "features": {"ads": True}})
    path = write_checklist(tmp_path / "checklist.json", MINI_MAP, profile, {"SELF-T-01": "yes"})
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert set(doc["features"]) == {"ads", "iap"}                      # kids is derived, so it is not asked
    assert doc["features"]["ads"]["answer"] is True and doc["features"]["iap"]["answer"] is None
    assert set(doc["answers"]) == {"SELF-T-01", "SELF-T-02", "SELF-T-03", "SELF-T-04"}
    assert doc["answers"]["SELF-T-01"]["answer"] == "yes" and doc["answers"]["SELF-T-04"]["compliant_answer"] == "no"
    doc["features"]["iap"]["answer"] = False
    doc["answers"]["SELF-T-03"]["answer"] = "N/A"
    doc["answers"]["SELF-T-04"]["answer"] = "maybe"                    # not an answer: the question stays open
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert load_answers_file(path) == ({"ads": True, "iap": False}, {"SELF-T-01": "yes", "SELF-T-03": "na"})


def test_checklist_answers_become_findings(rules):
    profile = feature_profile(MINI_MAP, {"target_audience": "kids", "features": {"ads": True, "iap": False}})
    answers = {"SELF-T-01": "no", "SELF-T-02": "no", "SELF-T-03": "na", "SELF-T-04": "yes"}
    found = enrich(checklist_findings(MINI_MAP, profile, answers), rules, question_rules(MINI_MAP))
    # SELF-T-02 belongs to a policy that does not apply (nothing is sold); "na" is always accepted.
    assert [(f["rule_id"], f["severity"], f["source"]) for f in found] == [
        ("SELF-T-01", "BLOCK", "checklist"), ("SELF-T-04", "WARN", "checklist")]
    assert found[0]["remediation"] == "Label them." and "https://example.com/ads" in found[0]["policy_ref"]
    assert verdict_for(found) == "BLOCK"


def mini_coverage(features, answers, sources, rules, extra=()):
    profile = feature_profile(MINI_MAP, {"target_audience": "kids", "features": features})
    found = enrich(checklist_findings(MINI_MAP, profile, answers) + list(extra), rules, question_rules(MINI_MAP))
    cov = build_coverage(MINI_MAP, profile, answers, found, sources, rules)
    return cov, {p["id"]: p for a in cov["areas"] for p in a["policies"]}


def test_coverage_status_of_every_policy(rules):
    good = {"SELF-T-01": "yes", "SELF-T-03": "yes", "SELF-T-04": "no"}
    cov, rows = mini_coverage({"ads": True, "iap": False}, good, ALL_SOURCES, rules)
    assert {k: r["status"] for k, r in rows.items()} == {"P-ADS": "ok", "P-IAP": "not_applicable", "P-ALL": "ok"}
    assert cov["complete"] is True and cov["counts"]["ok"] == 2 and cov["policies"] == 3
    assert "sells digital goods" in rows["P-IAP"]["detail"]

    # The emulator crawl did not run: the ads policy is only partly checked, so the result is not complete.
    cov, rows = mini_coverage({"ads": True, "iap": False}, good, {**ALL_SOURCES, "runtime": False}, rules)
    assert rows["P-ADS"]["status"] == "not_run" and rows["P-ADS"]["not_run_sources"] == ["runtime"]
    assert cov["complete"] is False and cov["missing_sources"] == ["runtime"]

    # Unanswered questions, and a feature nobody has answered yet.
    cov, rows = mini_coverage({"ads": True}, {"SELF-T-01": "yes"}, ALL_SOURCES, rules)
    assert rows["P-ALL"]["status"] == "needs_answer"
    assert [q["id"] for q in rows["P-ALL"]["unanswered"]] == ["SELF-T-03", "SELF-T-04"]
    assert rows["P-IAP"]["status"] == "needs_answer" and rows["P-IAP"]["unknown_features"] == ["iap"]
    assert cov["unknown_features"] == ["iap"] and cov["open_questions"] == 3 and cov["complete"] is False

    # Findings outrank everything else: BLOCK -> violation, WARN -> warning, an AI flag -> review.
    flag = finding("AI-001", "ai", "looks like a system dialog")
    cov, rows = mini_coverage({"ads": True, "iap": False}, {**good, "SELF-T-04": "yes"}, ALL_SOURCES, rules, [flag])
    assert rows["P-ADS"]["status"] == "review" and rows["P-ALL"]["status"] == "warning"
    cov, rows = mini_coverage({"ads": True, "iap": False}, {**good, "SELF-T-01": "no"}, ALL_SOURCES, rules, [flag])
    assert rows["P-ADS"]["status"] == "violation" and rows["P-ADS"]["findings"] == ["AI-001", "SELF-T-01"]


def test_ask_interactively_fills_features_then_questions():
    config, answers, asked = {"target_audience": "general"}, {}, []
    replies = iter(["y", "", "no", ""])      # shows ads: yes; sells goods: skip; then the questions that apply

    def fake_input(prompt):
        asked.append(prompt)
        return next(replies)

    ask_interactively(MINI_MAP, config, lambda: feature_profile(MINI_MAP, config), answers, fake_input, lambda _m: None)
    assert config["features"] == {"ads": True} and answers == {"SELF-T-01": "no"}
    assert len(asked) == 4 and "Are ads labelled?" in asked[2] and "banned content" in asked[3]


# ======================================================================================
# Store listing
# ======================================================================================
GOOD_LISTING = {"title": "Animal Match", "developer_name": "Example Studio",
                "short_description": "Match colourful animals and learn their names.",
                "full_description": "A matching game for young children. Players pair animal cards and unlock habitats."}
STUFFED = ("animal game, puzzle game, kids game, zoo game, match game, card game, memory game, fun game, "
           "learning game, toddler game, family game")


def listing_ids(listing, rules, **kw):
    return sorted({f["rule_id"] for f in analyze_listing(listing, rules, **kw)})


def test_clean_listing_has_no_findings(rules):
    assert listing_ids(GOOD_LISTING, rules) == []


@pytest.mark.parametrize("change,expected", [
    ({"title": "Animal Match: The Great Big Zoo Adventure"}, ["LIST-001"]),
    ({"short_description": ""}, ["LIST-002"]),
    ({"title": "#1 Animal Match"}, ["LIST-003"]),
    ({"title": "Animal Match \U0001f525"}, ["LIST-004"]),
    ({"title": "Animal Match!!!"}, ["LIST-004"]),
    ({"title": "ANIMAL MATCH"}, ["LIST-005"]),
    ({"full_description": STUFFED}, ["LIST-006"]),
    ({"full_description": GOOD_LISTING["full_description"] + " It is better than Candy Crush."}, ["LIST-007"]),
    ({"title": "Best Animal Match"}, ["LIST-011"]),
    ({"short_description": "Download now!!! The best free animal game"}, ["LIST-012"]),
])
def test_listing_text_rules(rules, change, expected):
    assert listing_ids({**GOOD_LISTING, **change}, rules) == expected


def test_listing_declarations_are_checked_against_the_build(rules, tmp_path):
    facts = {"sdks": [{"name": "AdMob", "type": "ads"}], "manifest": {"permissions": ["com.android.vending.BILLING"]}}
    listing = {**GOOD_LISTING, "contains_ads": False, "in_app_purchases": False,
               "screenshots": [str(tmp_path / "missing.png")]}
    assert listing_ids(listing, rules, static_facts=facts) == ["LIST-008", "LIST-009", "LIST-010"]
    capture = {"flows": [{"ad_network": "AdMob", "host": "googleads.g.doubleclick.net"}]}
    assert listing_ids({**GOOD_LISTING, "contains_ads": False}, rules, network_capture=capture) == ["LIST-008"]
    assert listing_ids({**GOOD_LISTING, "screenshots": make_shots(tmp_path, "s0.png", "s1.png")}, rules) == []


def test_listing_ads_flag_is_checked_against_your_own_answer(rules):
    cfg = load_config(None)
    cfg.update(privacy_policy_url="https://example.com/privacy", features={"ads": True})
    report = compile_report(cfg, rules, listing={**GOOD_LISTING, "contains_ads": False}, use_llm=False)
    hits = [f for f in report["findings"] if f["rule_id"] == "LIST-008"]
    assert len(hits) == 1 and "your answer" in hits[0]["evidence"] and report["verdict"] == "BLOCK"


# ======================================================================================
# AI review
# ======================================================================================
class FakeReviewer:
    name, label = "fake", "Fake reviewer"

    def __init__(self, answers=None):
        self.answers, self.calls = answers or {}, []

    def ask(self, prompt, schema, image_path=None):
        key = Path(image_path).name if image_path else "listing"
        self.calls.append((key, schema, prompt))
        answer = self.answers.get(key, {"issues": [], "is_ad": False})
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_shots(tmp_path, *names):
    out = []
    for name in names:
        (tmp_path / name).write_bytes(PNG)
        out.append(str(tmp_path / name))
    return out


def issue(rule, confidence="high", what="A fake virus warning fills the screen", **extra):
    return {"rule": rule, "confidence": confidence, "what": what, **extra}


def test_ai_review_keeps_only_confident_known_flags(tmp_path, kids_config):
    a, b = make_shots(tmp_path, "a.png", "b.png")
    reviewer = FakeReviewer({
        "a.png": {"is_ad": False, "issues": [issue("AI-005"), issue("AI-004", "low"), issue("AI-999"),
                                             issue("AI-010", what=" ")]},
        "listing": {"issues": [issue("AI-008", "medium", "'official' is not backed up", field="title")]},
    })
    profile = feature_profile(load_policy_map(), kids_config)
    result = run_ai_review(reviewer, kids_config, profile, screens=[a, b], listing=GOOD_LISTING)
    assert [(f["rule_id"], f["source"]) for f in result["findings"]] == [("AI-005", "ai"), ("AI-008", "ai")]
    assert result["findings"][0]["details"]["screenshots"][0]["path"] == a
    assert result["sources_run"] == {"ai_screens": True, "ai_listing": True}
    assert result["summary"] == {"provider": "Fake reviewer", "screens_reviewed": 2, "screens_failed": 0,
                                 "screens_not_reviewed": 0, "listing_reviewed": True, "flags": 2}
    assert [c[0] for c in reviewer.calls] == ["a.png", "b.png", "listing"]


def test_ai_review_only_asks_about_what_applies(tmp_path):
    menu, ad = make_shots(tmp_path, "menu.png", "ad.png")
    config = {"target_audience": "general", "features": {"ads": False, "iap": False}}
    profile = feature_profile(load_policy_map(), config)
    reviewer = FakeReviewer()
    events = {"screens": [{"path": ad, "label": "ad", "ts": 2, "is_ad": True}]}
    run_ai_review(reviewer, config, profile, runtime_events=events, screens=[menu])
    asked = {name: set(schema["properties"]["issues"]["items"]["properties"]["rule"]["enum"])
             for name, schema, _prompt in reviewer.calls}
    assert [c[0] for c in reviewer.calls] == ["ad.png", "menu.png"]             # ads are looked at first
    assert asked["menu.png"] == {"AI-004", "AI-005", "AI-006"}                  # no ads, purchases or children
    assert asked["ad.png"] == {"AI-001", "AI-002", "AI-003", "AI-004", "AI-005", "AI-006"}   # but an ad was seen


def test_ai_review_failures_are_reported_not_hidden(tmp_path, kids_config):
    a, b, c = make_shots(tmp_path, "a.png", "b.png", "c.png")
    profile = feature_profile(load_policy_map(), kids_config)
    result = run_ai_review(FakeReviewer({"a.png": ReviewError("model timed out")}), kids_config, profile, screens=[a, b])
    assert result["summary"]["screens_reviewed"] == 1 and result["summary"]["screens_failed"] == 1
    assert any("a.png failed: model timed out" in n for n in result["notes"])

    dead = FakeReviewer({"a.png": ReviewError("no credentials", fatal=True)})
    result = run_ai_review(dead, kids_config, profile, screens=[a, b], listing=GOOD_LISTING)
    assert [call[0] for call in dead.calls] == ["a.png"]               # no point failing the same way 20 more times
    assert result["sources_run"] == {"ai_screens": False, "ai_listing": False}
    assert any("stopped early" in n for n in result["notes"])

    capped = dict(kids_config, ai_review={"max_screens": 2})
    result = run_ai_review(FakeReviewer(), capped, profile, screens=[a, b, c])
    assert result["summary"]["screens_not_reviewed"] == 1 and any("2 of 3" in n for n in result["notes"])


def test_ai_flags_are_advisory_unless_configured(tmp_path, rules):
    shot, = make_shots(tmp_path, "warning.png")

    def run(**ai_cfg):
        cfg = load_config(None)
        cfg.update(privacy_policy_url="https://example.com/privacy", ai_review=ai_cfg)
        cfg["ollama"]["enabled"] = False       # keeps the test away from any real local model
        reviewer = FakeReviewer({"warning.png": {"is_ad": False, "issues": [issue("AI-005")]}})
        return compile_report(cfg, rules, screens=[shot], mode="policy", reviewer=reviewer)

    report = run()
    assert report["verdict"] == "PASS" and report["counts"]["REVIEW"] == 1
    assert report["findings"][0]["severity"] == "REVIEW" and report["ai_review"]["flags"] == 1
    rows = {p["id"]: p for a in report["coverage"]["areas"] for p in a["policies"]}
    assert rows["PRIV-DECEPTIVE"]["status"] == "review"
    assert "AI-005" in render_markdown(report)
    assert run(affects_verdict=True)["verdict"] == "WARN"


def stub_anthropic():
    """Stand-in for the anthropic package: only the exception names ClaudeReviewer relies on."""
    mod = types.ModuleType("anthropic")

    class AnthropicError(Exception):
        pass

    class APIConnectionError(AnthropicError):
        pass

    class APIStatusError(AnthropicError):
        def __init__(self, message="error", status_code=400):
            super().__init__(message)
            self.message, self.status_code = message, status_code

    mod.AnthropicError, mod.APIConnectionError, mod.APIStatusError = AnthropicError, APIConnectionError, APIStatusError
    for name in ("AuthenticationError", "PermissionDeniedError", "NotFoundError", "RateLimitError"):
        setattr(mod, name, type(name, (APIStatusError,), {}))
    return mod


class FakeClaudeClient:
    def __init__(self, response=None, error=None):
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self._response, self._error = response, error

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        if self._error:
            raise self._error
        return self._response


def claude_response(text, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="thinking", thinking=""),
                                                             SimpleNamespace(type="text", text=text)])


def test_claude_reviewer_request_shape_and_error_handling(tmp_path, monkeypatch):
    # Uses a stand-in for the SDK: this checks the reviewer's own logic, not the live API.
    stub = stub_anthropic()
    monkeypatch.setitem(sys.modules, "anthropic", stub)
    shot, = make_shots(tmp_path, "s.png")
    schema = ai_review.issues_schema(["AI-005"], with_is_ad=True)
    client = FakeClaudeClient(claude_response('{"issues": [], "is_ad": false}'))
    assert ClaudeReviewer(client=client).ask("Look at this", schema, image_path=shot) == {"issues": [], "is_ad": False}
    request = client.requests[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": schema}}
    image, text = request["messages"][0]["content"]
    assert image["source"]["media_type"] == "image/png" and base64.b64decode(image["source"]["data"]) == PNG
    assert text == {"type": "text", "text": "Look at this"}
    assert not {"temperature", "top_p", "thinking"} & set(request)

    def ask_with(**kw):
        with pytest.raises(ReviewError) as caught:
            ClaudeReviewer(client=FakeClaudeClient(**kw)).ask("x", schema)
        return caught.value

    assert ask_with(response=claude_response("", "refusal")).fatal is False
    assert "cut off" in str(ask_with(response=claude_response('{"iss', "max_tokens")))
    assert "not valid JSON" in str(ask_with(response=claude_response("Sure, here you go")))
    bad_key = ask_with(error=stub.AuthenticationError("bad key", 401))
    assert bad_key.fatal and "ANTHROPIC_API_KEY" in str(bad_key)
    assert ask_with(error=stub.APIStatusError("bad image", 400)).fatal is False    # one bad item must not stop the run
    assert ask_with(error=stub.APIStatusError("overloaded", 529)).fatal is True
    # With no key or sign-in the real SDK raises a plain TypeError before sending anything.
    no_login = ask_with(error=TypeError('"Could not resolve authentication method. Expected one of api_key, ..."'))
    assert no_login.fatal and "ant auth login" in str(no_login)
    assert ask_with(error=RuntimeError("surprise")).fatal is True                  # reported, never a crash


def test_claude_reviewer_with_the_real_sdk_against_a_local_server(tmp_path):
    """The installed anthropic SDK builds and parses the real request; a local fake server answers it.

    Nothing leaves this machine and no credentials are used. Skipped when the SDK is not installed.
    """
    anthropic = pytest.importorskip("anthropic")
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen, mode = {}, {"value": "ok"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.update(path=self.path, body=body, beta=self.headers.get("anthropic-beta"))
            if mode["value"] == "401":
                code, payload = 401, {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}
            else:
                code, payload = 200, {
                    "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
                    "content": [{"type": "thinking", "thinking": "", "signature": "sig"},
                                {"type": "text", "text": '{"issues": [{"rule": "AI-005", "confidence": "high", '
                                                         '"what": "Fake virus warning"}], "is_ad": false}'}],
                    "stop_reason": "refusal" if mode["value"] == "refusal" else "end_turn", "stop_sequence": None,
                    "usage": {"input_tokens": 10, "output_tokens": 5}}
            data = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = anthropic.Anthropic(api_key="local-test-only", max_retries=0,
                                     base_url=f"http://127.0.0.1:{server.server_address[1]}")
        shot, = make_shots(tmp_path, "s.png")
        schema = ai_review.issues_schema(["AI-005"], with_is_ad=True)
        answer = ClaudeReviewer(client=client).ask("Look at this", schema, image_path=shot)
        assert answer["issues"][0]["rule"] == "AI-005" and answer["is_ad"] is False
        body = seen["body"]
        assert seen["path"].startswith("/v1/messages") and "server-side-fallback-2026-07-01" in seen["beta"]
        assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
        assert body["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": schema}}
        assert [block["type"] for block in body["messages"][0]["content"]] == ["image", "text"]

        def failure(kind, with_client=client):
            mode["value"] = kind
            with pytest.raises(ReviewError) as caught:
                ClaudeReviewer(client=with_client).ask("x", schema)
            return caught.value

        assert failure("refusal").fatal is False
        assert failure("401").fatal and "ANTHROPIC_API_KEY" in str(failure("401"))
        offline = anthropic.Anthropic(api_key="local-test-only", max_retries=0, base_url="http://127.0.0.1:9")
        assert failure("ok", offline).fatal and "could not reach" in str(failure("ok", offline))
    finally:
        server.shutdown()
        server.server_close()


def test_ollama_reviewer_retries_once_while_the_model_loads():
    class Slow:
        def __init__(self, failures):
            self.failures, self.calls = failures, 0

        def generate(self, model, prompt, images=None, schema=None):
            self.calls += 1
            if self.calls <= self.failures:
                raise TimeoutError("timed out")
            return {"issues": []}

    client = Slow(1)
    assert OllamaReviewer(client, "vision", "text").ask("p", {}) == {"issues": []} and client.calls == 2
    with pytest.raises(ReviewError):
        OllamaReviewer(Slow(2), "vision", "text").ask("p", {})


class ModelsOllama(OllamaClient):
    def __init__(self, models):
        super().__init__("http://fake")
        self._listed = models

    def available(self):
        self._models = list(self._listed)
        return True


def test_ollama_falls_back_to_a_pulled_local_model_never_a_cloud_one():
    client = ModelsOllama(["glm-5.3-flash:cloud", "qwen3-vl:8b-instruct", "qwen2.5-coder:7b", "nomic-embed-text:latest"])
    assert client.resolve("llava", "vision")[0] == "qwen3-vl:8b-instruct"
    assert client.resolve("llama3.1", "text")[0] == "qwen2.5-coder:7b"
    assert client.resolve("qwen2.5-coder", "text") == ("qwen2.5-coder", None)
    model, note = ModelsOllama(["glm-5.3-flash:cloud"]).resolve("llama3.1", "text")
    assert model is None and "not pulled" in note
    # A cloud model is used only when the config names it.
    assert ModelsOllama(["glm-5.3-flash:cloud"]).resolve("glm-5.3-flash:cloud", "text")[0] == "glm-5.3-flash:cloud"


def test_make_reviewer_explains_why_ai_is_skipped(monkeypatch):
    assert make_reviewer({}, "off") == (None, ["AI review is off"])
    monkeypatch.setattr(ClaudeReviewer, "sdk_available", staticmethod(lambda: False))
    reviewer, notes = make_reviewer({}, "claude")
    assert reviewer is None and "pip install anthropic" in notes[0]
    reviewer, notes = make_reviewer({}, None, None)
    assert reviewer is None and "Ollama is not running" in notes[0]
    reviewer, notes = make_reviewer({}, "ollama", ModelsOllama(["glm-5.3-flash:cloud"]))
    assert reviewer is None and "ollama pull" in notes[0]
    monkeypatch.setattr(ClaudeReviewer, "sdk_available", staticmethod(lambda: True))
    reviewer, notes = make_reviewer({"ai_review": {"provider": "claude", "claude_effort": "low"}}, None)
    assert isinstance(reviewer, ClaudeReviewer) and (reviewer.model, reviewer.effort) == ("claude-opus-5-5", "low")
    reviewer, _notes = make_reviewer({}, "ollama", ModelsOllama(["qwen3-vl:8b-instruct"]))
    assert isinstance(reviewer, OllamaReviewer) and reviewer.vision_model == reviewer.text_model == "qwen3-vl:8b-instruct"


# ======================================================================================
# New deterministic checks
# ======================================================================================
def test_app_that_does_not_stay_open_is_reported(rules):
    crashed = {"launch": {"main_ui_at": None, "first_ad_at": None, "ad_before_main_ui": False,
                          "app_in_foreground": False, "end_screenshot": "end.png"}}
    found = evaluate_runtime(crashed, rules)
    assert [f["rule_id"] for f in found] == ["RUN-001"] and "crash" in found[0]["evidence"]
    healthy = {"launch": {"main_ui_at": 1.2, "first_ad_at": None, "ad_before_main_ui": False, "app_in_foreground": True}}
    assert evaluate_runtime(healthy, rules) == []


def test_kids_ads_must_be_closeable_after_five_seconds(rules, kids_config):
    kids = [f for f in evaluate_runtime(RUNTIME_EVENTS, rules, config=kids_config) if f["rule_id"] == "FAM-004"]
    assert len(kids) == 1 and "AdActivity" in kids[0]["evidence"]
    general = evaluate_runtime(RUNTIME_EVENTS, rules, config={"target_audience": "general"})
    assert "FAM-004" not in [f["rule_id"] for f in general]
    assert rules["rules"]["FAM-004"]["severity"] == "BLOCK"


def test_32bit_only_native_code_is_blocked(tmp_path, rules):
    def scan(*abis):
        apk = tmp_path / ("_".join(abis) + ".apk")
        with zipfile.ZipFile(apk, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("AndroidManifest.xml", build_axml(kids_manifest_tree(36)))
            for abi in abis:
                bits = 64 if abi in ("arm64-v8a", "x86_64") else 32
                zf.writestr(f"lib/{abi}/libmain.so", build_elf(0x4000, bits=bits) * 50)
        return [f["rule_id"] for f in analyze_static(extract_facts(apk, rules), load_config(None), rules)]

    assert "TECH-008" in scan("armeabi-v7a")
    assert "TECH-008" not in scan("armeabi-v7a", "arm64-v8a")
    assert "TECH-008" not in scan("arm64-v8a")


# ======================================================================================
# No-build mode: command line and web UI
# ======================================================================================
def test_cli_no_build_mode_checklist_round_trip(tmp_path):
    sample = str(ROOT / "examples" / "sample_app_config.json")
    checklist, out = tmp_path / "checklist.json", tmp_path / "out"

    def audit(*extra):
        code = cli.main(["--config", sample, "--no-llm", "--out", str(out), *extra])
        return code, json.loads((out / "compliance_report.json").read_text(encoding="utf-8"))

    code, report = audit("--listing", str(ROOT / "examples" / "sample_store_listing.json"),
                         "--write-checklist", str(checklist))
    assert code == 1 and report["mode"] == "policy" and [f["rule_id"] for f in report["findings"]] == ["LIST-010"]
    assert report["coverage"]["complete"] is False and report["coverage"]["counts"]["needs_answer"] > 0
    assert "provisional" in (out / "COMPLIANCE_REPORT.md").read_text(encoding="utf-8")

    doc = json.loads(checklist.read_text(encoding="utf-8"))
    for q in doc["answers"].values():
        q["answer"] = q["compliant_answer"]
    checklist.write_text(json.dumps(doc), encoding="utf-8")
    code, report = audit("--answers", str(checklist))
    cov = report["coverage"]
    assert code == 0 and report["findings"] == [] and cov["open_questions"] == 0 and cov["counts"]["ok"] > 0
    assert cov["complete"] is False and "static" in cov["missing_sources"]       # no build was scanned yet

    first = next(iter(doc["answers"]))
    doc["answers"][first]["answer"] = "no" if doc["answers"][first]["compliant_answer"] == "yes" else "yes"
    checklist.write_text(json.dumps(doc), encoding="utf-8")
    code, report = audit("--answers", str(checklist))
    assert code == 2 and [f["rule_id"] for f in report["findings"]] == [first]


def test_ui_checklist_listing_screens_and_no_build_job(ui):
    srv, call, ws = ui
    cfg = str(ROOT / "examples" / "sample_app_config.json")
    q = urllib.request.quote(cfg)
    status, state = call(f"/api/checklist?config={q}")
    assert status == 200 and state["answered"] == 0 and state["total"] == len(state["questions"]) > 20
    assert state["features"]["kids"]["derived"] is True and state["limits"]["title"] == 30
    first = state["questions"][0]["id"]

    status, state = call("/api/checklist", {"config": cfg, "features": {"ads": True, "ugc": True, "bogus": True},
                                            "answers": {first: "no"}})
    assert status == 200 and state["answered"] == 1 and state["features"]["ugc"]["value"] is True
    assert any(item["policy_id"] == "RC-UGC" for item in state["questions"])      # the questions follow the features
    assert (ws / "configs" / "sample_app_config.checklist.json").exists()
    status, again = call(f"/api/checklist?config={q}")
    assert again["answered"] == 1 and again["features"]["ugc"]["declared"] is True and "bogus" not in again["features"]

    status, saved = call("/api/listing", {"config": cfg, "listing": {
        "title": "#1 Animal Match", "short_description": "Match animals.", "full_description": "A matching game.",
        "contains_ads": True}})
    assert status == 200 and saved["saved"] is True
    status, up = call(f"/api/screens?config={q}&name=menu.png", PNG)
    assert status == 200 and up == {"name": "menu.png", "count": 1}
    status, err = call(f"/api/screens?config={q}&name=fake.png", b"MZ this is not an image")
    assert status == 400 and "not a valid image" in err["error"]
    status, err = call(f"/api/screens?config={q}&name=tool.exe", PNG)
    assert status == 400
    status, state = call(f"/api/checklist?config={q}")
    assert state["listing"]["title"] == "#1 Animal Match" and [s["name"] for s in state["screens"]] == ["menu.png"]

    status, job = call("/api/jobs", {"mode": "policy", "ai": "off", "config": cfg})
    assert status == 200
    deadline = time.time() + 60
    while time.time() < deadline:
        status, detail = call(f"/api/jobs/{job['id']}")
        if detail["status"] != "running":
            break
        time.sleep(0.3)
    assert detail["status"] == "done", detail["log"][-10:]
    report = detail["report"]
    assert report["mode"] == "policy" and report["verdict"] == "BLOCK" and report["coverage"]["complete"] is False
    assert {first, "LIST-003"} <= {f["rule_id"] for f in report["findings"]}

    status, _ = call("/api/screens/clear", {"config": cfg})
    status, state = call(f"/api/checklist?config={q}")
    assert status == 200 and state["screens"] == []
    status, saved = call("/api/listing", {"config": cfg, "listing": {}})
    assert saved == {"saved": False} and not (ws / "configs" / "sample_app_config.listing.json").exists()


# ======================================================================================
# Findings derived from the model's own description of a screenshot
# ======================================================================================
def saw(screen, close="not_applicable", price="not_applicable", issues=(), is_ad=False):
    return {"screen": screen, "close_control": close, "price": price, "is_ad": is_ad, "issues": list(issues)}


def review_one(shot, answer, features, ai=None, events=None):
    config = {"target_audience": "general", "features": features, "ai_review": ai or {}}
    profile = feature_profile(load_policy_map(), config)
    material = {"runtime_events": events} if events else {"screens": [shot]}
    return run_ai_review(FakeReviewer({Path(shot).name: answer}), config, profile, **material)["findings"]


def test_screenshot_schema_asks_for_a_description_before_the_issues():
    schema = ai_review.issues_schema(["AI-002"], with_is_ad=True, observe=True)
    assert list(schema["properties"]) == ["screen", "close_control", "price", "issues", "is_ad"]
    assert schema["required"] == list(schema["properties"])
    assert schema["properties"]["close_control"]["enum"] == ["clear", "hard_to_see", "none", "not_applicable"]
    assert list(ai_review.issues_schema(["AI-002"], with_is_ad=True)["properties"]) == ["issues", "is_ad"]
    assert list(ai_review.OBSERVE_SCHEMA["properties"]) == ["screen", "close_control", "price"]
    listing = ai_review.issues_schema(["AI-008"], with_is_ad=False, fields=["title"])
    assert list(listing["properties"]) == ["issues"]          # listing text has nothing to describe


@pytest.mark.parametrize("answer, expected", [
    (saw("full_screen_ad", close="none"), ["AI-002"]),
    (saw("full_screen_ad", close="hard_to_see"), ["AI-002"]),
    (saw("full_screen_ad", close="clear"), []),
    (saw("app_screen", close="none"), []),                     # only a full-screen ad needs a close control
    (saw("purchase_offer", price="none"), ["AI-007"]),
    (saw("purchase_offer", price="hard_to_see"), ["AI-007"]),
    (saw("purchase_offer", price="clear"), []),
    (saw("app_screen", price="none"), []),                     # an ordinary screen needs no price
    ({"issues": [], "is_ad": False}, []),                      # an answer without the description
])
def test_missing_close_button_and_missing_price_are_derived(tmp_path, answer, expected):
    shot = make_shots(tmp_path, "s.png")[0]
    findings = review_one(shot, answer, {"ads": True, "iap": True})
    assert [f["rule_id"] for f in findings] == expected
    assert all("AI confidence: medium" in f["evidence"] for f in findings)


def test_derived_findings_respect_features_confidence_and_do_not_duplicate(tmp_path):
    shot = make_shots(tmp_path, "s.png")[0]
    no_close = saw("full_screen_ad", close="none")
    # The model already reported it: one finding, the model's own wording.
    both = {**no_close, "issues": [issue("AI-002", what="The ad has no close button")]}
    findings = review_one(shot, both, {"ads": True})
    assert [f["rule_id"] for f in findings] == ["AI-002"]
    assert "The ad has no close button" in findings[0]["evidence"]
    # An app declared to have no ads is not asked about ads, so nothing is derived either.
    assert review_one(shot, no_close, {"ads": False}) == []
    # Derived findings are "medium" confidence: a stricter setting drops them.
    assert review_one(shot, no_close, {"ads": True}, ai={"min_confidence": "high"}) == []
    # A crawl screenshot already known to be an ad counts even if the model calls the screen something else.
    events = {"screens": [{"path": shot, "label": "ad", "is_ad": True, "ts": 1}]}
    findings = review_one(shot, saw("other", close="none"), {"ads": False}, events=events)
    assert [f["rule_id"] for f in findings] == ["AI-002"]


class TwoStepReviewer(FakeReviewer):
    """Like the local model: one question for problems, a second one that only describes the screen."""
    describe_separately = True

    def __init__(self, problems, description):
        super().__init__()
        self.problems, self.description = problems, description

    def ask(self, prompt, schema, image_path=None):
        describing = "issues" not in schema["properties"]
        self.calls.append(("describe" if describing else "problems", schema, prompt))
        answer = self.description if describing else self.problems
        if isinstance(answer, Exception):
            raise answer
        return answer


def two_step(shot, reviewer, features):
    config = {"target_audience": "general", "features": features}
    return run_ai_review(reviewer, config, feature_profile(load_policy_map(), config), screens=[shot])


def test_local_models_are_asked_two_short_questions_per_screenshot(tmp_path):
    shot = make_shots(tmp_path, "s.png")[0]
    described = {"screen": "full_screen_ad", "close_control": "none", "price": "not_applicable"}
    reviewer = TwoStepReviewer({"issues": [issue("AI-003", what="A casino ad")], "is_ad": True}, described)
    result = two_step(shot, reviewer, {"ads": True})
    assert [c[0] for c in reviewer.calls] == ["problems", "describe"]
    problems_schema, problems_prompt = reviewer.calls[0][1], reviewer.calls[0][2]
    assert list(problems_schema["properties"]) == ["issues", "is_ad"] and "Step 1" not in problems_prompt
    assert reviewer.calls[1][1] == ai_review.OBSERVE_SCHEMA and "close_control" in reviewer.calls[1][2]
    assert sorted(f["rule_id"] for f in result["findings"]) == ["AI-002", "AI-003"]

    # Nothing to describe when neither ads nor purchases apply: one question only.
    reviewer = TwoStepReviewer({"issues": [], "is_ad": False}, described)
    assert two_step(shot, reviewer, {"ads": False, "iap": False})["findings"] == []
    assert [c[0] for c in reviewer.calls] == ["problems"]

    # If the description fails, the problems already found are kept and the gap is reported.
    reviewer = TwoStepReviewer({"issues": [issue("AI-003", what="A casino ad")], "is_ad": True}, ReviewError("timed out"))
    result = two_step(shot, reviewer, {"ads": True})
    assert [f["rule_id"] for f in result["findings"]] == ["AI-003"]
    assert any("missing close button or price failed" in note for note in result["notes"])
    assert result["summary"]["screens_reviewed"] == 1

    # A reviewer that answers in one go (Claude) gets one combined question.
    one_go = FakeReviewer({"s.png": saw("full_screen_ad", close="none")})
    assert [f["rule_id"] for f in two_step(shot, one_go, {"ads": True})["findings"]] == ["AI-002"]
    assert len(one_go.calls) == 1 and "Step 1" in one_go.calls[0][2]
    assert list(one_go.calls[0][1]["properties"])[:3] == ["screen", "close_control", "price"]
    assert OllamaReviewer.describe_separately and not getattr(ClaudeReviewer, "describe_separately", False)


def test_ollama_is_given_the_schema_and_old_servers_still_work():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body["format"])
            old_server = self.server.old and isinstance(body["format"], dict)
            data = json.dumps({"error": "invalid format"} if old_server else {"response": '{"issues": []}'}).encode()
            self.send_response(400 if old_server else 200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.old = False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client = OllamaClient(f"http://127.0.0.1:{server.server_port}", 10)
        schema = ai_review.issues_schema(["AI-002"], with_is_ad=True)
        assert client.generate("m", "p", schema=schema) == {"issues": []} and seen == [schema]
        assert client.generate("m", "p") == {"issues": []} and seen[-1] == "json"
        server.old, seen[:] = True, []
        assert client.generate("m", "p", schema=schema) == {"issues": []}
        assert seen == [schema, "json"]                       # refused once, then asked the old way
    finally:
        server.shutdown()
        server.server_close()


# ======================================================================================
# AI reviewer benchmark (tools/benchmark_ai.py): scoring only, no model involved
# ======================================================================================
def test_benchmark_scoring_counts_hits_misses_and_false_alarms():
    sys.path.insert(0, str(ROOT / "tools"))
    import benchmark_ai

    def row(item_id, accept, flagged, failed=False):
        return {"id": item_id, "shows": item_id, "accept": accept, "flagged": flagged, "failed": failed, "seconds": 10.0}

    rows = [row("bad_right", ["AI-005"], ["AI-005"]), row("bad_wrong_rule", ["AI-002"], ["AI-004"]),
            row("bad_missed", ["AI-007"], []), row("bad_no_answer", ["AI-001"], [], failed=True),
            row("clean_ok", [], []), row("clean_flagged", [], ["AI-001"])]
    result = benchmark_ai.score(rows)
    assert (result["violations"], result["caught"], result["right_rule"]) == (3, 2, 1)   # the failed one is not scored
    assert result["missed"] == ["bad_missed"] and result["wrong_rule_only"] == ["bad_wrong_rule"]
    assert result["clean"] == 2 and result["false_alarms"] == ["clean_flagged"]
    assert result["no_answer"] == 1 and result["avg_seconds"] == 10.0
    table = benchmark_ai.markdown({"reviewer": "test", "date": "today", "screens": {"rows": rows, "score": result},
                                   "listings": {"rows": [], "score": benchmark_ai.score([])}})
    assert "**2 of 3**" in table and "FALSE ALARM" in table and "MISSED" in table and "no answer" in table
    ids = [scene[0] for scene in benchmark_ai.SCENES]
    assert len(ids) == len(set(ids)) == 32 and sum(1 for scene in benchmark_ai.SCENES if not scene[4]) == 12
    held = [scene[0] for scene in benchmark_ai.HOLDOUT]
    assert len(held) == len(set(held)) == 8 and not set(held) & set(ids)
    assert sum(1 for scene in benchmark_ai.HOLDOUT if not scene[4]) == 4     # half of them are clean
