"""Carry hand-added YouTube embeds across a re-render.

Two posts (`new-year-journal-prompts-2027`, `keep-new-years-resolution-voice-journal`) carry a
click-to-load YouTube facade that was added to the committed HTML by hand. The vendored renderer
builds pages from markdown, escapes raw HTML and knows nothing of video, so any retitle, FAQ,
strengthen or link edit to those posts would re-render them and drop the embed without a word.

An embed is four parts, and all four are lifted from the live page and put back:

- the facade CSS, `<style id="yt-facade-css">`, before `</head>`;
- one `<script type="application/ld+json" data-video="ID">` VideoObject per video, before `</head>`;
- the facade itself, `<figure class="yt-fig">` (or a `yt-sec` section) wrapping
  `<div class="yt" data-id="ID">`, after the same paragraph it followed on the live page, else
  before the FAQ, else at the end of the article;
- the click handler, `<script id="yt-facade-js">`, before `</body>`.

Every part is checked for in the new page before it is inserted, so running this twice, or over a
page that already has the embed, changes nothing. A live page without an embed leaves the new page
untouched.
"""

from __future__ import annotations

import html as htmllib
import re

_STYLE = re.compile(r"<style\b[^>]*>.*?</style>", re.S | re.I)
_SCRIPT = re.compile(r"<script\b[^>]*>.*?</script>", re.S | re.I)
_VIDEO_LD = re.compile(
    r"""<script\b(?=[^>]*type=["']application/ld\+json["'])(?=[^>]*\bdata-video=["']([^"']+)["'])"""
    r"""[^>]*>.*?</script>""", re.S | re.I)
_WRAPPER_OPEN = re.compile(
    r"""<(figure|section|div)\b(?=[^>]*\bclass=["'][^"']*\byt-(?:fig|sec)\b)[^>]*>""", re.I)
_BARE_OPEN = re.compile(r"""<div\b(?=[^>]*\bclass=["']yt["'])(?=[^>]*\bdata-id=)[^>]*>""", re.I)
_DATA_ID = re.compile(r"""\bdata-id=["']([^"']+)["']""")
_BLOCK = re.compile(r"<(p|ol|ul|h[1-6]|blockquote|table|pre)\b[^>]*>.*?</\1>", re.S | re.I)
_FAQ = re.compile(r"<h[23]\b[^>]*>\s*(?:FAQ|Frequently asked)", re.I)


def _is_facade_css(block: str) -> bool:
    return 'id="yt-facade-css"' in block or ".yt-fig" in block or ".yt>" in block


def _is_facade_js(block: str) -> bool:
    return 'id="yt-facade-js"' in block or "closest('.yt" in block or 'closest(".yt' in block


def _element_end(doc: str, tag: str, start: int) -> int:
    """Index just past the element of `tag` that opens at `start`, counting nested same-name tags."""
    pattern = re.compile(rf"<(/?){tag}\b[^>]*>", re.I)
    depth = 0
    for m in pattern.finditer(doc, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.end()
    return -1


def _facades(doc: str) -> list[tuple[int, int]]:
    """(start, end) of every facade element: a yt-fig/yt-sec wrapper, else a bare `.yt` div."""
    spans: list[tuple[int, int]] = []
    for m in _WRAPPER_OPEN.finditer(doc):
        if any(s <= m.start() < e for s, e in spans):
            continue
        end = _element_end(doc, m.group(1), m.start())
        if end > 0 and _DATA_ID.search(doc, m.start(), end):
            spans.append((m.start(), end))
    for m in _BARE_OPEN.finditer(doc):
        if any(s <= m.start() < e for s, e in spans):
            continue
        end = _element_end(doc, "div", m.start())
        if end > 0:
            spans.append((m.start(), end))
    return sorted(spans)


def _text(fragment: str) -> str:
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _anchor(doc: str, start: int) -> str | None:
    """Plain text of the block element that ends right before `start`, if one does."""
    last = None
    for m in _BLOCK.finditer(doc, 0, start):
        last = m
    if last is None or doc[last.end():start].strip():
        return None
    return _text(last.group(0)) or None


def _ids(doc: str) -> tuple[set[str], set[str]]:
    """(facade data-ids, VideoObject data-video ids) already on a page."""
    facade_ids = set()
    for s, e in _facades(doc):
        facade_ids |= set(_DATA_ID.findall(doc, s, e))
    return facade_ids, {m.group(1) for m in _VIDEO_LD.finditer(doc)}


def _insert_before(doc: str, marker: str, block: str) -> str:
    i = doc.lower().rfind(marker)
    if i < 0:
        return doc + "\n" + block
    return doc[:i] + block + "\n" + doc[i:]


def _place_facade(doc: str, facade: str, anchor: str | None) -> str:
    body_at = doc.lower().find("<body")
    body_at = 0 if body_at < 0 else body_at
    if anchor:
        for m in _BLOCK.finditer(doc, body_at):
            if _text(m.group(0)) == anchor:
                return doc[:m.end()] + "\n" + facade + doc[m.end():]
    faq = _FAQ.search(doc, body_at)
    if faq:
        return doc[:faq.start()] + facade + "\n" + doc[faq.start():]
    for marker in ('<div class="cta">', "</article>", "</main>", "</body>"):
        i = doc.find(marker, body_at)
        if i >= 0:
            return doc[:i] + facade + "\n" + doc[i:]
    return doc + "\n" + facade


def carry(live: str | None, doc: str) -> str:
    """`doc` with the video embed parts from `live` re-inserted, each at most once."""
    if not live:
        return doc
    head_end = live.lower().find("</head>")
    head = live[:head_end] if head_end >= 0 else live
    css = [b.group(0) for b in _STYLE.finditer(head) if _is_facade_css(b.group(0))]
    lds = [(m.group(1), m.group(0)) for m in _VIDEO_LD.finditer(live)]
    facades = [(live[s:e], _anchor(live, s)) for s, e in _facades(live)]
    js = [b.group(0) for b in _SCRIPT.finditer(live) if _is_facade_js(b.group(0))]
    if not (lds or facades):
        return doc

    if facades and not any(_is_facade_css(b.group(0)) for b in _STYLE.finditer(doc)):
        for block in css:
            doc = _insert_before(doc, "</head>", block)
    have_facades, have_lds = _ids(doc)
    for vid, block in lds:
        if vid not in have_lds:
            doc = _insert_before(doc, "</head>", block)
            have_lds.add(vid)
    for facade, anchor in facades:
        ids = set(_DATA_ID.findall(facade))
        if ids and ids <= have_facades:
            continue
        doc = _place_facade(doc, facade, anchor)
        have_facades |= ids
    if facades and not any(_is_facade_js(b.group(0)) for b in _SCRIPT.finditer(doc)):
        for block in js:
            doc = _insert_before(doc, "</body>", block)
    return doc
