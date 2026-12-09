"""Property tests for the one rule of AHA (R2): a quote is shown only if it is word for word in its source.

test_text.py checks hand-picked examples. These check the same rule on hundreds of made-up texts each: words in
both cases, with accents and digits, printed with any of the spaces, quote marks and dashes a page may use.
They cover what their names say and no more; a way of loosening the check that no test here names can still pass.
The cases are seeded from each test's own code, so the same ones run every time, here and in CI.
"""

import unicodedata

import pytest
from aha.text import Page, contains_quote, normalise
from hypothesis import assume, given, settings
from hypothesis import strategies as st

SAME_CASES_EVERY_RUN = settings(derandomize=True, database=None, deadline=None, max_examples=300)

# The marks `normalise` treats as one: each plain mark and the ways a page may print it.
RENDERINGS = {
    "'": "'\u2018\u2019\u201a\u201b",
    '"': '"\u201c\u201d\u201e',
    "-": "-\u2010\u2011\u2012\u2013\u2014\u2212",
    " ": [" ", "  ", "\n", "\t", "\n\n", "\u00a0", " \n\t "],
}
SOURCE_LETTERS = "abcdefghijklmABCDEFGHIJKLM\u00e9\u00e8\u00fc\u00f1\u00c9012345"
OTHER_LETTERS = "nopqrstuvwxyzNOPQRSTUVWXYZ\u00f6\u00e56789"
BLANKS = ["", " ", "\n\t ", "\u00a0", "\u00ad"]  # the last two: a no-break space and a soft hyphen


def _word(letters: str) -> st.SearchStrategy[str]:
    """A plain word, sometimes with an apostrophe or a hyphen inside, sometimes in double quotes."""
    core = st.text(letters, min_size=1, max_size=8)
    joined = st.builds(lambda a, mark, b: a + mark + b, core, st.sampled_from(["'", "-"]), core)
    quoted = core.map(lambda w: f'"{w}"')
    return st.one_of(core, core, joined, quoted)


words = st.lists(_word(SOURCE_LETTERS), min_size=1, max_size=12)


def _printed(data: st.DataObject, plain: str) -> str:
    """The same words as `plain`, with each space, quote mark and dash printed one of the ways a page might."""
    return "".join(data.draw(st.sampled_from(RENDERINGS[ch])) if ch in RENDERINGS else ch for ch in plain)


def _run_of(data: st.DataObject, source: list[str]) -> list[str]:
    """Some words of the source that stand next to each other."""
    start = data.draw(st.integers(0, len(source) - 1))
    end = data.draw(st.integers(start + 1, len(source)))
    return source[start:end]


@SAME_CASES_EVERY_RUN
@given(words)
def test_normalise_leaves_plain_words_alone(source):
    plain = " ".join(source)
    assert normalise(plain) == plain


@SAME_CASES_EVERY_RUN
@given(st.data(), words)
def test_two_printings_of_the_same_words_normalise_the_same(data, source):
    plain = " ".join(source)
    assert normalise(_printed(data, plain)) == plain


@SAME_CASES_EVERY_RUN
@given(st.data(), words)
def test_a_run_of_words_from_the_source_is_found_however_either_is_printed(data, source):
    quote = " ".join(_run_of(data, source))
    assert contains_quote(_printed(data, quote), _printed(data, " ".join(source)))


@SAME_CASES_EVERY_RUN
@given(st.data(), words, _word(OTHER_LETTERS))
def test_a_quote_with_a_word_the_source_lacks_is_never_found(data, source, stranger):
    run = _run_of(data, source)
    place = data.draw(st.integers(0, len(run)))
    quote = " ".join(run[:place] + [stranger] + run[place:])
    assert not contains_quote(_printed(data, quote), _printed(data, " ".join(source)))


@SAME_CASES_EVERY_RUN
@given(st.data(), st.lists(st.text(SOURCE_LETTERS, min_size=1, max_size=8), min_size=2, max_size=12))
def test_two_words_run_together_are_not_the_source_s_words(data, source):
    plain = " ".join(source)
    at = data.draw(st.integers(0, len(source) - 2))
    glued = source[at] + source[at + 1]
    assume(glued not in plain)
    assert not contains_quote(glued, _printed(data, plain))


def _without_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if not unicodedata.combining(ch))


@SAME_CASES_EVERY_RUN
@given(st.data(), words, st.sampled_from([str.swapcase, str.lower, str.upper, _without_accents]))
def test_the_same_letters_in_another_case_or_without_their_accents_are_not_the_source_s_words(data, source, altered):
    plain = " ".join(source)
    quote = altered(" ".join(_run_of(data, source)))
    assume(quote not in plain)
    assert not contains_quote(_printed(data, quote), _printed(data, plain))


@SAME_CASES_EVERY_RUN
@given(st.text(), st.sampled_from(BLANKS))
def test_an_empty_quote_is_never_found(source, blank):
    assert not contains_quote(blank, source)


@SAME_CASES_EVERY_RUN
@given(st.data(), st.text(min_size=1), st.text(), st.text())
def test_a_quote_found_in_a_passage_is_still_found_with_text_around_it(data, passage, before, after):
    start = data.draw(st.integers(0, len(passage) - 1))
    quote = passage[start : data.draw(st.integers(start + 1, len(passage)))]
    assume(contains_quote(quote, passage))
    assert contains_quote(quote, f"{before}\n\n{passage}\n\n{after}")


raw_sections = st.lists(
    st.fixed_dictionaries({"heading": st.text(max_size=20), "id": st.text(SOURCE_LETTERS, max_size=6), "text": st.text(max_size=80)}),
    max_size=8,
)


@SAME_CASES_EVERY_RUN
@given(raw_sections)
def test_every_section_sits_where_the_page_says_it_does(sections):
    page = Page.build("u", "T", sections)
    assert [s.text for s in page.sections] == [body for raw in sections if (body := raw["text"].strip())]
    for s in page.sections:
        assert page.text[s.start : s.end] == s.text
        assert page.section_at(s.start) is s
        assert page.section_at(s.end - 1) is s
    for earlier, later in zip(page.sections, page.sections[1:], strict=False):
        assert earlier.end < later.start


# Two gaps these properties turned up. Both are left as they are until Morgan decides: the check is AHA's one
# rule, and changing what counts as a match is not an agent's call. Each test passes once its gap is closed
# (the marks are not strict, so closing a gap does not then need an edit to this file, which the hooks lock).


@pytest.mark.xfail(reason="known gap: a piece of a word counts as a quote ('he cat' is found in 'the cat sat')")
def test_a_piece_of_a_word_is_not_a_quote():
    assert not contains_quote("he cat", "the cat sat")
    assert not contains_quote("art", "the party")


@pytest.mark.xfail(reason="known gap: a soft hyphen between a letter and its accent hides the word, so a real quote is dropped")
def test_a_soft_hyphen_inside_an_accented_letter_does_not_hide_the_word():
    source = "caf" + "e\u00ad\u0301"  # e, soft hyphen, combining acute accent
    assert normalise(normalise(source)) == normalise(source)
    assert contains_quote("caf\u00e9", source)
