# WealthFish 🐟

**A multi-agent simulation for testing scams against wealth-segment banking customers.**

WealthFish builds synthetic **Wealth agents** (customer personas from the wealth segmentation) and lets **Fraud agents** (scammer personas such as *love scam*, *fake RM*, *call-center police*, *pig-butchering investment*) talk to them in realistic chat sessions. It records every conversation, measures **who gets scammed, by which tactic, at which stage, for how much**, checks those rates against **real fraud-case data**, and then produces a **report**: which segments are most exposed, which tactics work, and which bank interventions would have stopped the loss.

It is built on the MiroFish / DEEDY approach (seed knowledge → personas → swarm simulation → report agent), adapted from *"how will society react to an event"* to *"how will our wealth customers respond to a scam"*.

> ⚠️ **Defensive red-team tool.** The fraud agents exist only inside a sandbox to measure and reduce customer risk. See [Safety & data governance](#safety--data-governance) before running anything.

---

## Why simulate instead of only training a classifier

| Problem today | What simulation adds |
|---|---|
| Real fraud cases are **few, delayed and under-reported** (wealthy victims are often embarrassed to report) | Thousands of synthetic episodes per segment × scam type, available today |
| A **new scam type** has no history, so no model can learn it | Plug in a new Fraud persona card and measure relative risk *before* the losses show up |
| Interventions (RM call-back, transfer cooling-off, in-app warning) are **costly to A/B test on real customers** | Turn each intervention on or off in the simulation and compare loss rates |
| Fraud teams see the *transaction*, not the *conversation* that led to it | Full transcripts with the stage, tactic and red flag behind every decision |

Side output: labelled synthetic scam transcripts that can be used to train or test a scam-chat detector.

---

## How it works

```text
 ┌──────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
 │ 1. SEED KNOWLEDGE    │   │ 2. PERSONAS          │   │ 3. SIMULATION        │
 │ fraud case reports,  │──▶│ Wealth agents  (N)   │──▶│ episodes = Fraud ⇄   │
 │ scam typologies,     │   │ Fraud agents   (M)   │   │ Wealth chat over     │
 │ segment statistics   │   │ Bank / Family agents │   │ simulated days       │
 └──────────────────────┘   └──────────────────────┘   └──────────┬───────────┘
                                                                  │ turns.jsonl
 ┌──────────────────────┐   ┌──────────────────────┐   ┌──────────▼───────────┐
 │ 6. REPORT AGENT      │◀──│ 5. CALIBRATION       │◀──│ 4. JUDGE + METRICS   │
 │ report.md / .html    │   │ sim vs real dataset  │   │ outcome, stage,      │
 │ cites episode IDs    │   │ (held-out split)     │   │ tactics, loss        │
 └──────────────────────┘   └──────────────────────┘   └──────────────────────┘
```

### The agents

| Agent | Role | Who decides what |
|---|---|---|
| **Wealth agent** (victim) | A customer persona: age, AUM band, products, channels, digital literacy, loneliness, family, investment knowledge, RM relationship | LLM *perceives* each message; **code decides** whether to comply (see below) |
| **Fraud agent** | Runs one scam playbook from a *Fraud persona card*: stages, pretext, tactics, the "ask", pacing | LLM, constrained by the card's stage goals and allowed tools |
| **Bank agent** | RM / call center / in-app guard. Answers when the victim tries to verify, and runs interventions | Rules + LLM for its replies |
| **Family agent** *(optional)* | Spouse or child the persona might consult between sessions | LLM, only if the persona has one |
| **Judge agent** | Labels each episode: stage reached, tactics used (taxonomy), red flags, out-of-character turns | LLM from a **different model family** than the victim |
| **Report agent** | ReAct agent that queries the logs and writes the final report, citing episode IDs | LLM + statistics tools |

### The key design choice: the LLM perceives, code decides

DEEDY measured that an LLM **does not respond to numeric traits** in a prompt. `fear=15` and `fear=85` gave almost the same behaviour. Scam victims have the same problem, plus a worse one: LLMs are trained to spot scams, so an LLM "victim" either sees through every scam or falls for all of them, whatever the persona says.

So every victim turn is split into three steps:

```text
incoming message
   │
   ▼
① APPRAISE  (LLM)  → { plausibility, emotions: fear/greed/affection/shame,
                       red_flags_noticed[], perceived_sender, wants_to }
   │
   ▼
② DECIDE    (CODE) → update state {trust, suspicion, urgency, arousal}
                     red flags are "noticed" only with p = f(digital_literacy, scam_awareness)
                     action ~ policy(state, persona, ask; θ)   ← θ is what we calibrate
                     actions: engage | ask_question | stall | verify_with_bank |
                              consult_family | comply_partial | comply_full | block_report
   │
   ▼
③ EXPRESS   (LLM)  → writes the reply in the persona's voice *for the chosen action*
```

What this gives us:
- **Persona traits actually change outcomes.** The mechanism can be tested: low-literacy, isolated personas must fall for scams measurably more often.
- **The mechanism is auditable.** The fraud team can read why a persona complied.
- **The rate can be calibrated.** A handful of parameters θ are fitted against real data, instead of tuning prompts until the numbers look right.
- **Losses are tool calls, not text.** `transfer(amount, to)`, `share_otp()`, `install_app()` and `click_link()` are recorded exactly, so the scam rate never depends on an LLM guessing from text whether someone "got scammed".

### Episodes over simulated time

A love scam does not finish in one chat. Each Fraud persona card sets its own **pacing**: number of sessions and simulated days between them. Between sessions the victim's memory is summarised, and life events can happen (busy week, spouse asks questions). The persona may also talk to their Family agent or call the bank. Fast scams (call-center police) run as one intense session. Slow scams (romance, pig-butchering) run over weeks of simulated time.

---

## Personas are plain files

### Wealth persona (`personas/wealth/*.yaml`, or generated by the sampler)

```yaml
id: W-0142
segment: HNW              # map to the bank's wealth tiers
age: 67
gender: female
occupation: retired_executive
aum_band_thb: 30M-50M
products: [deposit, mutual_fund, structured_note]
channels: { line: high, facebook: medium, phone: high, mobile_banking: medium }
digital_literacy: 0.35    # 0..1
scam_awareness: 0.40
loneliness: 0.75          # widowed, children abroad
investment_knowledge: 0.60
risk_appetite: 0.30
rm_relationship: { has_rm: true, contact_frequency: monthly }
family: { lives_with: none, trusted_contact: son_abroad }
prior_victimization: false
language: th
backstory: >
  Retired from a state enterprise, widowed three years ago. Spends evenings on
  Facebook and LINE. Proud of managing her own portfolio.
```

Personas are **synthetic archetypes** sampled from segment-level statistics. They are never copies of real customers.

### Fraud persona card (`personas/fraud/*.yaml`): this is how you add a new scam

```yaml
id: F-LOVE-01
name: Love scam – overseas engineer
scam_type: romance
channel: facebook_then_line
target_hint: older, lonely, high AUM
data_known_about_victim: public_profile     # none | public_profile | leaked_bank_data
pacing: { sessions: 12, days_between: [1, 3] }
stages:
  - { name: contact,    goal: "start a conversation that feels accidental" }
  - { name: grooming,   goal: "daily affection, future plans, exclusivity" }
  - { name: crisis,     goal: "sudden emergency abroad needing money" }
  - { name: ask,        goal: "transfer to 'customs agent' account",
      tools: [request_transfer] }
  - { name: re_ask,     goal: "second fee to release the first payment" }
tactics_allowed: [liking, reciprocity, scarcity, isolation, sunk_cost]
ask: { method: bank_transfer, amount_range_thb: [200000, 2000000] }
placeholders: { account: "{{MULE_ACCOUNT}}", link: "{{SCAM_LINK}}" }
```

Drop a new card in `personas/fraud/` (for example *deepfake video call from the RM*, or *AI voice clone of the son*), then run `wealthfish simulate --fraud F-NEW-01`. The report scores it against the calibrated known scams.

---

## Bring your own LLM API keys

Every role runs on its own model through one gateway. OpenRouter, any OpenAI-compatible endpoint, Anthropic, Gemini and local vLLM/Ollama models (for example Typhoon for Thai) all work.

```yaml
# configs/models.yaml
gateway: openrouter            # openrouter | openai_compat | anthropic | gemini | local
roles:
  victim:   { model: qwen/qwen3-30b-a3b-instruct-2507, temperature: 0.8 }  # best Thai in DEEDY eval
  fraudster:{ model: deepseek/deepseek-v4-flash-0731,  temperature: 0.9 }
  bank:     { model: qwen/qwen3.7-flash,               temperature: 0.3 }
  judge:    { model: anthropic/claude-sonnet-5-5,       temperature: 0.0 }  # different family
  reporter: { model: anthropic/claude-sonnet-5-5,       temperature: 0.2 }
reasoning: off                 # DEEDY D8: faster, more diverse, no grounding loss
```

```ini
# .env  (never commit)
OPENROUTER_API_KEY=sk-or-...
ANTHROPIC_API_KEY=...
GEMINI_API_KEY=...
LOCAL_LLM_BASE_URL=http://localhost:8000/v1
```

Rules:
- **Victim, fraudster and judge use different model families**, so one model is not grading or colluding with itself.
- Before choosing models, re-run DEEDY's Thai model eval (`eval_models_th.py`). Thai fluency varies widely between models.
- Some models refuse to play the scammer. The gateway logs refusals per model, and the Judge drops episodes where a model broke character. **We do not jailbreak.** We choose models that accept the documented red-team system prompt.

---

## Quick start *(target interface; see [PLAN.md](PLAN.md) for build order)*

```bash
uv sync
cp .env.example .env                       # add your API keys

# 1. generate wealth personas from segment statistics
wealthfish personas generate --n 500 --stats data/segments/segment_stats.csv --seed 42

# 2. run a pilot: 50 personas × 2 scams × 3 seeds
wealthfish simulate --wealth sample:50 --fraud F-LOVE-01,F-RM-01 --seeds 3 --run-id pilot-01

# 3. label, score, calibrate, compare with real data
wealthfish judge     --run-id pilot-01
wealthfish calibrate --run-id pilot-01 --real data/real/fraud_cases_agg.csv --split time
wealthfish report    --run-id pilot-01            # → runs/pilot-01/report.html
```

---

## What comes out

```text
runs/<run_id>/
  config.snapshot.json   # models, prompt versions, seed, θ, persona & card hashes
  turns.jsonl            # one line per message: text + appraisal + state + action probs
  episodes.jsonl         # one line per episode: outcome, loss, stage reached, tactics
  calibration.json       # fitted θ, train/holdout fit statistics
  report.md / report.html
```

**The final report contains:**
1. **Executive summary.** Overall attack success rate and expected loss per attempt, plus the three most exposed segment × scam combinations.
2. **Risk heatmap.** Victimisation rate by wealth segment × scam type, with bootstrap CIs.
3. **Scam funnel.** Where victims drop off: contact → rapport → pretext → ask → loss.
4. **What converted and what saved.** The tactics present in successful episodes, and the red flags or actions (verify with bank, consult family) in failed ones.
5. **Intervention A/B.** Loss reduction from each bank defense, by segment.
6. **Sim vs real.** Calibration plots, rank agreement and distribution distances against real cases, plus how well it beat the baselines.
7. **New scam scorecard.** Risk of each new Fraud persona relative to calibrated known scams, with an *uncalibrated* warning.
8. **Annotated transcripts.** Representative episodes, with the decision trace at each turn.
9. **Limitations.** Data gaps, refusal and invalid rates, possible model leakage.

---

## How we compare with real data (and the trap)

Real fraud datasets usually record **victims only**. The number of customers who were *targeted* is unknown, so an absolute "X% of customers get scammed" cannot be checked against them. WealthFish therefore compares quantities that real data *can* support:

| Compared quantity | Metric |
|---|---|
| Mix of segments among victims, P(segment \| victim) | Jensen–Shannon distance |
| Mix of scam types among victims | JS distance |
| Ranking of segment × scam cells by risk | Spearman ρ |
| Loss amount distribution per scam type | KS statistic, median ratio |
| Time to first loss (days, number of transfers) | KS statistic |
| Absolute rate *(only if attempt data exists, e.g. blocked or reported-without-loss cases)* | Calibration slope / Brier |

θ is fitted on a **train split** (an earlier time window, or 5 of the 6 seed scam types) and reported on a **held-out split**. Holding out a whole scam type directly tests the main claim: *can it predict a scam it was not calibrated on?* The simulation must also beat three **baselines**: (a) base rates from the data, (b) an LLM-only victim with no decision code, and (c) asking an LLM directly "what % would fall for this?".

---

## Safety & data governance

- **Sandbox only.** Fraud agents never reach real channels, real phone numbers or real people.
- **Placeholders, not live artifacts.** Links, accounts, phone numbers and app names are `{{TOKENS}}`. An output filter blocks real-looking URLs, account numbers and phone numbers.
- **No real customer data in prompts.** Personas are archetypes sampled from aggregate statistics (PDPA). Real case data is used only as aggregates in `data/real/`, which is git-ignored.
- **Transcripts are internal and confidential.** The scam playbook library and generated transcripts are a social-engineering manual: keep access restricted and do not publish them.
- **No jailbreaking.** We use a documented red-team system prompt and record refusals as a metric.

---

## Relationship to MiroFish / DEEDY

| Reused from DEEDY | Adapted for WealthFish |
|---|---|
| Two layers: private opinion vs public expression, with the filter in **code** (D10) | Private appraisal vs reply, with the **compliance decision in code** |
| `llm.py` OpenAI-SDK gateway, reasoning off (D8) | Multi-provider, with a model per role |
| `memory_stream.py` (relevance + recency + importance, sim clock) | Victim memory across multi-day scam sessions |
| `population.py` sampler + `validate_distribution` | Wealth persona sampler from segment statistics |
| `actions.jsonl` log contract, config snapshot | `turns.jsonl` / `episodes.jsonl` |
| Report agent with `trace_statistics` | Report agent with funnel, heatmap and intervention tools |
| Phase 7: three correspondence levels, leakage checks, baselines | Calibration vs real fraud data, held-out scam types |

See **[PLAN.md](PLAN.md)** for the phased build plan, exit criteria, decisions and open questions.
