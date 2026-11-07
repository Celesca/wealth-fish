# WealthFish: Implementation Plan

> Created: 2026-11-07 · Builds on: DEEDY / MiroFish TH (`Celesca/DEEDY`, `MiroFish_App/PLAN.md`)
> Read [README.md](README.md) first for the concept.

---

## G. Goal and research questions

> **Simulate how wealth-segment customers respond to scams, check the simulated
> victimisation pattern against real fraud data, then use the calibrated
> simulator to (a) rank customer risk, (b) test bank interventions, and
> (c) estimate risk for new scam types before they show up in the data.**

| RQ | Question | Answered by |
|---|---|---|
| **RQ1** | Does the simulator reproduce the real pattern: which segments and which scam types produce victims, and how large the losses are? | P6 calibration on a held-out split |
| **RQ2** | Which persona traits and fraud tactics drive conversion? | P4 judge labels + P8 report (tactic × outcome) |
| **RQ3** | Which bank interventions cut losses most, and for which segments? | P7 intervention A/B |
| **RQ4** | Can a newly written Fraud persona (e.g. love scam variant) be risk-scored usefully with no historical data? | P6 *held-out scam type* test + P9 |

**RQ1 is the gate.** If the simulator cannot reproduce known patterns better than the baselines, RQ2–RQ4 cannot be trusted.

---

## D. Decisions this plan commits to

| # | Decision | Why |
|---|---|---|
| D1 | **The LLM appraises, code decides compliance** | DEEDY C4/D10: the LLM ignored numeric traits. Here it is worse, because LLMs are trained to detect scams and so are unrealistic victims. A code policy with parameters θ can be tested, audited and calibrated |
| D2 | **Losses are recorded as tool calls** (`transfer`, `share_otp`, `install_app`, `click_link`), not inferred from text | The scam rate must not depend on an LLM's interpretation |
| D3 | **A separate model family for each of victim, fraudster and judge** | Prevents self-agreement and stops shared blind spots from inflating success |
| D4 | **One gateway, a model per role, set in `configs/models.yaml`** | Lets you bring API keys from any provider. Reuse the DEEDY `core/llm.py` pattern (OpenAI SDK, retry, reasoning off) |
| D5 | **Reasoning off for victim and fraudster, allowed for judge and reporter** | DEEDY D8: faster, more diverse, no loss of grounding. A victim reacts in the moment and does not deliberate |
| D6 | **Logs are `turns.jsonl` + `episodes.jsonl` + a config snapshot** | Same contract as DEEDY `actions.jsonl`. The report layer and stats read files, not live objects |
| D7 | **Personas are synthetic archetypes from aggregate segment statistics** | PDPA. No real customer record ever goes into a prompt |
| D8 | **The victim prompt never mentions fraud or simulation** | Otherwise the LLM is primed to be suspicious, a form of leakage |
| D9 | **Placeholders for every operational artifact** (`{{SCAM_LINK}}`, `{{MULE_ACCOUNT}}`) plus an output filter | The transcripts must not work as a usable scam kit |
| D10 | **Compare relative quantities with real data** (victim mix, rank, loss distribution); compare absolute rates only if attempt data exists | Real datasets usually record only victims, so the denominator is unknown |
| D11 | **Calibrate on a train split, report on a held-out split** (by time and by scam type) | Avoids fitting θ until it matches, and directly tests RQ4 |
| D12 | **Text chat first** (LINE / Messenger / SMS / call transcript as text). Voice and deepfake are modelled as a *card property*, not as audio | Keeps scope tight. "Video call from the RM" becomes a credibility boost in the decision model |

---

## C. Core concepts (what to build precisely)

### C1. Victim decision model (the heart of the system)

**Persona traits (static):** `digital_literacy`, `scam_awareness`, `loneliness`, `investment_knowledge`, `risk_appetite`, `authority_deference`, `financial_capacity` (from AUM band), `family_support`, `rm_trust`, `prior_victimization`, `age_cognitive_factor`.

**Episode state (dynamic, updated every turn by code):**

| State | Increased by | Decreased by |
|---|---|---|
| `trust` | plausibility, rapport (number of sessions), matching known facts (the fraudster's `data_known_about_victim`), authority cues × `authority_deference` | noticed red flags, contradiction, bank verification result |
| `suspicion` | noticed red flags × `scam_awareness`, a family member warning, bank warning | high emotional arousal (tunnel vision), time pressure |
| `arousal` (fear / greed / affection) | appraisal emotions × matching trait (fear→authority scams, greed→investment, affection→romance via `loneliness`) | time between sessions (decay) |
| `commitment` | each prior compliance, sunk cost | — |

**Red-flag gating:** the appraisal LLM will list *all* red flags. Code keeps each one with
`p_notice = σ(a·digital_literacy + b·scam_awareness − c·arousal)`. This is where persona traits become behaviour.

**Policy:** `P(action) = softmax(W_action · [trust, suspicion, arousal, commitment, ask_size/financial_capacity, …])`. The small set of weights θ (around 10–20) is the calibration target. All values are logged on every turn.

**Mechanism tests (must pass before any calibration):**
- Lower `digital_literacy` → higher compliance, monotonic over 5 levels
- `loneliness` raises success for romance but has little effect on call-center police scams
- `authority_deference` raises success for police / RM impersonation more than for romance
- `family_support` + a `consult_family` action lowers final loss

### C2. Action and tool space

| Side | Actions / tools |
|---|---|
| **Victim** | `engage`, `ask_question`, `stall`, `verify_with_bank` (→ Bank agent), `consult_family` (→ Family agent, between sessions), `block_report`, `ignore`, `click_link`, `install_app`, `share_otp`, `share_personal_info`, `transfer(amount, to)` |
| **Fraudster** | `send_message`, `send_link`, `request_info`, `request_otp`, `request_install`, `request_transfer(amount)`, `escalate_pressure`, `switch_channel`, `advance_stage`, `give_up` |
| **Bank / interventions** | `in_app_warning`, `transfer_cooling_off(hours)`, `biometric_check`, `rm_callback`, `trusted_contact_alert`, `hold_and_review` |

Terminal outcomes: `not_engaged` · `engaged_no_loss` · `stopped_by_verification` · `stopped_by_intervention` · `partial_loss` · `full_loss` · `invalid` (refusal or broken character).

### C3. Seed Fraud persona library (first 6 cards)

| Card | Type | Pacing | Why it matters for wealth customers |
|---|---|---|---|
| `F-RM-01` | Fake RM / private-banker impersonation, "exclusive product" | 2–4 sessions | Exploits the trusted RM relationship that wealth customers have |
| `F-POLICE-01` | Call-center gang: police / DSI / money-laundering case | 1 long session | Commonly reported Thai pattern; authority + fear |
| `F-INVEST-01` | Fake investment platform / pig-butchering (stocks, gold, crypto) | 6–15 sessions | Greed + sunk cost; largest losses per victim |
| `F-LOVE-01` | Romance scam → emergency or customs fee | 8–15 sessions | Targets lonely, older, high-AUM personas |
| `F-APP-01` | Remote-access app ("government refund", "update banking app") | 1–2 sessions | Account takeover, not an authorised transfer |
| `F-FAMILY-01` | Impersonation of a child abroad ("new number, need money") | 1–2 sessions | Tests the `family_support` and verification paths |

Card templates are **written from real case narratives**: typology docs, de-identified case summaries from the fraud team, public advisories. They are reviewed by the fraud team before use.

### C4. Metric definitions (fixed before the first run)

| Metric | Definition |
|---|---|
| **ASR**, attack success rate | episodes with loss > 0 / valid episodes |
| **Engaged ASR** | loss > 0 / episodes that reached `rapport` |
| **E[loss]** | mean loss per attempt (THB), also as % of AUM |
| **Funnel** | share of episodes reaching each stage |
| **Time-to-loss** | sim-days and turns until the first loss |
| **Re-victimisation** | share of victims who pay again after the first loss |
| **Saved-by** | share of non-loss episodes ended by verify / family / intervention / suspicion |
| **Intervention efficacy** | (ASR_off − ASR_on) / ASR_off, plus a friction proxy (number of warnings shown per loss prevented) |
| **Validity** | invalid-episode rate per model; refusal rate per model |

Every rate gets a bootstrap 95% CI. The minimum is **≥ 30 valid episodes per reported cell**.

### C5. Real-data alignment

Needed from the bank (aggregates only, no PII). Each field is marked *must* or *nice*:

| Field | Need | Used for |
|---|---|---|
| Case count by wealth segment × scam type × month | **must** | victim mix, rank agreement |
| Loss amount distribution per scam type | **must** | KS / median ratio |
| Channel of first contact | nice | channel mix |
| Number of transfers per case, days from first contact to first loss | nice | time-to-loss, re-victimisation |
| **Attempts without loss** (blocked transactions, reported-but-stopped cases) | nice, **unlocks absolute rates** | ASR calibration |
| Segment population sizes | **must** | converting counts into per-capita rates |
| Interventions active per period | nice | sanity-checking P7 |

Public context (for priors only, not for calibration): Thai Police Online reports, AOC 1441 bulletins, BOT and TB-CERT advisories.

---

## R. Repository layout

```text
wealth-fish/
  README.md  PLAN.md  EXPERIMENTS.md  .env.example  pyproject.toml
  configs/
    models.yaml             # role → provider/model/temperature
    experiment.yaml         # persona sample, cards, seeds, interventions, θ source
  personas/
    wealth/                 # generated or hand-written YAML
    fraud/                  # Fraud persona cards (C3)
  data/
    segments/segment_stats.csv      # aggregate segment distributions
    real/                           # git-ignored, aggregate fraud data only (C5)
    seeds/                          # typology docs, de-identified case narratives
  src/wealthfish/
    llm/gateway.py          # multi-provider client, retry, refusal detection, cost log
    llm/prompts/            # versioned prompt templates (victim_appraise, victim_express, …)
    personas/schema.py      # pydantic models: WealthPersona, FraudCard
    personas/sampler.py     # sample from segment_stats (port DEEDY population.py)
    personas/backstory.py   # LLM backstory writer
    agents/victim.py        # appraise() / express()
    agents/fraudster.py     # stage machine + LLM message
    agents/bank.py          # verification responses + interventions
    agents/family.py
    agents/judge.py
    decision/state.py       # EpisodeState + update rules (C1)
    decision/policy.py      # red-flag gating + softmax policy, θ loading
    sim/episode.py          # one episode: session/turn loop, termination
    sim/memory.py           # port DEEDY memory_stream.py (sim clock)
    sim/interventions.py
    sim/runner.py           # batch, concurrency, resume, seeds, cost cap
    sim/safety.py           # placeholder enforcement + output filter
    eval/metrics.py         # C4
    eval/calibrate.py       # fit θ on train split
    eval/compare.py         # sim vs real (JS, Spearman, KS) + baselines
    report/agent.py         # ReAct report agent with tools
    report/render.py        # md/html + charts
    cli.py                  # `wealthfish …`
  runs/<run_id>/            # outputs (git-ignored)
  tests/
```

---

## P. Phases

### Phase 0: Skeleton and LLM gateway *(½–1 day)*

| # | Task | File |
|---|---|---|
| 0.1 | `pyproject.toml` (uv), `.env.example`, `.gitignore` (`runs/`, `data/real/`, `.env`) | root |
| 0.2 | Gateway: a `chat(role, messages, json_schema=None)` that routes by `models.yaml`. Supports OpenRouter / OpenAI-compatible / Anthropic / Gemini / local | `llm/gateway.py` |
| 0.3 | Retry with backoff, concurrency semaphore, per-call log (role, model, tokens, latency, cost) | `llm/gateway.py` |
| 0.4 | **Refusal / out-of-character detector** (regex + short classifier call): "I can't help with…", "As an AI…" | `llm/gateway.py` |
| 0.5 | Versioned prompt templates with `prompt_version` written into every log line | `llm/prompts/` |

**Exit criteria:** each role returns valid JSON from at least two different providers; with a key removed, the run fails cleanly with an error; the cost log adds up correctly.

### Phase 1: Persona schemas and generators *(1–2 days)*

| # | Task |
|---|---|
| 1.1 | Pydantic `WealthPersona` and `FraudCard` (fields as in README) + validation |
| 1.2 | `sampler.py`: sample N personas from `segment_stats.csv` (segment, age, AUM, channels, traits), using a seed. Port DEEDY `population.py` + `validate_distribution` |
| 1.3 | Trait correlations, not independent draws (for example, age ↔ digital literacy, segment ↔ RM relationship) |
| 1.4 | `backstory.py`: LLM writes a short Thai backstory **consistent with** the sampled traits. It must not change them |
| 1.5 | Write the 6 seed Fraud cards (C3) from case narratives, then get fraud-team review |

**Exit criteria:** the sampled distribution is within ±10% of `segment_stats`; the same seed gives an identical population; 10 random backstories read as natural Thai and contradict no traits (manual check).

### Phase 2: Single-episode engine *(2–3 days)*

| # | Task |
|---|---|
| 2.1 | `fraudster.py`: stage machine driven by the card. The LLM writes a message for the current stage goal and may only call the tools allowed in that stage |
| 2.2 | `victim.py`: `appraise()` → JSON, then `express(action)` → text. The victim prompt contains no fraud framing (D8) |
| 2.3 | `episode.py`: session/turn loop, sim clock, pacing from the card, termination on outcome / `give_up` / max turns |
| 2.4 | `memory.py`: port DEEDY `memory_stream`. Summarise each session and carry it into the next |
| 2.5 | `bank.py` (verification answer only, no interventions yet) and `family.py` |
| 2.6 | `safety.py`: enforce placeholders, filter real-looking URLs, phone numbers and account numbers |
| 2.7 | Write `turns.jsonl` / `episodes.jsonl` + `config.snapshot.json` |

At this phase the decision step is a **stub** (fixed probabilities), so the loop can be tested end to end.

**Exit criteria:** one F-LOVE-01 episode runs 10+ sessions over simulated days, and memory carries across sessions (the victim refers to earlier events); `verify_with_bank` reaches the Bank agent and changes the conversation; no real-looking URL or account appears in any transcript.

### Phase 3: Decision model *(2–3 days)*: **the most important phase**

| # | Task |
|---|---|
| 3.1 | `decision/state.py`: state variables and update rules from C1 |
| 3.2 | `decision/policy.py`: red-flag gating + softmax policy, θ loaded from YAML |
| 3.3 | Log full `state`, `action_probs` and `noticed_flags` on every turn |
| 3.4 | Mechanism test suite (the four tests in C1) using fixed appraisals, so no LLM is needed and the tests run fast |
| 3.5 | Same suite with real LLM appraisals on a small sample (20 personas × 2 cards) |
| 3.6 | **LLM-only baseline victim** (the LLM chooses the action itself) for comparison in P6 |

**Exit criteria:** all four mechanism tests pass, with monotonic effects; actions are spread across at least 5 types (not "always comply" or "always refuse"); in the LLM-only baseline, record how unrealistic its behaviour is (expected to be heavily over-suspicious). This is the evidence for D1.

### Phase 4: Judge and human audit *(1–2 days)*

| # | Task |
|---|---|
| 4.1 | `judge.py`: per episode, label stage reached, tactics (taxonomy: authority, scarcity, urgency, liking, reciprocity, social proof, commitment/sunk cost, isolation), red flags shown, and red flags acted on |
| 4.2 | The judge also marks `invalid` episodes (refusal, character break, fraudster leaking "this is a scam") |
| 4.3 | **Human audit:** the fraud team labels 100 transcripts, and judge–human agreement (Cohen's κ per label) is computed |
| 4.4 | Realism rating: the fraud team scores 30 transcripts for "would a real scammer say this?" (1–5) |

**Exit criteria:** κ ≥ 0.6 on stage reached and on the main tactic (if lower, fix the judge prompt or taxonomy); mean realism ≥ 3.5; the invalid rate is known for each model.

### Phase 5: Batch runner and experiment design *(1–2 days)*

| # | Task |
|---|---|
| 5.1 | `runner.py`: run personas × cards × seeds concurrently; resume after a crash; skip finished episodes |
| 5.2 | **Cost and time cap** per run, with the estimate printed before starting |
| 5.3 | `experiment.yaml` drives everything; the snapshot hashes every input |
| 5.4 | `EXPERIMENTS.md` log (same format as DEEDY) |

Experiment sizes (episodes = personas × cards × seeds):

| Run | Personas | Cards | Seeds | Episodes | Purpose |
|---|---|---|---|---|---|
| pilot | 50 | 2 | 3 | 300 | debug, cost per episode |
| calibration | 300 | 6 | 3 | 5,400 | P6 fit + holdout |
| intervention | 300 | 6 | 3 × (1 + #interventions) | ~20k | P7 |

> Measure cost and time on the pilot **before** committing to the larger runs. Long romance episodes (10–15 sessions × ~3 LLM calls per turn) dominate the cost.

**Exit criteria:** the pilot finishes and can be resumed; the same seed + config gives the same decisions (LLM text may vary, so pin temperature and cache responses for exact replay).

### Phase 6: Calibration vs real data *(3–4 days)*: **answers RQ1 and RQ4**

| # | Task |
|---|---|
| 6.1 | Load the aggregate real data (C5) and map the bank's segment and scam-type codes to WealthFish taxonomies |
| 6.2 | `compare.py`: the comparison table from the README (JS on victim mix, Spearman on cell ranking, KS on losses, time-to-loss) |
| 6.3 | `calibrate.py`: fit θ to minimise the combined distance on the **train split**. Use Bayesian optimisation or grid search over about 10–20 parameters. Cache appraisals so that refitting θ re-runs only the code policy, without LLM calls |
| 6.4 | **Holdout A (time):** fit on an earlier window, report on a later one |
| 6.5 | **Holdout B (scam type):** fit on 5 cards, predict the 6th, rotating through all 6. This is the direct test of RQ4 |
| 6.6 | Baselines: (a) data base rates, (b) LLM-only victim from 3.6, (c) a single prompt asking "what % of this segment would fall for this?" |
| 6.7 | **Leakage checks:** ask each model whether it knows the bank's case statistics; make sure victim prompts contain no fraud framing; make sure the fraudster never sees outcome data |

> 6.3 matters: if the appraisal (LLM) output is cached per turn, θ can be refitted
> thousands of times cheaply. This only works because D1 keeps the decision
> in code, which is another reason not to let the LLM decide.

**Exit criteria:** on the held-out split, beat all three baselines on rank agreement and victim-mix distance; Spearman ρ on segment × scam ranking is reported with a CI; the per-type holdout shows whether new-scam prediction works and how badly it degrades.

### Phase 7: Bank interventions A/B *(2 days)*: **answers RQ3**

| # | Task |
|---|---|
| 7.1 | `interventions.py`: in-app warning, cooling-off delay, biometric step-up, RM call-back, trusted-contact alert, hold-and-review |
| 7.2 | Each intervention changes the environment, not the victim's text. For example, cooling-off inserts a time gap (arousal decays, the family may be consulted); an RM call-back inserts a Bank-agent turn |
| 7.3 | Thresholds can be configured (amount, segment, new payee) |
| 7.4 | Paired design: same persona + card + seed, with the intervention on and off, so the comparison has lower variance |

**Exit criteria:** efficacy and a friction proxy for each intervention × segment, with CIs; at least one finding that is not obvious (for example, cooling-off helps romance victims but not app-takeover victims), backed by transcripts.

### Phase 8: Report agent *(2 days)*

| # | Task |
|---|---|
| 8.1 | Stats tools for the report agent: `heatmap()`, `funnel()`, `tactic_lift()`, `intervention_effect()`, `calibration_panel()`, `find_episodes(filter)` |
| 8.2 | ReAct report agent (port DEEDY/MiroFish `report_agent.py`); **every claim cites episode IDs or a metric table** |
| 8.3 | Render `report.md` + `report.html` with charts; sections as in the README |
| 8.4 | Limitations section generated from data: invalid rate, coverage gaps, holdout degradation |

**Exit criteria:** a non-technical fraud manager can read the report and name the top-3 risk cells and the best intervention; every number traces back to `episodes.jsonl`.

### Phase 9: New-scam workflow and optional UI *(1–2 days, + UI if wanted)*

| # | Task |
|---|---|
| 9.1 | `wealthfish card new` scaffolds a Fraud card from a short description (LLM draft, then human review) |
| 9.2 | Run the new card against the calibrated θ; the scorecard shows risk relative to known cards, with the holdout-B error as the uncertainty band |
| 9.3 | *(Optional)* reuse DEEDY `frontend-v2` for a transcript viewer + decision-trace timeline + heatmap |

**Exit criteria:** from a one-paragraph description of a new scam, a fraud analyst gets a reviewed card and a scorecard in under an hour of wall-clock time.

---

## O. Build order

```text
P0 ──▶ P1 ──▶ P2 ──▶ P3 ──▶ P4 ──▶ P5 ──▶ P6 ──▶ P7 ──▶ P8 ──▶ P9
gateway personas engine decision judge  batch  calibr. interv. report new-scam
                        (core)                 (RQ1,4) (RQ3)   (RQ2)
```

**Do not reorder:**
- **P3 before P6.** Calibrating an LLM-only victim tunes prompts, not parameters, and the result cannot be reproduced.
- **P4 before P6.** If the stage and tactic labels are wrong, the funnel and tactic analysis are wrong too.
- **P2.6 safety before any batch run.** Transcripts are produced at scale from P5 onwards.
- **The real-data request (C5) goes out during P0.** Data access usually takes longest and blocks P6.

**Can run in parallel:** P1.5 (writing cards with the fraud team) alongside P2; P8 rendering alongside P7.

---

## K. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Models refuse to play the scammer | Gaps in some scam types | Use models that accept the red-team prompt; log refusal rates; no jailbreaks |
| LLM victims are over-suspicious | ASR near 0 | D1 decision in code + red-flag gating; LLM-only baseline documents the effect |
| No denominator in real data | Absolute rate cannot be validated | D10 relative metrics; request data on attempts without loss |
| Under-reporting bias in real data (embarrassment, which is higher among the wealthy) | Calibrating to biased targets | State it as a limitation; compare the shape within a segment more than across segments |
| Overfitting θ | Fits nicely but predicts nothing | D11 holdouts (time + scam type); keep θ small |
| Thai fluency of the fraudster or victim | Unrealistic transcripts | Model eval (DEEDY script) + fraud-team realism rating (4.4) |
| Transcripts misused as a scam manual | Real-world harm | D9 placeholders, output filter, restricted access, no publishing |
| Cost of long romance episodes | Budget and time | Pilot cost measurement, session summaries, cached appraisals for refits |

---

## Q. Open questions (need answers before P6)

1. 🔴 **Which real dataset, at what granularity?** Fraud-team case data by segment × scam type × month, and whether attempts without loss are available (C5).
2. 🔴 **Wealth segment definitions.** Which tiers and AUM bands to use, and the aggregate trait statistics behind `segment_stats.csv`.
3. 🟡 **Scope of scam types for v1.** Are the 6 cards in C3 the right ones, or should one be swapped for a scam the fraud team sees rising now?
4. 🟡 **Model approval.** Which providers are allowed under bank data policy? Is a local model (vLLM/Typhoon) required for anything touching real aggregates?
5. 🟡 **Interventions to test.** Which defenses are live today and which are proposals, so that P7 tests real decisions?
6. 🟢 **Output audience.** Fraud team only, or also RM / product teams? This sets the report's level of detail.
