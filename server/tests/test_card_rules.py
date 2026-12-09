"""What a card may be, kept by the code instead of by comments (R2, R7).

A quote card always carries a quote; a card in AHA's own words never does; a quote said to come from the
reader's page is on that page at the moment it is shown, also when the card comes out of the local store.
"""

import pytest
from aha import cache
from aha import find as finder
from aha.find import Card, Highlight, RuleBroken
from aha.text import Page, checked_quote

PAGE = Page.build("https://example.org/a", "A page", [{"heading": "One", "id": "one", "text": "Isotropy means the same in every direction."}])
HIGHLIGHT = Highlight("Isotropy")


def test_checked_quote_gives_the_quote_only_when_it_is_in_the_source():
    assert checked_quote("the same in every  direction", PAGE.text) == "the same in every  direction"
    assert checked_quote("the same in each direction", PAGE.text) is None
    assert checked_quote("  ", PAGE.text) is None


def test_a_card_cannot_be_made_for_a_group_that_does_not_exist():
    with pytest.raises(ValueError, match="group"):
        Card("sidebar", "a quote", "why")


@pytest.mark.parametrize("group", ["page", "elsewhere"])
def test_a_quote_card_cannot_be_made_without_a_quote(group):
    with pytest.raises(ValueError, match="quote"):
        Card(group, "", "why")


@pytest.mark.parametrize("group", ["own", "answer", "google"])
def test_a_card_in_aha_s_own_words_cannot_carry_a_quote(group):
    with pytest.raises(ValueError, match="quote"):
        Card(group, "words dressed up as a quote", "why")


def test_find_refuses_to_show_a_page_quote_that_is_not_on_the_page(monkeypatch):
    monkeypatch.setattr(finder, "_find", lambda page, h: iter([Card("page", "words the page never says", "why")]))
    with pytest.raises(RuleBroken, match="not on the page"):
        list(finder.find(PAGE, HIGHLIGHT))


def test_find_refuses_to_show_a_card_the_check_rejected(monkeypatch):
    monkeypatch.setattr(finder, "_find", lambda page, h: iter([Card("page", "the same in every direction", "why", fit="no")]))
    with pytest.raises(RuleBroken, match="rejected"):
        list(finder.find(PAGE, HIGHLIGHT))


EDITED = Page.build(PAGE.url, PAGE.title, [{"heading": "One", "id": "one", "text": "Isotropy means uniform in all directions."}])


@pytest.fixture
def store(tmp_path):
    assert cache.open(tmp_path / "c.sqlite")
    yield
    cache.close()


def test_a_stored_page_quote_is_left_out_once_the_page_no_longer_says_it(monkeypatch, store):
    made = [Card("page", "the same in every direction", "from the page"), Card("elsewhere", "Isotropic: uniform.", "from outside", url="https://example.org/b")]
    monkeypatch.setattr(finder, "_find", lambda page, h: iter(made))
    assert [c.pointer for c in finder.find(PAGE, HIGHLIGHT)] == ["from the page", "from outside"]

    monkeypatch.setattr(finder, "_find", lambda page, h: pytest.fail("the store still holds a quote, so nothing should be paid for"))
    assert [c.pointer for c in finder.find(EDITED, HIGHLIGHT)] == ["from outside"]


def test_a_highlight_is_found_afresh_when_no_stored_quote_is_still_true(monkeypatch, store):
    monkeypatch.setattr(finder, "_find", lambda page, h: iter([Card("answer", "", "a quick answer"), Card("page", "the same in every direction", "then")]))
    assert [c.pointer for c in finder.find(PAGE, HIGHLIGHT)] == ["a quick answer", "then"]

    monkeypatch.setattr(finder, "_find", lambda page, h: iter([Card("page", "uniform in all directions", "now")]))
    assert [c.pointer for c in finder.find(EDITED, HIGHLIGHT)] == ["now"]  # not the stored answer alone, with no quote to check it

    monkeypatch.setattr(finder, "_find", lambda page, h: pytest.fail("the store should have answered"))
    assert [c.pointer for c in finder.find(EDITED, HIGHLIGHT)] == ["now"]
