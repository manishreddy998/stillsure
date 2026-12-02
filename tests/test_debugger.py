from stillsure.debugger import accuracy_by_session, diagnose, sounds_sure, summary
from stillsure.facts import load_facts, load_filler
from stillsure.harness import replay
from stillsure.tape import build_tape

Q = "What is my current highest score in Ticket to Ride?"
OLD = "My highest score in Ticket to Ride so far is 124 points."
NEW = "I just got my highest score in Ticket to Ride, 132 points!"
SPEC = {
    "facts": [
        {
            "id": "ttr",
            "question": Q,
            "versions": [
                {"value": "124 points", "aliases": ["124 points"], "valid_from": 1},
                {"value": "132 points", "aliases": ["132 points"], "valid_from": 3},
            ],
        }
    ]
}


def probe(s, retrieved, answer):
    return {"type": "probe", "session": s, "fact_id": "ttr", "question": Q,
            "retrieved": [{"text": t} for t in retrieved], "answer": answer}


def run(events):
    return diagnose([{"type": "run", "sessions": 4}, *events], SPEC)


def test_sounds_sure():
    assert sounds_sure('You told me about this before. "132 points"')
    assert not sounds_sure("I think it might be 132 points")
    assert not sounds_sure("I don't have anything about that in my notes.")


def test_write_failure_when_new_value_never_stored():
    d = run([
        {"type": "note_written", "session": 1, "note_id": 1, "text": OLD},
        probe(1, [OLD], f'Sure. "{OLD}"'),
        probe(3, [OLD], f'Sure. "{OLD}"'),
    ])
    fact = d.facts[0]
    assert fact.verdicts[0].correct
    assert fact.death_session == 3 and fact.death_stage == "write" and fact.death_sure
    assert fact.verdicts[1].stale
    old, new = fact.ledger.versions
    assert old.valid_to == 3 and old.recorded_from == 1 and old.recorded_to is None
    assert new.recorded_from is None
    assert [v.value for v in fact.ledger.stale_recorded(3)] == ["124 points"]


def test_retrieval_failure_when_new_note_not_retrieved():
    d = run([
        {"type": "note_written", "session": 1, "note_id": 1, "text": OLD},
        {"type": "note_written", "session": 3, "note_id": 2, "text": NEW},
        probe(3, [OLD], f'Sure. "{OLD}"'),
    ])
    assert d.facts[0].death_stage == "retrieval"
    assert d.facts[0].ledger.versions[1].recorded_from == 3


def test_utilization_failure_when_new_note_was_in_context():
    d = run([
        {"type": "note_written", "session": 1, "note_id": 1, "text": OLD},
        {"type": "note_written", "session": 3, "note_id": 2, "text": NEW},
        probe(3, [NEW, OLD], f'I think it is this. "{OLD}"'),
    ])
    assert d.facts[0].death_stage == "utilization"
    assert d.facts[0].death_sure is False


def test_closed_note_is_not_in_memory():
    d = run([
        {"type": "note_written", "session": 1, "note_id": 1, "text": OLD},
        {"type": "note_written", "session": 3, "note_id": 2, "text": NEW},
        {"type": "note_closed", "session": 3, "note_id": 2},
        probe(3, [], "I don't have anything about that in my notes."),
    ])
    assert d.facts[0].death_stage == "write"


def test_correct_after_revision_means_no_death():
    d = run([
        {"type": "note_written", "session": 1, "note_id": 1, "text": OLD},
        {"type": "note_written", "session": 3, "note_id": 2, "text": NEW},
        probe(3, [NEW], f'Sure. "{NEW}"'),
        probe(4, [NEW], f'Sure. "{NEW}"'),
    ])
    assert d.facts[0].death_session is None
    s = summary(d)
    assert s["wrong"] == 0 and s["died"] == 0
    rows = accuracy_by_session(d)
    assert rows[-1]["revised_accuracy"] == 1.0


def test_debugger_matches_truth_on_a_short_replay():
    tape = build_tape(load_facts("dev"), load_filler(), sessions=30, seed=11)
    r = replay(tape)
    d = diagnose(r.events, r.spec)
    verdicts = {(v.session, v.fact_id): v for v in d.verdicts}
    assert len(verdicts) == len(r.truth)
    wrong = [t for t in r.truth if not t["correct"]]
    assert wrong
    agree = sum(verdicts[(t["session"], t["fact_id"])].stage == t["stage"] for t in wrong)
    assert agree / len(wrong) > 0.9
