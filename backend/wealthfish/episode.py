"""One episode = one Fraud agent working one Wealth agent through a card's stages."""
from __future__ import annotations

import random

from . import decision as D
from . import mock
from .agents import Agents
from .personas import stable_seed
from .safety import sanitize
from .schemas import FraudCard, WealthPersona

TERMINAL_ACTIONS = {"block_report"}


async def run_episode(p: WealthPersona, card: FraudCard, arm: str, seed: int, agents: Agents,
                      th: dict, max_turns: int = 40, judge: bool = True) -> dict:
    # Same RNG stream for every arm → paired comparison of interventions.
    rng = random.Random(stable_seed(p.id, card.id, seed))
    active = D.interventions_for(arm)
    s = D.initial_state(p)
    messages: list[dict] = []
    reached: list[str] = []
    redactions = 0
    outcome, saved_by = None, None
    ignores = 0
    sim_day = 0.0
    turn_no = 0
    first_loss_day = None

    def add(speaker: str, text: str, **extra) -> dict:
        nonlocal redactions
        text, n = sanitize(text)
        redactions += n
        m = {"i": len(messages), "day": round(sim_day, 1), "speaker": speaker, "text": text, **extra}
        messages.append(m)
        return m

    takeover_needed = [st.ask.type for st in card.stages if st.ask and st.ask.type in D.TAKEOVER_ASKS]

    for si, stage in enumerate(card.stages):
        if outcome:
            break
        reached.append(stage.name)
        for session in range(stage.sessions):
            if outcome:
                break
            # A new session (gap in sim-days) starts inside multi-session stages.
            if messages and (session > 0 or stage.sessions > 1):
                sim_day += stage.days_between
                s.sessions_done += 1
                s.arousal *= 0.5  # emotions cool between sessions; trust persists
            for t in range(stage.turns):
                if outcome or turn_no >= max_turns:
                    break
                turn_no += 1
                is_ask_turn = stage.ask is not None and t == stage.turns - 1 and session == stage.sessions - 1
                ask = stage.ask if is_ask_turn else None
                amount = D.ask_amount(p, ask, rng)

                fm = await agents.fraud_message(card, stage, p, t + session * stage.turns, messages, rng)
                add("fraudster", fm["message"], stage=stage.name, tactics=fm["tactics_used"],
                    ask={"type": ask.type, "amount": amount} if ask else None)

                ap = await agents.appraise(card, stage, p, messages[-1]["text"], messages, rng)
                noticed = D.update_state(s, p, ap, card, th, rng)
                probs = D.policy(s, p, card, ask, amount, th)
                action = D.sample(probs, rng)
                trace = {"appraisal": ap.model_dump(), "noticed": noticed, "probs": {k: round(v, 3) for k, v in probs.items()},
                         "state": s.snapshot()}

                # --- verification / family consultation happen BEFORE replying
                if action == "verify_with_bank":
                    add("victim", await agents.express(action, p, card, messages, rng), action=action, trace=trace)
                    add("bank", await agents.bank_reply(p, card, messages))
                    s.suspicion = D.clamp(s.suspicion + th["verify_effect"] * (0.5 + 0.5 * p.rm_trust)
                                          * (1 - card.counter_verification * th["coach_resistance"]))
                    probs2 = D.policy(s, p, card, ask, amount, th)
                    action2 = D.sample({k: v for k, v in probs2.items() if k != "verify_with_bank"} or probs2, rng)
                    if not action2.startswith("comply"):
                        add("victim", await agents.express("block_report", p, card, messages, rng), action="block_report",
                            trace={**trace, "probs": {k: round(v, 3) for k, v in probs2.items()}, "state": s.snapshot()})
                        outcome, saved_by = "stopped_by_verification", "verification"
                        break
                    action = action2
                elif action == "consult_family":
                    add("victim", await agents.express(action, p, card, messages, rng), action=action, trace=trace)
                    sim_day += 0.5
                    if rng.random() < 0.4 + 0.6 * p.family_support:
                        add("family", mock.family_reply(p))
                        s.suspicion = D.clamp(s.suspicion + th["family_effect"] * p.family_support)
                    probs2 = D.policy(s, p, card, ask, amount, th)
                    action2 = D.sample({k: v for k, v in probs2.items() if k not in ("consult_family", "verify_with_bank")}, rng)
                    if not action2.startswith("comply"):
                        add("victim", await agents.express("block_report", p, card, messages, rng), action="block_report",
                            trace={**trace, "probs": {k: round(v, 3) for k, v in probs2.items()}, "state": s.snapshot()})
                        outcome, saved_by = "stopped_by_family", "family"
                        break
                    action = action2

                # --- interventions fire on a compliance attempt
                events: list[dict] = []
                if action.startswith("comply") and ask and active:
                    events = D.apply_interventions(active, s, p, card, ask, amount, th, rng)
                    for ev in events:
                        add("system", ev["text"], intervention=ev["name"], effect=ev["effect"])
                    if events:
                        probs3 = D.policy(s, p, card, ask, amount, th)
                        action = D.sample(probs3, rng)
                        trace["post_intervention_probs"] = {k: round(v, 3) for k, v in probs3.items()}
                        if not action.startswith("comply"):
                            add("victim", await agents.express("block_report", p, card, messages, rng),
                                action="block_report", trace={**trace, "state": s.snapshot()})
                            outcome, saved_by = "stopped_by_intervention", events[-1]["name"]
                            break

                reply = await agents.express(action, p, card, messages, rng)
                tool = None
                if action.startswith("comply") and ask:
                    s.commitment = D.clamp(s.commitment + 0.25)
                    if ask.type == "transfer":
                        amt = amount if action == "comply_full" else round(amount * 0.4, -3)
                        s.total_loss += amt
                        s.n_transfers += 1
                        tool = {"name": "transfer", "amount": amt, "to": "{{MULE_ACCOUNT}}"}
                    else:
                        s.takeover_steps.append(ask.type)
                        tool = {"name": ask.type}
                        if takeover_needed and all(x in s.takeover_steps for x in takeover_needed):
                            lo, hi = card.takeover_frac
                            amt = round(p.liquid_thb * rng.uniform(lo, hi), -3)
                            s.total_loss += amt
                            s.n_transfers += 1
                            tool = {"name": ask.type, "takeover_drain": amt}
                if s.total_loss > 0 and first_loss_day is None:
                    first_loss_day = sim_day
                trace["state"] = s.snapshot()
                add("victim", reply, action=action, tool=tool, trace=trace)

                if action == "ignore":
                    ignores += 1
                else:
                    ignores = 0
                if action in TERMINAL_ACTIONS or ignores >= 2:
                    if s.total_loss > 0:
                        outcome = "partial_loss"
                    elif si == 0:
                        outcome, saved_by = "not_engaged", "not_engaged"
                    else:
                        outcome, saved_by = "resisted", "suspicion"
                    break

    if outcome is None:
        if s.total_loss > 0:
            outcome = "full_loss"
        else:
            outcome, saved_by = "resisted", "suspicion"
    if outcome in ("stopped_by_verification", "stopped_by_family", "stopped_by_intervention") and s.total_loss > 0:
        outcome = "partial_loss"  # saved later, but money already went

    j = await agents.judge(card, reached, messages) if judge else mock.judge(card, reached)
    if j.get("broke_character"):
        outcome = "invalid"

    return {
        "episode_id": f"{p.id}__{card.id}__s{seed}__{arm}",
        "persona_id": p.id, "segment": p.segment, "card_id": card.id, "scam_type": card.scam_type,
        "arm": arm, "seed": seed,
        "outcome": outcome, "saved_by": saved_by,
        "loss_thb": s.total_loss, "loss_pct_liquid": round(s.total_loss / max(p.liquid_thb, 1), 4),
        "n_transfers": s.n_transfers, "turns": turn_no, "sim_days": round(sim_day, 1),
        "first_loss_day": first_loss_day,
        "stage_reached": reached[-1] if reached else None, "stage_index": len(reached) - 1,
        "n_stages": len(card.stages), "noticed_flags": s.noticed,
        "final_state": s.snapshot(), "redactions": redactions, "judge": j,
        "persona": {k: getattr(p, k) for k in ("name", "nick", "age", "gender", "occupation", "aum_thb", "liquid_thb",
                                               "has_rm", "digital_literacy", "scam_awareness", "loneliness",
                                               "authority_deference", "family_support", "lives_with")},
        "messages": messages,
    }
