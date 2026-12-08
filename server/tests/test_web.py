from aha import web

HTML = """<html><head><title> A  page </title><style>p{}</style></head><body>
<nav><p>Menu junk</p></nav>
<p>Lead <b>text</b> here.</p>
<h2 id="hist">History <span>of it</span></h2>
<p>Old things.</p><ul><li>One</li><li>Two</li></ul>
<script>var x = "hidden";</script>
<h3>Empty section</h3>
<footer><p>Footer junk</p></footer></body></html>"""


def test_read_html_sections_and_skips():
    title, sections = web.read_html(HTML)
    assert title == "A page"
    assert sections == [
        {"heading": "", "id": "", "text": "Lead text here."},
        {"heading": "History of it", "id": "hist", "text": "Old things.\n\nOne\n\nTwo"},
    ]


def test_only_public_http_urls_are_fetched():
    assert not web.is_public_url("file:///etc/passwd")
    assert not web.is_public_url("http://127.0.0.1:8765/api/health")
    assert not web.is_public_url("http://localhost/")
    assert web.fetch("http://127.0.0.1:1/") == ("", [])


def test_site_and_fragment():
    assert web.site("https://www.example.org/a/b") == "example.org"
    assert web.with_fragment("https://e.org/a#old", "new id") == "https://e.org/a#new%20id"
    assert web.with_fragment("https://e.org/a#old", "") == "https://e.org/a"
