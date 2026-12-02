from stillsure.ledger import FactLedger, build_versions, record_times


def test_versions_close_when_next_starts():
    vs = build_versions([{"value": "25:50", "valid_from": 22}, {"value": "27:12", "valid_from": 4}])
    assert [v.value for v in vs] == ["27:12", "25:50"]
    assert vs[0].valid_to == 22 and vs[1].valid_to is None
    ledger = FactLedger("5k", vs)
    assert ledger.current(10).value == "27:12"
    assert ledger.current(22).value == "25:50"
    assert ledger.current(3) is None


def test_record_times_and_lag():
    start, end = record_times({4: True, 5: True, 6: False, 7: False})
    assert (start, end) == (4, 6)
    assert record_times({1: False, 2: False}) == (None, None)
    vs = build_versions([{"value": "a", "valid_from": 4}, {"value": "b", "valid_from": 22}])
    vs[0].recorded_from, vs[0].recorded_to = 4, None
    vs[1].recorded_from = None
    ledger = FactLedger("x", vs)
    assert vs[0].record_lag == 0
    assert vs[1].record_lag is None
    assert [v.value for v in ledger.stale_recorded(30)] == ["a"]
    assert ledger.stale_recorded(10) == []
