"""Command line for StillSure."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .agent import POLICIES, MemoryAgent
from .debugger import diagnose
from .facts import load_facts, load_filler
from .harness import replay
from .report import to_html, to_json, to_text
from .trace import read_jsonl, read_spec, write_jsonl


def _replay_to(out: Path, args) -> tuple[list[dict], dict]:
    facts = load_facts(None if args.facts == "all" else args.facts)
    from .tape import build_tape

    tape = build_tape(
        facts,
        load_filler(),
        sessions=args.sessions,
        seed=args.seed,
        revise_share=0.0 if args.controls else 0.75,
        fault_share=0.0 if args.no_faults else 0.5,
    )
    reader = None
    if getattr(args, "reader", "extractive") == "openai":
        from .llm import OpenAIReader

        reader = OpenAIReader(model=args.model, base_url=args.base_url)
    agent = MemoryAgent(policy=args.policy, reader=reader)
    r = replay(tape, agent=agent)
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "trace.jsonl", r.events)
    (out / "spec.json").write_text(json.dumps(r.spec, indent=1) + "\n")
    write_jsonl(out / "truth.jsonl", r.truth)
    return r.events, r.spec


def _diagnose_to(out: Path, events: list[dict], spec: dict, limit: int) -> str:
    start = time.perf_counter()
    diag = diagnose(events, spec)
    took = time.perf_counter() - start
    (out / "report.json").write_text(json.dumps(to_json(diag), indent=1) + "\n")
    (out / "report.html").write_text(to_html(diag, events), encoding="utf-8")
    probes = sum(1 for e in events if e.get("type") == "probe")
    return to_text(diag, limit) + f"\n{probes:,} answers diagnosed in {took:.2f} s. Report in {out / 'report.html'}\n"


def _add_replay_args(p: argparse.ArgumentParser, sessions: int, seed: int) -> None:
    p.add_argument("--out", default="out", help="folder for trace.jsonl, spec.json, truth.jsonl and the reports")
    p.add_argument("--policy", choices=POLICIES, default="append")
    p.add_argument("--sessions", type=int, default=sessions)
    p.add_argument("--seed", type=int, default=seed)
    p.add_argument("--facts", choices=["dev", "heldout", "all"], default="dev")
    p.add_argument("--controls", action="store_true", help="no fact ever changes")
    p.add_argument("--no-faults", action="store_true", help="do not seed any faults")
    p.add_argument("--limit", type=int, default=5, help="dead facts to print")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stillsure", description="Find the session where agent memory went stale.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    demo = sub.add_parser("demo", help="replay 60 sessions offline and diagnose them")
    _add_replay_args(demo, 60, 7)

    rp = sub.add_parser("replay", help="replay a seeded tape through the test agent and diagnose it")
    _add_replay_args(rp, 60, 1)
    rp.add_argument("--reader", choices=["extractive", "openai"], default="extractive")
    rp.add_argument("--model", default="qwen2.5:1.5b")
    rp.add_argument("--base-url", default="http://localhost:11434/v1")

    dg = sub.add_parser("diagnose", help="diagnose your own trace")
    dg.add_argument("trace")
    dg.add_argument("--spec", required=True)
    dg.add_argument("--out", default="out")
    dg.add_argument("--limit", type=int, default=5)

    args = parser.parse_args(argv)
    out = Path(args.out)
    if args.cmd in ("demo", "replay"):
        events, spec = _replay_to(out, args)
    else:
        events, spec = read_jsonl(args.trace), read_spec(args.spec)
        out.mkdir(parents=True, exist_ok=True)
    sys.stdout.write(_diagnose_to(out, events, spec, args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
