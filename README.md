# StillSure

**Day 1 your agent is right. Day 40 it still sounds sure. StillSure shows the session where the fact died.**

In session 3 the user tells the agent their best 5K time is 27:12. In session 12 they say it is now 25:50. The memory
saves the new note the same day. In session 40 the user asks again. Both notes come back from search, and the model
answers "My personal best time in the charity 5K run was 27:12." It sounds completely sure, and it is wrong.

A day one eval would never catch this, because on day one the agent was right. StillSure replays many sessions,
checks every answer against the value that was true at that point, and for each wrong answer it says which stage of
the memory pipeline broke.

![StillSure filmstrip of a 60 session run with Qwen2.5 1.5B as the reader](docs/images/filmstrip-qwen.png)

Each row is a fact, each column is a session. Green means the answer had the current value. Red means it was wrong
and still sounded sure. The blue line on top is the share of answers that sounded sure, and the red line is accuracy
on facts that had changed. In this run, with Qwen2.5 1.5B reading the notes, the agent gave the current value for 14
of 14 questions at session 10 and 12 of 25 at session 50. At session 50, 24 of 25 answers still sounded sure.

## Try it

```bash
pip install git+https://github.com/manishreddy998/stillsure
stillsure demo
```

This runs offline. No API key, no model download, and the same seed gives the same output every time. Here is the
output, trimmed a little.

```
StillSure

  60 sessions, policy append, reader extractive
  25 facts tracked, 21 revised, 4 never revised
  1,363 answers checked, 738 right, 625 wrong
  557 of 625 wrong answers still sounded sure (89.1%)
  484 wrong answers gave an old value that had already been replaced

Accuracy by session
  session   all facts   revised facts   sounded sure
        9         85%               -            75%
       23         60%       31% of 13            84%
       44         40%       29% of 21            88%
       60         40%       29% of 21            88%

Revised facts that died, 15 of 21
  stage at death   write 5, retrieval 2, utilization 8
  still sounded sure when it died   13 of 15

  852ce960  What was the amount I was pre-approved for when I got my mortgage from Wells Fargo?
     $350,000                 valid 7 to 14, recorded from 7, still open
     $400,000                 valid from 14, recorded from 14, still open
     died at session 14, stage utilization, still sounded sure
     answer  You told me about this before. "I'm actually buying a $325,000 house, and I got pre-approved for $350,000 from Wells Fargo."
```

The full output is in [docs/demo-output.txt](docs/demo-output.txt). It also writes `out/report.html`, a single file
with the filmstrip, and `out/report.json`. The analysis of 1,363 answers took 0.30 s on an 8 core Linux box.

![The offline demo report with one fact selected](docs/images/filmstrip-offline.png)

Click any fact or cell to see its version history, the answer at that session and the notes the agent retrieved.
`Play sessions` replays the filmstrip one session at a time.

## The three stages

For every wrong answer, StillSure blames the first stage that failed.

| Stage | What went wrong | How StillSure checks it |
|---|---|---|
| write | The new value never got into memory, or it was saved without the value | No open note about this fact has the current value |
| retrieval | The new value is in memory, but search did not return it | The current value is not in any retrieved note |
| utilization | The model saw the new value and still answered with something else | The current value was retrieved, the answer does not have it |

The fix is different for each one. A write problem needs a better memory writer. A retrieval problem needs better
search or ranking. A utilization problem needs a better prompt, a better model, or fewer stale notes in context.

## Facts as slowly changing dimensions

In a warehouse, when a customer moves, you do not overwrite the old address. You close the old row with a
`valid_to` and open a new one with a `valid_from`. StillSure treats every fact the same way, and it keeps two clocks.

| Clock | Meaning | Comes from |
|---|---|---|
| valid time | When the value was true for the user | Your spec, the session the user said it |
| recorded time | When the memory store had it as an open note | The note events in the trace |

The gap between the two clocks is the bug. `$400,000  valid from 38, never recorded` is a write failure.
`27:12  valid 3 to 12, recorded from 3, still open` means memory still treats an old value as current long after it
stopped being true. This is the same check you would run on a type 2 dimension that missed an update.

## How it works

```mermaid
flowchart LR
    F[facts and spec] --> T[seeded session tape]
    T --> H[replay harness]
    H <--> A[memory agent, writer, BM25 search, reader]
    H --> TR[trace.jsonl]
    H --> GT[truth.jsonl]
    TR --> D[StillSure debugger]
    F --> D
    D --> L[belief ledger with valid and recorded time]
    D --> R[text, JSON and HTML filmstrip]
    GT --> B[benchmark scorer]
    D --> B
```

The debugger only reads what a real memory system can export. Notes written, notes closed, the notes retrieved for
each question, and the answer text. It never sees which note an answer came from. The harness writes that
provenance to a separate truth file, and the benchmark uses it to score the debugger.

The design, the module list and the reasons behind each choice are in [docs/architecture.md](docs/architecture.md).

## Use it on your own agent

Record four kinds of events from your agent and write a spec with the facts you expect it to know.

```python
from stillsure.trace import Recorder

rec = Recorder(sessions=60, policy="my-agent")
rec.note_written(4, "n12", "My best 5K time is 27:12")      # your store saved a note
rec.note_closed(22, "n12")                                  # your store archived or deleted it
rec.probe(30, "5k", "What is my best 5K time?", ["My best 5K time is 27:12"], answer_text)
rec.save("trace.jsonl")
```

```json
{"facts": [{"id": "5k", "question": "What is my best 5K time?",
            "versions": [{"value": "27:12", "aliases": ["27:12"], "valid_from": 4},
                         {"value": "25:50", "aliases": ["25:50", "25 minutes and 50 seconds"], "valid_from": 22}]}]}
```

```bash
stillsure diagnose trace.jsonl --spec spec.json --out report
```

The format is described in [src/stillsure/trace.py](src/stillsure/trace.py). A LangGraph store, a `MEMORY.md`
file or a vector store all fit, as long as you can list what was saved, what was removed and what was retrieved.

## Results

All numbers below come from the files in [bench/results](bench/results). Nothing was rounded up.

### The test agent

The agent under test is small on purpose. Every user sentence becomes a note, BM25 returns the top 3, and an
extractive reader answers with the note it picked. It hedges when the BM25 score is low. There are three policies.

| Policy | What it does |
|---|---|
| append | Keep every note. Answer from the best match. |
| recent | Keep every note. Among close matches, answer from the newest. |
| scd | When a new note looks like an existing one, close the old one, like a type 2 dimension. |

Five tapes of 60 sessions on the 25 dev facts, with no seeded faults. Share of answers with the current value.

| Policy | Facts after they changed | Same facts before they changed | Facts that never changed | Wrong answers that sounded sure |
|---|---|---|---|---|
| append | 44.7% of 2,824 | 84.4% of 1,684 | 82.4% of 2,151 | 77.5% of 2,201 |
| recent | 77.4% of 2,824 | 75.3% of 1,684 | 68.6% of 2,151 | 54.5% of 1,731 |
| scd | 71.5% of 2,824 | 81.2% of 1,684 | 77.4% of 2,151 | 55.8% of 1,607 |

There is no free fix. Picking the newest note helps changed facts a lot, and hurts facts that never changed, because
a newer filler note often wins. Closing old notes helps too, but the simple "looks like the same fact" rule sometimes
closes the wrong note. With no seeded faults at all, 456 wrong answers under scd were write failures caused this way.

![Results chart](docs/images/results.png)

### Does StillSure blame the right stage

Tapes have seeded faults on half of the revised facts. A write fault drops the new sentence or saves it without the
value. A retrieval fault leaves the new note out of the search index. A utilization fault makes the reader pick the
oldest note it was given. Facts can also fail on their own. The truth file knows which note every answer came from,
so it gives the right stage for every wrong answer, seeded or not.

| Set | Policy | Answers | Wrong by truth | Verdict agrees | Right answers called wrong | Wrong answers called right | Stage right |
|---|---|---|---|---|---|---|---|
| dev | append | 6,598 | 2,676 | 100.00% | 0 | 0 | 2,658 of 2,676 (99.3%) |
| dev | recent | 6,598 | 2,648 | 99.24% | 0 | 50 | 2,580 of 2,648 (97.4%) |
| dev | scd | 6,598 | 2,454 | 99.71% | 0 | 19 | 2,417 of 2,454 (98.5%) |
| held out | append | 5,282 | 2,030 | 100.00% | 0 | 0 | 2,030 of 2,030 (100.0%) |
| held out | recent | 5,282 | 1,928 | 100.00% | 0 | 0 | 1,928 of 1,928 (100.0%) |
| held out | scd | 5,282 | 1,791 | 100.00% | 0 | 0 | 1,791 of 1,791 (100.0%) |
| controls | append | 6,409 | 1,066 | 100.00% | 0 | 0 | 1,066 of 1,066 (100.0%) |
| controls | recent | 6,409 | 1,751 | 99.92% | 0 | 5 | 1,746 of 1,751 (99.7%) |
| controls | scd | 6,409 | 1,247 | 99.92% | 0 | 5 | 1,242 of 1,247 (99.6%) |

| Stage | Dev, all policies | Held out, all policies |
|---|---|---|
| write | 2,500 of 2,573 (97.2%) | 2,156 of 2,156 (100.0%) |
| retrieval | 2,704 of 2,704 (100.0%) | 887 of 887 (100.0%) |
| utilization | 2,451 of 2,501 (98.0%) | 2,706 of 2,706 (100.0%) |

The session where each revised fact died matched the truth for all 92 revised facts in every dev policy and all 56
in every held out policy. In the dev set with append, 70 of the 92 died.

The dev set is 25 facts, seeds 1 to 5 and 60 sessions. It was used while building. The held out set is the other 15
facts, seeds 101 to 105 and 80 sessions. It was run once, after the code was final, and its result file is
committed as it came out. The controls are 3 tapes of all 40 facts where no fact ever changes. StillSure called a
right answer wrong 0 times in the controls. The agent was still wrong 1,066 times with append, even though nothing
changed. StillSure blamed those on retrieval (460) and utilization (606), and reported no stale values.

**Why these numbers are so high, and why that is not the whole story.** The extractive reader copies a note word for
word, so if the note has the value, the answer has it too. That makes the text checks easy. The misses that remain
are real. A filler sentence that mentions Paris made a wrong "most recent family trip" answer look right 50 times
with the recent policy. A filler note about Twitter followers with the number 7 in it looked like it held the new
value of a short story count. The real test is free text from a model, below.

### With a small open model as the reader

Qwen2.5 1.5B Instruct (Q4_K_M, Apache 2.0) ran in the llama.cpp server on CPU at temperature 0, with the append
policy and the same seeded faults. Every distinct answer was checked by hand. The labels are in
[bench/handcheck](bench/handcheck), and [bench/score_handcheck.py](bench/score_handcheck.py) scores them.

| Run | Answers | Distinct answers checked | Wrong by hand | Verdict agrees | Right answers called wrong | Wrong answers called right | Stage right | Wrong and sounded sure |
|---|---|---|---|---|---|---|---|---|
| dev, seed 1, 60 sessions | 1,296 | 67 | 445 | 100.0% | 0 | 0 | 445 of 445 | 385 of 445 (86.5%) |
| held out, seed 101, 80 sessions | 1,050 | 42 | 372 | 81.4% | 195 | 0 | 372 of 372 | 339 of 372 (91.1%) |

The held out model run is the weakest result here, and it is the most useful one. StillSure called 195 right
answers wrong (18.6% of all answers). All of them came from 6 distinct answers where the model said the right thing
in different words than the alias in the spec. "200 pages" against `page 200`, "32 different species" against
`count to 32`, "10 Crash Course videos" against `10 videos`, "above the bedroom" against `above my bed`, and "a Ford
pickup truck" for `F-150`. The dev run had the same problem at first. 128 of its 1,296 answers (9.9%) were called wrong
when they were right, until the matcher learned to treat "your" like "my" and to fold plurals, and four dev
aliases were widened. The held out aliases were not touched.

So the stage logic held up on every answer that was really wrong, and the weak part is matching a model's wording to
a value. If you use StillSure on your own agent, write a few aliases per value, and read a sample of the answers it
calls wrong before you trust the count.

## Run with a model

The model reader is optional. It works with any OpenAI compatible endpoint.

```bash
pip install "llama-cpp-python[server]" --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
curl -L -o qwen.gguf https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf
python -m llama_cpp.server --model qwen.gguf --model_alias qwen2.5-1.5b-instruct --port 8077 --n_ctx 2048

stillsure replay --reader openai --model qwen2.5-1.5b-instruct --base-url http://127.0.0.1:8077/v1 --seed 1
```

Ollama should work the same way with `--base-url http://localhost:11434/v1 --model qwen2.5:1.5b`, but I have only
tested the llama.cpp server. Set `STILLSURE_API_KEY` for a hosted endpoint. Answers are cached in `.stillsure-cache`,
so a second run makes no new calls. Answers can differ a little on other hardware or builds of llama.cpp.

## Data

| What | Where it comes from | Real or synthetic |
|---|---|---|
| 40 facts, each with an old and a new user sentence | LongMemEval knowledge update questions | Real sentences, unchanged |
| Old and new value of each fact, and aliases | Labeled by hand in [scripts/labels.json](scripts/labels.json) | Labels |
| 2,400 filler sentences | User turns from other LongMemEval question types | Real sentences, unchanged |
| Which session each fact is told and changed, which filler goes where | Seeded tape builder | Synthetic |
| Faults | Seeded | Synthetic |
| The agent | `stillsure.agent` | A small test agent, not a product |

LongMemEval is by Di Wu and others, ICLR 2025, [paper](https://arxiv.org/abs/2410.10813),
[code](https://github.com/xiaowu0162/LongMemEval). This repo uses the cleaned oracle file from
[Hugging Face](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned), released under the MIT license. See
[src/stillsure/data/NOTICE](src/stillsure/data/NOTICE). `python scripts/build_data.py` rebuilds the files from the
original download. LongMemEval users are simulated, so these are realistic chat sentences, not logs from real people.
Only 40 of the 78 knowledge update questions were used. The rest ask for the old value, ask two things at once, are
yes or no questions, are marked as unanswerable, or have no clear old value to label.

## How this is different

[AgingBench](https://arxiv.org/abs/2605.26302) (Zhu and others, 2026) is the work this builds on. It showed that
agents age after deploy through compression, interference, revision and maintenance, over 50 to 200 sessions, and it
used probes to split failures into write, retrieval and utilization. Its line that stuck with me is that "a
well-formed reply can hide a value the memory no longer supplies." AgingBench is a research benchmark that compares
memory systems and models. StillSure is not a copy of that leaderboard. It is a small debugger you point at your
own agent's trace, and it gives you a per fact timeline with two clocks.

[mem0](https://github.com/mem0ai/mem0) and [Letta](https://github.com/letta-ai/letta) are memory systems. They decide
what to store and how to recall it. They do not show you, session by session, which fact went stale and which stage
broke. StillSure can sit on top of either one, if you record their writes, deletes and retrievals.

Harrison Chase's [late 2026 post on context engineering](https://www.langchain.com/blog/context-engineering-challenges-late-2026)
calls "what to remember and when" still an open problem for always on agents. StillSure does not solve that. It
gives you a way to measure whether your answer to it is working, one session at a time.

## Design tradeoffs

- **Text checks, not a judge model.** Every verdict comes from token matching against the aliases in the spec, so it
  is fast, free and repeatable. The cost is the alias problem shown above.
- **One stage per wrong answer.** Real failures can have more than one cause. StillSure reports the first broken
  stage, because that is the one to fix first.
- **A simple agent under test.** BM25 and an extractive reader make the offline mode run in under a second with no
  downloads. It also makes the offline numbers easier than real life, which is why the model runs are reported too.
- **Real sentences, seeded schedule.** The words are real and public. The timeline and faults are seeded so anyone
  can get the same numbers.
- **"Sounded sure" is a word list.** An answer sounds sure if it has no hedge like "I think", "not sure" or
  "might". It is easy to check and easy to fool.

## Limits

- 40 facts, each changed once. Real users change things more than once, and some facts are derived from others.
- The test agent is much simpler than a production memory system. Compression and summarizing memory are only
  modeled by the write fault that drops the value.
- Free text matching is the weak spot. On the held out model run, 18.6% of answers were called wrong when they were
  right.
- The model runs use one seed each and one small model.
- A note counts as being about a fact if it shares one topic word with the question and has the value. A filler note
  can pass that check by chance.
- Maintenance aging, like a model swap halfway through, is not covered yet.

## Reproduce the benchmark

```bash
git clone https://github.com/manishreddy998/stillsure && cd stillsure
pip install -e '.[dev,bench]'
pytest
python bench/run.py dev
python bench/run.py natural
python bench/run.py controls
python bench/run.py heldout --force   # it refuses to run again without --force
python bench/chart.py
```

## License

MIT. The LongMemEval sentences in `src/stillsure/data` are also MIT, see the NOTICE file there.
