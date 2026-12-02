import json

from stillsure.cli import main


def test_demo_writes_reports(tmp_path, capsys):
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out), "--sessions", "20"]) == 0
    text = capsys.readouterr().out
    assert "answers checked" in text and "Stage of every wrong answer" in text
    for name in ("trace.jsonl", "spec.json", "truth.jsonl", "report.json", "report.html"):
        assert (out / name).exists()
    report = json.loads((out / "report.json").read_text())
    assert report["sessions"] == 20
    assert "const D = " in (out / "report.html").read_text()


def test_demo_is_repeatable(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    main(["demo", "--out", str(a), "--sessions", "20"])
    main(["demo", "--out", str(b), "--sessions", "20"])
    assert (a / "trace.jsonl").read_text() == (b / "trace.jsonl").read_text()
    assert (a / "report.json").read_text() == (b / "report.json").read_text()


def test_diagnose_reads_a_trace(tmp_path, capsys):
    out = tmp_path / "r"
    main(["replay", "--out", str(out), "--sessions", "20", "--controls"])
    capsys.readouterr()
    assert main(["diagnose", str(out / "trace.jsonl"), "--spec", str(out / "spec.json"), "--out", str(tmp_path / "d")]) == 0
    assert "0 revised" in capsys.readouterr().out
