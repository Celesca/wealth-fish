"""Batch runs: personas × cards × seeds × arms, persisted to runs/<run_id>/."""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
import traceback
from datetime import datetime, timezone

from . import config
from .agents import Agents
from .cards import load_cards
from .episode import run_episode
from .llm import Gateway
from .personas import generate_population
from .schemas import RunConfig

SUMMARY_DROP = {"messages"}


class RunManager:
    def __init__(self) -> None:
        self.live: dict[str, dict] = {}
        self.tasks: dict[str, asyncio.Task] = {}

    # ---------------------------------------------------------------- storage
    def run_dir(self, run_id: str):
        return config.RUNS_DIR / run_id

    def _write_meta(self, meta: dict) -> None:
        d = self.run_dir(meta["run_id"])
        d.mkdir(parents=True, exist_ok=True)
        (d / "run.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))

    def list_runs(self) -> list[dict]:
        out = []
        if config.RUNS_DIR.exists():
            for p in config.RUNS_DIR.glob("*/run.json"):
                meta = self.live.get(p.parent.name) or json.loads(p.read_text())
                out.append(meta)
        return sorted(out, key=lambda m: m.get("created_at", ""), reverse=True)

    def get_meta(self, run_id: str) -> dict | None:
        if run_id in self.live:
            return self.live[run_id]
        p = self.run_dir(run_id) / "run.json"
        return json.loads(p.read_text()) if p.exists() else None

    def episodes(self, run_id: str) -> list[dict]:
        p = self.run_dir(run_id) / "episodes.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]

    def episode(self, run_id: str, episode_id: str) -> dict | None:
        p = self.run_dir(run_id) / "episodes" / f"{episode_id}.json"
        return json.loads(p.read_text()) if p.exists() else None

    # ---------------------------------------------------------------- execution
    def start(self, cfg: RunConfig) -> dict:
        cards = load_cards()
        card_ids = cfg.fraud_cards or list(cards)
        unknown = [c for c in card_ids if c not in cards]
        if unknown:
            raise ValueError(f"unknown fraud cards: {unknown}")
        mode = cfg.mode
        if mode == "auto":
            mode = "llm" if config.llm_available() else "mock"
        if mode == "llm" and not config.llm_available():
            raise ValueError("mode=llm but no API key configured (set OPENROUTER_API_KEY or LLM_API_KEY)")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        run_id = f"{stamp}-{hashlib.sha1(cfg.model_dump_json().encode()).hexdigest()[:5]}"
        total = cfg.n_personas * len(card_ids) * cfg.seeds * len(cfg.arms)
        meta = {
            "run_id": run_id, "label": cfg.label or run_id, "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "queued", "mode": mode, "config": cfg.model_dump(), "card_ids": card_ids,
            "total": total, "done": 0, "errors": 0, "llm_stats": None, "llm_fallbacks": 0,
            "models": config.models_config().get("roles") if mode == "llm" else None,
            "theta": config.theta(),
            "card_snapshot": {cid: cards[cid].model_dump() for cid in card_ids},
        }
        self.live[run_id] = meta
        self._write_meta(meta)
        self.tasks[run_id] = asyncio.create_task(self._execute(run_id, cfg, card_ids, mode))
        return meta

    async def _execute(self, run_id: str, cfg: RunConfig, card_ids: list[str], mode: str) -> None:
        meta = self.live[run_id]
        meta["status"] = "running"
        t0 = time.monotonic()
        cards = load_cards()
        personas = generate_population(cfg.n_personas, cfg.persona_seed, cfg.stratify)
        th = meta["theta"]
        gateway = Gateway() if mode == "llm" else None
        agents = Agents(gateway)
        d = self.run_dir(run_id)
        (d / "episodes").mkdir(parents=True, exist_ok=True)
        (d / "personas.json").write_text(json.dumps([p.model_dump() for p in personas], ensure_ascii=False))
        sem = asyncio.Semaphore(6 if mode == "llm" else 64)
        lock = asyncio.Lock()
        summary_f = open(d / "episodes.jsonl", "w", encoding="utf-8")

        async def one(p, card, seed, arm):
            async with sem:
                try:
                    ep = await run_episode(p, card, arm, seed, agents, th, cfg.max_turns,
                                           judge=cfg.judge and mode == "llm")
                except Exception:
                    meta["errors"] += 1
                    meta["last_error"] = traceback.format_exc()[-800:]
                    return
                (d / "episodes" / f"{ep['episode_id']}.json").write_text(json.dumps(ep, ensure_ascii=False))
                async with lock:
                    summary_f.write(json.dumps({k: v for k, v in ep.items() if k not in SUMMARY_DROP}, ensure_ascii=False) + "\n")
                    summary_f.flush()
                    meta["done"] += 1
                    if meta["done"] % 20 == 0:
                        self._write_meta(meta)

        try:
            jobs = [one(p, cards[cid], seed, arm)
                    for p in personas for cid in card_ids for seed in range(cfg.seeds) for arm in cfg.arms]
            await asyncio.gather(*jobs)
            meta["status"] = "done"
        except Exception:
            meta["status"] = "failed"
            meta["last_error"] = traceback.format_exc()[-800:]
        finally:
            summary_f.close()
            meta["elapsed_s"] = round(time.monotonic() - t0, 1)
            meta["llm_fallbacks"] = agents.fallbacks
            if gateway:
                meta["llm_stats"] = gateway.stats.as_dict()
                await gateway.close()
            self._write_meta(meta)
            self.live.pop(run_id, None)


manager = RunManager()
