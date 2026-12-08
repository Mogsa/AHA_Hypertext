from aha.wiki import page_url, split_sections


def test_split_sections_keeps_lead_and_drops_reference_lists():
    extract = "Lead text.\n\n== History ==\nOld things.\n\n=== Early ===\nOlder.\n\n== References ==\nA list.\n"
    sections = split_sections(extract)
    assert [(s["heading"], s["text"]) for s in sections] == [("", "Lead text."), ("History", "Old things."), ("Early", "Older.")]


def test_page_url():
    assert page_url("Normal distribution", "Standard_normal") == "https://en.wikipedia.org/wiki/Normal_distribution#Standard_normal"
    assert page_url("Normal distribution") == "https://en.wikipedia.org/wiki/Normal_distribution"
