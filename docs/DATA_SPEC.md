# Real fraud data: the shape WealthFish needs

> The goal is to compare simulated scam outcomes with what really happened.
> This spec says **which tables, which columns, at what grain**, and what each one is used for.
> The demo ships a **synthetic sample** with exactly this shape in [`backend/data/real_sample/`](../backend/data/real_sample/), clearly marked as fake.

## 0. Principles

1. **No PII.** No names, national IDs, account numbers, phone numbers or free-text chat. Customers are identified only by a salted hash, and only if case-level data is allowed at all.
2. **Victims alone are not enough.** A table of losses cannot give a *rate*. The simulator needs a **denominator**: segment population, plus attempts that did not lead to loss. Without them only *relative* comparisons are possible (README, "the trap").
3. **Use WealthFish codes** (`segment`, `scam_type`, `channel`, `outcome`). The bank keeps a mapping table from internal codes; see §6.
4. **Aggregates are fine.** If case-level data cannot leave the fraud team, the aggregate table in §5 supports everything except time-to-loss.

## 1. `fraud_cases`: one row per confirmed scam case (must have)

| Column | Type | Example | Notes |
|---|---|---|---|
| `case_id` | string | `C-2025-001234` | opaque |
| `customer_hash` | string | `a91f…` | salted hash; used to detect repeat victims |
| `report_date` | date | `2025-08-14` | when the bank or police received the report |
| `first_contact_date` | date \| null | `2025-07-02` | as stated by the victim |
| `first_loss_date` | date \| null | `2025-07-20` | first fraudulent debit |
| `segment` | enum | `HNW` | WealthFish segment code at the time of the case (§6) |
| `age_band` | enum | `60-69` | 10-year bands |
| `gender` | enum | `F` / `M` / `U` | optional |
| `region` | enum | `BKK` | optional |
| `aum_band` | enum | `30M-50M` | at the month before the case |
| `has_rm` | bool | `true` | |
| `scam_type` | enum | `INV_PLATFORM` | taxonomy in [RESEARCH_SCAM_TYPES.md](RESEARCH_SCAM_TYPES.md) |
| `contact_channel` | enum | `facebook` | first contact: `phone`, `sms`, `line`, `facebook`, `tiktok`, `email`, `dating_app`, `in_person`, `other` |
| `payment_channel` | enum | `mobile_banking` | `mobile_banking`, `internet_banking`, `branch`, `atm`, `card`, `crypto` |
| `loss_mechanism` | enum | `authorised_transfer` | `authorised_transfer`, `account_takeover`, `credential_theft`, `card_fraud` |
| `n_transactions` | int | `7` | fraudulent debits in this case |
| `gross_loss_thb` | number | `4200000` | total debited |
| `recovered_thb` | number | `350000` | frozen or returned |
| `net_loss_thb` | number | `3850000` | |
| `stopped_by` | enum \| null | `null` | if partly stopped: `customer`, `rm_callback`, `cooling_off`, `in_app_warning`, `biometric`, `family`, `police_freeze`, `other` |
| `interventions_shown` | list[enum] | `["in_app_warning"]` | what fired during the case |
| `reported_by` | enum | `customer` | `customer`, `family`, `bank_detection`, `police` |

**Used for:** P(segment \| victim), P(scam_type \| victim), loss distribution per type, repeat-transfer rate, time-to-loss, and which interventions fired before loss.

## 2. `fraud_attempts`: one row per attempt with no completed loss (strongly wanted)

These are the cases that **unlock absolute rates**.

| Column | Type | Notes |
|---|---|---|
| `attempt_id`, `customer_hash`, `event_date` | | |
| `segment`, `age_band`, `has_rm` | | same codes as §1 |
| `scam_type` | enum \| `UNKNOWN` | if known |
| `source` | enum | `blocked_transfer`, `warning_cancelled` (customer cancelled after a warning), `reported_no_loss` (customer reported contact, no loss), `rm_intervened`, `mule_payee_hit` |
| `attempted_amount_thb` | number \| null | |
| `outcome` | enum | `no_loss`, `loss_later` (links to a case_id) |
| `linked_case_id` | string \| null | |

**Used for:** an estimate of attempts per segment, so that **sim ASR ≈ victims / (victims + attempts)** can be calibrated as a lower bound, and real intervention efficacy (cancel rate after a warning).

## 3. `segment_population`: one row per month × segment (must have)

| Column | Type | Notes |
|---|---|---|
| `month` | `YYYY-MM` | |
| `segment` | enum | |
| `active_customers` | int | |
| `median_aum_thb` | number | optional |
| `share_age_60_plus` | float | optional, used for persona sampling |
| `share_has_rm` | float | optional |

**Used for:** per-capita victimisation rates, `cases / active_customers`, so segments of very different size can be compared.

## 4. `fraud_transactions`: one row per fraudulent debit (nice to have)

`case_id, seq, txn_datetime, amount_thb, payee_is_new (bool), payee_flagged_mule (bool), channel, biometric_passed (bool), warning_shown (bool)`

**Used for:** the escalation curve (does the 2nd or 3rd transfer grow?), time between transfers, and whether biometric or warnings were present at each step.

## 5. Aggregate fallback: `fraud_cases_agg`

If case-level data is not allowed, use one row per **month × segment × scam_type** (optionally × age_band). **Suppress cells with fewer than 10 cases.**

| Column | Notes |
|---|---|
| `month, segment, scam_type` | grain |
| `n_cases` | |
| `n_customers` | distinct victims |
| `total_net_loss_thb`, `median_net_loss_thb`, `p90_net_loss_thb` | |
| `mean_n_transactions` | |
| `median_days_contact_to_loss` | |
| `n_stopped_partially` | |
| `n_attempts_no_loss` | if available |

## 6. Mapping tables (kept by the bank)

```text
segment_map.csv     internal_segment_code → WealthFish segment (e.g. MASS_AFFLUENT, AFFLUENT, HNW, UHNW)
scam_type_map.csv   internal_fraud_category / police category → WealthFish scam_type
channel_map.csv     internal channel codes → WealthFish channel
```

## 7. How each comparison uses the data

| WealthFish metric | Real counterpart | Tables | Test |
|---|---|---|---|
| Victim mix by segment | P(segment \| case) | 1 | Jensen–Shannon distance |
| Victim mix by scam type | P(scam_type \| case) | 1 | JS distance |
| Risk ranking of segment × type | cases / active customers | 1 + 3 | Spearman ρ |
| Loss per victim, by type | `net_loss_thb` | 1 | median ratio, KS |
| Transfers per victim (re-victimisation) | `n_transactions` | 1 / 4 | mean ratio |
| Days to first loss | `first_loss − first_contact` | 1 | median ratio |
| ASR (absolute) | victims / (victims + attempts) | 1 + 2 | calibration plot, *lower bound only* |
| Intervention effect | `warning_cancelled` rate, `stopped_by` | 1 + 2 | direction check |

## 8. Splits for calibration

- **Time split:** fit on months ≤ T, evaluate on months > T.
- **Scam-type split:** fit on all types except one, evaluate on the held-out type (rotate). This tests "can it score a new scam".

## 9. Known biases to report

- **Under-reporting**, likely higher in wealth segments (reputation, embarrassment).
- **Label noise:** `scam_type` is assigned by staff at reporting time; hybrid scams (romance → investment) are often coded as just one type. Allow multi-label, or `primary_scam_type` + `secondary_scam_type`.
- **Survivorship in attempts:** `fraud_attempts` only contains attempts the bank saw.
