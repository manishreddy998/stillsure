from stillsure.agent import ABSTAIN, MemoryAgent, compress
from stillsure.facts import load_facts, load_filler
from stillsure.harness import replay
from stillsure.tape import build_tape
from stillsure.values import mentions


def test_tape_is_seeded_and_repeatable():
    facts, filler = load_facts("dev"), load_filler()
    a = build_tape(facts, filler, sessions=30, seed=3)
    b = build_tape(facts, filler, sessions=30, seed=3)
    assert [(p.stated, p.revised, p.fault) for p in a.plans] == [(p.stated, p.revised, p.fault) for p in b.plans]
    assert a.turns == b.turns
    for p in a.plans:
        assert 1 <= p.stated
        if p.revised is not None:
            assert p.revised >= p.stated + 5


def test_control_tape_has_no_revisions():
    tape = build_tape(load_facts("dev"), load_filler(), sessions=30, seed=1, revise_share=0)
    assert all(p.revised is None and p.fault is None for p in tape.plans)


def test_compress_drops_the_value():
    text = "By the way, I just finished my 5th project since starting painting classes."
    out = compress(text, ("5th project",))
    assert "painting" in out
    assert not mentions(out, ["5th project"])


def test_agent_answers_from_its_notes():
    agent = MemoryAgent()
    agent.write(1, "My highest score in Ticket to Ride so far is 124 points.")
    agent.write(1, "I went to the farmers market on Saturday.")
    answer, note, hits = agent.answer("What is my current highest score in Ticket to Ride?")
    assert "124 points" in answer and note.id == 0
    assert agent.answer("What colour is my car?")[0] == ABSTAIN


def test_scd_closes_the_old_version():
    agent = MemoryAgent(policy="scd")
    for text in load_filler()[:20]:
        agent.write(1, text)
    agent.write(1, "Also, I've been crushing it in Ticket to Ride lately, my highest score so far is 124 points.")
    events = agent.write(9, "I just got my highest score in Ticket to Ride, 132 points!")
    assert {"type": "note_closed", "session": 9, "note_id": 20} in events
    answer, _, _ = agent.answer("What is my current highest score in Ticket to Ride?")
    assert "132" in answer


def test_replay_writes_trace_spec_and_truth():
    tape = build_tape(load_facts("dev")[:5], load_filler(), sessions=20, seed=2)
    r = replay(tape)
    assert r.events[0]["type"] == "run"
    probes = [e for e in r.events if e["type"] == "probe"]
    assert len(probes) == len(r.truth) > 0
    allowed = {"type", "session", "note_id", "text", "fact_id", "question", "retrieved", "answer"}
    assert all(set(e) <= allowed for e in r.events[1:])
    assert {f["id"] for f in r.spec["facts"]} == {p.fact.id for p in tape.plans}
    for row in r.truth:
        assert row["correct"] == (row["stage"] is None)
        if not row["correct"]:
            assert row["stage"] == row["stage_if_wrong"]
