"""`render` is the single door every article change goes through. This is what it must guarantee.

Committing markdown alone publishes nothing — Vercel serves `public/` with `buildCommand: null`,
which is how PR #68 merged and produced a 404. So the markdown, the rendered page, the sitemap
entry and the index link are all or none.
"""
from __future__ import annotations

import datetime as dt

import pytest

from autoseo.publish import blog

from .conftest import ARTICLES_SITEMAP, BAD_SLUG_MARKDOWN, FILED_SLUG, SITEMAP_INDEX


@pytest.fixture
def rendered(site_stub, monkeypatch):
    """Render the article that broke 2026-08-26, against a site that has the live sitemaps."""
    monkeypatch.setattr(blog, "fetch_articles", dict)
    site_stub["website/public/sitemap-articles.xml"] = ARTICLES_SITEMAP
    site_stub["website/public/sitemap.xml"] = SITEMAP_INDEX
    return blog.render({FILED_SLUG: BAD_SLUG_MARKDOWN})


def test_emits_markdown_page_sitemap_and_index(rendered):
    assert set(rendered) == {
        f"website/content/articles/{FILED_SLUG}.md",
        f"website/public/blog/{FILED_SLUG}.html",
        "website/public/sitemap-articles.xml",
        "website/public/sitemap.xml",
    }


def test_the_committed_markdown_carries_the_corrected_slug(rendered):
    """Not the model's version. The file on disk has to agree with the page that was rendered."""
    md = rendered[f"website/content/articles/{FILED_SLUG}.md"]
    assert md.splitlines()[1] == f"slug: {FILED_SLUG}"


def test_the_page_is_rendered_at_the_filed_address(rendered):
    html = rendered[f"website/public/blog/{FILED_SLUG}.html"]
    assert f"/blog/{FILED_SLUG}" in html
    assert "<h1>" in html


def test_the_new_article_is_in_the_sitemap(rendered):
    xml = rendered["website/public/sitemap-articles.xml"]
    assert f"/blog/{FILED_SLUG}</loc>" in xml


def test_the_index_is_re_dated_to_today(rendered):
    today = dt.date.today().isoformat()
    assert f"sitemap-articles.xml</loc><lastmod>{today}" in rendered["website/public/sitemap.xml"]


def test_a_slug_the_renderer_would_skip_raises_rather_than_shipping_a_404(site_stub, monkeypatch):
    """The guard that caught the original bug. `_align_slug` should make this unreachable — this
    test exists so that it stays unreachable if the renderer's contract ever changes."""
    monkeypatch.setattr(blog, "fetch_articles", dict)
    monkeypatch.setattr(blog, "_align_slug", lambda markdown, slug: markdown)  # defeat the fix
    with pytest.raises(RuntimeError, match="renderer produced no"):
        blog.render({FILED_SLUG: BAD_SLUG_MARKDOWN})


def test_the_rendered_page_carries_the_social_card(rendered):
    """The renderer emits no og:image, so `render` has to add it on the way out — the same way it
    re-applies the agent note and the entity block. Without this the loop keeps publishing pages
    that share as a bare URL."""
    html = rendered[f"website/public/blog/{FILED_SLUG}.html"]
    assert 'property="og:image"' in html
    assert 'content="summary_large_image"' in html
    assert "max-image-preview:large" in html


def _ld_article(html: str) -> dict:
    import json
    import re
    for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("@type") in ("Article", "BlogPosting"):
            return data
    raise AssertionError("no Article JSON-LD")


def test_a_first_publish_is_dated_today(rendered):
    today = dt.date.today().isoformat()
    html = rendered[f"website/public/blog/{FILED_SLUG}.html"]
    art = _ld_article(html)
    assert art["datePublished"] == today and art["dateModified"] == today
    assert f'<meta property="article:published_time" content="{today}">' in html
    assert f'<meta property="article:modified_time" content="{today}">' in html


def test_a_frontmatter_date_is_the_publish_date(site_stub, monkeypatch):
    monkeypatch.setattr(blog, "fetch_articles", dict)
    md = BAD_SLUG_MARKDOWN.replace("voice: karthik\n", 'voice: karthik\ndate: "2026-11-02"\n')
    html = blog.render({FILED_SLUG: md}, day=dt.date(2026, 12, 29))[f"website/public/blog/{FILED_SLUG}.html"]
    art = _ld_article(html)
    assert (art["datePublished"], art["dateModified"]) == ("2026-11-02", "2026-12-29")


def test_a_re_render_keeps_the_live_publish_date(site_stub, monkeypatch):
    monkeypatch.setattr(blog, "fetch_articles", dict)
    site_stub[f"website/public/blog/{FILED_SLUG}.html"] = (
        '<meta property="og:type" content="article">'
        '<meta property="article:published_time" content="2026-09-14">')
    html = blog.render({FILED_SLUG: BAD_SLUG_MARKDOWN}, day=dt.date(2026, 12, 29))[
        f"website/public/blog/{FILED_SLUG}.html"]
    art = _ld_article(html)
    assert (art["datePublished"], art["dateModified"]) == ("2026-09-14", "2026-12-29")


def test_the_stamp_matches_the_site_script_byte_for_byte():
    """website/stamp_dates.py re-run over a page autoseo stamped must change nothing."""
    import importlib.util
    import pathlib
    import tempfile

    from autoseo.publish import dates

    script = pathlib.Path("/Users/karthikeyanng/CascadeProjects/voicetotext/website/stamp_dates.py")
    if not script.exists():
        pytest.skip("site repo not checked out")
    spec = importlib.util.spec_from_file_location("stamp_dates", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    raw = ('<meta property="og:type" content="article"><meta property="og:title" content="x">\n'
           '<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Article", '
           '"headline": "Caf\\u00e9 notes"}</script>\n'
           '<script type="application/ld+json">{"@type": "BreadcrumbList"}</script>')
    with tempfile.TemporaryDirectory() as tmp:
        public = pathlib.Path(tmp)
        (public / "blog").mkdir()
        (public / "blog" / "p.html").write_text(raw, encoding="utf-8")
        mod.PUBLIC = public
        mod.stamp_article("p", "2026-11-02", "2026-12-29")
        theirs = (public / "blog" / "p.html").read_text(encoding="utf-8")
    assert dates.stamp(raw, "2026-11-02", "2026-12-29") == theirs
    assert dates.stamp(theirs, "2026-11-02", "2026-12-29") == theirs
