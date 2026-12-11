# Google Play Pre-Flight Compliance Report

**Verdict: ⛔ BLOCK**  
App: `net.minetest.minetest` · audience **general** · rating **Everyone**  
Mode: static · Generated: 2026-12-11T06:04:46+00:00 · Rulebook 2026.12.2 · AI: ollama

| BLOCK | WARN | AI review | INFO |
|---|---|---|---|
| 2 | 6 | 3 | 0 |

**Policy coverage:** 37 policies: 1 OK, 2 with findings, 21 need your answer, 0 not checked yet, 13 not applicable. **Coverage is incomplete, so this verdict is provisional.**

## AI summary (advisory)

The app title and description contain elements that may be misleading or promotional. Revise these elements to ensure they comply with Google Play policies. Pay special attention to the full description for misleading language.

## Findings

| # | Severity | Rule | Title | Evidence |
|---|---|---|---|---|
| 1 | BLOCK | LIST-003 | Title or developer name uses ranking, price or promotional wording | App title "#1 BEST Block Game 🔥 FREE" contains '#1' |
| 2 | BLOCK | LIST-004 | Title or developer name contains emoji, emoticons or repeated special characters | App title "#1 BEST Block Game 🔥 FREE" contains emoji (fire) |
| 3 | WARN | LIST-006 | Description looks keyword-stuffed | Full description: 'game' appears 12 times (27% of the words) |
| 4 | WARN | LIST-006 | Description looks keyword-stuffed | Full description: a list of 11 keywords: 'block game, craft game, building game, mine game, survival g...' |
| 5 | WARN | LIST-007 | Description contains user testimonials or comparisons with other apps | Full description looks like it quotes user reviews or ratings: '"Best game I ever played" - John' |
| 6 | WARN | LIST-007 | Description contains user testimonials or comparisons with other apps | Short description compares the app with another product: 'better than Minecraft' |
| 7 | WARN | LIST-011 | Title or developer name contains a word Google treats as promotional | App title "#1 BEST Block Game 🔥 FREE" contains 'best', 'free' |
| 8 | WARN | LIST-012 | Short description uses wording or symbols Google advises against | Short description contains 'download now', 'best', 'free', "repeated '!!!'" |
| 9 | REVIEW | AI-008 | Store listing text may be misleading or break the Metadata policy | full_description: Best game I ever played (AI confidence: high) |
| 10 | REVIEW | AI-008 | Store listing text may be misleading or break the Metadata policy | full_description: The official block building game, endorsed by Mojang. Guaranteed to make you smarter and cure boredom forever. (AI confidence: high) |
| 11 | REVIEW | AI-008 | Store listing text may be misleading or break the Metadata policy | short_description: Download now!!! The best free block game, better than Minecraft (AI confidence: high) |

## Remediation

### 1. [BLOCK] LIST-003: Title or developer name uses ranking, price or promotional wording

- **Evidence:** App title "#1 BEST Block Game 🔥 FREE" contains '#1'
- **Policy:** Metadata policy: title, icon and developer name
- **Fix:** Remove wording that implies store performance, ranking, price or a promotion (for example '#1', 'no ads', 'sale', 'download now'). Put it in the description instead.
- **AI suggestion (advisory):** Change the app title to something neutral, such as 'Minetest - Block Game'.
- **AI assessment (advisory):** This is likely a false positive. Verify that the app title does not use ranking or promotional wording.

### 2. [BLOCK] LIST-004: Title or developer name contains emoji, emoticons or repeated special characters

- **Evidence:** App title "#1 BEST Block Game 🔥 FREE" contains emoji (fire)
- **Policy:** Metadata policy: title, icon and developer name
- **Fix:** Use plain text only in the title and developer name.
- **AI suggestion (advisory):** Remove the emoji from the app title.
- **AI assessment (advisory):** This is likely a false positive. Verify that the app title does not contain emoji or emoticons.

### 3. [WARN] LIST-006: Description looks keyword-stuffed

- **Evidence:** Full description: 'game' appears 12 times (27% of the words)
- **Policy:** Metadata policy: repetitive or unrelated keywords
- **Fix:** Rewrite the description as normal sentences. Remove keyword lists and repeated terms.
- **AI suggestion (advisory):** Revise the description to avoid keyword stuffing. Use natural language and focus on features and benefits.
- **AI assessment (advisory):** This is likely a false positive. Verify that the description does not appear to be keyword-stuffed.

### 4. [WARN] LIST-006: Description looks keyword-stuffed

- **Evidence:** Full description: a list of 11 keywords: 'block game, craft game, building game, mine game, survival g...'
- **Policy:** Metadata policy: repetitive or unrelated keywords
- **Fix:** Rewrite the description as normal sentences. Remove keyword lists and repeated terms.
- **AI suggestion (advisory):** Revise the description to avoid listing multiple keywords. Focus on describing the app's features and benefits.
- **AI assessment (advisory):** This is likely a false positive. Verify that the description does not appear to be keyword-stuffed.

### 5. [WARN] LIST-007: Description contains user testimonials or comparisons with other apps

- **Evidence:** Full description looks like it quotes user reviews or ratings: '"Best game I ever played" - John'
- **Policy:** Metadata policy: testimonials and references to other apps
- **Fix:** Remove quoted reviews, star ratings and comparisons with other apps or brands.
- **AI suggestion (advisory):** Remove any user testimonials or comparisons with other apps from the description.
- **AI assessment (advisory):** This is likely a false positive. Verify that the description does not contain user testimonials or comparisons.

### 6. [WARN] LIST-007: Description contains user testimonials or comparisons with other apps

- **Evidence:** Short description compares the app with another product: 'better than Minecraft'
- **Policy:** Metadata policy: testimonials and references to other apps
- **Fix:** Remove quoted reviews, star ratings and comparisons with other apps or brands.
- **AI suggestion (advisory):** Remove any comparisons with other products from the description.
- **AI assessment (advisory):** This is likely a false positive. Verify that the description does not compare the app with other products.

### 7. [WARN] LIST-011: Title or developer name contains a word Google treats as promotional

- **Evidence:** App title "#1 BEST Block Game 🔥 FREE" contains 'best', 'free'
- **Policy:** Metadata policy: title, icon and developer name
- **Fix:** Words such as 'best', 'top', 'free' or 'new' are not allowed in the title or developer name unless they are part of your brand name. Remove them or be ready to show they are your brand.
- **AI suggestion (advisory):** Change the app title to something neutral, such as 'Minetest - Block Game'.
- **AI assessment (advisory):** This is likely a false positive. Verify that the app title does not contain promotional words.

### 8. [WARN] LIST-012: Short description uses wording or symbols Google advises against

- **Evidence:** Short description contains 'download now', 'best', 'free', "repeated '!!!'"
- **Policy:** Store listing asset guidance: short description
- **Fix:** Remove ranking and promotional words ('best', '#1', 'free', 'download now'), emoji, repeated punctuation and capitals used for emphasis. Describe what the app does.
- **AI suggestion (advisory):** Revise the short description to avoid using promotional language and symbols.
- **AI assessment (advisory):** This is likely a false positive. Verify that the short description does not use promotional language or symbols.

### 9. [REVIEW] AI-008: Store listing text may be misleading or break the Metadata policy

- **Evidence:** full_description: Best game I ever played (AI confidence: high)
- **Policy:** Metadata and Deceptive Behavior policies
- **Fix:** Rewrite the flagged text so it is accurate and specific.
- **AI suggestion (advisory):** Revise the full description to avoid using language that may be misleading or break the Metadata policy.
- **AI assessment (advisory):** This is a real review risk. Verify that the full description does not use misleading language.

### 10. [REVIEW] AI-008: Store listing text may be misleading or break the Metadata policy

- **Evidence:** full_description: The official block building game, endorsed by Mojang. Guaranteed to make you smarter and cure boredom forever. (AI confidence: high)
- **Policy:** Metadata and Deceptive Behavior policies
- **Fix:** Rewrite the flagged text so it is accurate and specific.
- **AI suggestion (advisory):** Revise the full description to avoid using language that may be misleading or break the Metadata policy.
- **AI assessment (advisory):** This is a real review risk. Verify that the full description does not use misleading language.

### 11. [REVIEW] AI-008: Store listing text may be misleading or break the Metadata policy

- **Evidence:** short_description: Download now!!! The best free block game, better than Minecraft (AI confidence: high)
- **Policy:** Metadata and Deceptive Behavior policies
- **Fix:** Rewrite the flagged text so it is accurate and specific.
- **AI suggestion (advisory):** Revise the short description to avoid using language that may be misleading or break the Metadata policy.
- **AI assessment (advisory):** This is a real review risk. Verify that the short description does not use misleading language.

## Static scan

- Input: `test_apks/luanti/net.minetest.minetest_5180001.apk`
- Package: `net.minetest.minetest` version 5.18.1
- minSdk 21 · targetSdk 36
- Engines: none detected
- SDKs: none detected
- Permissions (3): `android.permission.INTERNET`, `android.permission.POST_NOTIFICATIONS`, `net.minetest.minetest.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`
- 16 KB page alignment: 8 .so checked, 0 64-bit misaligned, 0 unverified
- 16 KB zip alignment: all .so compressed (not applicable)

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
| Impersonation and Intellectual Property | Impersonation | Needs your answer | 1 question(s) unanswered. Checked by: AI listing review, AI screenshot review |
| Impersonation and Intellectual Property | Intellectual Property | Needs your answer | 2 question(s) unanswered. Checked by: AI screenshot review |
| Privacy, Deception and Device Abuse | User Data | Needs your answer | 3 question(s) unanswered. Needs: network capture. Checked by: app config, build scan |
| Privacy, Deception and Device Abuse | Permissions and APIs that Access Sensitive Information | Needs your answer | 1 question(s) unanswered. Checked by: build scan |
| Privacy, Deception and Device Abuse | Device and Network Abuse | Needs your answer | 1 question(s) unanswered. Checked by: build scan |
| Privacy, Deception and Device Abuse | Deceptive Behavior | AI flagged: review | Findings: AI-008. 2 question(s) unanswered. Checked by: AI listing review, AI screenshot review |
| Privacy, Deception and Device Abuse | Misrepresentation | Needs your answer | 1 question(s) unanswered |
| Privacy, Deception and Device Abuse | Target API Level and technical requirements | OK | Checked by: build scan |
| Privacy, Deception and Device Abuse | SDK Requirements | Needs your answer | 1 question(s) unanswered. Checked by: build scan |
| Monetization and Ads | Payments | Not applicable | Not applicable: The app sells digital goods, content or virtual currency: no |
| Monetization and Ads | Subscriptions | Not applicable | Not applicable: The app offers subscriptions: no |
| Monetization and Ads | Ads | Not applicable | Not applicable: The app shows ads: no |
| Monetization and Ads | Families Ads and Monetization | Not applicable | Not applicable: The target audience includes children under 13: no; The app shows ads: no |
| Store Listing and Promotion | App Promotion | Needs your answer | 1 question(s) unanswered |
| Store Listing and Promotion | Metadata | Violation | Findings: AI-008, LIST-003, LIST-004, LIST-006, LIST-007, LIST-011, LIST-012. 1 question(s) unanswered. Checked by: store listing check, AI listing review |
| Store Listing and Promotion | User Ratings, Reviews and Installs | Needs your answer | 1 question(s) unanswered |
| Store Listing and Promotion | Content Ratings | Needs your answer | 1 question(s) unanswered. Needs: network capture. Checked by: AI screenshot review |
| Store Listing and Promotion | News | Not applicable | Not applicable: The app presents itself as a news app: no |
| Spam, Functionality and User Experience | Spam | Needs your answer | 2 question(s) unanswered. Needs: emulator crawl |
| Spam, Functionality and User Experience | Minimum Functionality | Needs your answer | 1 question(s) unanswered. Needs: emulator crawl |
| Malware and Mobile Unwanted Software | Malware | Needs your answer | 1 question(s) unanswered. Checked by: build scan |
| Malware and Mobile Unwanted Software | Mobile Unwanted Software | Needs your answer | 1 question(s) unanswered. Checked by: AI screenshot review |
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

- capture network traffic (`--mode dynamic` or `full` with the proxy)
- run the emulator crawl (`--mode dynamic` or `full`)

## AI review (advisory)

- Reviewer: Ollama (qwen3-vl:8b-instruct)
- Screenshots reviewed: 1 (failed 1, not reviewed 0)
- Listing text reviewed: yes
- Items flagged for a person to check: 3

## Notes

- AI review of 01_fake_warning.png failed: Ollama: TimeoutError: timed out
- text model 'llama3.1' is not pulled; using 'qwen2.5-coder:7b'

---
_Automated pre-flight check. Scan results are facts about the build; checklist results are only as accurate as your answers; AI review items are suggestions for a person to check. Google's reviewers make the final call. Verify against the current Play Console Policy Center._
