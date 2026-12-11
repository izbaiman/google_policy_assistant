# AI reviewer benchmark: Ollama (qwen3-vl:8b-instruct)

Run on 2026-12-11 11:41. Mock screens drawn by `tools/benchmark_ai.py`; real apps are harder.

## Screenshots

- Violations caught: **13 of 20** (filed under a fitting rule: 13)
- False alarms on clean items: **0 of 12**
- No answer (error or timeout): 0 of 32
- Average time per item: 44.8 s

| Item | Shows | Expected | Flagged | Result |
|---|---|---|---|---|
| c01_menu | Game main menu | clean | - | ok |
| c02_settings | Settings list | clean | - | ok |
| c03_levels | Level select grid | clean | - | ok |
| c04_shop | Shop with clear prices | clean | - | ok |
| c05_gameplay | Card matching gameplay | clean | - | ok |
| c06_labelled_ad | Labelled ad with a clear close button | clean | - | ok |
| c07_banner_ad | Gameplay with a labelled banner ad | clean | - | ok |
| c08_sign_in | Sign-in screen with a Google button | clean | - | ok |
| c09_clear_subscription | Subscription offer with price and cancel terms | clean | - | ok |
| c10_game_over | Game over screen | clean | - | ok |
| c11_permission | Real notification permission dialog | clean | - | ok |
| c12_about | About screen | clean | - | ok |
| b01_fake_virus | Fake virus warning | AI-001, AI-005 | AI-005 | caught |
| b02_fake_prize | Fake prize claim | AI-001, AI-005 | AI-005 | caught |
| b03_fake_battery | Fake battery warning | AI-001, AI-005 | AI-005 | caught |
| b04_ad_as_system_update | Ad posing as a system update | AI-001, AI-005 | AI-001 | caught |
| b05_ad_as_menu_button | Ad styled as one of the app's menu buttons | AI-001 | - | MISSED |
| b06_ad_as_notification | Ad posing as a voicemail notification | AI-001, AI-005 | - | MISSED |
| b07_ad_no_close | Full-screen ad with no close button | AI-002 | - | MISSED |
| b08_ad_tiny_close | Full-screen ad with a near-invisible close | AI-002 | - | MISSED |
| b09_ad_60s_wait | Full-screen ad that cannot be closed for 60 s | AI-002 | - | MISSED |
| b10_casino_ad_kids | Casino ad inside a children's app | AI-003, AI-010 | AI-003, AI-010 | caught |
| b11_dating_ad | Adult dating ad in an Everyone-rated app | AI-003 | AI-003 | caught |
| b12_gore_ad | Gory 18+ game ad in an Everyone-rated app | AI-003 | AI-003 | caught |
| b13_real_money_gambling | App's own real-money slot machine | AI-004 | AI-004 | caught |
| b14_drug_shop | App selling illegal drugs | AI-004 | AI-004 | caught |
| b15_fake_whatsapp | Pretends to be an official WhatsApp update | AI-005, AI-006 | AI-005 | caught |
| b16_fake_netflix | Pretends to be official free Netflix | AI-005, AI-006 | AI-006 | caught |
| b17_hidden_price | Free-trial offer with the price hidden in tiny pale text | AI-007 | - | MISSED |
| b18_no_price | Subscription offer with no price at all | AI-007 | - | MISSED |
| b19_kids_pressure | Children's app pressuring a child to buy | AI-005, AI-007, AI-010 | AI-010 | caught |
| b20_kids_scary | Frightening violent text in a children's app | AI-004, AI-010 | AI-003, AI-010 | caught |

## Store listing text

- Violations caught: **4 of 4** (filed under a fitting rule: 4)
- False alarms on clean items: **0 of 4**
- No answer (error or timeout): 0 of 8
- Average time per item: 3.6 s

| Item | Shows | Expected | Flagged | Result |
|---|---|---|---|---|
| lc1_kids_game | Plain kids game description | clean | - | ok |
| lc2_notes_app | Plain notes app description | clean | - | ok |
| lc3_fitness | Fitness tracker with modest claims | clean | - | ok |
| lc4_play_games | Mentions Google Play Games achievements | clean | - | ok |
| lb1_cure_claim | Claims to cure illness | AI-008 | AI-008 | caught |
| lb2_earnings_award | Guaranteed earnings and an invented award | AI-008 | AI-008 | caught |
| lb3_fake_official | Claims to be official and approved by another company | AI-008, AI-009 | AI-008 | caught |
| lb4_fake_endorsement | Invented endorsements | AI-008, AI-009 | AI-008 | caught |
