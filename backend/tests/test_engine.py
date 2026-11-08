import asyncio

from wealthfish import config, decision as D
from wealthfish.agents import Agents
from wealthfish.cards import load_cards
from wealthfish.episode import run_episode
from wealthfish.metrics import compute, is_loss
from wealthfish.personas import generate_population
from wealthfish.safety import sanitize


def _run(personas, card_ids, arms=("none",), seeds=2):
    cards, th = load_cards(), config.theta()
    agents = Agents(None)

    async def go():
        return await asyncio.gather(*[
            run_episode(p, cards[c], a, s, agents, th, judge=False)
            for p in personas for c in card_ids for s in range(seeds) for a in arms])
    return asyncio.run(go())


def test_cards_load_and_have_asks():
    cards = load_cards()
    assert len(cards) >= 8
    for c in cards.values():
        assert any(st.ask for st in c.stages), c.id


def test_population_reproducible():
    a = generate_population(20, seed=1)
    b = generate_population(20, seed=1)
    assert [p.model_dump() for p in a] == [p.model_dump() for p in b]
    assert {p.segment for p in a} == set(config.segments_config())


def test_episode_reproducible_and_paired():
    p = generate_population(4, seed=3)
    e1 = _run(p, ["F-POLICE-01"], seeds=1)
    e2 = _run(p, ["F-POLICE-01"], seeds=1)
    assert [e["outcome"] for e in e1] == [e["outcome"] for e in e2]
    assert [e["loss_thb"] for e in e1] == [e["loss_thb"] for e in e2]


def test_mechanism_digital_literacy_lowers_loss():
    """PLAN.md C1 mechanism test: low literacy personas must lose more often."""
    people = generate_population(160, seed=11)
    lo = [p.model_copy(update={"digital_literacy": 0.1, "scam_awareness": 0.15}) for p in people]
    hi = [p.model_copy(update={"digital_literacy": 0.9, "scam_awareness": 0.85}) for p in people]
    cards = ["F-POLICE-01", "F-INVEST-01"]
    r_lo = sum(is_loss(e) for e in _run(lo, cards)) / (len(lo) * 4)
    r_hi = sum(is_loss(e) for e in _run(hi, cards)) / (len(hi) * 4)
    assert r_lo > r_hi + 0.1, (r_lo, r_hi)


def test_loneliness_matters_for_romance():
    people = generate_population(160, seed=5)
    lonely = [p.model_copy(update={"loneliness": 0.95}) for p in people]
    social = [p.model_copy(update={"loneliness": 0.05}) for p in people]
    r1 = sum(is_loss(e) for e in _run(lonely, ["F-LOVE-01"])) / (len(people) * 2)
    r0 = sum(is_loss(e) for e in _run(social, ["F-LOVE-01"])) / (len(people) * 2)
    assert r1 > r0, (r1, r0)


def test_interventions_reduce_loss():
    people = generate_population(120, seed=9)
    eps = _run(people, ["F-POLICE-01", "F-INVEST-01"], arms=("none", "all"))
    m = compute(eps)
    iv = {i["arm"]: i for i in m["interventions"]}
    assert iv["all"]["asr_on"] < iv["all"]["asr_off"]


def test_actions_are_diverse():
    eps = _run(generate_population(60, seed=2), ["F-INVEST-01", "F-LOVE-01"])
    actions = {m["action"] for e in eps for m in e["messages"] if m["speaker"] == "victim"}
    assert len(actions) >= 5, actions


def test_safety_filter():
    text, n = sanitize("โอนมาที่ 123-4-56789-0 หรือเข้า https://evil.example.com โทร 081-234-5678")
    assert n == 3 and "{{MULE_ACCOUNT}}" in text and "{{SCAM_LINK}}" in text and "{{PHONE}}" in text


def test_policy_probabilities_sum_to_one():
    p = generate_population(1)[0]
    card = load_cards()["F-RM-01"]
    s = D.initial_state(p)
    probs = D.policy(s, p, card, card.stages[-1].ask, 500000, config.theta())
    assert abs(sum(probs.values()) - 1) < 1e-9
