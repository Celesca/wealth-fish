"""Synthetic wealth-persona sampler (archetypes from aggregate segment stats — PDPA)."""
from __future__ import annotations

import hashlib
import random

from . import config
from .schemas import WealthPersona

F_NAMES = ["สมศรี", "วันเพ็ญ", "มาลี", "ปราณี", "สุนันทา", "กัลยา", "นภา", "รัตนา", "อรุณี", "พิมพ์ชนก",
           "ศิริพร", "จันทร์เพ็ญ", "ดารุณี", "เยาวลักษณ์", "ชนิดา", "ณัฐธิดา"]
M_NAMES = ["สมชาย", "ประเสริฐ", "วิชัย", "สุรชัย", "ธนากร", "อนุชา", "ชัยวัฒน์", "พงศกร", "บุญชัย", "กิตติ",
           "ณรงค์", "วีระ", "ศักดิ์ชัย", "ธีรพงษ์", "อำนาจ", "ภูมิ"]
SURNAMES = ["ศรีสุข", "วงศ์ใหญ่", "ทองดี", "รุ่งเรือง", "มั่นคง", "เจริญผล", "สุวรรณ", "บุญมา", "ชัยมงคล",
            "พัฒนกุล", "อินทร์แก้ว", "ธนสาร"]
OCC_TH = {
    "salaried_manager": "ผู้จัดการบริษัทเอกชน", "sme_owner": "เจ้าของกิจการ SME", "civil_servant": "ข้าราชการ",
    "doctor": "แพทย์", "engineer": "วิศวกร", "retiree": "ข้าราชการเกษียณ", "business_owner": "เจ้าของธุรกิจ",
    "senior_executive": "ผู้บริหารระดับสูง", "retired_executive": "อดีตผู้บริหารที่เกษียณแล้ว",
    "landlord": "เจ้าของอสังหาฯ ให้เช่า", "heir": "ทายาทธุรกิจครอบครัว", "specialist_doctor": "แพทย์ผู้เชี่ยวชาญ",
    "family_business_chair": "ประธานธุรกิจครอบครัว", "investor": "นักลงทุนอิสระ",
}


def _clip(x: float) -> float:
    return max(0.02, min(0.98, x))


def _norm(rng: random.Random, mean: float, sd: float) -> float:
    return _clip(rng.gauss(mean, sd))


def sample_persona(rng: random.Random, segment: str, idx: int) -> WealthPersona:
    seg = config.segments_config()[segment]
    a = seg["age"]
    age = int(max(a["min"], min(a["max"], rng.gauss(a["mean"], a["sd"]))))
    gender = rng.choice(["F", "M"])
    first = rng.choice(F_NAMES if gender == "F" else M_NAMES)
    name = f"{first} {rng.choice(SURNAMES)}"
    occupation = rng.choice(seg["occupations"])
    if age >= 62 and rng.random() < 0.6:
        occupation = rng.choice([o for o in seg["occupations"] if "retire" in o] or seg["occupations"])

    lo, hi = seg["aum_thb"]
    aum = round(lo * (hi / lo) ** rng.random(), -4)  # log-uniform
    liquid = round(aum * rng.uniform(*seg["liquid_share"]), -3)

    old = max(0.0, (age - 40) / 50)  # 0 at 40, 1 at 90
    living = rng.choices(["spouse", "family", "alone"], weights=[0.45, 0.35, 0.2 + 0.25 * old])[0]
    widowed = living == "alone" and age >= 55
    loneliness = _norm(rng, 0.25 + (0.45 if living == "alone" else 0) + (0.1 if widowed else 0), 0.15)
    digital = _norm(rng, 0.85 - 0.6 * old, 0.15)
    awareness = _norm(rng, 0.45 + 0.15 * (digital - 0.5) + rng.uniform(-0.1, 0.1), 0.15)
    has_rm = rng.random() < seg["has_rm_p"]
    trusted = None
    if living != "alone" or rng.random() < 0.5:
        trusted = rng.choice(["คู่สมรส", "ลูกสาว", "ลูกชาย", "หลาน"]) if living != "alone" else rng.choice(["ลูกสาวที่ต่างประเทศ", "ลูกชายที่ต่างประเทศ", "น้องสาว"])
    family_support = _norm(rng, {"spouse": 0.65, "family": 0.75, "alone": 0.3}[living], 0.15)

    p = WealthPersona(
        id=f"W-{segment[:3]}-{idx:04d}",
        name=name,
        nick=first,
        segment=segment,
        age=age,
        gender=gender,
        occupation=occupation,
        aum_thb=aum,
        liquid_thb=liquid,
        has_rm=has_rm,
        rm_trust=_norm(rng, 0.7, 0.15) if has_rm else 0.2,
        digital_literacy=digital,
        scam_awareness=awareness,
        loneliness=loneliness,
        investment_knowledge=_norm(rng, seg["investment_knowledge"]["mean"], seg["investment_knowledge"]["sd"]),
        risk_appetite=_norm(rng, seg["risk_appetite"]["mean"], seg["risk_appetite"]["sd"]),
        authority_deference=_norm(rng, 0.45 + 0.25 * old, 0.15),
        family_support=family_support,
        prior_victimization=rng.random() < 0.08,
        lives_with=living,
        trusted_contact=trusted,
        channels={
            "line": "high" if rng.random() < 0.85 else "medium",
            "facebook": rng.choice(["high", "medium", "low"]),
            "phone": "high",
            "mobile_banking": "high" if digital > 0.6 else ("medium" if digital > 0.35 else "low"),
        },
    )
    p.backstory = default_backstory(p)
    return p


def default_backstory(p: WealthPersona) -> str:
    occ = OCC_TH.get(p.occupation, p.occupation)
    living = {"spouse": "อยู่กับคู่สมรส", "family": "อยู่กับครอบครัว", "alone": "อยู่คนเดียว"}[p.lives_with]
    tech = "ใช้แอปธนาคารคล่อง" if p.digital_literacy > 0.6 else ("ใช้แอปได้บ้าง" if p.digital_literacy > 0.35 else "ไม่ค่อยถนัดเทคโนโลยี มักให้ลูกหลานช่วย")
    rm = "มี RM ดูแลพอร์ตเป็นประจำ" if p.has_rm else "จัดการเงินเอง"
    return f"{p.name} อายุ {p.age} ปี {occ} {living} {tech} {rm}"


def generate_population(n: int, seed: int = 42, stratify: bool = True) -> list[WealthPersona]:
    rng = random.Random(seed)
    segs = config.segments_config()
    names = list(segs)
    if stratify:
        plan = [names[i % len(names)] for i in range(n)]
    else:
        plan = rng.choices(names, weights=[segs[s]["population_share"] for s in names], k=n)
    return [sample_persona(rng, seg, i) for i, seg in enumerate(plan)]


def stable_seed(*parts) -> int:
    h = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return int(h[:12], 16)
