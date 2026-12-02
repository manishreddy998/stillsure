"""Trace format.

A trace is a JSON lines file. StillSure only needs four kinds of events, and any memory system can write them.

    {"type": "run", "sessions": 60, "policy": "append", "seed": 7}
    {"type": "note_written", "session": 4, "note_id": 12, "text": "..."}
    {"type": "note_closed", "session": 22, "note_id": 12}
    {"type": "probe", "session": 30, "fact_id": "5k", "question": "...",
     "retrieved": [{"note_id": 12, "text": "..."}], "answer": "..."}

The spec is a JSON file with the facts you expect the agent to know, and the session each value became true.

    {"facts": [{"id": "5k", "question": "...",
                "versions": [{"value": "27:12", "aliases": ["27:12"], "valid_from": 4}]}]}
"""

from __future__ import annotations

import json
from pathlib import Path


def write_jsonl(path: str | Path, rows) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def read_spec(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Recorder:
    """Record your own agent in the StillSure trace format.

    rec = Recorder(sessions=60)
    rec.note_written(session, note_id, text)   # when your store saves something
    rec.note_closed(session, note_id)          # when your store deletes or archives it
    rec.probe(session, fact_id, question, retrieved_texts, answer)
    rec.save("trace.jsonl")
    """

    def __init__(self, **run_info):
        self.events: list[dict] = [{"type": "run", **run_info}]

    def note_written(self, session: int, note_id, text: str) -> None:
        self.events.append({"type": "note_written", "session": session, "note_id": note_id, "text": text})

    def note_closed(self, session: int, note_id) -> None:
        self.events.append({"type": "note_closed", "session": session, "note_id": note_id})

    def probe(self, session: int, fact_id: str, question: str, retrieved: list[str], answer: str) -> None:
        hits = [{"note_id": None, "text": t} for t in retrieved]
        self.events.append(
            {
                "type": "probe",
                "session": session,
                "fact_id": fact_id,
                "question": question,
                "retrieved": hits,
                "answer": answer,
            }
        )

    def save(self, path: str | Path) -> None:
        write_jsonl(path, self.events)
