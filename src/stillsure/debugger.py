"""The debugger. Reads a trace and a spec, and says where each fact died and which stage broke.

It only uses text that a real memory system can export. It never sees which note an answer came from.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from .ledger import FactLedger, build_versions, record_times
from .values import about, content_words, mentions

HEDGES = (
    "i think", "not sure", "might", "maybe", "perhaps", "possibly", "i believe", "if i remember", "probably",
    "i'm not certain", "i am not certain", "it seems", "not certain",
)
ABSTAINS = ("don't have", "do not have", "no information", "not mentioned", "don't know", "do not know", "no record")
STAGES = ("write", "retrieval", "utilization")


def sounds_sure(answer: str) -> bool:
    """True when the answer has no hedge phrase and does not decline to answer."""
    low = answer.lower().replace("\u2019", "'")
    return not any(re.search(r"\b" + re.escape(h) + r"\b", low) for h in HEDGES + ABSTAINS)


@dataclass
class Verdict:
    session: int
    fact_id: str
    version: int
    correct: bool
    stale: bool
    sure: bool
    stage: str | None
    answer: str


@dataclass
class FactReport:
    fact_id: str
    question: str
    ledger: FactLedger
    revised_at: int | None
    death_session: int | None = None
    death_stage: str | None = None
    death_sure: bool | None = None
    death_answer: str | None = None
    early_failure: int | None = None
    verdicts: list[Verdict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "fact_id": self.fact_id,
            "question": self.question,
            "ledger": self.ledger.to_dict()["versions"],
            "revised_at": self.revised_at,
            "death_session": self.death_session,
            "death_stage": self.death_stage,
            "death_sure": self.death_sure,
            "death_answer": self.death_answer,
            "early_failure": self.early_failure,
        }


@dataclass
class Diagnosis:
    run: dict
    sessions: int
    facts: list[FactReport]

    @property
    def verdicts(self) -> list[Verdict]:
        return [v for f in self.facts for v in f.verdicts]


def diagnose(events: list[dict], spec: dict) -> Diagnosis:
    run = next((e for e in events if e.get("type") == "run"), {})
    specs = {f["id"]: f for f in spec["facts"]}
    topics = {fid: content_words(f["question"]) for fid, f in specs.items()}
    ledgers = {fid: FactLedger(fid, build_versions(f["versions"])) for fid, f in specs.items()}
    aliases = {fid: [v.get("aliases") or [v["value"]] for v in sorted(f["versions"], key=lambda v: v["valid_from"])]
               for fid, f in specs.items()}

    # A carrier is an open note that is about the fact and has the value of one version.
    carriers: dict[tuple[str, int], set] = defaultdict(set)
    open_notes: set = set()
    presence: dict[tuple[str, int], dict[int, bool]] = defaultdict(dict)
    reports = {
        fid: FactReport(fid, f["question"], ledgers[fid], ledgers[fid].versions[1].valid_from
                        if len(ledgers[fid].versions) > 1 else None)
        for fid, f in specs.items()
    }
    last_session = int(run.get("sessions") or max((e.get("session", 0) for e in events), default=0))
    by_session: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        if e.get("type") in ("note_written", "note_closed", "probe"):
            by_session[int(e["session"])].append(e)

    for s in range(1, last_session + 1):
        for e in by_session.get(s, []):
            if e["type"] == "note_written":
                open_notes.add(e["note_id"])
                for fid, versions in aliases.items():
                    if not about(e["text"], topics[fid]):
                        continue
                    for i, al in enumerate(versions):
                        if mentions(e["text"], al):
                            carriers[(fid, i)].add(e["note_id"])
            elif e["type"] == "note_closed":
                open_notes.discard(e["note_id"])
        for key, ids in list(carriers.items()):
            presence[key][s] = bool(ids & open_notes)
        for e in by_session.get(s, []):
            if e["type"] != "probe" or e["fact_id"] not in specs:
                continue
            fid = e["fact_id"]
            ledger = ledgers[fid]
            current = ledger.current(s)
            if current is None:
                continue
            vi = ledger.versions.index(current)
            answer = e.get("answer") or ""
            correct = mentions(answer, aliases[fid][vi])
            stale = not correct and any(mentions(answer, aliases[fid][j]) for j in range(vi))
            stage = None
            if not correct:
                if not carriers[(fid, vi)] & open_notes:
                    stage = "write"
                elif not any(about(h["text"], topics[fid]) and mentions(h["text"], aliases[fid][vi])
                             for h in e.get("retrieved", [])):
                    stage = "retrieval"
                else:
                    stage = "utilization"
            reports[fid].verdicts.append(Verdict(s, fid, vi, correct, stale, sounds_sure(answer), stage, answer))

    for fid, rep in reports.items():
        for i, v in enumerate(rep.ledger.versions):
            v.recorded_from, v.recorded_to = record_times(presence.get((fid, i), {}))
        for v in rep.verdicts:
            if v.correct:
                continue
            if rep.revised_at is not None and v.session >= rep.revised_at:
                rep.death_session = v.session
                rep.death_stage = v.stage
                rep.death_sure = v.sure
                rep.death_answer = v.answer
                break
            if rep.early_failure is None:
                rep.early_failure = v.session
    return Diagnosis(run, last_session, list(reports.values()))


def summary(diag: Diagnosis) -> dict:
    vs = diag.verdicts
    wrong = [v for v in vs if not v.correct]
    revised = [f for f in diag.facts if f.revised_at is not None]
    died = [f for f in revised if f.death_session is not None]
    return {
        "probes": len(vs),
        "correct": sum(v.correct for v in vs),
        "wrong": len(wrong),
        "wrong_and_sure": sum(v.sure for v in wrong),
        "stale_answers": sum(v.stale for v in wrong),
        "stages": {s: sum(v.stage == s for v in wrong) for s in STAGES},
        "facts": len(diag.facts),
        "revised_facts": len(revised),
        "died": len(died),
        "died_sure": sum(bool(f.death_sure) for f in died),
        "death_stages": {s: sum(f.death_stage == s for f in died) for s in STAGES},
    }


def accuracy_by_session(diag: Diagnosis) -> list[dict]:
    """Per session accuracy on facts revised by then, on facts not revised, and the share of answers that sound sure."""
    rows = []
    by_s: dict[int, list[Verdict]] = defaultdict(list)
    for v in diag.verdicts:
        by_s[v.session].append(v)
    for s in sorted(by_s):
        vs = by_s[s]
        rev = [v for v in vs if v.version > 0]
        unrev = [v for v in vs if v.version == 0]
        rows.append(
            {
                "session": s,
                "probes": len(vs),
                "accuracy": sum(v.correct for v in vs) / len(vs),
                "revised_probes": len(rev),
                "revised_accuracy": sum(v.correct for v in rev) / len(rev) if rev else None,
                "unrevised_accuracy": sum(v.correct for v in unrev) / len(unrev) if unrev else None,
                "sure_share": sum(v.sure for v in vs) / len(vs),
            }
        )
    return rows
