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


def _pdf(pages: list[str], title: str = "") -> bytes:
    import io

    from reportlab.pdfgen import canvas

    out = io.BytesIO()
    c = canvas.Canvas(out)
    c.setTitle(title)
    for text in pages:
        y = 760
        for line in text.split("\n"):
            c.drawString(72, y, line)
            y -= 16
        c.showPage()
    c.save()
    return out.getvalue()


def test_read_pdf_gives_one_section_per_page():
    title, sections = web.read_pdf(_pdf(["SIGReg is a penalty.\nIt matches embeddings.", "", "An isotropic Gaussian."], "A paper"))
    assert title == "A paper"
    assert sections == [
        {"heading": "Page 1", "id": "page=1", "text": "SIGReg is a penalty. It matches embeddings."},
        {"heading": "Page 3", "id": "page=3", "text": "An isotropic Gaussian."},
    ]
    assert web.read_pdf(b"not a pdf") == ("", [])


def test_arxiv_pdf_and_abs_urls_point_at_html_versions():
    want = ["https://arxiv.org/html/2511.08544v2", "https://ar5iv.labs.arxiv.org/html/2511.08544v2"]
    assert web.arxiv_html("https://arxiv.org/pdf/2511.08544v2") == want
    assert web.arxiv_html("https://arxiv.org/pdf/2511.08544v2.pdf#page=3") == want
    assert web.arxiv_html("http://www.arxiv.org/abs/2511.08544v2") == want
    assert web.arxiv_html("https://arxiv.org/pdf/hep-th/9901001") == [
        "https://arxiv.org/html/hep-th/9901001",
        "https://ar5iv.labs.arxiv.org/html/hep-th/9901001",
    ]
    assert web.arxiv_html("https://arxiv.org/html/2511.08544v2") == []
    assert web.arxiv_html("https://example.org/pdf/1.pdf") == []


def test_fetch_readable_prefers_the_html_version(monkeypatch):
    long_text = "word " * 600
    pages = {"https://ar5iv.labs.arxiv.org/html/1234.5678": ("T", [{"heading": "", "id": "", "text": long_text}])}
    monkeypatch.setattr(web, "fetch", lambda url: pages.get(url, ("", [])))
    assert web.fetch_readable("https://arxiv.org/pdf/1234.5678")[0] == "https://ar5iv.labs.arxiv.org/html/1234.5678"
    assert web.fetch_readable("https://example.org/a") == ("https://example.org/a", "", [])


MATHS = r"""<html><head><title>1Figure caption. Top-left: junk</title><meta name="citation_title" content="LeJEPA: a paper"></head><body>
<p>We denote the mapping as <math alttext="f_{\bm{\theta}}:\mathbb{R}^{D}\rightarrow\mathbb{R}^{K}" display="inline"><semantics><mrow><mi>𝑓</mi><mi>𝜽</mi><mo>:</mo></mrow>
<annotation encoding="application/x-tex">f_{\bm{\theta}}:\mathbb{R}^{D}\rightarrow\mathbb{R}^{K}</annotation></semantics></math> with <math alttext="K"><mi>𝐾</mi></math> the dimension.</p>
<p>KaTeX style: <span class="katex"><math><semantics><mi>x</mi><annotation encoding="application/x-tex">x^2</annotation></semantics></math></span> here.</p>
<p>Wikipedia style: <span data-mw='{"name":"math","body":{"extsrc":"\\varphi_X(t)"}}'><math><mi>φ</mi></math></span> there.</p>
</body></html>"""


def test_formulas_in_fetched_pages_are_read_as_tex_not_glyphs():
    title, sections = web.read_html(MATHS)
    assert title == "LeJEPA: a paper"
    text = sections[0]["text"]
    assert r"We denote the mapping as $f_{\bm{\theta}}:\mathbb{R}^{D}\rightarrow\mathbb{R}^{K}$ with $K$ the dimension." in text
    assert "KaTeX style: $x^2$ here." in text
    assert r"Wikipedia style: $\varphi_X(t)$ there." in text
    assert "𝑓" not in text and "𝐾" not in text
