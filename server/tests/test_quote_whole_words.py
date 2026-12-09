"""Word for word means whole words (R2): a quote may not begin or end part-way through one of the source's words.

Before this, "he cat" was found in "the cat sat", because the check only asked whether the letters were there
in a row. Finding where a highlight sits (`Page.section_containing`) keeps the looser question on purpose:
a reader may select half a word, and that is their choice, not a quote AHA is vouching for.
"""

import re

import pytest
from aha.text import Page, checked_quote, contains_quote
from hypothesis import given, settings
from hypothesis import strategies as st

SAME_CASES_EVERY_RUN = settings(derandomize=True, database=None, deadline=None, max_examples=500)


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        ("he cat", "the cat sat"),  # begins inside a word
        ("the ca", "the cat sat"),  # ends inside a word
        ("art", "the party"),  # both
        ("1", "12 apples"),  # digits make words too
        ("caf", "a café nearby"),  # an accented letter is part of its word
        ("seq", "a seq\u0301 here"),  # so is an accent that stays a separate mark (no single letter for q with acute)
        ("igma", "the \u03c3igma rule"),  # other alphabets with spaces between words
    ],
)
def test_a_piece_of_a_word_is_not_a_quote(quote, source):
    assert not contains_quote(quote, source)
    assert checked_quote(quote, source) is None


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        ("the cat", "the cat sat"),
        ("cat sat", "the cat sat"),
        ("the cat sat", "the cat sat"),
        ("art", "the party has art in it"),  # a later, whole occurrence counts
        ("it", "it's fine"),  # a word may stop at an apostrophe
        ("state", "state-of-the-art methods"),  # or at a hyphen
        ("isotropic Gaussian", "an (isotropic Gaussian), say."),  # or at brackets and commas
        ("the dimension", "with $K$ the dimension."),
        ("$K$", "with $K$ the dimension."),  # a formula is not a word; its token stands whole
        ("12", "12 apples"),
        ("the result", "the result\u00b9 holds"),  # a footnote number glued to a word is not part of the word
        ("shown previously", "as shown previously12,13 in mice"),
        ("x", "x\u00b2 + 1"),
        ("一个测试", "这是一个测试。"),  # Chinese has no spaces between words
        ("テスト", "これはテストです"),  # nor has Japanese
    ],
)
def test_whole_words_are_a_quote(quote, source):
    assert contains_quote(quote, source)


def _words(s: str) -> list[str]:
    """Runs of letters, runs of digits, and each space, in order."""
    return re.findall(r"\d+|[^\W\d_]+|\s", s)


def _is_a_run_of_whole_words(quote: str, source: str) -> bool:
    """The same question asked a second way, for plain letters, digits and spaces only: split both into words
    and look for the quote's words standing next to each other, spaced the same, among the source's."""
    wanted, have = _words(quote.strip()), _words(source)
    return bool(wanted) and any(have[i : i + len(wanted)] == wanted for i in range(len(have) - len(wanted) + 1))


@SAME_CASES_EVERY_RUN
@given(st.data(), st.lists(st.text("abABé12", min_size=1, max_size=4), min_size=1, max_size=8))
def test_the_check_agrees_with_splitting_into_words(data, words):
    source = " ".join(words)
    start = data.draw(st.integers(0, len(source) - 1))
    quote = source[start : data.draw(st.integers(start + 1, len(source)))]
    assert contains_quote(quote, source) == _is_a_run_of_whole_words(quote, source)


def test_a_highlight_of_half_a_word_still_finds_its_section():
    page = Page.build("u", "T", [{"heading": "One", "id": "one", "text": "Nothing here."}, {"heading": "Two", "id": "two", "text": "Isotropic noise."}])
    found = page.section_containing("sotrop")
    assert found is not None and found.heading == "Two"
