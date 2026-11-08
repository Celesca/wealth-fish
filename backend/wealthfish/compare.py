"""Simulation vs real fraud data (DATA_SPEC.md §7).

Only quantities that victim-only data can support are compared; every
assumption needed to make sim and real comparable is returned alongside the
numbers so the UI/report can show it.
"""
from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from . import config
from .metrics import is_loss, valid


def _data_dir() -> tuple[Path, bool]:
    if (config.REAL_DIR / "fraud_cases.csv").exists():
        return config.REAL_DIR, False
    return config.REAL_SAMPLE_DIR, True


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_real() -> dict:
    d, synthetic = _data_dir()
    return {
        "dir": str(d), "synthetic": synthetic,
        "cases": _read(d / "fraud_cases.csv"),
        "population": _read(d / "segment_population.csv"),
        "attempts": _read(d / "fraud_attempts.csv"),
    }


def _norm(c: dict) -> dict:
    z = sum(c.values())
    return {k: v / z for k, v in c.items()} if z else {k: 0 for k in c}


def js_distance(p: dict, q: dict) -> float:
    keys = set(p) | set(q)
    p = _norm({k: p.get(k, 0) for k in keys})
    q = _norm({k: q.get(k, 0) for k in keys})
    m = {k: (p[k] + q[k]) / 2 for k in keys}

    def kl(a, b):
        return sum(a[k] * math.log2(a[k] / b[k]) for k in keys if a[k] > 0 and b[k] > 0)

    return round(math.sqrt(max(0.0, (kl(p, m) + kl(q, m)) / 2)), 4)


def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3:
        return None
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = math.sqrt(sum((x - ma) ** 2 for x in ra))
    vb = math.sqrt(sum((y - mb) ** 2 for y in rb))
    return round(cov / (va * vb), 3) if va and vb else None


def compare(eps: list[dict]) -> dict:
    real = load_real()
    if not real["cases"]:
        return {"available": False, "reason": "no fraud_cases.csv found in data/real or data/real_sample"}

    eps = [e for e in valid(eps) if e["arm"] == "none"] or valid(eps)
    sim_types = sorted({e["scam_type"] for e in eps})
    segs = list(config.segments_config())

    # --- population shares (latest month) for re-weighting a stratified sample
    pop = {}
    if real["population"]:
        last = max(r["month"] for r in real["population"])
        pop = {r["segment"]: float(r["active_customers"]) for r in real["population"] if r["month"] == last}
    else:
        pop = {s: v["population_share"] for s, v in config.segments_config().items()}
    pop_share = _norm(pop)

    cases = [c for c in real["cases"] if c["scam_type"] in sim_types]
    excluded = Counter(c["scam_type"] for c in real["cases"] if c["scam_type"] not in sim_types)

    # --- simulated per-cell ASR
    cell = defaultdict(list)
    for e in eps:
        cell[(e["segment"], e["scam_type"])].append(1 if is_loss(e) else 0)
    sim_asr = {k: sum(v) / len(v) for k, v in cell.items()}

    # 1. victim mix by segment
    real_seg = Counter(c["segment"] for c in cases)
    sim_seg = {s: pop_share.get(s, 0) * sum(sim_asr.get((s, t), 0) for t in sim_types) for s in segs}
    base_seg = dict(pop_share)  # baseline: victims proportional to population

    # 2. victim mix by scam type (assumes equal attempt volume per type)
    real_type = Counter(c["scam_type"] for c in cases)
    sim_type = {t: sum(pop_share.get(s, 0) * sim_asr.get((s, t), 0) for s in segs) for t in sim_types}
    base_type = {t: 1.0 for t in sim_types}

    # 3. per-capita risk ranking (segment × type)
    months = len({c["report_date"][:7] for c in real["cases"]}) or 1
    real_rate, sim_rate, cells = [], [], []
    rc = Counter((c["segment"], c["scam_type"]) for c in cases)
    for s in segs:
        for t in sim_types:
            if (s, t) in sim_asr and pop.get(s):
                real_rate.append(rc.get((s, t), 0) / pop[s] / months * 1e5)
                sim_rate.append(sim_asr[(s, t)])
                cells.append({"segment": s, "scam_type": t, "real_per_100k_month": round(real_rate[-1], 3),
                              "sim_asr": round(sim_rate[-1], 3)})

    # 4. loss per victim by scam type
    loss_rows = []
    for t in sim_types:
        rl = [float(c["net_loss_thb"]) for c in cases if c["scam_type"] == t]
        sl = [e["loss_thb"] for e in eps if e["scam_type"] == t and is_loss(e)]
        rt = [float(c["n_transactions"]) for c in cases if c["scam_type"] == t]
        st = [e["n_transfers"] for e in eps if e["scam_type"] == t and is_loss(e)]
        rd = [float(c["days_contact_to_loss"]) for c in cases if c["scam_type"] == t and c.get("days_contact_to_loss")]
        sd = [e.get("first_loss_day", 0) for e in eps if e["scam_type"] == t and is_loss(e)]
        loss_rows.append({
            "scam_type": t,
            "real_median_loss": round(median(rl)) if rl else None,
            "sim_median_loss": round(median(sl)) if sl else None,
            "ratio": round(median(sl) / median(rl), 2) if rl and sl and median(rl) else None,
            "real_mean_txn": round(sum(rt) / len(rt), 2) if rt else None,
            "sim_mean_txn": round(sum(st) / len(st), 2) if st else None,
            "real_median_days": median(rd) if rd else None,
            "sim_median_days": median(sd) if sd else None,
        })

    # 5. ASR lower bound where attempt data exists
    asr_lb = []
    if real["attempts"]:
        att = Counter(a["segment"] for a in real["attempts"])
        for s in segs:
            v = real_seg.get(s, 0)
            if v + att.get(s, 0):
                sim_cells = [sim_asr[(s, t)] for t in sim_types if (s, t) in sim_asr]
                asr_lb.append({"segment": s, "real_asr_lower_bound": round(v / (v + att.get(s, 0)), 3),
                               "sim_asr": round(sum(sim_cells) / len(sim_cells), 3) if sim_cells else None})

    def mix_rows(real_c, sim_c, base_c):
        keys = sorted(set(real_c) | set(sim_c))
        r, s_, b = _norm({k: real_c.get(k, 0) for k in keys}), _norm({k: sim_c.get(k, 0) for k in keys}), _norm({k: base_c.get(k, 0) for k in keys})
        return [{"key": k, "real": round(r[k], 4), "sim": round(s_[k], 4), "baseline": round(b[k], 4)} for k in keys]

    return {
        "available": True,
        "synthetic_real_data": real["synthetic"],
        "data_dir": real["dir"],
        "n_real_cases": len(real["cases"]), "n_real_cases_compared": len(cases),
        "excluded_scam_types": dict(excluded),
        "victim_mix_segment": {
            "rows": mix_rows(real_seg, sim_seg, base_seg),
            "js_sim": js_distance(real_seg, sim_seg), "js_baseline": js_distance(real_seg, base_seg),
            "baseline": "victims proportional to segment population",
        },
        "victim_mix_scam_type": {
            "rows": mix_rows(real_type, sim_type, base_type),
            "js_sim": js_distance(real_type, sim_type), "js_baseline": js_distance(real_type, base_type),
            "baseline": "uniform over scam types",
        },
        "risk_ranking": {"cells": cells, "spearman": spearman(sim_rate, real_rate)},
        "loss_by_type": loss_rows,
        "asr_lower_bound": asr_lb,
        "assumptions": [
            "Simulated personas are stratified; segment results are re-weighted by real active-customer counts.",
            "Victim mix by scam type assumes every scam type attempts customers at the same volume (unknown in real data).",
            "Per-capita real rates use reported cases only; under-reporting (likely higher in wealth segments) biases them down.",
            "Real ASR lower bound = victims / (victims + attempts the bank observed); true attempts are higher.",
        ],
    }
