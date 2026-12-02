"""Benchmark StillSure against the truth file.

    python bench/run.py dev        # development set, used while building
    python bench/run.py natural    # same facts, no seeded faults, to compare policies
    python bench/run.py controls   # no fact ever changes, to count false alarms
    python bench/run.py heldout    # held out facts and seeds, run once
    python bench/run.py model --base-url http://localhost:11434/v1 --model qwen2.5:1.5b

Each run writes bench/results/<name>.json. The held out run refuses to run again if its result file exists.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from stillsure.agent import POLICIES, MemoryAgent
from stillsure.debugger import STAGES, diagnose
from stillsure.facts import load_facts, load_filler
from stillsure.harness import replay
from stillsure.tape import build_tape

RESULTS = Path(__file__).resolve().parent / "results"

SETS = {
    "dev": {"facts": "dev", "seeds": [1, 2, 3, 4, 5], "sessions": 60, "revise": 0.75, "faults": 0.5},
    "natural": {"facts": "dev", "seeds": [1, 2, 3, 4, 5], "sessions": 60, "revise": 0.75, "faults": 0.0},
    "controls": {"facts": "all", "seeds": [201, 202, 203], "sessions": 60, "revise": 0.0, "faults": 0.0},
    "heldout": {"facts": "heldout", "seeds": [101, 102, 103, 104, 105], "sessions": 80, "revise": 0.75, "faults": 0.5},
}


def _first_wrong_after(rows, start):
    for r in rows:
        if r["session"] >= start and not r["correct"]:
            return r["session"]
    return None


def _kind(t: dict, plan) -> str:
    if t["version"] == 1:
        return "revised"
    return "never revised" if plan.revised is None else "before revision"


def score_policy(cfg: dict, policy: str, reader_factory=None) -> dict:
    facts = load_facts(None if cfg["facts"] == "all" else cfg["facts"])
    filler = load_filler()
    c = Counter()
    stage_conf = defaultdict(Counter)
    seeded = defaultdict(Counter)
    by_session = defaultdict(Counter)
    deaths = Counter()
    took = 0.0
    for seed in cfg["seeds"]:
        tape = build_tape(facts, filler, sessions=cfg["sessions"], seed=seed,
                          revise_share=cfg["revise"], fault_share=cfg["faults"])
        agent = MemoryAgent(policy=policy, reader=reader_factory() if reader_factory else None)
        r = replay(tape, agent=agent)
        t0 = time.perf_counter()
        diag = diagnose(r.events, r.spec)
        took += time.perf_counter() - t0
        verdicts = {(v.session, v.fact_id): v for v in diag.verdicts}
        model_run = reader_factory is not None
        for t in r.truth:
            v = verdicts[(t["session"], t["fact_id"])]
            plan = tape.plan(t["fact_id"])
            c["probes"] += 1
            if model_run:
                # No provenance for which note a model used. Score the stage only for answers StillSure calls wrong.
                if not v.correct:
                    c["wrong"] += 1
                    c["sure_wrong"] += v.sure
                    stage_conf[t["stage_if_wrong"]][v.stage] += 1
                kind = _kind(t, plan)
                by_session[(kind, t["session"])]["n"] += 1
                by_session[(kind, t["session"])]["ok"] += v.correct
                by_session[("all", t["session"])]["n"] += 1
                by_session[("all", t["session"])]["ok"] += v.correct
                by_session[("sounded sure", t["session"])]["n"] += 1
                by_session[("sounded sure", t["session"])]["ok"] += v.sure
                continue
            truth_ok = t["correct"]
            c["truth_wrong"] += not truth_ok
            c["truth_right"] += truth_ok
            c["verdict_agree"] += v.correct == truth_ok
            c["false_alarm"] += (not v.correct) and truth_ok
            c["miss"] += v.correct and not truth_ok
            if not truth_ok:
                c["sure_wrong"] += v.sure
                c["stale_wrong"] += t["stale"]
                stage_conf[t["stage"]][v.stage or "called right"] += 1
                if t["seeded_stage"]:
                    seeded[t["seeded_stage"]][v.stage or "called right"] += 1
            kind = _kind(t, plan)
            by_session[(kind, t["session"])]["n"] += 1
            by_session[(kind, t["session"])]["ok"] += truth_ok
            by_session[("all", t["session"])]["n"] += 1
            by_session[("all", t["session"])]["ok"] += truth_ok
            by_session[("sounded sure", t["session"])]["n"] += 1
            by_session[("sounded sure", t["session"])]["ok"] += v.sure
        if not model_run:
            truth_by_fact = defaultdict(list)
            for t in r.truth:
                truth_by_fact[t["fact_id"]].append(t)
            for f in diag.facts:
                if f.revised_at is None:
                    continue
                true_death = _first_wrong_after(truth_by_fact[f.fact_id], f.revised_at)
                deaths["revised_facts"] += 1
                deaths["died"] += true_death is not None
                deaths["exact"] += f.death_session == true_death
        c["facts"] += len(facts)
        c["tapes"] += 1
    out = {"policy": policy, "counts": dict(c), "diagnose_seconds": round(took, 3)}
    stages = {}
    total_ok = total = 0
    for s in STAGES:
        row = dict(stage_conf.get(s, {}))
        n = sum(row.values())
        ok = row.get(s, 0)
        total_ok += ok
        total += n
        stages[s] = {"n": n, "attributed_right": ok, "accuracy": ok / n if n else None, "labels": row}
    out["stage_attribution"] = stages
    out["stage_accuracy_overall"] = total_ok / total if total else None
    out["seeded_faults"] = {k: dict(v) for k, v in seeded.items()}
    out["deaths"] = dict(deaths)
    series = defaultdict(list)
    for (kind, s), v in sorted(by_session.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        series[kind].append({"session": s, "n": v["n"], "accuracy": v["ok"] / v["n"]})
    out["accuracy_by_session"] = dict(series)
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("name", choices=[*SETS, "model"])
    p.add_argument("--force", action="store_true")
    p.add_argument("--model", default="qwen2.5:1.5b")
    p.add_argument("--base-url", default="http://localhost:11434/v1")
    p.add_argument("--model-set", default="dev", choices=["dev", "heldout"])
    p.add_argument("--seeds", default=None, help="comma separated seeds for the model run")
    args = p.parse_args(argv)
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = args.name if args.name != "model" else f"model-{args.model_set}"
    path = RESULTS / f"{name}.json"
    if args.name in ("heldout",) or name == "model-heldout":
        if path.exists() and not args.force:
            print(f"{path} exists. The held out set is run once. Not running it again.")
            return 1
    started = time.time()
    if args.name == "model":
        from stillsure.llm import OpenAIReader

        cfg = dict(SETS[args.model_set])
        cfg["seeds"] = [int(x) for x in args.seeds.split(",")] if args.seeds else cfg["seeds"][:1]
        policies = ["append"]
        factory = lambda: OpenAIReader(args.model, args.base_url)  # noqa: E731
        res = {"set": name, "config": cfg, "model": args.model,
               "policies": {pol: score_policy(cfg, pol, factory) for pol in policies}}
    else:
        cfg = SETS[args.name]
        res = {"set": name, "config": cfg, "policies": {pol: score_policy(cfg, pol) for pol in POLICIES}}
    res["wall_seconds"] = round(time.time() - started, 1)
    path.write_text(json.dumps(res, indent=1) + "\n")
    for pol, r in res["policies"].items():
        c = r["counts"]
        line = f"{name:<14} {pol:<7} probes {c['probes']:>6}"
        if "truth_wrong" in c:
            line += (f"  truth wrong {c['truth_wrong']:>5}  verdict agree {c['verdict_agree'] / c['probes']:.4f}"
                     f"  false alarms {c['false_alarm']}  misses {c['miss']}")
        acc = r["stage_accuracy_overall"]
        line += f"  stage acc {acc:.4f}" if acc is not None else ""
        print(line)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
