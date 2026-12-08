from aha.text import Page, contains_quote, normalise, sentence_around


def test_normalise_folds_quotes_dashes_spaces():
    assert normalise("a—b  “c”\n d") == 'a-b "c" d'


def test_contains_quote_is_word_for_word():
    src = "SIGReg pushes embeddings toward an isotropic Gaussian. It is cheap."
    assert contains_quote("pushes  embeddings toward an isotropic Gaussian", src)
    assert not contains_quote("pushes embeddings toward a Gaussian", src)
    assert not contains_quote("", src)


def test_page_sections_and_offsets():
    page = Page.build(
        "u",
        "T",
        [
            {"heading": "", "id": "", "text": "Opening words."},
            {"heading": "Method", "id": "m", "text": "We define SIGReg here."},
            {"heading": "Empty", "id": "e", "text": "  "},
        ],
    )
    assert [s.heading for s in page.sections] == ["", "Method"]
    for s in page.sections:
        assert page.text[s.start : s.end] == s.text
    assert page.section_at(page.text.index("define")).heading == "Method"
    assert page.section_at(page.text.index("Method")).heading == "Method"
    assert page.section_at(0).heading == ""
    assert page.section_containing("We define SIGReg").id == "m"


def test_sentence_around():
    text = "First one. We regularise with SIGReg today. Last one."
    assert sentence_around(text, "SIGReg") == "We regularise with SIGReg today."
    assert sentence_around(text, "absent") == ""
