"""sources.py with the network replaced: the shape of each request and how each reply is read."""

from aha import sources


def test_semantic_scholar_prefers_the_most_readable_address(monkeypatch):
    seen = {}

    def fake(url, headers=None, body=None, timeout=6):
        seen.update(url=url, headers=headers)
        return {
            "data": [
                {"title": "A", "externalIds": {"ArXiv": "2511.08544", "DOI": "10.1/x"}, "openAccessPdf": {"url": "https://x.org/a.pdf"}},
                {"title": "B", "externalIds": {"DOI": "10.2/y"}, "openAccessPdf": None},
                {"title": "C", "externalIds": {}, "openAccessPdf": {"url": "https://x.org/c.pdf"}},
                {"title": "D", "externalIds": None, "url": "https://www.semanticscholar.org/paper/d"},
            ]
        }

    monkeypatch.setattr(sources, "_json", fake)
    monkeypatch.delenv("S2_API_KEY", raising=False)
    assert sources.semantic_scholar("sketched isotropic gaussian") == [
        ("https://arxiv.org/abs/2511.08544", "A"),
        ("https://doi.org/10.2/y", "B"),
        ("https://x.org/c.pdf", "C"),
        ("https://www.semanticscholar.org/paper/d", "D"),
    ]
    assert "query=sketched+isotropic+gaussian" in seen["url"] and seen["headers"] is None


def test_engines_without_a_key_or_a_reply_give_nothing(monkeypatch):
    for name in ("EXA_API_KEY", "BRAVE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sources, "_json", lambda *a, **k: None)
    assert sources.exa("q") == [] and sources.brave("q") == [] and sources.web("q") == []
    assert sources.semantic_scholar("q") == [] and sources.google("q") is None and not sources.google_enabled()


def test_exa_and_brave_replies(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "k")
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    calls = []

    def fake(url, headers=None, body=None, timeout=6):
        calls.append((url, headers, body))
        if "exa.ai" in url:
            return {"results": [{"url": "https://a.org/1", "title": "One"}, {"title": "no url"}]}
        return {"web": {"results": [{"url": "https://b.org/2", "title": "Two", "description": "d"}]}}

    monkeypatch.setattr(sources, "_json", fake)
    assert sources.exa("what is x") == [("https://a.org/1", "One")]
    assert calls[0][1] == {"x-api-key": "k"} and calls[0][2]["query"] == "what is x"
    assert sources.brave("what is x") == [("https://b.org/2", "Two")]
    assert calls[1][1] == {"X-Subscription-Token": "k"} and "q=what+is+x" in calls[1][0]


def test_googles_reply_is_passed_through_unchanged(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    reply = {
        "candidates": [
            {
                "content": {"parts": [{"text": "Spain won. "}, {"text": "2 to 1."}]},
                "groundingMetadata": {
                    "searchEntryPoint": {"renderedContent": "<style>.c{}</style><div class='c'>chip</div>"},
                    "groundingChunks": [{"web": {"uri": "https://vertexaisearch.cloud.google.com/r/1", "title": "uefa.com"}}, {"other": {}}],
                },
            }
        ]
    }
    seen = {}

    def fake(url, headers=None, body=None, timeout=6):
        seen.update(url=url, headers=headers, body=body)
        return reply

    monkeypatch.setattr(sources, "_json", fake)
    out = sources.google("Who won?")
    assert out == {
        "text": "Spain won. 2 to 1.",
        "chip": "<style>.c{}</style><div class='c'>chip</div>",
        "links": [{"uri": "https://vertexaisearch.cloud.google.com/r/1", "title": "uefa.com"}],
    }
    assert seen["body"]["tools"] == [{"google_search": {}}] and seen["headers"] == {"x-goog-api-key": "k"} and ":generateContent" in seen["url"]
    monkeypatch.setattr(sources, "_json", lambda *a, **k: {"candidates": []})
    assert sources.google("x") is None
