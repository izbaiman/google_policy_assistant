# Google Play Pre-Flight Compliance Report

**Verdict: ✅ PASS**  
App: `net.minetest.minetest` · audience **general** · rating **Everyone**  
Mode: policy · Generated: 2026-12-11T06:07:01+00:00 · Rulebook 2026.12.2 · AI: ollama

| BLOCK | WARN | AI review | INFO |
|---|---|---|---|
| 0 | 0 | 1 | 0 |

**Policy coverage:** 37 policies: 0 OK, 2 with findings, 21 need your answer, 1 not checked yet, 13 not applicable. **Coverage is incomplete, so this verdict is provisional.**

## AI summary (advisory)

The app contains a fake system warning, which is misleading and could be considered a review risk. The developer should remove this warning to ensure the app's integrity and user trust.

## Findings

| # | Severity | Rule | Title | Evidence |
|---|---|---|---|---|
| 1 | REVIEW | AI-005 | Screen may be deceptive (fake warning, fake prize or misleading claim) | The screenshot shows a fake system warning claiming the phone has viruses and battery damage, which is misleading. (AI confidence: high; 01_fake_warning.png) |

## Remediation

### 1. [REVIEW] AI-005: Screen may be deceptive (fake warning, fake prize or misleading claim)

- **Evidence:** The screenshot shows a fake system warning claiming the phone has viruses and battery damage, which is misleading. (AI confidence: high; 01_fake_warning.png)
- **Policy:** Deceptive Behavior policy
- **Fix:** Remove fake system messages, fake rewards and claims the app cannot deliver.
- **AI suggestion (advisory):** Remove the fake system warning from the app. Ensure that any system dialogs or notifications are genuine and not misleading.
- **AI assessment (advisory):** This is likely a real review risk. Verify manually by checking the app's system dialogs and notifications to ensure they are accurate and not deceptive.
- **Screenshot (your screenshot: The screenshot shows a fake system warning claiming the phone has viruses and battery damage, which is misleading.):** `test_apks\ai_demo\shots\01_fake_warning.png`

## Policy coverage

Every Google Play policy area, and what this audit could say about it.

| Area | Policy | Status | Detail |
|---|---|---|---|
| Restricted Content | Child Endangerment | Needs your answer | 1 question(s) unanswered. Checked by: AI screenshot review |
| Restricted Content | Inappropriate Content | Needs your answer | 2 question(s) unanswered. Checked by: AI screenshot review |
| Restricted Content | Financial Services | Not applicable | Not applicable: The app offers loans, trading, crypto or other financial services: no |
| Restricted Content | Real-Money Gambling, Games and Contests | Not applicable | Not applicable: The app has real-money gambling, betting or paid contests: no |
| Restricted Content | Illegal Activities | Needs your answer | 1 question(s) unanswered |
| Restricted Content | User Generated Content | Needs your answer | 3 question(s) unanswered |
| Restricted Content | Health Content and Services | Not applicable | Not applicable: The app has health, medical or fitness features: no |
| Restricted Content | Blockchain-based Content | Not applicable | Not applicable: The app offers loans, trading, crypto or other financial services: no |
| Restricted Content | AI-Generated Content | Not applicable | Not applicable: The app generates content with AI (chatbot, image or voice generation): no |
| Restricted Content | Age-Restricted Content and Functionality | Not applicable | Not applicable: The app has dating, social networking, or chat with strangers: no |
| Impersonation and Intellectual Property | Impersonation | Needs your answer | 1 question(s) unanswered. Checked by: AI screenshot review. AI review not run |
| Impersonation and Intellectual Property | Intellectual Property | Needs your answer | 2 question(s) unanswered. Checked by: AI screenshot review |
| Privacy, Deception and Device Abuse | User Data | Needs your answer | 3 question(s) unanswered. Needs: build scan, network capture. Checked by: app config |
| Privacy, Deception and Device Abuse | Permissions and APIs that Access Sensitive Information | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Privacy, Deception and Device Abuse | Device and Network Abuse | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Privacy, Deception and Device Abuse | Deceptive Behavior | AI flagged: review | Findings: AI-005. 2 question(s) unanswered. Checked by: AI screenshot review |
| Privacy, Deception and Device Abuse | Misrepresentation | Needs your answer | 1 question(s) unanswered |
| Privacy, Deception and Device Abuse | Target API Level and technical requirements | Not checked yet | Needs: build scan |
| Privacy, Deception and Device Abuse | SDK Requirements | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Monetization and Ads | Payments | Not applicable | Not applicable: The app sells digital goods, content or virtual currency: no |
| Monetization and Ads | Subscriptions | Not applicable | Not applicable: The app offers subscriptions: no |
| Monetization and Ads | Ads | Not applicable | Not applicable: The app shows ads: no |
| Monetization and Ads | Families Ads and Monetization | Not applicable | Not applicable: The target audience includes children under 13: no; The app shows ads: no |
| Store Listing and Promotion | App Promotion | Needs your answer | 1 question(s) unanswered |
| Store Listing and Promotion | Metadata | Needs your answer | 1 question(s) unanswered. Needs: store listing check. AI review not run |
| Store Listing and Promotion | User Ratings, Reviews and Installs | Needs your answer | 1 question(s) unanswered |
| Store Listing and Promotion | Content Ratings | Needs your answer | 1 question(s) unanswered. Needs: network capture. Checked by: AI screenshot review |
| Store Listing and Promotion | News | Not applicable | Not applicable: The app presents itself as a news app: no |
| Spam, Functionality and User Experience | Spam | Needs your answer | 2 question(s) unanswered. Needs: emulator crawl |
| Spam, Functionality and User Experience | Minimum Functionality | Needs your answer | 1 question(s) unanswered. Needs: emulator crawl |
| Malware and Mobile Unwanted Software | Malware | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Malware and Mobile Unwanted Software | Mobile Unwanted Software | AI flagged: review | Findings: AI-005. 1 question(s) unanswered. Checked by: AI screenshot review |
| Families | Families Policy Requirements | Not applicable | Not applicable: The target audience includes children under 13: no |
| Families | Families Self-Certified Ads SDK Program | Not applicable | Not applicable: The target audience includes children under 13: no; The app shows ads: no |
| Other Programs | Wear OS, Android TV, Android Auto and other form factors | Needs your answer | 1 question(s) unanswered |
| Play Console requirements | App content declarations | Needs your answer | 1 question(s) unanswered |
| Play Console requirements | Developer account requirements | Needs your answer | 2 question(s) unanswered |

### Questions only you can answer

Answer with `--ask`, or fill in a checklist file (`--write-checklist`, then `--answers`).

- `SELF-RC-01` (Child Endangerment): Is the app free of any content that sexualises minors, and free of adult themes if it appeals to children?
- `SELF-RC-02` (Inappropriate Content): Is the app free of sexual content, graphic or gratuitous violence, hate speech, terrorist content, bullying and self-harm content?
- `SELF-RC-03` (Inappropriate Content): Is the app free of features that sell or help buy weapons, explosives, illegal drugs, tobacco, vapes or alcohol?
- `SELF-RC-07` (Illegal Activities): Is the app free of content or features that facilitate illegal activities (for example selling prescription drugs without a prescription, or instructions for crimes)?
- `SELF-RC-08` (User Generated Content): Must users accept your terms of use or content policy before they can create or upload content?
- `SELF-RC-09` (User Generated Content): Can users report objectionable content and users, and block other users, from inside the app?
- `SELF-RC-10` (User Generated Content): Do you moderate user content and act on reports (remove content, ban abusive users)?
- `SELF-IMP-01` (Impersonation): Are the app name, icon, developer name and listing free of anything that implies it comes from or is endorsed by a company, developer or government body that has not authorised it?
- `SELF-IP-01` (Intellectual Property): Do you own, or have documented permission for, every character, image, sound, music track, video, font and trademark in the app and its listing?
- `SELF-IP-02` (Intellectual Property): Is the app free of features that help users infringe copyright (for example downloading from streaming services without permission)?
- `SELF-PRIV-01` (User Data): Does the Data safety form in Play Console match everything your app and its SDKs collect and share?
- `SELF-PRIV-02` (User Data): Before collecting personal or sensitive data in a way users would not expect, does the app show a prominent in-app disclosure and ask for consent?
- `SELF-PRIV-03` (User Data): Is the privacy policy linked inside the app as well as in the store listing?
- `SELF-PRIV-05` (Permissions and APIs that Access Sensitive Information): Does the app request only permissions needed for features the user can see, at the moment the feature is used?
- `SELF-PRIV-06` (Device and Network Abuse): Does the app avoid downloading executable code (dex, native libraries, scripts that change app behaviour) from anywhere other than Google Play?
- `SELF-PRIV-07` (Deceptive Behavior): Does the app do exactly what its listing says, with no hidden features and no claims it cannot deliver?
- `SELF-PRIV-08` (Deceptive Behavior): Is the app free of fake system messages, fake virus or battery warnings, and fake prize or reward claims?
- `SELF-PRIV-09` (Misrepresentation): Do the developer account and listing state accurately who you are and what the app is for?
- `SELF-PRIV-10` (SDK Requirements): Have you checked that every third-party SDK in the app follows Play policy and does not sell or misuse user data?
- `SELF-STORE-01` (App Promotion): Is the app promoted only through honest channels: no misleading ads, no pages that redirect to Google Play without a user action, no unsolicited SMS?
- `SELF-STORE-02` (Metadata): Do the screenshots and video show the real in-app experience, without misleading edits?
- `SELF-STORE-03` (User Ratings, Reviews and Installs): Do you avoid rewarding users for ratings or reviews, buying reviews, and using install-boosting services?
- `SELF-STORE-04` (Content Ratings): Have you answered the content rating questionnaire accurately, and repeated it after any change to the app's content?
- `SELF-SPAM-01` (Spam): Is the app meaningfully different from other apps on Google Play, including your own (not a template or reskin of the same app)?
- `SELF-SPAM-02` (Spam): Does the app offer more than a wrapper around a website you do not own, or a page of affiliate links?
- `SELF-FUNC-01` (Minimum Functionality): Does the release build install, open and work without crashes or freezes on recent Android versions?
- `SELF-MAL-01` (Malware): Does all code in the build, including SDKs, come from sources you trust, with no hidden data collection, premium SMS or behaviour hidden from the user?
- `SELF-MAL-02` (Mobile Unwanted Software): Is the app free of hidden or auto-clicked ads, and free of screens that imitate the Android system or other apps?
- `SELF-OTHER-01` (Wear OS, Android TV, Android Auto and other form factors): If you distribute for Wear OS, Android TV, Android Auto or another form factor: have you checked that programme's extra requirements?
- `SELF-CON-01` (App content declarations): Have you completed every declaration under Play Console > App content: privacy policy, ads, app access, content rating, target audience, data safety, financial features and health apps (plus news and government apps if they apply)?
- `SELF-CON-02` (Developer account requirements): If your personal developer account was created after 13 November 2023: have you run a closed test with at least 12 testers for 14 days in a row?
- `SELF-CON-03` (Developer account requirements): If this is a financial, health or medical, VPN or government app: is it published from an organisation developer account?

### Checks that did not run

- give your store listing (`--listing store_listing.json`)
- capture network traffic (`--mode dynamic` or `full` with the proxy)
- run the emulator crawl (`--mode dynamic` or `full`)
- scan a build (`--mode static` with an .apk or .aab)

## AI review (advisory)

- Reviewer: Ollama (qwen3-vl:8b-instruct)
- Screenshots reviewed: 2 (failed 0, not reviewed 0)
- Listing text reviewed: no
- Items flagged for a person to check: 1

## Notes

- text model 'llama3.1' is not pulled; using 'qwen2.5-coder:7b'

---
_Automated pre-flight check. Scan results are facts about the build; checklist results are only as accurate as your answers; AI review items are suggestions for a person to check. Google's reviewers make the final call. Verify against the current Play Console Policy Center._
