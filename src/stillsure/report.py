"""Text, JSON and HTML output for a diagnosis."""

from __future__ import annotations

import html
import json

from .debugger import STAGES, Diagnosis, accuracy_by_session, summary


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "n/a"


def _clock(v) -> str:
    valid = f"valid {v.valid_from} to {v.valid_to}" if v.valid_to else f"valid from {v.valid_from}"
    if v.recorded_from is None:
        rec = "never recorded"
    elif v.recorded_to is None:
        rec = f"recorded from {v.recorded_from}, still open"
    else:
        rec = f"recorded {v.recorded_from} to {v.recorded_to}"
    return f"{valid}, {rec}"


def to_text(diag: Diagnosis, limit: int = 5) -> str:
    s = summary(diag)
    run = diag.run
    lines = ["StillSure", ""]
    lines.append(f"  {diag.sessions} sessions, policy {run.get('policy', '?')}, reader {run.get('reader', '?')}")
    lines.append(f"  {s['facts']} facts tracked, {s['revised_facts']} revised, {s['facts'] - s['revised_facts']} never revised")
    lines.append(f"  {s['probes']:,} answers checked, {s['correct']:,} right, {s['wrong']:,} wrong")
    lines.append(f"  {s['wrong_and_sure']:,} of {s['wrong']:,} wrong answers still sounded sure ({_pct(s['wrong_and_sure'], s['wrong'])})")
    lines.append(f"  {s['stale_answers']:,} wrong answers gave an old value that had already been replaced")
    lines.append("")
    lines.append("Accuracy by session")
    lines.append("  session   all facts   revised facts   sounded sure")
    rows = accuracy_by_session(diag)
    step = max(1, len(rows) // 8)
    for r in rows[::step] + ([rows[-1]] if (len(rows) - 1) % step else []):
        rev = "-" if r["revised_accuracy"] is None else f"{100 * r['revised_accuracy']:.0f}% of {r['revised_probes']}"
        lines.append(f"  {r['session']:>7}   {100 * r['accuracy']:>8.0f}%   {rev:>13}   {100 * r['sure_share']:>11.0f}%")
    lines.append("")
    lines.append(f"Revised facts that died, {s['died']} of {s['revised_facts']}")
    stages = ", ".join(f"{k} {v}" for k, v in s["death_stages"].items())
    lines.append(f"  stage at death   {stages}")
    lines.append(f"  still sounded sure when it died   {s['died_sure']} of {s['died']}")
    died = sorted((f for f in diag.facts if f.death_session), key=lambda f: f.death_session)
    for f in died[:limit]:
        lines.append("")
        lines.append(f"  {f.fact_id}  {f.question}")
        for v in f.ledger.versions:
            lines.append(f"     {v.value:<24} {_clock(v)}")
        sure = "still sounded sure" if f.death_sure else "hedged"
        lines.append(f"     died at session {f.death_session}, stage {f.death_stage}, {sure}")
        ans = f.death_answer if len(f.death_answer) < 160 else f.death_answer[:157] + "..."
        lines.append(f"     answer  {ans}")
    if len(died) > limit:
        lines.append("")
        lines.append(f"  and {len(died) - limit} more, see the JSON or HTML report")
    lines.append("")
    lines.append("Stage of every wrong answer")
    lines.append("  " + ", ".join(f"{k} {s['stages'][k]}" for k in STAGES))
    return "\n".join(lines) + "\n"


def to_json(diag: Diagnosis) -> dict:
    return {
        "run": diag.run,
        "sessions": diag.sessions,
        "summary": summary(diag),
        "by_session": accuracy_by_session(diag),
        "facts": [f.to_dict() for f in diag.facts],
    }


def _film_data(diag: Diagnosis, events: list[dict] | None) -> dict:
    retrieved = {}
    for e in events or []:
        if e.get("type") == "probe":
            retrieved[(e["session"], e["fact_id"])] = [h["text"][:180] for h in e.get("retrieved", [])]
    facts = []
    for f in diag.facts:
        cells = {}
        for v in f.verdicts:
            cells[v.session] = {
                "c": 1 if v.correct else 0,
                "s": 1 if v.sure else 0,
                "st": v.stage,
                "old": 1 if v.stale else 0,
                "a": v.answer[:240],
                "r": retrieved.get((v.session, f.fact_id), []),
            }
        facts.append({**f.to_dict(), "cells": cells})
    facts.sort(key=lambda f: (f["death_session"] is None, f["death_session"] or 0, f["revised_at"] or 999))
    return {"sessions": diag.sessions, "run": diag.run, "summary": summary(diag),
            "by_session": accuracy_by_session(diag), "facts": facts}


def to_html(diag: Diagnosis, events: list[dict] | None = None, title: str = "StillSure report") -> str:
    data = json.dumps(_film_data(diag, events), ensure_ascii=False).replace("</", "<\\/")
    return _HTML.replace("__TITLE__", html.escape(title)).replace("__DATA__", data)


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>__TITLE__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  :root { --ok:#22a06b; --bad:#d64545; --warn:#e2a400; --none:#eef0f3; --ink:#1f2933; --muted:#66727f; --line:#e3e6ea; }
  * { box-sizing: border-box; }
  body { margin:0; font-family: Inter, "Segoe UI", system-ui, -apple-system, sans-serif; color:var(--ink); background:#fbfbfc; }
  header { padding:22px 28px 10px; }
  h1 { font-size:20px; margin:0 0 4px; letter-spacing:-0.01em; }
  .sub { color:var(--muted); font-size:13px; }
  .cards { display:flex; gap:12px; padding:8px 28px 4px; flex-wrap:wrap; }
  .card { background:#fff; border:1px solid var(--line); border-radius:10px; padding:12px 16px; min-width:170px; }
  .card b { display:block; font-size:22px; letter-spacing:-0.02em; }
  .card span { color:var(--muted); font-size:12px; }
  main { display:grid; grid-template-columns: minmax(0,1fr) 380px; gap:16px; padding:12px 28px 28px; }
  .panel { background:#fff; border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
  .chart-title { font-size:13px; font-weight:600; margin-bottom:6px; display:flex; gap:16px; align-items:center; }
  .key { display:inline-flex; align-items:center; gap:6px; font-weight:500; color:var(--muted); font-size:12px; }
  .key i { width:14px; height:3px; display:inline-block; border-radius:2px; }
  .film { overflow-x:auto; margin-top:10px; }
  table.grid { border-collapse:separate; border-spacing:2px; font-size:11px; }
  table.grid td.q { white-space:nowrap; max-width:300px; overflow:hidden; text-overflow:ellipsis; padding-right:8px; color:#3e4c59; cursor:pointer; }
  table.grid tr.sel td.q { font-weight:700; color:var(--ink); }
  td.c { width:12px; height:16px; border-radius:3px; cursor:pointer; position:relative; }
  td.c.n { background:var(--none); cursor:default; }
  td.c.g { background:var(--ok); }
  td.c.r { background:var(--bad); }
  td.c.y { background:var(--warn); }
  td.c.rev { box-shadow: inset 2px 0 0 #1f2933; }
  td.c.hid { visibility:hidden; }
  td.c.pick { outline:2px solid #1f2933; outline-offset:1px; }
  thead td { color:var(--muted); font-size:10px; text-align:center; }
  .legend { display:flex; gap:14px; font-size:12px; color:var(--muted); margin:10px 0 0; flex-wrap:wrap; }
  .legend i { width:12px; height:12px; display:inline-block; border-radius:3px; vertical-align:-2px; margin-right:5px; }
  .side h2 { font-size:15px; margin:0 0 6px; }
  .side .q { font-size:14px; margin-bottom:10px; }
  .side table { width:100%; border-collapse:collapse; font-size:12px; margin:6px 0 10px; }
  .side th, .side td { text-align:left; border-bottom:1px solid var(--line); padding:5px 4px; }
  .side th { color:var(--muted); font-weight:500; }
  .pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; }
  .pill.write { background:#fde8e8; color:#a61b1b; }
  .pill.retrieval { background:#fff4d6; color:#8a5a00; }
  .pill.utilization { background:#e6efff; color:#1d4ed8; }
  .pill.ok { background:#e3f6ec; color:#11704a; }
  .quote { background:#f6f7f9; border-left:3px solid var(--bad); padding:8px 10px; font-size:12.5px; border-radius:4px; margin:6px 0; }
  .quote.good { border-left-color: var(--ok); }
  .notes { font-size:11.5px; color:#3e4c59; margin:4px 0 0 0; padding-left:16px; }
  .timeline { font-size:12.5px; margin:8px 0; padding-left:0; list-style:none; }
  .timeline li { padding:3px 0 3px 14px; position:relative; }
  .timeline li::before { content:""; position:absolute; left:0; top:9px; width:7px; height:7px; border-radius:50%; background:#9aa5b1; }
  .timeline li.dead::before { background:var(--bad); }
  .timeline li.good::before { background:var(--ok); }
  button { font:inherit; font-size:12px; border:1px solid var(--line); background:#fff; border-radius:8px; padding:5px 10px; cursor:pointer; }
  .muted { color:var(--muted); font-size:12px; }
</style>
</head>
<body>
<header>
  <h1>StillSure</h1>
  <div class="sub" id="sub"></div>
</header>
<div class="cards" id="cards"></div>
<main>
  <section class="panel">
    <div class="chart-title">Over the sessions
      <span class="key"><i style="background:#1f6feb"></i>answers that sounded sure</span>
      <span class="key"><i style="background:#d64545"></i>right on revised facts</span>
      <span class="key"><i style="background:#9aa5b1"></i>right on facts never revised</span>
      <span style="flex:1"></span><button id="play">Play sessions</button>
    </div>
    <svg id="chart" width="100%" height="150" viewBox="0 0 1000 150" preserveAspectRatio="none"></svg>
    <div class="film"><table class="grid" id="grid"></table></div>
    <div class="legend">
      <span><i style="background:var(--ok)"></i>right value</span>
      <span><i style="background:var(--bad)"></i>wrong and sounded sure</span>
      <span><i style="background:var(--warn)"></i>wrong but hedged</span>
      <span><i style="background:var(--none)"></i>not told yet</span>
      <span><i style="background:#fff;box-shadow:inset 2px 0 0 #1f2933"></i>session where the fact changed</span>
    </div>
  </section>
  <aside class="panel side" id="side"><div class="muted">Click a fact or a cell to see its history.</div></aside>
</main>
<script>
const D = __DATA__;
const N = D.sessions, S = D.summary;
const pct = (a,b) => b ? (100*a/b).toFixed(1) + "%" : "n/a";
const esc = t => String(t).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
document.getElementById("sub").textContent =
  `${N} sessions, policy ${D.run.policy || "?"}, reader ${D.run.reader || "?"}, seed ${D.run.seed ?? "?"}`;
const cards = [
  [S.died + " of " + S.revised_facts, "revised facts died"],
  [pct(S.died_sure, S.died), "still sounded sure when they died"],
  [pct(S.wrong_and_sure, S.wrong), "of all wrong answers sounded sure"],
  [S.stages.write + " / " + S.stages.retrieval + " / " + S.stages.utilization, "wrong answers by write / retrieval / utilization"],
];
document.getElementById("cards").innerHTML = cards.map(c => `<div class="card"><b>${c[0]}</b><span>${c[1]}</span></div>`).join("");

function chart(upto) {
  const W = 1000, H = 150, pad = 14;
  const x = s => pad + (W - 2*pad) * (s - 1) / Math.max(1, N - 1);
  const y = v => H - pad - (H - 2*pad) * v;
  const rows = D.by_session.filter(r => r.session <= upto);
  const line = (key, color, dash) => {
    const pts = rows.filter(r => r[key] !== null).map(r => `${x(r.session).toFixed(1)},${y(r[key]).toFixed(1)}`);
    return pts.length ? `<polyline fill="none" stroke="${color}" stroke-width="2.5" ${dash ? 'stroke-dasharray="6 4"' : ""} points="${pts.join(" ")}"/>` : "";
  };
  let g = "";
  for (const v of [0, 0.5, 1]) g += `<line x1="0" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="#eef0f3"/>` +
    `<text x="${W - 4}" y="${y(v) + (v === 1 ? 11 : -3)}" font-size="10" fill="#9aa5b1" text-anchor="end">${v * 100}%</text>`;
  document.getElementById("chart").innerHTML = g + line("unrevised_accuracy", "#9aa5b1", true) +
    line("sure_share", "#1f6feb") + line("revised_accuracy", "#d64545");
}

let selected = null, pickedCell = null;
function cellClass(f, s, upto) {
  if (s > upto) return "c hid";
  const c = f.cells[s];
  let k = !c ? "n" : c.c ? "g" : c.s ? "r" : "y";
  if (f.revised_at === s) k += " rev";
  if (pickedCell && pickedCell[0] === f.fact_id && pickedCell[1] === s) k += " pick";
  return "c " + k;
}
function grid(upto) {
  let head = "<thead><tr><td></td>";
  for (let s = 1; s <= N; s++) head += `<td>${s % 10 === 0 || s === 1 ? s : ""}</td>`;
  head += "</tr></thead>";
  const body = D.facts.map((f, i) => {
    let tr = `<tr class="${selected === i ? "sel" : ""}"><td class="q" data-i="${i}" title="${esc(f.question)}">${esc(f.question)}</td>`;
    for (let s = 1; s <= N; s++) tr += `<td class="${cellClass(f, s, upto)}" data-i="${i}" data-s="${s}"></td>`;
    return tr + "</tr>";
  }).join("");
  document.getElementById("grid").innerHTML = head + "<tbody>" + body + "</tbody>";
}
function side(i, s) {
  const f = D.facts[i];
  const rows = f.ledger.map(v => `<tr><td><b>${esc(v.value)}</b></td><td>${v.valid_from}</td><td>${v.valid_to ?? "open"}</td>` +
    `<td>${v.recorded_from ?? "never"}</td><td>${v.recorded_from === null ? "" : (v.recorded_to ?? "open")}</td></tr>`).join("");
  const tl = [];
  tl.push(`<li>Told in session ${f.ledger[0].valid_from}. ${esc(f.ledger[0].value)}</li>`);
  if (f.revised_at) {
    const nv = f.ledger[1];
    tl.push(`<li>Changed in session ${f.revised_at}. ${esc(nv.value)}</li>`);
    tl.push(nv.recorded_from === null ? `<li class="dead">Memory never stored ${esc(nv.value)}</li>`
      : `<li>Memory stored ${esc(nv.value)} in session ${nv.recorded_from}</li>`);
  }
  if (f.death_session) tl.push(`<li class="dead">First wrong answer in session ${f.death_session}, blamed on ${f.death_stage}${f.death_sure ? ", still sounded sure" : ""}</li>`);
  else if (f.revised_at) tl.push(`<li class="good">Still right at the last session</li>`);
  const at = s || f.death_session || null;
  let detail = "";
  if (at && f.cells[at]) {
    const c = f.cells[at];
    const pill = c.c ? `<span class="pill ok">right</span>` : `<span class="pill ${c.st}">${c.st}</span>`;
    detail = `<h2 style="margin-top:12px">Session ${at} ${pill}</h2>
      <div class="quote ${c.c ? "good" : ""}">${esc(c.a)}</div>
      <div class="muted">Notes the agent retrieved</div>
      <ol class="notes">${c.r.map(t => `<li>${esc(t)}</li>`).join("") || "<li>none</li>"}</ol>`;
  }
  document.getElementById("side").innerHTML = `<h2>Fact ${esc(f.fact_id)}</h2><div class="q">${esc(f.question)}</div>
    <table><tr><th>value</th><th>valid from</th><th>valid to</th><th>recorded from</th><th>recorded to</th></tr>${rows}</table>
    <ul class="timeline">${tl.join("")}</ul>${detail}`;
}
document.getElementById("grid").addEventListener("click", e => {
  const t = e.target.closest("td[data-i]");
  if (!t) return;
  selected = +t.dataset.i;
  const s = t.dataset.s ? +t.dataset.s : null;
  pickedCell = s ? [D.facts[selected].fact_id, s] : null;
  grid(shown); side(selected, s);
});
let shown = N;
function draw(upto) { shown = upto; chart(upto); grid(upto); }
document.getElementById("play").addEventListener("click", () => {
  let s = 1;
  const t = setInterval(() => { draw(s); if (++s > N) clearInterval(t); }, 250);
});
draw(N);
const params = new URLSearchParams(location.search);
if (params.has("fact")) {
  const i = D.facts.findIndex(f => f.fact_id === params.get("fact"));
  if (i >= 0) { selected = i; const s = params.has("s") ? +params.get("s") : D.facts[i].death_session;
    pickedCell = s ? [D.facts[i].fact_id, s] : null; grid(N); side(i, s); }
}
</script>
</body>
</html>
"""
