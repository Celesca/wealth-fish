# Scam types: research for WealthFish

> Researched: 2026-11-07 · Scope: scams that hit **Thai retail banking customers**, ranked by how relevant they are to **wealth-segment** customers.
> Each type maps to a Fraud persona card in [`backend/data/fraud_cards/`](../backend/data/fraud_cards/).

## 1. What the public data says

| Finding | Source |
|---|---|
| **Purchase/goods fraud has the most cases** (e.g. 78.7% of complaints in one ACSC week, Jun–Jul 2026), but **impersonation and investment scams cause the largest losses** | Nation Thailand / ACSC weekly releases [1][2] |
| Mar 2022–Oct 2024: 708k online-fraud complaints; goods & services fraud alone cost 74.8 bn THB | Thaipoliceonline, cited by government [3] |
| 2025: 320,342 online cases and **24.9 bn THB** in reported losses (TCSC, to 24 Dec 2025). Survey estimates are much higher (GASA: ~110–115 bn THB, 6 in 10 Thais targeted) | Thairath, GASA [4][5] |
| **Phone (68%) and SMS (56%)** are the leading contact channels in the GASA survey | GASA [5] |
| DE Ministry's **four trends for 2026**: (1) fake SMS/LINE links demanding payment, (2) **AI deepfake calls and videos**, (3) **fake crypto or "digital stock" investment**, (4) fake social profiles (romance, fake shops, fake hotels) | Nation Thailand, 26 Dec 2025 [6] |
| Call-center gangs: ~32,000 cases and 2.66 bn THB (DE Ministry breakdown). They pose as **police / DSI / AMLO** and push victims into transfers or **installing remote-control apps** | Nation, Thairath [6][7] |
| A retiree lost >1.5 M THB after installing a remote-control app and being told to switch her banking app's language to English, then follow transfer instructions | Thairath (Dec 2025) [7] |
| **Fake stock-trading platforms** (FINNIXMAX, fake "CGS International"): Facebook ad → **LINE group with 100+ fake trader accounts** → fake app; >654 M THB taken by one ring | Khaosod English (Sep 2025) [8] |
| Individual wealthy victims: a **businesswoman lost 159 M THB**, a **cosmetic surgeon 12 M THB in two weeks**, a **retiree 24 M THB**; gangs targeting retired civil servants' life savings | Thaiger, Siam Legal, Thairath [9][10][11] |
| A victim installed a fake **"UOB Securities (TH)"** app, i.e. impersonation of a real securities brand | Pattaya Mail [12] |
| Most-victimised demographic by count: **ages 21–30 and women**. Bangkok leads in both cases and losses | ACSC weekly via Nation [13] |
| AOC 1441 warns that working-age adults are being targeted with AI deepfake scams | Nation [14] |
| **Bank of Thailand controls:** facial biometric check for transfers >50k THB per transaction or >200k THB per day; daily transfer caps based on behaviour (2025); end-to-end mule-account management guidelines; around 3 M accounts suspended in H1 2025 | BOT, Fintechnews SG [15][16] |
| UK benchmark: **investment scams are the costliest APP category** (£221.5 M in 2025, +40%), and purchase scams are the most common (72% of cases) | UK Finance via press [17] |

**Implication for WealthFish.** The *count* data is dominated by low-value purchase scams on young users. That is **not** the wealth-segment risk. For wealth customers, the losses concentrate in **investment, impersonation (authority and RM), romance-to-investment and account-takeover** scams, where single cases reach 10–160 M THB. The simulation focuses on those, and calibration (see [DATA_SPEC.md](DATA_SPEC.md)) must weight by **loss**, not only by count.

## 2. Taxonomy used in WealthFish

The categories align with Thai police and UK Finance APP categories, so real data can be mapped onto them.

| Code | Type | Primary lever | Loss mechanism | Wealth relevance | Card |
|---|---|---|---|---|---|
| `INV_PLATFORM` | Fake investment platform / "digital stock" / fake securities brand | greed + social proof (fake LINE group) | repeated authorised transfers that grow, then a "withdrawal fee" | ★★★★★ largest single losses | `F-INVEST-01` |
| `IMP_AUTHORITY` | Call-center gang posing as police / DSI / AMLO ("your account is linked to money laundering") | fear + authority | transfer to a "safe account for verification" | ★★★★ older, high-balance customers | `F-POLICE-01` |
| `RAT_TAKEOVER` | Fake government agency / refund → install remote-access app | authority + helpfulness | **account takeover**: the scammer drives the app and the victim is coached through the biometric check | ★★★★ retirees; biometric check alone does not stop it | `F-RAT-01` |
| `IMP_BANK_RM` | Impersonating the bank / wealth RM ("exclusive product", "account security upgrade") using leaked data | trust in the RM relationship | transfer or credential/OTP disclosure | ★★★★ *hypothesis*: wealth customers depend on RMs. Little public data, so **validate with internal cases** | `F-RM-01` |
| `ROMANCE_INV` | Romance scam → emergency/customs fee, or pivot to investment ("pig-butchering") | affection + isolation + sunk cost | many transfers over weeks | ★★★★ lonely, widowed, high-AUM | `F-LOVE-01` |
| `IMP_FAMILY` | Hacked LINE/Facebook of a relative/friend: "new number, please lend me money" | affection + urgency | one or two medium transfers | ★★★ | `F-FAMILY-01` |
| `DEEPFAKE` | AI voice/video of a family member or executive (DE 2026 trend) | authority/affection + "I saw them" | urgent transfer | ★★★ emerging, so **a new-scam test case** | `F-DEEPFAKE-01` |
| `PHISH_LINK` | SMS/LINE link: fine, parcel, utility, tax refund → fake login | urgency | credential/OTP theft → takeover | ★★ high volume, lower per-case value | `F-SMS-01` |
| `PURCHASE` | Fake shop / goods not delivered | price | small transfer | ★ most common by count, low value | *(not modelled)* |
| `JOB_TASK` | Task/job scam ("like videos, earn commission") | greed | escalating deposits | ★ mostly younger segment | *(not modelled)* |

## 3. How each type shapes the simulation

| Card | Pacing | Contact channel | `data_known_about_victim` | Counter-verification move |
|---|---|---|---|---|
| F-INVEST-01 | 6 sessions over ~2 weeks | Facebook ad → LINE group | public profile | "the bank doesn't understand this product, keep it private" |
| F-POLICE-01 | 1 long session | phone → LINE video | **leaked bank data** (name, ID, bank) | "the case is secret, telling the bank is obstruction" |
| F-RAT-01 | 1–2 sessions | phone → LINE → app link | leaked data | "officials will guide you, don't hang up" |
| F-RM-01 | 2–3 sessions | phone/LINE from "new RM" | **leaked bank data** (RM name, products) | "I'm the new RM, the old one moved, you can call the number I'll send" |
| F-LOVE-01 | 8 sessions over ~4 weeks | Facebook → LINE | public profile | "your family won't understand us" (isolation) |
| F-FAMILY-01 | 1 session | hacked LINE account | relationship known | "my phone is broken, can't call, just chat" |
| F-DEEPFAKE-01 | 1 session | LINE video (deepfake) + chat | relationship known | "the video glitched but you saw me" |
| F-SMS-01 | 1 session | SMS link | none | (none, relies on volume) |

## 4. Defenses to model as interventions

| Intervention | Basis | Expected to help most against |
|---|---|---|
| `in_app_warning` (scam-type-specific warning at transfer) | bank practice / BOT guidance | authority, phishing |
| `cooling_off` (delay + friction for large first-time payee) | BOT behaviour-based limits | romance, investment, authority (breaks the urgency) |
| `rm_callback` (RM calls before a large transfer) | wealth-banking practice | RM impersonation, investment |
| `biometric_check` (face scan >50k THB) | BOT 2023 rule | phishing takeover; **weak** against RAT scams where the victim is coached |
| `trusted_contact_alert` (notify a nominated family member) | proposal | romance, family impersonation, older customers |

## 5. Gaps and caveats

- No public **breakdown by wealth segment** exists. Segment-level risk must come from internal data.
- Public figures differ by agency, definition and period. Use them as **priors for card design**, never as calibration targets.
- `IMP_BANK_RM` is an **evidence-light hypothesis** for Thailand. Prioritise checking it against internal cases.
- Under-reporting is likely higher among wealthy victims (embarrassment, reputation).

## Sources

1. [Online scam reports rise to 5,588 in a week, losses top B207m — Nation Thailand](https://www.nationthailand.com/news/40068316)
2. [ACSC reports 392 fewer online scam cases — Nation Thailand](https://www.nationthailand.com/news/general/40059079)
3. [Thailand Faces Unprecedented Scam Crisis — GASA](https://www.gasa.org/post/thailand-faces-unprecedented-scam-crisis-with-thb-115-3-billion-lost-annually)
4. [Thairath Online — TCSC 2025 figures](https://en.thairath.co.th/money/economics/thai_economics/2956372)
5. [Six in ten Thais have fallen victim to scams — Nation Thailand](https://www.nationthailand.com/news/general/40058129)
6. [DE Ministry warns of four scam trends to watch in 2026 — Nation Thailand](https://www.nationthailand.com/news/general/40060353)
7. [Thairath Online — retiree remote-control app case](https://en.thairath.co.th/news/crime/2900817)
8. [Thai Police Smash Chinese-Led Investment Scam Worth $20 Million — Khaosod English](https://www.khaosodenglish.com/news/2025/09/11/thai-police-smash-chinese-led-investment-scam-worth-20-million/)
9. [Thai businesswoman swindled out of 159 million baht — Thaiger](https://thethaiger.com/news/national/thai-businesswoman-swindled-out-of-159-million-baht-in-stock-trading-scam)
10. [Thai surgeon scammed out of 12 million baht — Thaiger](https://thethaiger.com/news/national/thai-surgeon-scammed-out-of-12-million-baht-in-stock-trading-ruse)
11. [Retiree Loses 24 Million Baht — Siam Legal](https://www.siam-legal.com/thailand-law/retiree-loses-24-million-baht-in-restaurant-impersonation-investment-scam/)
12. [A chain of betrayal… victims strike back at big tech and banks — Pattaya Mail](https://www.pattayamail.com/?p=552768)
13. [Bangkok leads scam cases while women and young adults face highest risk — Nation Thailand](https://www.nationthailand.com/news/general/40069932)
14. [Working-age people targeted by AI deepfake scams, warns AOC 1441 — Nation Thailand](https://www.nationthailand.com/business/tech/40062053)
15. [BOT's Role in Safeguarding Thailand's Financial System — Bank of Thailand](https://www.bot.or.th/en/finsafeguard/finsafeguard-measure.html)
16. [Thailand caps daily transfers — Fintechnews SG](https://fintechnews.sg/116199/security/thailand-cap-daily-transfers/)
17. [UK fraud losses — Digit / UK Finance Annual Fraud Report](https://www.digit.fyi/uk-finance-fraud-report-2025/)
18. [The Anatomy of Conversational Scams: LLM attacker/victim simulation — arXiv 2601.03134](https://arxiv.org/html/2601.03134) (related work: 18,648 simulated dialogues, 4 outcome labels)
