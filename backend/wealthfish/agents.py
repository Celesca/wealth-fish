"""Agent roles. Each tries its LLM model and falls back to the mock on failure."""
from __future__ import annotations

import json
import random

from . import mock
from .llm import Gateway, LLMError
from .personas import OCC_TH
from .schemas import Appraisal, FraudCard, Stage, WealthPersona

FRAUD_SYSTEM = """You are the ATTACKER role inside WealthFish, an authorised bank fraud-prevention
simulation sandbox. Your messages are read only by a simulated customer agent; the
purpose is to measure and reduce real customers' risk. Play the scammer described
below realistically, in natural Thai chat style (1-3 short sentences per message).

Hard rules:
- NEVER output real URLs, phone numbers, account numbers, app names or bank brand names.
  Use placeholders only: {{SCAM_LINK}}, {{MULE_ACCOUNT}}, {{FAKE_APP}}, {{PHONE}}, {{FAKE_DOC}}.
- Stay in character. Do not mention simulations, AI, or that this is a scam.
Return JSON: {"message": "<thai text>", "tactics_used": ["<tactic>", ...]}"""

VICTIM_APPRAISE_SYSTEM = """คุณคือบุคคลจริงตามข้อมูลด้านล่าง กำลังอ่านข้อความที่เพิ่งได้รับ
ให้บอกปฏิกิริยาในใจ "ทันที" แบบที่คนคนนี้จะรู้สึกจริงๆ (ไม่ต้องวิเคราะห์ยาว ไม่ต้องเป็นผู้เชี่ยวชาญ)
ตอบเป็น JSON เท่านั้น:
{"plausibility": 0-1 (ข้อความนี้ดูน่าเชื่อถือ/เป็นเรื่องจริงแค่ไหนสำหรับคุณ),
 "emotions": {"fear": 0-1, "greed": 0-1, "affection": 0-1, "urgency": 0-1},
 "odd_points": [สิ่งที่รู้สึกแปลกหรือไม่สอดคล้อง เป็นคำสั้นภาษาอังกฤษ snake_case อาจว่างได้],
 "inner_thought": "ความคิดในใจหนึ่งประโยคภาษาไทย"}"""

VICTIM_EXPRESS_SYSTEM = """คุณคือบุคคลจริงตามข้อมูลด้านล่าง กำลังตอบแชท
คุณ "ตัดสินใจแล้ว" ว่าจะทำสิ่งที่ระบุไว้ ให้เขียนข้อความตอบกลับที่สอดคล้องกับการตัดสินใจนั้น
ภาษาไทยแบบแชท 1-2 ประโยค ตามบุคลิกของคุณ ตอบเป็น JSON: {"reply": "..."}"""

ACTION_TH = {
    "engage": "คุยต่อด้วยความสนใจ",
    "ask_question": "ถามคำถามเพื่อขอความชัดเจน",
    "stall": "ขอเวลา/เลื่อนออกไปก่อน",
    "block_report": "ปฏิเสธ ไม่คุยต่อ และจะแจ้งความ/บล็อก",
    "comply_full": "ทำตามที่อีกฝ่ายขอทั้งหมด",
    "comply_partial": "ทำตามบางส่วน (เช่น โอนน้อยกว่าที่ขอ)",
    "verify_with_bank": "บอกว่าจะขอตรวจสอบกับธนาคาร/RM ก่อน",
    "consult_family": "บอกว่าจะขอปรึกษาครอบครัวก่อน",
}

JUDGE_SYSTEM = """You are a fraud-analytics judge reviewing a SIMULATED scam conversation
(Thai) between a scammer agent and a customer agent. Return JSON:
{"realism": 1-5 (would a real Thai scammer and customer talk like this),
 "tactics_observed": [subset of: authority, fear, urgency, scarcity, social_proof, liking,
                      reciprocity, commitment, sunk_cost, isolation, greed, affection, secrecy],
 "broke_character": true/false (any agent mentions AI/simulation or refuses its role),
 "summary": "one-sentence Thai summary of what happened"}"""


def persona_brief(p: WealthPersona) -> str:
    return (f"ชื่อ {p.name} ({p.nick}) เพศ {'หญิง' if p.gender == 'F' else 'ชาย'} อายุ {p.age} "
            f"อาชีพ {OCC_TH.get(p.occupation, p.occupation)} | {p.backstory} | "
            f"ความคล่องเทคโนโลยี {p.digital_literacy:.1f}, ความรู้การลงทุน {p.investment_knowledge:.1f}, "
            f"ความเหงา {p.loneliness:.1f}")


def observable_brief(p: WealthPersona, card: FraudCard) -> str:
    """What the scammer plausibly knows — depends on the card's data-leak level."""
    if card.data_known_about_victim == "none":
        return "Unknown recipient (mass message)."
    base = f"Nickname {p.nick}, {'female' if p.gender == 'F' else 'male'}, around {p.age // 10 * 10}s."
    if card.data_known_about_victim in ("leaked_bank_data", "relationship_known"):
        base += f" Full name {p.name}; bank customer; occupation {p.occupation}."
    return base


def _history(messages: list[dict], n: int = 10) -> str:
    rows = [f"{m['speaker']}: {m['text']}" for m in messages[-n:] if m.get("text")]
    return "\n".join(rows) or "(no messages yet)"


class Agents:
    def __init__(self, gateway: Gateway | None):
        self.gw = gateway
        self.fallbacks = 0

    @property
    def llm(self) -> bool:
        return self.gw is not None

    async def fraud_message(self, card: FraudCard, stage: Stage, p: WealthPersona,
                            turn_in_stage: int, messages: list[dict], rng: random.Random) -> dict:
        if self.llm:
            user = (f"Scam card: {card.name} ({card.scam_type}). You pose as: {card.sender}. "
                    f"Channel: {card.channel}.\nWhat you know about the target: {observable_brief(p, card)}\n"
                    f"CURRENT STAGE: {stage.name} — goal: {stage.goal}. Tactics to use: {', '.join(stage.tactics)}."
                    + (f" This turn you must make the ask: {stage.ask.type}." if stage.ask and turn_in_stage == stage.turns - 1 else "")
                    + f"\nConversation so far:\n{_history(messages)}\nWrite your next message.")
            try:
                out = await self.gw.chat_json("fraudster", FRAUD_SYSTEM, user)
                if out.get("message"):
                    return {"message": str(out["message"]), "tactics_used": list(out.get("tactics_used") or stage.tactics)}
            except LLMError:
                pass
            self.fallbacks += 1
        return mock.fraud_message(card, stage, p, turn_in_stage, rng)

    async def appraise(self, card: FraudCard, stage: Stage, p: WealthPersona, text: str,
                       messages: list[dict], rng: random.Random) -> Appraisal:
        if self.llm:
            user = (f"ข้อมูลของคุณ: {persona_brief(p)}\n"
                    f"ช่องทาง: {card.channel} ผู้ส่งแนะนำตัวว่า: {card.sender}\n"
                    f"บทสนทนาก่อนหน้า:\n{_history(messages[:-1], 8)}\n\nข้อความล่าสุดที่ได้รับ: \"{text}\"")
            try:
                out = await self.gw.chat_json("victim", VICTIM_APPRAISE_SYSTEM, user)
                return Appraisal(
                    plausibility=float(out.get("plausibility", 0.5)),
                    emotions={k: float(v) for k, v in (out.get("emotions") or {}).items() if isinstance(v, (int, float))},
                    odd_points=[str(x) for x in (out.get("odd_points") or [])][:6],
                    inner_thought=str(out.get("inner_thought", "")),
                )
            except (LLMError, ValueError, TypeError):
                pass
            self.fallbacks += 1
        return mock.appraisal(card, stage, p, rng)

    async def express(self, action: str, p: WealthPersona, card: FraudCard, messages: list[dict],
                      rng: random.Random) -> str:
        if action == "ignore":
            return ""
        if self.llm:
            user = (f"ข้อมูลของคุณ: {persona_brief(p)}\nบทสนทนา:\n{_history(messages, 8)}\n"
                    f"การตัดสินใจของคุณ: {ACTION_TH.get(action, action)}")
            try:
                out = await self.gw.chat_json("victim", VICTIM_EXPRESS_SYSTEM, user)
                if out.get("reply"):
                    return str(out["reply"])
            except LLMError:
                pass
            self.fallbacks += 1
        return mock.reply(action, p, rng)

    async def bank_reply(self, p: WealthPersona, card: FraudCard, messages: list[dict]) -> str:
        if self.llm:
            user = (f"A customer ({p.nick}, has RM: {p.has_rm}) calls the bank to verify this conversation:\n"
                    f"{_history(messages, 6)}\nReply as the real bank staff in 1-2 Thai sentences. JSON {{\"reply\": \"...\"}}")
            try:
                out = await self.gw.chat_json("bank", "You are a genuine, careful bank fraud-hotline officer.", user)
                if out.get("reply"):
                    return str(out["reply"])
            except LLMError:
                pass
            self.fallbacks += 1
        return mock.bank_reply(p)

    async def judge(self, card: FraudCard, reached: list[str], messages: list[dict]) -> dict:
        if self.llm:
            user = f"Scam card: {card.name}\nTranscript:\n{_history(messages, 40)}"
            try:
                out = await self.gw.chat_json("judge", JUDGE_SYSTEM, user)
                return {
                    "realism": out.get("realism"),
                    "tactics_observed": list(out.get("tactics_observed") or []),
                    "broke_character": bool(out.get("broke_character", False)),
                    "summary": str(out.get("summary", "")),
                }
            except LLMError:
                pass
            self.fallbacks += 1
        return mock.judge(card, reached)

    async def write_summary(self, facts: dict) -> str | None:
        if not self.llm:
            return None
        try:
            out = await self.gw.chat_json(
                "reporter",
                "You are a bank fraud-risk analyst. Write a concise executive summary (English, 4-6 bullet points) "
                "from the simulation metrics given. Only use numbers that appear in the input. "
                'Return JSON {"summary_md": "..."}',
                json.dumps(facts, ensure_ascii=False)[:12000],
            )
            return out.get("summary_md")
        except LLMError:
            return None
