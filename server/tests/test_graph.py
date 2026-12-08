import pytest

from aha import graph


@pytest.fixture(autouse=True)
def db(monkeypatch, tmp_path):
    monkeypatch.setenv("AHA_DB", str(tmp_path / "g.sqlite"))


def test_same_passage_is_saved_once_and_fragments_are_ignored():
    a = graph.save_anchor("https://a.org/p#one", "SIGReg", "A", prefix="with ")
    assert graph.save_anchor("https://a.org/p#two", "SIGReg", "A", prefix="with ") == a
    assert graph.save_anchor("https://a.org/p", "SIGReg", "A", prefix="other ") != a


def test_edges_are_unique_and_need_real_distinct_anchors():
    a = graph.save_anchor("https://a.org/p", "x")
    b = graph.save_anchor("https://b.org/q", "y", kind="quote")
    e = graph.save_edge(a, b, "elsewhere", "note")
    assert e is not None and graph.save_edge(a, b, "elsewhere") == e
    assert graph.save_edge(a, a, "manual") is None
    assert graph.save_edge(a, 999, "manual") is None


def test_graph_survives_reopening_the_file():
    a = graph.save_anchor("https://a.org/p", "x", "Title A")
    b = graph.save_anchor("https://a.org/p", "y")
    graph.save_edge(a, b, "page")
    g = graph.everything()
    assert len(g["pages"]) == 1 and g["pages"][0]["title"] == "Title A"
    assert [x["quote"] for x in g["pages"][0]["anchors"]] == ["x", "y"]
    assert g["edges"][0]["kind"] == "page"
    assert graph.for_page("https://a.org/p")["backlinks"] == []
