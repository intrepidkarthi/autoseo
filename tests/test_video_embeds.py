"""A re-render must not drop a hand-added YouTube embed.

The renderer builds pages from markdown and escapes raw HTML, so the facade, its CSS, its click
handler and the VideoObject JSON-LD exist only in the committed page. `render` lifts them from the
live page and puts them back; these tests pin that it does so exactly once per part.
"""
from __future__ import annotations

import pytest

from autoseo.publish import blog, video

from .conftest import ARTICLES_SITEMAP, BAD_SLUG_MARKDOWN, FILED_SLUG, SITEMAP_INDEX

VID = "Gx_m7ywyFQQ"

CSS = """<style id="yt-facade-css">
.yt-fig{margin:32px auto;max-width:340px}
.yt>button,.yt>iframe{position:absolute;inset:0}
</style>"""

LD = (f'<script type="application/ld+json" data-video="{VID}">{{"@context": "https://schema.org", '
      f'"@type": "VideoObject", "name": "A message to 2027 me."}}</script>')

FACADE = f"""<figure class="yt-fig">
  <div class="yt" data-id="{VID}" data-title="A message to 2027 me." style="aspect-ratio:9/16">
    <button type="button" aria-label="Play video"><span class="yt-btn"><svg viewBox="0 0 24 24"><path d="M6 4l15 8-15 8z"/></svg></span></button>
  </div>
  <figcaption>Sealed until a date you pick. <a href="https://www.youtube.com/watch?v={VID}">Watch on YouTube</a>.</figcaption>
</figure>"""

JS = """<script id="yt-facade-js">
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('.yt>button');if(!b)return;});
</script>"""


def page(body: str, head: str = "") -> str:
    return (f'<html><head><title>t</title>\n<script type="application/ld+json">{{"@type": "BlogPosting"}}'
            f"</script>\n{head}</head>\n<body>\n<main>\n{body}\n</main>\n<footer>f</footer>\n</body></html>")


ANCHOR = "<p>A sealed entry is hidden until the date, not <em>encrypted</em>.</p>"
LIVE = page(f"<h1>T</h1>\n<p>Intro.</p>\n{ANCHOR}\n{FACADE}\n<h2>Next</h2>\n<p>More.</p>\n"
            f"<h2>FAQ</h2>\n<p>Q</p>", head=f"{CSS}\n{LD}\n").replace("</body>", f"{JS}\n</body>")


def counts(doc: str) -> tuple[int, int, int, int]:
    return (doc.count('id="yt-facade-css"'), doc.count(f'data-video="{VID}"'),
            doc.count('<figure class="yt-fig">'), doc.count('id="yt-facade-js"'))


def test_every_part_is_carried_once_into_its_place():
    fresh = page(f"<h1>T</h1>\n<p>Intro, edited.</p>\n{ANCHOR}\n<h2>Next</h2>\n<p>More.</p>\n"
                 f"<h2>FAQ</h2>\n<p>Q</p>\n<h2>FAQ extra</h2>")
    out = video.carry(LIVE, fresh)
    assert counts(out) == (1, 1, 1, 1)
    head, body = out.split("</head>")
    assert 'id="yt-facade-css"' in head and f'data-video="{VID}"' in head
    assert out.index(ANCHOR) < out.index("<figure") < out.index("<h2>Next</h2>")
    assert out.index("</footer>") < out.index('id="yt-facade-js"') < out.index("</body>")


def test_facade_falls_back_to_before_the_faq_when_its_paragraph_is_gone():
    fresh = page("<h1>T</h1>\n<p>Rewritten.</p>\n<h2>Next</h2>\n<p>More.</p>\n<h2>FAQ</h2>\n<p>Q</p>")
    out = video.carry(LIVE, fresh)
    assert counts(out) == (1, 1, 1, 1)
    assert out.index("<p>More.</p>") < out.index("<figure") < out.index("<h2>FAQ</h2>")


def test_facade_falls_back_to_end_of_article_without_a_faq():
    out = video.carry(LIVE, page("<h1>T</h1>\n<p>Rewritten.</p>"))
    assert out.index("<p>Rewritten.</p>") < out.index("<figure") < out.index("</main>")


def test_carrying_twice_changes_nothing():
    fresh = page(f"<h1>T</h1>\n{ANCHOR}\n<h2>FAQ</h2>")
    once = video.carry(LIVE, fresh)
    assert video.carry(LIVE, once) == once
    assert video.carry(LIVE, LIVE) == LIVE


def test_page_without_an_embed_is_untouched():
    plain_live = page(f"<h1>T</h1>\n{ANCHOR}")
    fresh = page(f"<h1>T</h1>\n{ANCHOR}\n<p>New.</p>")
    assert video.carry(plain_live, fresh) == fresh
    assert video.carry(None, fresh) == fresh


@pytest.fixture
def site(site_stub, monkeypatch):
    monkeypatch.setattr(blog, "fetch_articles", dict)
    site_stub["website/public/sitemap-articles.xml"] = ARTICLES_SITEMAP
    site_stub["website/public/sitemap.xml"] = SITEMAP_INDEX
    return site_stub


def test_render_keeps_the_embed_of_the_live_page(site):
    anchor = "<p>Your phone has a Neural Engine inside its chip.</p>"
    live = page(f"<h1>Use AI</h1>\n{anchor}\n{FACADE}", head=f"{CSS}\n{LD}\n") \
        .replace("</body>", f"{JS}\n</body>")
    site[f"website/public/blog/{FILED_SLUG}.html"] = live
    out = blog.render({FILED_SLUG: BAD_SLUG_MARKDOWN})[f"website/public/blog/{FILED_SLUG}.html"]
    assert counts(out) == (1, 1, 1, 1)
    assert out.index(anchor) < out.index('<figure class="yt-fig">')
    # A second edit renders from a live page that already has the re-inserted embed.
    site[f"website/public/blog/{FILED_SLUG}.html"] = out
    again = blog.render({FILED_SLUG: BAD_SLUG_MARKDOWN})[f"website/public/blog/{FILED_SLUG}.html"]
    assert counts(again) == (1, 1, 1, 1)


def test_render_of_a_page_without_an_embed_adds_nothing(site):
    out = blog.render({FILED_SLUG: BAD_SLUG_MARKDOWN})[f"website/public/blog/{FILED_SLUG}.html"]
    assert counts(out) == (0, 0, 0, 0)
    assert "yt-" not in out
