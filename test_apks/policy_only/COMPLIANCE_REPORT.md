# Google Play Pre-Flight Compliance Report

**Verdict: ✅ PASS**  
App: `com.example.kidsgame` · audience **kids** · rating **Everyone**  
Mode: policy · Generated: 2026-12-11T06:35:18+00:00 · Rulebook 2026.12.2 · AI: ollama

| BLOCK | WARN | AI review | INFO |
|---|---|---|---|
| 0 | 0 | 0 | 0 |

**Policy coverage:** 37 policies: 0 OK, 0 with findings, 25 need your answer, 2 not checked yet, 10 not applicable. **Coverage is incomplete, so this verdict is provisional.**

## Findings

No policy issues detected by the enabled checks.

## Policy coverage

Every Google Play policy area, and what this audit could say about it.

| Area | Policy | Status | Detail |
|---|---|---|---|
| Restricted Content | Child Endangerment | Needs your answer | 1 question(s) unanswered. AI review not run |
| Restricted Content | Inappropriate Content | Needs your answer | 2 question(s) unanswered. AI review not run |
| Restricted Content | Financial Services | Not applicable | Not applicable, because this is not true for your app: The app offers loans, trading, crypto or other financial services (your answer) |
| Restricted Content | Real-Money Gambling, Games and Contests | Not applicable | Not applicable, because this is not true for your app: The app has real-money gambling, betting or paid contests (your answer) |
| Restricted Content | Illegal Activities | Needs your answer | 1 question(s) unanswered |
| Restricted Content | User Generated Content | Not applicable | Not applicable, because this is not true for your app: Users can post or share content that other users see (your answer) |
| Restricted Content | Health Content and Services | Not applicable | Not applicable, because this is not true for your app: The app has health, medical or fitness features (your answer) |
| Restricted Content | Blockchain-based Content | Not applicable | Not applicable, because this is not true for your app: The app offers loans, trading, crypto or other financial services (your answer) |
| Restricted Content | AI-Generated Content | Not applicable | Not applicable, because this is not true for your app: The app generates content with AI (chatbot, image or voice generation) (your answer) |
| Restricted Content | Age-Restricted Content and Functionality | Not applicable | Not applicable, because this is not true for your app: The app has dating, social networking, or chat with strangers (your answer) |
| Impersonation and Intellectual Property | Impersonation | Needs your answer | 1 question(s) unanswered. AI review not run |
| Impersonation and Intellectual Property | Intellectual Property | Needs your answer | 2 question(s) unanswered. AI review not run |
| Privacy, Deception and Device Abuse | User Data | Needs your answer | 3 question(s) unanswered. Needs: build scan, network capture. Checked by: app config |
| Privacy, Deception and Device Abuse | Permissions and APIs that Access Sensitive Information | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Privacy, Deception and Device Abuse | Device and Network Abuse | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Privacy, Deception and Device Abuse | Deceptive Behavior | Needs your answer | 2 question(s) unanswered. AI review not run |
| Privacy, Deception and Device Abuse | Misrepresentation | Needs your answer | 1 question(s) unanswered |
| Privacy, Deception and Device Abuse | Target API Level and technical requirements | Not checked yet | Needs: build scan |
| Privacy, Deception and Device Abuse | SDK Requirements | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Monetization and Ads | Payments | Not applicable | Not applicable, because this is not true for your app: The app sells digital goods, content or virtual currency (your answer) |
| Monetization and Ads | Subscriptions | Not applicable | Not applicable, because this is not true for your app: The app offers subscriptions (your answer) |
| Monetization and Ads | Ads | Needs your answer | 5 question(s) unanswered. Needs: emulator crawl, network capture, build scan, store listing check. AI review not run |
| Monetization and Ads | Families Ads and Monetization | Needs your answer | 2 question(s) unanswered. Needs: build scan, network capture, emulator crawl. AI review not run |
| Store Listing and Promotion | App Promotion | Needs your answer | 1 question(s) unanswered |
| Store Listing and Promotion | Metadata | Needs your answer | 1 question(s) unanswered. Needs: store listing check. AI review not run |
| Store Listing and Promotion | User Ratings, Reviews and Installs | Needs your answer | 1 question(s) unanswered |
| Store Listing and Promotion | Content Ratings | Needs your answer | 1 question(s) unanswered. Needs: network capture. AI review not run |
| Store Listing and Promotion | News | Not applicable | Not applicable, because this is not true for your app: The app presents itself as a news app (your answer) |
| Spam, Functionality and User Experience | Spam | Needs your answer | 2 question(s) unanswered. Needs: emulator crawl |
| Spam, Functionality and User Experience | Minimum Functionality | Needs your answer | 1 question(s) unanswered. Needs: emulator crawl |
| Malware and Mobile Unwanted Software | Malware | Needs your answer | 1 question(s) unanswered. Needs: build scan |
| Malware and Mobile Unwanted Software | Mobile Unwanted Software | Needs your answer | 1 question(s) unanswered. AI review not run |
| Families | Families Policy Requirements | Needs your answer | 3 question(s) unanswered. Needs: build scan, network capture. AI review not run |
| Families | Families Self-Certified Ads SDK Program | Not checked yet | Needs: build scan |
| Other Programs | Wear OS, Android TV, Android Auto and other form factors | Needs your answer | 1 question(s) unanswered |
| Play Console requirements | App content declarations | Needs your answer | 1 question(s) unanswered |
| Play Console requirements | Developer account requirements | Needs your answer | 2 question(s) unanswered |

### Questions only you can answer

Answer with `--ask`, or fill in a checklist file (`--write-checklist`, then `--answers`).

- `SELF-RC-01` (Child Endangerment): Is the app free of any content that sexualises minors, and free of adult themes if it appeals to children?
- `SELF-RC-02` (Inappropriate Content): Is the app free of sexual content, graphic or gratuitous violence, hate speech, terrorist content, bullying and self-harm content?
- `SELF-RC-03` (Inappropriate Content): Is the app free of features that sell or help buy weapons, explosives, illegal drugs, tobacco, vapes or alcohol?
- `SELF-RC-07` (Illegal Activities): Is the app free of content or features that facilitate illegal activities (for example selling prescription drugs without a prescription, or instructions for crimes)?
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
- `SELF-MON-05` (Ads): Are full-screen ads shown only at natural breaks (between levels, after a task is finished) and never while the user is playing or in the middle of something?
- `SELF-MON-06` (Ads): Do ads appear only inside the app: never on the lock screen, in notifications, as home-screen shortcuts or over other apps?
- `SELF-MON-07` (Ads): Are ads clearly distinguishable from app content, and kept away from buttons where accidental taps are likely?
- `SELF-MON-08` (Ads): Is 'Contains ads' set to Yes in Play Console?
- `SELF-MON-09` (Ads): Do rewarded ads play only when the user chooses to watch, and is the promised reward always given?
- `SELF-MON-10` (Families Ads and Monetization): Is interest-based advertising and remarketing turned off for child users in every ad SDK?
- `SELF-MON-11` (Families Ads and Monetization): Are ad formats suitable for children: every interrupting ad closeable after 5 seconds, no interstitial at launch, one ad placement per screen, and ads clearly separated from game content?
- `SELF-STORE-01` (App Promotion): Is the app promoted only through honest channels: no misleading ads, no pages that redirect to Google Play without a user action, no unsolicited SMS?
- `SELF-STORE-02` (Metadata): Do the screenshots and video show the real in-app experience, without misleading edits?
- `SELF-STORE-03` (User Ratings, Reviews and Installs): Do you avoid rewarding users for ratings or reviews, buying reviews, and using install-boosting services?
- `SELF-STORE-04` (Content Ratings): Have you answered the content rating questionnaire accurately, and repeated it after any change to the app's content?
- `SELF-SPAM-01` (Spam): Is the app meaningfully different from other apps on Google Play, including your own (not a template or reskin of the same app)?
- `SELF-SPAM-02` (Spam): Does the app offer more than a wrapper around a website you do not own, or a page of affiliate links?
- `SELF-FUNC-01` (Minimum Functionality): Does the release build install, open and work without crashes or freezes on recent Android versions?
- `SELF-MAL-01` (Malware): Does all code in the build, including SDKs, come from sources you trust, with no hidden data collection, premium SMS or behaviour hidden from the user?
- `SELF-MAL-02` (Mobile Unwanted Software): Is the app free of hidden or auto-clicked ads, and free of screens that imitate the Android system or other apps?
- `SELF-FAM-01` (Families Policy Requirements): Is everything a child can reach in the app appropriate for children, including links, social features and ads?
- `SELF-FAM-02` (Families Policy Requirements): Have you declared the correct age groups under Play Console > App content > Target audience and content?
- `SELF-FAM-03` (Families Policy Requirements): Does the app comply with children's privacy laws (COPPA, GDPR) and avoid collecting personal data from children without verifiable parental consent?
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

- Reviewer: Claude (claude-opus-5-5)
- Screenshots reviewed: 0 (failed 1, not reviewed 0)
- Listing text reviewed: no
- Items flagged for a person to check: 0

## Notes

- AI review of 01_fake_warning.png failed: Claude: no credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY.
- AI review stopped early; the remaining items were not reviewed
- text model 'llama3.1' is not pulled; using 'qwen2.5-coder:7b'

---
_Automated pre-flight check. Scan results are facts about the build; checklist results are only as accurate as your answers; AI review items are suggestions for a person to check. Google's reviewers make the final call. Verify against the current Play Console Policy Center._
