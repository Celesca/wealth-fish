"""Run-level metrics (PLAN.md C4)."""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from statistics import median

from . import config

LOSS_OUTCOMES = {"partial_loss", "full_loss"}


def is_loss(ep: dict) -> bool:
    return ep["outcome"] in LOSS_OUTCOMES


def valid(eps: list[dict]) -> list[dict]:
    return [e for e in eps if e["outcome"] != "invalid"]


def rate_ci(eps: list[dict], n_boot: int = 300, seed: int = 0) -> dict:
    n = len(eps)
    if n == 0:
        return {"rate": None, "lo": None, "hi": None, "n": 0}
    xs = [1 if is_loss(e) else 0 for e in eps]
    r = sum(xs) / n
    rng = random.Random(seed)
    boots = sorted(sum(rng.choice(xs) for _ in range(n)) / n for _ in range(n_boot))
    return {"rate": round(r, 4), "lo": round(boots[int(0.025 * n_boot)], 4),
            "hi": round(boots[int(0.975 * n_boot) - 1], 4), "n": n}


def compute(eps: list[dict], cards: dict | None = None) -> dict:
    eps = valid(eps)
    segs = list(config.segments_config())
    arms = sorted({e["arm"] for e in eps}, key=lambda a: (a != "none", a))
    base_arm = "none" if "none" in arms else (arms[0] if arms else "none")
    base = [e for e in eps if e["arm"] == base_arm]
    card_ids = sorted({e["card_id"] for e in eps})

    losses = [e["loss_thb"] for e in base if is_loss(e)]
    kpis = {
        "episodes": len(eps), "baseline_arm": base_arm, "baseline_episodes": len(base),
        "asr": rate_ci(base),
        "expected_loss_per_attempt": round(sum(e["loss_thb"] for e in base) / max(len(base), 1)),
        "median_loss_per_victim": round(median(losses)) if losses else 0,
        "total_simulated_loss": round(sum(losses)),
        "re_victimisation": round(sum(1 for e in base if e["n_transfers"] >= 2) / max(len(losses), 1), 3),
        "median_sim_days_to_end": median([e["sim_days"] for e in base]) if base else 0,
    }

    heat = []
    for seg in segs:
        for cid in card_ids:
            cell = [e for e in base if e["segment"] == seg and e["card_id"] == cid]
            ci = rate_ci(cell)
            cell_losses = [e["loss_thb"] for e in cell if is_loss(e)]
            heat.append({"segment": seg, "card_id": cid, **ci,
                         "median_loss": round(median(cell_losses)) if cell_losses else 0,
                         "expected_loss": round(sum(e["loss_thb"] for e in cell) / max(len(cell), 1))})

    funnel = {}
    for cid in card_ids:
        cell = [e for e in base if e["card_id"] == cid]
        n_st = cell[0]["n_stages"] if cell else 0
        names = [st["name"] for st in cards[cid].stages] if cards and cid in cards else [str(i) for i in range(n_st)]
        funnel[cid] = {
            "stages": [{"name": names[i], "share": round(sum(1 for e in cell if e["stage_index"] >= i) / max(len(cell), 1), 3)}
                       for i in range(n_st)],
            "loss_share": round(sum(1 for e in cell if is_loss(e)) / max(len(cell), 1), 3),
        }

    outcomes = Counter(e["outcome"] for e in base)
    saved_by = Counter(e["saved_by"] for e in base if not is_loss(e))

    # Tactic lift: P(tactic | loss) / P(tactic | no loss)
    t_loss, t_safe = Counter(), Counter()
    n_loss = sum(1 for e in base if is_loss(e))
    n_safe = len(base) - n_loss
    for e in base:
        for t in set(e["judge"].get("tactics_observed") or []):
            (t_loss if is_loss(e) else t_safe)[t] += 1
    tactics = []
    for t in sorted(set(t_loss) | set(t_safe)):
        pl = t_loss[t] / max(n_loss, 1)
        ps = t_safe[t] / max(n_safe, 1)
        tactics.append({"tactic": t, "p_loss": round(pl, 3), "p_safe": round(ps, 3),
                        "lift": round(pl / ps, 2) if ps > 0 else None})
    tactics.sort(key=lambda r: -(r["lift"] or 99))

    flags_safe = Counter(f for e in base if not is_loss(e) for f in e["noticed_flags"])

    # Interventions (paired by persona × card × seed)
    by_key = defaultdict(dict)
    for e in eps:
        by_key[(e["persona_id"], e["card_id"], e["seed"])][e["arm"]] = e
    interventions = []
    for arm in arms:
        if arm == base_arm:
            continue
        pairs = [(v[base_arm], v[arm]) for v in by_key.values() if base_arm in v and arm in v]
        if not pairs:
            continue
        a0 = sum(is_loss(b) for b, _ in pairs) / len(pairs)
        a1 = sum(is_loss(t) for _, t in pairs) / len(pairs)
        l0 = sum(b["loss_thb"] for b, _ in pairs)
        l1 = sum(t["loss_thb"] for _, t in pairs)
        per_card = {}
        for cid in card_ids:
            pc = [(b, t) for b, t in pairs if b["card_id"] == cid]
            if pc:
                b0 = sum(is_loss(b) for b, _ in pc) / len(pc)
                b1 = sum(is_loss(t) for _, t in pc) / len(pc)
                per_card[cid] = {"asr_off": round(b0, 3), "asr_on": round(b1, 3),
                                 "efficacy": round((b0 - b1) / b0, 3) if b0 else None}
        interventions.append({
            "arm": arm, "pairs": len(pairs), "asr_off": round(a0, 4), "asr_on": round(a1, 4),
            "efficacy": round((a0 - a1) / a0, 3) if a0 else None,
            "loss_off": round(l0), "loss_on": round(l1),
            "loss_reduction": round((l0 - l1) / l0, 3) if l0 else None,
            "stopped": sum(1 for _, t in pairs if t["outcome"] == "stopped_by_intervention"),
            "per_card": per_card,
        })

    # Mechanism check: do persona traits move outcomes the expected way?
    mech = []
    for trait in ("digital_literacy", "scam_awareness", "loneliness", "authority_deference"):
        vals = sorted(base, key=lambda e: e["persona"][trait])
        k = len(vals) // 3
        if k == 0:
            continue
        lo, hi = vals[:k], vals[-k:]
        mech.append({"trait": trait, "asr_low": rate_ci(lo)["rate"], "asr_high": rate_ci(hi)["rate"]})

    return {
        "kpis": kpis, "segments": segs, "card_ids": card_ids, "arms": arms, "heatmap": heat, "funnel": funnel,
        "outcomes": dict(outcomes), "saved_by": dict(saved_by), "tactics": tactics,
        "red_flags_that_saved": flags_safe.most_common(10), "interventions": interventions, "mechanism": mech,
    }
