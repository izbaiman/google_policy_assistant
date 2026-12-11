# Google Play Pre-Flight Compliance Report

**Verdict: ⛔ BLOCK**  
App: `net.minetest.minetest` · audience **general** · rating **Everyone**  
Mode: static · Generated: 2026-12-11T05:29:02+00:00 · Rulebook 2026.12 · AI: rule-only

| BLOCK | WARN | INFO |
|---|---|---|
| 1 | 0 | 0 |

## Findings

| # | Severity | Rule | Title | Evidence |
|---|---|---|---|---|
| 1 | BLOCK | DS-003 | Privacy policy URL missing | app_config.json has no privacy_policy_url |

## Remediation

### 1. [BLOCK] DS-003: Privacy policy URL missing

- **Evidence:** app_config.json has no privacy_policy_url
- **Policy:** User Data policy: privacy policy requirement
- **Fix:** Add a public, non-PDF privacy policy URL in Play Console and inside the app.

## Static scan

- Input: `test_apks/luanti/net.minetest.minetest_5180001.apk`
- Package: `net.minetest.minetest` version 5.18.1
- minSdk 21 · targetSdk 36
- Engines: none detected
- SDKs: none detected
- Permissions (3): `android.permission.INTERNET`, `android.permission.POST_NOTIFICATIONS`, `net.minetest.minetest.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`
- 16 KB page alignment: 8 .so checked, 0 64-bit misaligned, 0 unverified
- 16 KB zip alignment: all .so compressed (not applicable)

---
_Automated pre-flight check. It reduces, but does not remove, the need for manual policy review. Verify against the current Play Console Policy Center._
