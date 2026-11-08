"""CLI: run a simulation without the web UI.

    uv run python scripts/simulate.py --n 40 --arms none,all --mode mock
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import asyncio
import json

from wealthfish import compare, metrics, report
from wealthfish.runner import manager
from wealthfish.schemas import RunConfig


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--cards", default="")
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--arms", default="none")
    ap.add_argument("--mode", default="auto", choices=["auto", "llm", "mock"])
    ap.add_argument("--label", default="cli")
    a = ap.parse_args()
    cfg = RunConfig(n_personas=a.n, fraud_cards=[c for c in a.cards.split(",") if c], seeds=a.seeds,
                    arms=a.arms.split(","), mode=a.mode, label=a.label)
    meta = manager.start(cfg)
    await manager.tasks[meta["run_id"]]
    meta = manager.get_meta(meta["run_id"])
    eps = manager.episodes(meta["run_id"])
    m = metrics.compute(eps)
    print(json.dumps({"run_id": meta["run_id"], "status": meta["status"], "mode": meta["mode"],
                      "errors": meta["errors"], "kpis": m["kpis"], "outcomes": m["outcomes"]}, ensure_ascii=False, indent=1))
    md = await report.build(meta, m, compare.compare(eps))
    (manager.run_dir(meta["run_id"]) / "report.md").write_text(md, encoding="utf-8")
    print(f"report → {manager.run_dir(meta['run_id']) / 'report.md'}")


if __name__ == "__main__":
    asyncio.run(main())
