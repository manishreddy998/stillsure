from stillsure.facts import load_facts, load_filler
from stillsure.values import mentions


def test_splits_do_not_overlap():
    dev = {f.id for f in load_facts("dev")}
    held = {f.id for f in load_facts("heldout")}
    assert dev and held
    assert not dev & held
    assert len(dev | held) == len(load_facts())


def test_each_sentence_has_its_own_value_only():
    for f in load_facts():
        old, new = f.versions
        assert mentions(old.text, old.aliases), f.id
        assert mentions(new.text, new.aliases), f.id
        assert not mentions(old.text, new.aliases), f.id
        assert not mentions(new.text, old.aliases), f.id


def test_filler_is_loaded():
    filler = load_filler()
    assert len(filler) > 1000
    assert all(40 <= len(s) <= 200 for s in filler)
