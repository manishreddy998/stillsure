# StillSure architecture

StillSure is a debugger for agent memory over time. You give it a recording of many sessions with a memory enabled
agent, and a short list of facts you expect the agent to know. It tells you, for each fact, the session where the
agent stopped giving the current value, and which stage of the memory pipeline broke.

There are three stages, and StillSure blames exactly one of them for each wrong answer.

| Stage | What went wrong |
|---|---|
| write | The new value never made it into memory, or it was saved without the value itself |
| retrieval | The new value is in memory, but it was not in the notes handed to the model for that question |
| utilization | The new value was in the notes the model saw, and the answer still used something else |

The idea comes from data warehousing. A fact like "my 5K personal best" is treated like a row in a slowly changing
dimension. When it changes, the old version is not deleted. It gets a `valid_to`, and the new version gets a
`valid_from`. StillSure keeps two clocks for every version, the session when the user said it (valid time) and the
session when the memory store actually recorded it (recorded time). Most memory bugs show up as a gap between those
two clocks.

## Components

```mermaid
flowchart LR
    D[LongMemEval knowledge update pairs] --> F[fact set]
    FL[LongMemEval filler sentences] --> T
    F --> T[tape builder with a seed]
    T --> H[replay harness]
    H --> A[memory agent under test]
    A --> H
    H --> TR[trace.jsonl]
    H --> SP[spec.json]
    H --> GT[truth.jsonl, kept away from the debugger]
    TR --> DB[StillSure debugger]
    SP --> DB
    DB --> L[bi temporal belief ledger]
    DB --> R[text report, JSON and HTML filmstrip]
    GT --> B[benchmark scorer]
    DB --> B
```

| Module | Job |
|---|---|
| `values.py` | Normalizes text and values so that `seven`, `7` and `7th` match, and `$400,000` matches `400000`. Finds a value in a sentence on word boundaries. |
| `facts.py` | Loads the fact set built from LongMemEval and splits it into a development set and a held out set. |
| `tape.py` | Builds a seeded session tape. Each fact is stated in one session, maybe revised in a later one, and asked about in every session after it was stated. Real filler sentences fill the rest of each session. |
| `agent.py` | A small memory agent to test against. It has a writer, a BM25 retriever and a reader. There are three policies. `append` keeps every note, `recent` answers from the newest close match, and `scd` closes an older note when a new one looks like the same fact. Faults can be seeded at each stage. |
| `harness.py` | Replays a tape through the agent and records what happened. It writes the trace and the spec that StillSure reads, and a separate truth file with note provenance. |
| `trace.py` | The trace format and a small `Recorder` so you can record your own agent in the same format. |
| `ledger.py` | The bi temporal belief ledger. Valid time comes from the spec. Recorded time comes from the memory events in the trace. |
| `debugger.py` | Judges each answer, finds the session where each fact died, and attributes each wrong answer to write, retrieval or utilization. |
| `report.py` | Prints the result, writes JSON, and writes a single HTML file with the session filmstrip. |
| `llm.py` | An optional reader that calls any OpenAI compatible endpoint, for example a small open model in Ollama. |
| `cli.py` | `stillsure demo`, `stillsure replay` and `stillsure diagnose`. |

## Data flow

1. **Facts.** Each fact comes from one LongMemEval knowledge update question. The user states a value in one
   session (for example a 5K time of 27:12) and a new value in a later one (25:50). The two real user sentences are
   kept as they are. The old and new values were labeled by hand so they can be matched in text.
2. **Tape.** For a seed and a number of sessions, every fact gets a session where it is first stated. Most facts
   also get a later session where it is revised. Some facts are never revised. These are the controls. Every session
   also has real user sentences from other LongMemEval conversations, which pile up in memory as noise.
3. **Faults.** Some revised facts get one seeded fault. A write fault drops the new sentence, or saves a short version
   without the value. A retrieval fault leaves the new note out of the search index. A utilization fault makes the
   reader prefer the oldest note it was given. Facts with no seeded fault can still fail on their own, for example
   when filler notes push the new note out of the top results.
4. **Replay.** In each session the agent writes notes from the user sentences. Then every fact that has been stated
   is asked with its real LongMemEval question. The agent retrieves notes and answers.
5. **Trace.** The harness writes what a real system would let you see. Notes written, notes closed, the notes
   retrieved for each question, and the answer text. It does not write note provenance into the trace.
6. **Diagnose.** StillSure rebuilds the memory state for every session from the note events. For each question it
   checks three things in order. Is the current value anywhere in memory, in a note about this fact. Was it in the
   retrieved notes. Did the answer use it. The first check that fails is the stage.
7. **Ledger.** For each fact StillSure writes a version history with both clocks. For example the old value had
   `valid_to` at session 22 but memory still had it as current at session 61.
8. **Score.** The benchmark compares the debugger output with the truth file. The truth file knows exactly which
   note each answer came from, so it can say if the answer was right and which stage failed, without matching text.

## What "the session where the fact died" means

For a revised fact, it is the first session at or after the revision where the answer does not have the current
value. StillSure also reports if the answer still sounded sure at that point. A fact can die before it is revised,
for example when it is never retrieved at all. Those are reported as failures too, but they are not counted as stale
answers.

## Sounding sure

An answer sounds sure when it has none of the hedge phrases in `HEDGES` in `debugger.py`, such as "I think", "not
sure" or "might". This is a fixed word list, not a second model acting as a judge, so anyone can check it. It is a
weak signal and the README says so.

## Design decisions

**Text in, verdict out.** The debugger only reads what a real memory system could export. Notes, retrieved notes and
answers. It never sees which note an answer came from. That is what makes the benchmark honest, because the truth
file is built from provenance that StillSure cannot see.

**Order of checks.** Write is checked before retrieval, and retrieval before utilization. If the value is not in
memory, a retrieval check cannot pass, so the earliest broken stage is the one you need to fix first.

**Two clocks, not one.** A single timestamp per memory cannot tell "the user never told me" apart from "the user told
me and I did not save it". Valid time against recorded time makes that difference explicit.

**Real sentences, seeded schedule.** The words come from LongMemEval, a public dataset under the MIT license. The
schedule of sessions, the filler mix and the faults are seeded, so every run can be repeated exactly. This is a lab
setup, not a live user, and the README says so.

**A small agent on purpose.** The agent under test is simple, BM25 and an extractive reader, so that the offline mode
needs no API key and no model download. A model can replace the reader with `--reader openai`.

**One label per wrong answer.** Real failures can have more than one cause. StillSure reports the first broken stage
only. This keeps the result easy to act on, and it is also a limit.

## Testing

1. Unit tests for value matching, the ledger and the stage checks.
2. Small hand written traces where the right stage is known.
3. A replay test that runs a short tape end to end and checks the debugger against the truth file.
4. A benchmark with a development set, a held out set run once, and control tapes where no fact changes.
