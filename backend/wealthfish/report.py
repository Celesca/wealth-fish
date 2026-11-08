"""Final report (markdown). Every number comes from metrics/compare output."""
from __future__ import annotations

from . import config
from .agents import Agents
from .llm import Gateway


def _pct(x) -> str:
    return "–" if x is None else f"{x * 100:.1f}%"


def _thb(x) -> str:
    return "–" if x is None else f"฿{x:,.0f}"


def _deterministic_summary(m: dict, cmp: dict, cards: dict) -> list[str]:
    k = m["kpis"]
    out = [f"- Attack success rate (baseline, no interventions): **{_pct(k['asr']['rate'])}** "
           f"(95% CI {_pct(k['asr']['lo'])}–{_pct(k['asr']['hi'])}, n={k['asr']['n']})."]
    out.append(f"- Expected loss per scam attempt: **{_thb(k['expected_loss_per_attempt'])}**; "
               f"median loss per victim {_thb(k['median_loss_per_victim'])}.")
    top = sorted([c for c in m["heatmap"] if c["rate"] is not None], key=lambda c: -(c["expected_loss"] or 0))[:3]
    if top:
        out.append("- Highest expected-loss cells: " + "; ".join(
            f"{c['segment']} × {cards.get(c['card_id'], c['card_id'])} ({_pct(c['rate'])}, {_thb(c['expected_loss'])}/attempt)" for c in top) + ".")
    ivs = [i for i in m["interventions"] if i["efficacy"] is not None]
    if ivs:
        best = max(ivs, key=lambda i: i["loss_reduction"] or 0)
        out.append(f"- Best intervention by loss reduction: **{best['arm']}** (−{_pct(best['loss_reduction'])} loss, "
                   f"ASR {_pct(best['asr_off'])} → {_pct(best['asr_on'])}).")
    if cmp.get("available"):
        rr = cmp["risk_ranking"]["spearman"]
        out.append(f"- Sim vs {'SYNTHETIC sample' if cmp['synthetic_real_data'] else 'real'} data: risk-ranking Spearman ρ = {rr}; "
                   f"segment victim-mix JS = {cmp['victim_mix_segment']['js_sim']} (baseline {cmp['victim_mix_segment']['js_baseline']}).")
    return out


async def build(meta: dict, m: dict, cmp: dict, use_llm: bool = False) -> str:
    cards = {cid: (c.get("name_th") or c["name"]) for cid, c in meta.get("card_snapshot", {}).items()}
    k = m["kpis"]
    L: list[str] = []
    L.append(f"# WealthFish simulation report — {meta['label']}")
    L.append(f"_Run `{meta['run_id']}` · mode **{meta['mode']}** · {k['episodes']} valid episodes · "
             f"θ: uncalibrated demo defaults_\n")
    if meta["mode"] == "mock":
        L.append("> ⚠️ **Mock mode**: messages are templated; behaviour comes from the code decision model with "
                 "card-derived appraisals. Use LLM mode for realistic transcripts.\n")

    L.append("## 1. Executive summary")
    llm_summary = None
    if use_llm and meta["mode"] == "llm" and config.llm_available():
        gw = Gateway()
        try:
            llm_summary = await Agents(gw).write_summary({"kpis": k, "heatmap": m["heatmap"],
                                                         "interventions": m["interventions"], "cards": cards})
        finally:
            await gw.close()
    L.extend([llm_summary] if llm_summary else _deterministic_summary(m, cmp, cards))

    L.append("\n## 2. Risk heatmap — attack success rate by segment × scam")
    L.append("| Segment | " + " | ".join(cards.get(c, c) for c in m["card_ids"]) + " |")
    L.append("|---|" + "---|" * len(m["card_ids"]))
    for seg in m["segments"]:
        row = [c for c in m["heatmap"] if c["segment"] == seg]
        L.append(f"| {seg} | " + " | ".join(f"{_pct(c['rate'])} (n={c['n']})" for c in row) + " |")

    L.append("\n## 3. Scam funnel (share of episodes reaching each stage)")
    for cid, f in m["funnel"].items():
        L.append(f"- **{cards.get(cid, cid)}**: " + " → ".join(f"{s['name']} {_pct(s['share'])}" for s in f["stages"])
                 + f" → loss {_pct(f['loss_share'])}")

    L.append("\n## 4. What converted and what saved")
    L.append("| Tactic | P(tactic \\| loss) | P(tactic \\| no loss) | Lift |")
    L.append("|---|---|---|---|")
    for t in m["tactics"][:10]:
        L.append(f"| {t['tactic']} | {_pct(t['p_loss'])} | {_pct(t['p_safe'])} | {t['lift'] if t['lift'] is not None else '∞'} |")
    L.append("\n**Saved by:** " + ", ".join(f"{k_} {v}" for k_, v in sorted(m["saved_by"].items(), key=lambda x: -x[1])))
    if m["red_flags_that_saved"]:
        L.append("\n**Red flags most often noticed by personas who did not lose money:** "
                 + ", ".join(f"`{f}` ({n})" for f, n in m["red_flags_that_saved"]))

    L.append("\n## 5. Intervention A/B (paired: same persona × scam × seed)")
    if m["interventions"]:
        L.append("| Intervention | ASR off | ASR on | Efficacy | Loss reduction | Stopped |")
        L.append("|---|---|---|---|---|---|")
        for i in m["interventions"]:
            L.append(f"| {i['arm']} | {_pct(i['asr_off'])} | {_pct(i['asr_on'])} | {_pct(i['efficacy'])} | "
                     f"{_pct(i['loss_reduction'])} | {i['stopped']} |")
    else:
        L.append("_No intervention arms in this run._")

    L.append("\n## 6. Simulation vs real data")
    if cmp.get("available"):
        if cmp["synthetic_real_data"]:
            L.append("> ⚠️ Compared against the **SYNTHETIC sample** in `data/real_sample/` (shape only). "
                     "Put real aggregates in `data/real/` to get meaningful numbers.\n")
        vs, vt = cmp["victim_mix_segment"], cmp["victim_mix_scam_type"]
        L.append(f"- Victim mix by segment: JS distance sim **{vs['js_sim']}** vs baseline {vs['js_baseline']} ({vs['baseline']}).")
        L.append(f"- Victim mix by scam type: JS distance sim **{vt['js_sim']}** vs baseline {vt['js_baseline']} ({vt['baseline']}).")
        L.append(f"- Risk ranking (segment × scam), Spearman ρ: **{cmp['risk_ranking']['spearman']}**")
        L.append("\n| Scam type | Real median loss | Sim median loss | Ratio | Real txns | Sim txns |")
        L.append("|---|---|---|---|---|---|")
        for r in cmp["loss_by_type"]:
            L.append(f"| {r['scam_type']} | {_thb(r['real_median_loss'])} | {_thb(r['sim_median_loss'])} | {r['ratio']} | "
                     f"{r['real_mean_txn']} | {r['sim_mean_txn']} |")
        L.append("\n**Assumptions:** " + " ".join(cmp["assumptions"]))
    else:
        L.append("_No real data available._")

    L.append("\n## 7. Mechanism check (do persona traits matter?)")
    L.append("| Trait | ASR, lowest third | ASR, highest third |")
    L.append("|---|---|---|")
    for r in m["mechanism"]:
        L.append(f"| {r['trait']} | {_pct(r['asr_low'])} | {_pct(r['asr_high'])} |")

    L.append("\n## 8. Limitations")
    L.append(f"- θ is not calibrated (PLAN.md Phase 6). LLM fallbacks to mock in this run: {meta.get('llm_fallbacks', 0)}.")
    L.append("- Scam types without a card (e.g. PURCHASE, JOB_TASK) are excluded from comparisons.")
    L.append("- Interventions are modelled as environment changes with hand-set effect sizes.")
    return "\n".join(L)
