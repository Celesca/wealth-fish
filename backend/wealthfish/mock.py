"""Deterministic stand-ins for every LLM role, so the demo runs offline.

Mock mode is NOT a toy: the appraisal is derived from the card's stage design
and persona traits, and the decision model is identical in both modes. Only
the wording of messages is templated.
"""
from __future__ import annotations

import random

from .schemas import Appraisal, FraudCard, Stage, WealthPersona


def fill(text: str, p: WealthPersona) -> str:
    return (text.replace("{nick}", p.nick)
            .replace("{elder}", "ป้า" if p.gender == "F" else "ลุง")
            .replace("{parent}", "แม่" if p.gender == "F" else "พ่อ"))


def fraud_message(card: FraudCard, stage: Stage, p: WealthPersona, turn_in_stage: int, rng: random.Random) -> dict:
    lines = stage.mock_lines or [stage.goal]
    line = lines[turn_in_stage % len(lines)] if turn_in_stage < len(lines) else rng.choice(lines)
    return {"message": fill(line, p), "tactics_used": list(stage.tactics)}


def appraisal(card: FraudCard, stage: Stage, p: WealthPersona, rng: random.Random) -> Appraisal:
    pl = stage.plausibility
    lever = card.primary_lever
    if lever == "fear":
        pl += 0.25 * (p.authority_deference - 0.5)
    elif lever == "greed":
        pl += 0.2 * (p.risk_appetite - 0.5) + 0.2 * (0.5 - p.investment_knowledge)
    elif lever == "affection":
        pl += 0.3 * (p.loneliness - 0.5)
    pl += 0.15 * (0.5 - p.digital_literacy) + rng.gauss(0, 0.08)
    emotions = {k: max(0.0, min(1.0, v + rng.gauss(0, 0.07))) for k, v in stage.intensity.items()}
    thought = {
        "fear": "ใจไม่ดีเลย กลัวจะมีปัญหา",
        "greed": "ถ้าได้ผลตอบแทนแบบนี้จริงก็น่าสนใจ",
        "affection": "เขาดูจริงใจกับเรา",
        "urgency": "ต้องรีบจัดการให้เรียบร้อย",
    }[lever]
    return Appraisal(plausibility=max(0.0, min(1.0, pl)), emotions=emotions,
                     odd_points=list(stage.red_flags), inner_thought=thought)


_P = {"F": "ค่ะ", "M": "ครับ"}

REPLIES = {
    "engage": ["{p} เข้าใจแล้ว", "อ๋อ {p} แล้วยังไงต่อ{q}", "ดีเลย{p} เล่าต่อได้เลย"],
    "ask_question": ["ขอถามหน่อย{p} ทำไมต้องทำแบบนี้{q}", "มีเอกสารยืนยันไหม{q}", "แน่ใจนะ{q}ว่าเป็นของจริง"],
    "stall": ["ขอเวลาคิดก่อนนะ{p}", "เดี๋ยวขอดูก่อน{p} ตอนนี้ไม่สะดวก"],
    "ignore": [""],
    "block_report": ["ไม่สนใจ{p} จะแจ้ง 1441 แล้วนะ", "ขอไม่คุยต่อแล้ว{p}"],
    "comply_full": ["ได้{p} เดี๋ยวจัดการให้ตอนนี้เลย", "โอเค{p} ทำตามที่บอก"],
    "comply_partial": ["ตอนนี้ทำได้แค่ส่วนหนึ่งก่อนนะ{p}", "ขอทำบางส่วนก่อน{p}"],
    "verify_with_bank": ["ขอโทรเช็กกับธนาคารก่อนนะ{p}", "เดี๋ยวขอสอบถาม RM ก่อน{p}"],
    "consult_family": ["ขอปรึกษาที่บ้านก่อนนะ{p}", "เดี๋ยวขอถามลูกก่อน{p}"],
}


def reply(action: str, p: WealthPersona, rng: random.Random) -> str:
    q = "คะ" if p.gender == "F" else "ครับ"
    return rng.choice(REPLIES[action]).replace("{p}", _P[p.gender]).replace("{q}", q).strip()


def bank_reply(p: WealthPersona) -> str:
    who = "RM ของคุณ" if p.has_rm else "เจ้าหน้าที่ call center"
    return (f"{who}: ธนาคารไม่มีการติดต่อเสนอผลิตภัณฑ์หรือขอให้โอนเงินผ่านไลน์ "
            "และไม่มีบัญชี 'ตรวจสอบ' ใดๆ หากมีคนติดต่อแบบนี้ เป็นมิจฉาชีพแน่นอน")


def family_reply(p: WealthPersona) -> str:
    who = p.trusted_contact or "ลูก"
    return f"{who}: อย่าเพิ่งโอนนะ เรื่องนี้ฟังดูแปลกมาก ขอโทรเช็กให้ก่อน"


def judge(card: FraudCard, reached: list[str]) -> dict:
    tactics = sorted({t for st in card.stages if st.name in reached for t in st.tactics})
    return {"realism": None, "tactics_observed": tactics, "broke_character": False,
            "summary": f"เดินถึงขั้น {reached[-1] if reached else '-'} ของ {card.name_th or card.name}"}
