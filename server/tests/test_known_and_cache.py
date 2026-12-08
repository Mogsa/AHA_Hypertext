"""Model knowledge first (known.py) and the local store (cache.py): no network, no cost."""

import pytest
from aha import cache, known, llm, sources

# ---- naming sources from what the model knows ------------------------------


def test_parse_reads_the_four_forms_and_ignores_anything_else():
    reply = (
        "Here you go:\n"
        "arxiv: 2105.04906\n"
        "1. wikipedia: Covariance matrix\n"
        "- paper: VICReg: Variance-Invariance-Covariance Regularization\n"
        "url: https://cs231n.github.io/neural-networks-2/\n"
        "book: something else\n"
    )
    assert known.parse(reply) == [
        ("arxiv", "2105.04906"),
        ("wikipedia", "Covariance matrix"),
        ("paper", "VICReg: Variance-Invariance-Covariance Regularization"),
        ("url", "https://cs231n.github.io/neural-networks-2/"),
    ]


def test_parse_keeps_at_most_the_limit():
    reply = "\n".join(f"wikipedia: Page {i}" for i in range(10))
    assert len(known.parse(reply)) == known.MAX_NAMED


def test_resolve_turns_names_into_real_addresses(monkeypatch):
    assert known.resolve("arxiv", "arXiv:2105.04906v3") == ("https://arxiv.org/abs/2105.04906v3", "")
    assert known.resolve("arxiv", "the VICReg paper") is None
    assert known.resolve("wikipedia", "Covariance matrix") == (
        "https://en.wikipedia.org/wiki/Covariance_matrix",
        "Wikipedia: Covariance matrix",
    )
    assert known.resolve("url", "https://example.org/notes") == ("https://example.org/notes", "")
    assert known.resolve("url", "http://example.org/plain") is None
    assert known.resolve("url", "https://127.0.0.1/secret") is None  # never a local address
    assert known.resolve("book", "anything") is None


def test_a_paper_title_is_matched_in_semantic_scholar(monkeypatch):
    seen = []

    def fake_json(url, headers=None, body=None, timeout=6):
        seen.append(url)
        return {"data": [{"title": "VICReg", "externalIds": {"ArXiv": "2105.04906"}}]}

    monkeypatch.setattr(sources, "_json", fake_json)
    assert known.resolve("paper", "VICReg") == ("https://arxiv.org/abs/2105.04906", "VICReg")
    assert "search/match" in seen[0]
    monkeypatch.setattr(sources, "_json", lambda *a, **k: None)
    assert known.resolve("paper", "A paper nobody wrote") is None


def test_named_sources_resolves_drops_and_never_repeats(monkeypatch):
    monkeypatch.setattr(sources, "_json", lambda *a, **k: None)  # the paper title finds nothing
    monkeypatch.setattr(
        llm,
        "say",
        lambda system, prompt, max_tokens=400: "arxiv: 2105.04906\npaper: Made Up Title\nwikipedia: Covariance matrix\narxiv: 2105.04906",
    )
    assert known.named_sources("What is SIGReg?") == [
        ("https://arxiv.org/abs/2105.04906", ""),
        ("https://en.wikipedia.org/wiki/Covariance_matrix", "Wikipedia: Covariance matrix"),
    ]


def test_knowing_nothing_or_failing_gives_nothing(monkeypatch):
    monkeypatch.setattr(llm, "say", lambda system, prompt, max_tokens=400: "NONE")
    assert known.named_sources("x") == []

    def boom(*a, **k):
        raise RuntimeError("no key")

    monkeypatch.setattr(llm, "say", boom)
    assert known.named_sources("x") == []


# ---- the local store --------------------------------------------------------


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("AHA_CACHE", raising=False)
    assert cache.open(tmp_path / "c.sqlite")
    yield
    cache.close()


def test_the_store_is_off_until_opened():
    cache.close()
    cache.put("pages", "k", 1, days=1)
    assert cache.get("pages", "k") is None and not cache.is_open()


def test_aha_cache_off_keeps_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("AHA_CACHE", "off")
    assert not cache.open(tmp_path / "c.sqlite") and not cache.is_open()


def test_a_value_comes_back_until_it_expires(store):
    cache.put("cards", "k", [{"quote": "q"}], days=1)
    assert cache.get("cards", "k") == [{"quote": "q"}]
    cache.put("cards", "old", [1], days=-1)
    assert cache.get("cards", "old") is None


def test_a_fetched_page_is_kept_but_a_failed_fetch_is_tried_again(store):
    calls = []

    def fetch(url):
        calls.append(url)
        return (url, "Title", [{"heading": "", "id": "", "text": "words"}]) if "good" in url else (url, "", [])

    assert cache.fetched_page("https://good.example/a", fetch)[1] == "Title"
    assert cache.fetched_page("https://good.example/a", fetch)[2][0]["text"] == "words"
    cache.fetched_page("https://bad.example/a", fetch)
    cache.fetched_page("https://bad.example/a", fetch)
    assert calls == ["https://good.example/a", "https://bad.example/a", "https://bad.example/a"]


def test_the_same_highlight_has_the_same_key_and_a_different_one_does_not():
    a = cache.card_key("https://x.org/p#sec", "SIGReg", "We use ", ".", "", "paper")
    assert a == cache.card_key("https://x.org/p", "SIGReg", "We use ", ".", "", "paper")
    assert a != cache.card_key("https://x.org/p", "SIGReg", "We use ", ".", "why?", "paper")
