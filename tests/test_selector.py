from promo.candidates import CandidateGenerator
from promo.describe import Describer
from promo.llm import LLMResponse
from promo.selector import Selector, parse_json, unknown_money

DATE = "03/12/2026"


def scripted(*replies):
    """A fake chat() that returns the given texts in order and records the conversation."""
    calls = []

    def chat(system, messages):
        calls.append(messages)
        return LLMResponse(text=replies[len(calls) - 1], tool_calls=[], stop_reason="end_turn"), "fake"
    chat.calls = calls
    return chat


def setup(store, chat):
    gen = CandidateGenerator(store, DATE)
    cands = gen.generate()
    standalone = {c.id: c.best for c in cands}
    return Selector(Describer(store, DATE), chat), cands, standalone


def test_parse_json_tolerates_fences():
    assert parse_json('```json\n{"choices": ["C1"]}\n```') == {"choices": ["C1"]}


def test_retry_then_accept(store):
    chat = scripted("sure! here you go", '{"choices": ["C2", "C1"], "extra": "ignored"}')
    sel, cands, sa = setup(store, chat)
    picked = sel.pick(cands, sa, [])
    assert [c.id for c in picked] == ["C2", "C1"]
    assert len(chat.calls) == 2 and "could not be used" in chat.calls[1][-1]["content"]
    assert sel.flags == []


def test_unknown_ids_twice_fall_back_and_flag(store):
    sel, cands, sa = setup(store, scripted('{"choices": ["C999"]}', '{"choices": ["NEW_PROMO"]}'))
    picked = sel.pick(cands, sa, [])
    assert len(picked) == len(cands)
    assert sel.flags and sel.flags[0].kind == "other"


def test_invented_rupees_replaced_by_template(store):
    sel, cands, _ = setup(store, None)
    rec = cands[0].best
    good = '{"rationales": {"R1": "You keep at least ₹999999 per order."}}'
    sel.chat = scripted(good, good)
    out = sel.explain([(rec, "", None)])
    assert "999999" not in out[0].rationale and out[0].rationale
    assert sel.flags


def test_unknown_money_detector():
    assert unknown_money("keeps ₹20, was Rs 35", "worst ₹20.4, cost was ₹35") == []
    assert unknown_money("keeps ₹50", "worst ₹20") == ["₹50"]
    assert unknown_money("Rs, as before, 1,881 units; 999 rupees", "1881 units") == ["₹999"]   # no crash on "Rs,"


def test_gold_mention_rejected_when_gold_not_in_plan(store):
    sel, cands, _ = setup(store, None)
    rec = next(c.best for c in cands if c.best.promo_code == "ITEM_PCT" and c.best.platforms == ["zomato"])
    reply = '{"rationales": {"R1": "Gold members get extra off too."}}'
    sel.chat = scripted(reply, reply)
    out = sel.explain([(rec, "", None)])
    assert "Gold" not in out[0].rationale and sel.flags


def test_rationale_must_state_cost_per_order(store):
    sel, cands, _ = setup(store, None)
    rec = cands[0].best
    no_cost = '{"rationales": {"R1": "Great visibility, top placement on the app."}}'
    with_cost = '{"rationales": {"R1": "It costs you ₹40 per order at worst and gets top placement."}}'
    sel.chat = scripted(no_cost, with_cost)
    out = sel.explain([(rec, "", 40.0)])
    assert "₹40" in out[0].rationale and sel.flags == []


def test_template_never_cuts_a_sentence(store):
    d = Describer(store, DATE)
    rec = setup(store, None)[1][0].best
    text = d.template_rationale(rec, "x" * 700, 12.0)
    assert len(text) <= 600 and text.endswith(".")


def test_anthropic_key_is_tried_first(monkeypatch):
    from promo import llm as kit_llm, llm_provider
    monkeypatch.delenv("PROMO_LLM_MOCK", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("OPEN_AI_API_KEY", "test")
    monkeypatch.setattr(kit_llm, "_real_chat", lambda s, m, t, n: LLMResponse("{}", [], "end_turn"))
    monkeypatch.setattr(llm_provider, "_openai_chat", lambda *a: (_ for _ in ()).throw(AssertionError("called")))
    assert llm_provider.chat("sys", [{"role": "user", "content": "hi"}])[1] == "anthropic"
