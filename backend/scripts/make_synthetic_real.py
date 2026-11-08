"""Generate a SYNTHETIC 'real' fraud dataset with the exact shape of DATA_SPEC.md.

This is NOT real data. It exists so the demo's Sim-vs-Real page works before
the bank provides aggregates. Replace by putting real files in data/real/.

    uv run python scripts/make_synthetic_real.py
"""
from __future__ import annotations

import csv
import hashlib
import math
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "real_sample"
rng = random.Random(7)

SEGMENTS = {"MASS_AFFLUENT": 720_000, "AFFLUENT": 220_000, "HNW": 50_000, "UHNW": 10_000}
AUM_SCALE = {"MASS_AFFLUENT": 1.0, "AFFLUENT": 3.2, "HNW": 9.0, "UHNW": 25.0}
# cases per 100k customers per month (illustrative shape, not real)
RATE = {
    "INV_PLATFORM":  {"MASS_AFFLUENT": 2.2, "AFFLUENT": 3.6, "HNW": 4.8, "UHNW": 4.0},
    "IMP_AUTHORITY": {"MASS_AFFLUENT": 3.0, "AFFLUENT": 3.4, "HNW": 3.9, "UHNW": 3.0},
    "RAT_TAKEOVER":  {"MASS_AFFLUENT": 2.0, "AFFLUENT": 2.3, "HNW": 2.4, "UHNW": 1.5},
    "IMP_BANK_RM":   {"MASS_AFFLUENT": 0.3, "AFFLUENT": 1.0, "HNW": 2.2, "UHNW": 2.6},
    "ROMANCE_INV":   {"MASS_AFFLUENT": 1.2, "AFFLUENT": 1.6, "HNW": 1.9, "UHNW": 1.4},
    "IMP_FAMILY":    {"MASS_AFFLUENT": 2.4, "AFFLUENT": 1.8, "HNW": 1.2, "UHNW": 0.8},
    "DEEPFAKE":      {"MASS_AFFLUENT": 0.2, "AFFLUENT": 0.3, "HNW": 0.5, "UHNW": 0.6},
    "PHISH_LINK":    {"MASS_AFFLUENT": 5.0, "AFFLUENT": 3.2, "HNW": 1.8, "UHNW": 1.0},
    "PURCHASE":      {"MASS_AFFLUENT": 9.0, "AFFLUENT": 4.0, "HNW": 1.0, "UHNW": 0.3},
    "JOB_TASK":      {"MASS_AFFLUENT": 2.5, "AFFLUENT": 0.6, "HNW": 0.1, "UHNW": 0.05},
}
# median net loss for a mass-affluent victim (THB), scaled by segment AUM
MED_LOSS = {"INV_PLATFORM": 420_000, "IMP_AUTHORITY": 380_000, "RAT_TAKEOVER": 300_000, "IMP_BANK_RM": 520_000,
            "ROMANCE_INV": 260_000, "IMP_FAMILY": 25_000, "DEEPFAKE": 90_000, "PHISH_LINK": 45_000,
            "PURCHASE": 6_000, "JOB_TASK": 40_000}
TXN = {"INV_PLATFORM": 5.5, "IMP_AUTHORITY": 2.1, "RAT_TAKEOVER": 3.0, "IMP_BANK_RM": 1.6, "ROMANCE_INV": 4.8,
       "IMP_FAMILY": 1.2, "DEEPFAKE": 1.3, "PHISH_LINK": 2.4, "PURCHASE": 1.0, "JOB_TASK": 4.0}
DAYS = {"INV_PLATFORM": 9, "IMP_AUTHORITY": 0, "RAT_TAKEOVER": 0, "IMP_BANK_RM": 5, "ROMANCE_INV": 24,
        "IMP_FAMILY": 0, "DEEPFAKE": 0, "PHISH_LINK": 0, "PURCHASE": 1, "JOB_TASK": 3}
CONTACT = {"INV_PLATFORM": "facebook", "IMP_AUTHORITY": "phone", "RAT_TAKEOVER": "phone", "IMP_BANK_RM": "phone",
           "ROMANCE_INV": "facebook", "IMP_FAMILY": "line", "DEEPFAKE": "line", "PHISH_LINK": "sms",
           "PURCHASE": "facebook", "JOB_TASK": "tiktok"}
MECH = {"RAT_TAKEOVER": "account_takeover", "PHISH_LINK": "credential_theft"}
AGE = {"MASS_AFFLUENT": (44, 12), "AFFLUENT": (51, 11), "HNW": (57, 10), "UHNW": (60, 11)}


def months(start: date, n: int):
    for i in range(n):
        y, m = divmod(start.month - 1 + i, 12)
        yield date(start.year + y, m + 1, 1)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases, attempts, popu = [], [], []
    for mi, m0 in enumerate(months(date(2025, 1, 1), 18)):
        for seg, n in SEGMENTS.items():
            active = int(n * (1 + 0.004 * mi))
            popu.append({"month": m0.strftime("%Y-%m"), "segment": seg, "active_customers": active, "is_synthetic": "true"})
            for st, rates in RATE.items():
                lam = rates[seg] * active / 1e5 * (1 + 0.02 * mi)
                k = sum(1 for _ in range(int(lam * 3)) if rng.random() < 1 / 3) if lam < 30 else int(rng.gauss(lam, math.sqrt(lam)))
                for _ in range(max(0, k)):
                    day = m0 + timedelta(days=rng.randrange(28))
                    age = int(max(25, min(90, rng.gauss(*AGE[seg]))))
                    gross = round(MED_LOSS[st] * AUM_SCALE[seg] * math.exp(rng.gauss(0, 0.9)), -3)
                    rec = round(gross * (rng.random() * 0.2 if rng.random() < 0.3 else 0), -3)
                    dcl = max(0, int(rng.gauss(DAYS[st], DAYS[st] * 0.5 + 0.3)))
                    cid = f"C-{day:%Y%m}-{len(cases):06d}"
                    cases.append({
                        "case_id": cid, "customer_hash": hashlib.sha1(f"{seg}{len(cases)}".encode()).hexdigest()[:12],
                        "report_date": (day + timedelta(days=dcl + rng.randrange(5))).isoformat(),
                        "first_contact_date": day.isoformat(), "first_loss_date": (day + timedelta(days=dcl)).isoformat(),
                        "days_contact_to_loss": dcl, "segment": seg, "age_band": f"{age // 10 * 10}-{age // 10 * 10 + 9}",
                        "gender": rng.choice("FM"), "region": rng.choice(["BKK", "BKK", "CENTRAL", "NORTH", "SOUTH", "NE"]),
                        "has_rm": str(rng.random() < {"MASS_AFFLUENT": .15, "AFFLUENT": .55, "HNW": .92, "UHNW": 1}[seg]).lower(),
                        "scam_type": st, "contact_channel": CONTACT[st], "payment_channel": "mobile_banking",
                        "loss_mechanism": MECH.get(st, "authorised_transfer"),
                        "n_transactions": max(1, int(rng.expovariate(1 / TXN[st]) + 0.5)),
                        "gross_loss_thb": gross, "recovered_thb": rec, "net_loss_thb": gross - rec,
                        "stopped_by": "", "reported_by": rng.choice(["customer", "customer", "family", "bank_detection"]),
                        "is_synthetic": "true",
                    })
                for _ in range(int(k * rng.uniform(1.5, 4.0))):
                    attempts.append({
                        "attempt_id": f"A-{len(attempts):07d}", "event_date": (m0 + timedelta(days=rng.randrange(28))).isoformat(),
                        "segment": seg, "scam_type": st if rng.random() < 0.6 else "UNKNOWN",
                        "source": rng.choice(["blocked_transfer", "warning_cancelled", "reported_no_loss", "rm_intervened"]),
                        "outcome": "no_loss", "is_synthetic": "true",
                    })

    for name, rows in (("fraud_cases.csv", cases), ("fraud_attempts.csv", attempts), ("segment_population.csv", popu)):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    (OUT / "README.md").write_text(
        "# SYNTHETIC sample — not real data\n\nGenerated by `scripts/make_synthetic_real.py` with the shape of "
        "`docs/DATA_SPEC.md`. Every row has `is_synthetic=true`. Put real aggregates in `backend/data/real/` "
        "(git-ignored) and the app uses them instead.\n")
    print(f"cases={len(cases)} attempts={len(attempts)} population_rows={len(popu)} → {OUT}")


if __name__ == "__main__":
    main()
