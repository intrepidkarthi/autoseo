"""The vendored renderer turned `### X` into `<p>### X</p>` on 63 live posts. Subheadings are headings."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "render_articles", Path(__file__).resolve().parents[1] / "vendor" / "render_articles.py"
)
ra = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ra)


def test_h3_and_h4_render_as_headings():
    html, _ = ra.body_to_html("## Section\n\n### Sub one\n\nText.\n\n#### Deeper\n\nMore.")
    assert "<h2>Section</h2>" in html
    assert "<h3>Sub one</h3>" in html
    assert "<h4>Deeper</h4>" in html
    assert "###" not in html


def test_subheading_inline_markdown_and_escaping_match_h2():
    html, _ = ra.body_to_html("### **Bold** & [link](/x) <b>")
    assert html == '<h3><strong>Bold</strong> &amp; <a href="/x">link</a> &lt;b&gt;</h3>'


def test_subheading_closes_the_open_paragraph_and_list():
    html, _ = ra.body_to_html("A line\n### Head\n1. one\n#### Next")
    assert html.split("\n") == ["<p>A line</p>", "<h3>Head</h3>", "<ol><li>one</li></ol>", "<h4>Next</h4>"]


def test_faq_still_parses_after_a_subheading_in_the_questions_section():
    _, faq = ra.body_to_html("## Questions\n\n### Basics\n\n**Is it free?**\nYes.")
    assert faq == [("Is it free?", "Yes.")]


def test_five_hashes_and_hashtags_are_left_alone():
    html, _ = ra.body_to_html("##### not a heading\n\n#hashtag")
    assert "<h5>" not in html and "<h3>" not in html
