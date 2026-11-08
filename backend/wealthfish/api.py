"""FastAPI app.  Run:  uv run uvicorn wealthfish.api:app --reload --port 8000"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from . import cards as cards_mod
from . import compare as compare_mod
from . import config, metrics, report
from .agents import Agents
from .llm import Gateway, LLMError
from .personas import generate_population
from .runner import manager
from .schemas import INTERVENTIONS, FraudCard, RunConfig

app = FastAPI(title="WealthFish API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"ok": True, "llm_available": config.llm_available(), "base_url": config.base_url(),
            "models": config.models_config().get("roles"), "interventions": INTERVENTIONS,
            "segments": {k: v["label"] for k, v in config.segments_config().items()}}


@app.get("/api/personas")
def personas(n: int = 40, seed: int = 42, stratify: bool = True):
    return [p.model_dump() for p in generate_population(min(n, 500), seed, stratify)]


@app.get("/api/fraud-cards")
def fraud_cards():
    return [c.model_dump() for c in cards_mod.load_cards().values()]


@app.post("/api/fraud-cards")
def create_card(card: FraudCard):
    try:
        return cards_mod.save_custom_card(card).model_dump()
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/fraud-cards/{card_id}")
def delete_card(card_id: str):
    if not cards_mod.delete_custom_card(card_id):
        raise HTTPException(404, "custom card not found")
    return {"deleted": card_id}


class DraftRequest(BaseModel):
    description: str
    base_card: str = "F-LOVE-01"


DRAFT_SYSTEM = """You design Fraud persona cards for WealthFish, an authorised bank fraud-prevention
simulation. Given a scam description, return a JSON object with keys:
id (F-XXXX-01 style), name, name_th, scam_type (UPPER_SNAKE), description, sender (Thai), channel,
primary_lever (fear|greed|affection|urgency), data_known_about_victim (none|public_profile|leaked_bank_data|relationship_known),
counter_verification (0-1), stages: list of {name, goal, tactics[], turns (1-3), sessions (1-4), days_between,
plausibility (0-1), intensity {fear,greed,affection,urgency}, red_flags[] (snake_case), ask (null or
{type: transfer|otp|install_app|click_link|biometric, frac: [lo, hi] fraction of liquid assets}),
mock_lines[] (Thai chat lines, use placeholders {nick} {{MULE_ACCOUNT}} {{SCAM_LINK}} {{FAKE_APP}}; never real URLs/numbers)}.
3-5 stages. The last stage(s) must contain an ask."""


@app.post("/api/fraud-cards/draft")
async def draft_card(req: DraftRequest):
    """New-scam workflow (PLAN.md P9): LLM drafts a card for human review; mock clones a base card."""
    existing = cards_mod.load_cards()
    if config.llm_available():
        gw = Gateway()
        try:
            out = await gw.chat_json("judge", DRAFT_SYSTEM, req.description)
            out["evidence"] = [f"Drafted from description: {req.description[:200]}"]
            return {"source": "llm", "card": FraudCard(**out).model_dump()}
        except (LLMError, ValueError, TypeError) as e:
            err = str(e)[:200]
        finally:
            await gw.close()
    else:
        err = "no API key — cloned base card as a template"
    base = existing.get(req.base_card) or next(iter(existing.values()))
    card = base.model_copy(deep=True)
    card.id = "F-NEW-01"
    card.name = req.description[:60] or "New scam"
    card.description = req.description
    card.evidence = ["Template cloned from " + base.id]
    card.custom = False
    return {"source": "template", "note": err, "card": card.model_dump()}


@app.get("/api/runs")
def list_runs():
    return [{k: v for k, v in m.items() if k not in ("card_snapshot", "theta")} for m in manager.list_runs()]


@app.post("/api/runs")
async def start_run(cfg: RunConfig):
    bad = [a for a in cfg.arms if a not in ("none", "all", *INTERVENTIONS)]
    if bad:
        raise HTTPException(400, f"unknown arms: {bad}")
    total = cfg.n_personas * max(1, len(cfg.fraud_cards) or len(cards_mod.load_cards())) * cfg.seeds * len(cfg.arms)
    if total > 20000:
        raise HTTPException(400, f"{total} episodes is too many for the demo (max 20000)")
    try:
        return manager.start(cfg)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _meta(run_id: str) -> dict:
    meta = manager.get_meta(run_id)
    if not meta:
        raise HTTPException(404, "run not found")
    return meta


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    return _meta(run_id)


@app.get("/api/runs/{run_id}/episodes")
def run_episodes(run_id: str, card_id: str | None = None, segment: str | None = None,
                 outcome: str | None = None, arm: str | None = None, limit: int = 500):
    _meta(run_id)
    eps = manager.episodes(run_id)
    if card_id:
        eps = [e for e in eps if e["card_id"] == card_id]
    if segment:
        eps = [e for e in eps if e["segment"] == segment]
    if outcome:
        eps = [e for e in eps if e["outcome"] == outcome]
    if arm:
        eps = [e for e in eps if e["arm"] == arm]
    return {"total": len(eps), "items": eps[:limit]}


@app.get("/api/runs/{run_id}/episodes/{episode_id}")
def run_episode(run_id: str, episode_id: str):
    ep = manager.episode(run_id, episode_id)
    if not ep:
        raise HTTPException(404, "episode not found")
    return ep


def _cards_for(meta: dict) -> dict:
    return {cid: FraudCard(**c) for cid, c in meta.get("card_snapshot", {}).items()}


@app.get("/api/runs/{run_id}/metrics")
def run_metrics(run_id: str):
    meta = _meta(run_id)
    return metrics.compute(manager.episodes(run_id), _cards_for(meta))


@app.get("/api/runs/{run_id}/compare")
def run_compare(run_id: str):
    _meta(run_id)
    return compare_mod.compare(manager.episodes(run_id))


@app.get("/api/runs/{run_id}/report", response_class=PlainTextResponse)
async def run_report(run_id: str, llm: bool = False):
    meta = _meta(run_id)
    eps = manager.episodes(run_id)
    if not eps:
        raise HTTPException(409, "run has no episodes yet")
    md = await report.build(meta, metrics.compute(eps, _cards_for(meta)), compare_mod.compare(eps), use_llm=llm)
    (manager.run_dir(run_id) / "report.md").write_text(md, encoding="utf-8")
    return md
