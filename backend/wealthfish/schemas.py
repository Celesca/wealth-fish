"""Pydantic models shared by the engine and the API."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

AskType = Literal["transfer", "otp", "install_app", "click_link", "biometric", "info"]

VICTIM_ACTIONS_ASK = [
    "comply_full", "comply_partial", "ask_question", "stall",
    "verify_with_bank", "consult_family", "block_report",
]
VICTIM_ACTIONS_CHAT = ["engage", "ask_question", "stall", "ignore", "block_report"]

INTERVENTIONS = ["in_app_warning", "cooling_off", "rm_callback", "biometric_check", "trusted_contact_alert"]


class WealthPersona(BaseModel):
    id: str
    name: str
    nick: str
    segment: str
    age: int
    gender: Literal["F", "M"]
    occupation: str
    aum_thb: float
    liquid_thb: float
    has_rm: bool
    rm_trust: float = Field(ge=0, le=1)
    digital_literacy: float = Field(ge=0, le=1)
    scam_awareness: float = Field(ge=0, le=1)
    loneliness: float = Field(ge=0, le=1)
    investment_knowledge: float = Field(ge=0, le=1)
    risk_appetite: float = Field(ge=0, le=1)
    authority_deference: float = Field(ge=0, le=1)
    family_support: float = Field(ge=0, le=1)
    prior_victimization: bool = False
    lives_with: str = "family"
    trusted_contact: Optional[str] = None
    channels: dict[str, str] = {}
    backstory: str = ""


class Ask(BaseModel):
    type: AskType
    frac: list[float] = [0.0, 0.0]  # fraction of liquid assets requested


class Stage(BaseModel):
    name: str
    goal: str
    tactics: list[str] = []
    turns: int = 2
    sessions: int = 1
    days_between: float = 1
    plausibility: float = 0.5
    intensity: dict[str, float] = {}
    red_flags: list[str] = []
    ask: Optional[Ask] = None
    mock_lines: list[str] = []


class FraudCard(BaseModel):
    id: str
    name: str
    name_th: str = ""
    scam_type: str
    description: str = ""
    sender: str
    channel: str
    primary_lever: Literal["fear", "greed", "affection", "urgency"]
    data_known_about_victim: str = "none"
    counter_verification: float = Field(0.3, ge=0, le=1)
    takeover_frac: list[float] = [0.3, 0.7]
    evidence: list[str] = []
    stages: list[Stage]
    custom: bool = False


class Appraisal(BaseModel):
    plausibility: float = 0.5
    emotions: dict[str, float] = {}
    odd_points: list[str] = []
    inner_thought: str = ""


class RunConfig(BaseModel):
    n_personas: int = Field(40, ge=1, le=2000)
    persona_seed: int = 42
    stratify: bool = True  # equal personas per segment (re-weighted in comparisons)
    fraud_cards: list[str] = []  # empty = all
    seeds: int = Field(1, ge=1, le=10)
    arms: list[str] = ["none"]  # "none", an intervention name, or "all"
    mode: Literal["auto", "llm", "mock"] = "auto"
    judge: bool = True
    max_turns: int = 40
    label: str = ""
