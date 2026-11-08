"""Victim decision model — the LLM appraises, CODE decides (PLAN.md D1 / C1).

Every number here is logged per turn so a fraud analyst can read *why* a
persona complied, and the weights θ (configs/theta.yaml) are what calibration
fits against real data.
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field

from .schemas import Appraisal, Ask, FraudCard, WealthPersona, VICTIM_ACTIONS_ASK, VICTIM_ACTIONS_CHAT

TAKEOVER_ASKS = {"install_app", "otp", "click_link", "biometric"}


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


@dataclass
class EpisodeState:
    trust: float = 0.15
    suspicion: float = 0.1
    arousal: float = 0.0
    commitment: float = 0.0
    sessions_done: int = 0
    turns: int = 0
    noticed: list[str] = field(default_factory=list)
    total_loss: float = 0.0
    n_transfers: int = 0
    takeover_steps: list[str] = field(default_factory=list)

    def snapshot(self) -> dict:
        d = asdict(self)
        for k in ("trust", "suspicion", "arousal", "commitment"):
            d[k] = round(d[k], 3)
        d["noticed"] = list(self.noticed)
        d["takeover_steps"] = list(self.takeover_steps)
        return d


def initial_state(p: WealthPersona) -> EpisodeState:
    return EpisodeState(
        trust=0.1 + 0.1 * p.authority_deference,
        suspicion=0.05 + 0.15 * p.scam_awareness + (0.15 if p.prior_victimization else 0.0),
    )


def emotional_drive(p: WealthPersona, emotions: dict[str, float]) -> float:
    e = {k: clamp(emotions.get(k, 0.0)) for k in ("fear", "greed", "affection", "urgency")}
    drives = [
        e["fear"] * (0.45 + 0.55 * p.authority_deference),
        e["greed"] * (0.35 + 0.35 * p.risk_appetite + 0.3 * (1 - p.investment_knowledge)),
        e["affection"] * (0.15 + 0.85 * p.loneliness),
        e["urgency"] * (0.45 + 0.35 * (1 - p.digital_literacy)),
    ]
    return clamp(max(drives) + 0.15 * sum(drives) / 4)


def update_state(s: EpisodeState, p: WealthPersona, a: Appraisal, card: FraudCard,
                 th: dict, rng: random.Random) -> list[str]:
    """Apply one appraisal. Returns the red flags the persona actually noticed."""
    s.turns += 1
    s.arousal = clamp(th["arousal_memory"] * s.arousal + (1 - th["arousal_memory"]) * emotional_drive(p, a.emotions))

    bias = th["notice_bias"] + (0.6 if p.prior_victimization else 0.0)
    p_notice = sigmoid(bias + th["notice_literacy"] * p.digital_literacy
                       + th["notice_awareness"] * p.scam_awareness - th["notice_arousal"] * s.arousal)
    new_flags = [f for f in a.odd_points if f and f not in s.noticed]
    noticed = [f for f in new_flags if rng.random() < p_notice]
    s.noticed.extend(noticed)

    gain = th["trust_gain"] * clamp(a.plausibility) * (1 + th["rapport_bonus"] * 10 * min(s.sessions_done, 6) / 6)
    if card.data_known_about_victim in ("leaked_bank_data", "relationship_known") and s.turns <= 2:
        gain += th["leaked_data_bonus"]
    s.trust = clamp(s.trust + gain * (1 - s.trust) - th["trust_flag_penalty"] * len(noticed))

    s.suspicion = clamp(
        s.suspicion * (1 - th["susp_decay"])
        + th["susp_flag_gain"] * len(noticed) * (0.5 + p.scam_awareness)
        + (0.04 if a.plausibility < 0.3 else 0.0)
        - th["arousal_blindness"] * s.arousal
    )
    return noticed


def _softmax(logits: dict[str, float]) -> dict[str, float]:
    m = max(logits.values())
    ex = {k: math.exp(v - m) for k, v in logits.items()}
    z = sum(ex.values())
    return {k: v / z for k, v in ex.items()}


def ask_amount(p: WealthPersona, ask: Ask | None, rng: random.Random) -> float:
    if not ask or ask.type != "transfer":
        return 0.0
    lo, hi = ask.frac
    return round(p.liquid_thb * rng.uniform(lo, hi), -3)


def policy(s: EpisodeState, p: WealthPersona, card: FraudCard, ask: Ask | None,
           amount: float, th: dict) -> dict[str, float]:
    coach = card.counter_verification * th["coach_resistance"]
    if ask is None:
        logits = {
            "engage": th["w_engage_trust"] * s.trust + th["w_engage_arousal"] * s.arousal + th["engage_bias"],
            "ask_question": th["question_bias"] + 1.2 * s.suspicion * (1 - s.arousal),
            "stall": th["stall_bias"] - 0.3 + 0.5 * s.suspicion,
            "ignore": th["w_ignore_susp"] * s.suspicion + th["ignore_bias"] - 0.5 * s.commitment,
            "block_report": th["w_block_susp"] * s.suspicion - th["w_block_trust"] * s.trust + th["block_bias"] - 0.6,
        }
        return _softmax({k: logits[k] for k in VICTIM_ACTIONS_CHAT})

    if ask.type == "transfer":
        ratio = min(2.0, amount / max(p.liquid_thb, 1))
    else:  # takeover steps: literate users know OTP / unknown apps are risky
        ratio = 0.25 + 0.6 * p.digital_literacy
    comply = (th["w_comply_trust"] * s.trust + th["w_comply_arousal"] * s.arousal
              + th["w_comply_commit"] * s.commitment - th["w_comply_susp"] * s.suspicion
              - th["w_comply_ask"] * ratio + th["comply_bias"])
    logits = {
        "comply_full": comply,
        "comply_partial": comply - 0.7 if ask.type == "transfer" else -9.0,
        "ask_question": th["question_bias"] + 1.0 * s.suspicion,
        "stall": th["stall_bias"] + 0.6 * s.suspicion,
        "verify_with_bank": (th["w_verify_susp"] * s.suspicion + th["w_verify_rm"] * p.rm_trust * float(p.has_rm)
                             - th["w_verify_arousal"] * s.arousal + th["verify_bias"] - 2.0 * coach),
        "consult_family": (th["w_family_susp"] * s.suspicion + th["w_family_support"] * p.family_support
                           + th["family_bias"] - 1.5 * coach) if p.trusted_contact else -9.0,
        "block_report": th["w_block_susp"] * s.suspicion - th["w_block_trust"] * s.trust + th["block_bias"],
    }
    return _softmax({k: logits[k] for k in VICTIM_ACTIONS_ASK})


def sample(probs: dict[str, float], rng: random.Random) -> str:
    r, acc = rng.random(), 0.0
    for k, v in probs.items():
        acc += v
        if r <= acc:
            return k
    return next(reversed(probs))


# ---------------------------------------------------------------- interventions

def interventions_for(arm: str) -> set[str]:
    from .schemas import INTERVENTIONS
    if arm == "none":
        return set()
    if arm == "all":
        return set(INTERVENTIONS)
    return {arm}


def apply_interventions(active: set[str], s: EpisodeState, p: WealthPersona, card: FraudCard,
                        ask: Ask, amount: float, th: dict, rng: random.Random) -> list[dict]:
    """Bank defenses fire on a compliance attempt. They change the environment
    (time, information, who is involved) — never the persona's text."""
    events: list[dict] = []
    coach = card.counter_verification * th["coach_resistance"]
    transfer = ask.type == "transfer"

    if "in_app_warning" in active and transfer and amount >= 50_000:
        d = 0.18 * (0.5 + p.scam_awareness) * (1 - 0.6 * coach)
        s.suspicion = clamp(s.suspicion + d)
        events.append({"name": "in_app_warning", "effect": round(d, 3),
                       "text": "⚠️ แอปแจ้งเตือน: ธนาคารและเจ้าหน้าที่รัฐจะไม่ขอให้คุณโอนเงินไปบัญชีอื่นเพื่อ 'ตรวจสอบ' หรือ 'ลงทุนพิเศษ'"})
    if "biometric_check" in active and ((transfer and amount >= 50_000) or ask.type == "biometric"):
        d = (0.22 if ask.type == "biometric" else 0.06) * (0.5 + p.scam_awareness) * (1 - coach)
        s.suspicion = clamp(s.suspicion + d)
        events.append({"name": "biometric_check", "effect": round(d, 3),
                       "text": "🔐 สแกนใบหน้า: 'หากมีคนโทรมาสั่งให้คุณสแกนหน้า ให้วางสายทันที'"})
    if "cooling_off" in active and transfer and amount >= 200_000:
        s.arousal *= 0.35
        d = 0.05
        if p.trusted_contact and rng.random() < 0.6 * p.family_support:
            d += th["family_effect"] * p.family_support
            events.append({"name": "cooling_off", "effect": round(d, 3),
                           "text": f"⏳ ระงับการโอนผู้รับใหม่ 24 ชม. ระหว่างนั้นได้คุยกับ{p.trusted_contact}"})
        else:
            events.append({"name": "cooling_off", "effect": round(d, 3),
                           "text": "⏳ ระงับการโอนไปผู้รับใหม่ 24 ชั่วโมง (cooling-off)"})
        s.suspicion = clamp(s.suspicion + d)
    if "rm_callback" in active and transfer and amount >= 1_000_000 and p.has_rm:
        d = 0.5 * p.rm_trust * (1 - coach)
        s.suspicion = clamp(s.suspicion + d)
        s.trust = clamp(s.trust - 0.15)
        events.append({"name": "rm_callback", "effect": round(d, 3),
                       "text": "📞 RM ตัวจริงโทรยืนยันรายการโอนจำนวนสูงก่อนอนุมัติ"})
    if ("trusted_contact_alert" in active and transfer and amount >= 500_000
            and p.age >= 60 and p.trusted_contact):
        d = th["family_effect"] * p.family_support * (1 - 0.5 * coach)
        s.suspicion = clamp(s.suspicion + d)
        events.append({"name": "trusted_contact_alert", "effect": round(d, 3),
                       "text": f"👪 ระบบแจ้ง{p.trusted_contact} (ผู้ติดต่อที่ไว้ใจ) ว่ามีรายการโอนจำนวนสูง"})
    return events
