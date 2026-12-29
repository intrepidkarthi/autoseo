"""Publish and modified dates on the pages the renderer builds.

`vendor/render_articles.py` emits an Article node with no `datePublished` or `dateModified` and no
`article:published_time` / `article:modified_time` meta, so every post it renders looks undated to
search engines. The site repo backfills them with `website/stamp_dates.py`; this applies the same
stamp at render time so a new or re-rendered post never ships undated in between.

The output is byte-for-byte what `stamp_dates.stamp_article` writes, so running that script over a
page this produced changes nothing. Applied to the renderer's output for the reason `entity` and
`social` are: the vendored renderer stays re-copyable unchanged.
"""

from __future__ import annotations

import json
import re

_LD = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)
_OG_TYPE = '<meta property="og:type" content="article">'


def existing_published(doc: str | None) -> str | None:
    """The publish date a live page already claims, so a re-render does not re-date it."""
    if not doc:
        return None
    m = re.search(r'<meta property="article:published_time" content="(\d{4}-\d{2}-\d{2})', doc)
    if m:
        return m.group(1)
    m = re.search(r'"datePublished":\s*"(\d{4}-\d{2}-\d{2})', doc)
    return m.group(1) if m else None


def stamp(doc: str, published: str, modified: str) -> str:
    """Set the dates on the page's Article/BlogPosting JSON-LD and its article:* meta tags."""

    def ld(m: re.Match[str]) -> str:
        try:
            data = json.loads(m.group(2))
        except ValueError:
            return m.group(0)
        if not isinstance(data, dict) or data.get("@type") not in ("Article", "BlogPosting"):
            return m.group(0)
        if data.get("datePublished") == published and data.get("dateModified") == modified:
            return m.group(0)
        data["datePublished"] = published
        data["dateModified"] = modified
        return m.group(1) + json.dumps(data, ensure_ascii=False) + m.group(3)

    doc = _LD.sub(ld, doc)
    for prop, day in (("article:modified_time", modified), ("article:published_time", published)):
        tag = f'<meta property="{prop}" content="{day}">'
        pattern = rf'<meta property="{prop}" content="[^"]*">'
        if re.search(pattern, doc):
            doc = re.sub(pattern, tag, doc)
        else:
            doc = doc.replace(_OG_TYPE, _OG_TYPE + tag, 1)
    return doc
