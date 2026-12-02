import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bench_run", ROOT / "bench" / "run.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_dev_benchmark_stays_above_its_floor():
    cfg = dict(bench.SETS["dev"], seeds=[1])
    for policy in ("append", "scd"):
        r = bench.score_policy(cfg, policy)
        c = r["counts"]
        assert c["false_alarm"] == 0
        assert r["stage_accuracy_overall"] > 0.95
        assert r["deaths"]["exact"] == r["deaths"]["revised_facts"]


def test_heldout_set_is_not_run_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "RESULTS", tmp_path)
    (tmp_path / "heldout.json").write_text("{}")
    assert bench.main(["heldout"]) == 1
