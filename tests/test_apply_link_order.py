"""A link to a post that did not go out this run must wait for it.

On 2026-12-11 ten hand-written posts were queued with one link each. The daily cap published
seven and held three, and apply shipped all ten links anyway, so three live pages pointed at 404s.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

from autoseo.act import apply, ledger, policy
from autoseo.core import config


@pytest.fixture
def run(db, monkeypatch):
    from autoseo.publish import attribution, delist, indexnow, retire
    from autoseo.publish import blog as publisher

    monkeypatch.setattr(config, "settings", replace(config.settings, gh_dailyvox_token="x"))
    for mod, name in ((delist, "apply"), (retire, "retire"), (publisher, "relink"),
                      (attribution, "backfill"), (indexnow, "ensure_key")):
        monkeypatch.setattr(mod, name, lambda dry_run=False: "")
    monkeypatch.setattr(indexnow, "submit", lambda urls, dry_run=False: 0)
    monkeypatch.setattr(policy, "paused", lambda: "")
    monkeypatch.setattr(policy, "posts_per_day", lambda: 1)
    monkeypatch.setattr(publisher, "publish", lambda draft, dry_run=False: f"post:{draft.slug}")
    monkeypatch.setattr(publisher, "add_link",
                        lambda slug, target, title, rationale="", dry_run=False: f"link:{target}")
    return apply.run


def queue(slug: str, donor: str) -> None:
    ledger.plan(ledger.Item(kind=ledger.Kind.POST, title=slug, body="", rationale="",
                            meta={"slug": slug, "markdown": "", "description": ""}))
    ledger.plan(ledger.Item(kind=ledger.Kind.LINK, title=f"link {slug}", body="", rationale="",
                            meta={"slug": donor, "target_slug": slug, "target_title": slug}))


def test_links_to_held_posts_wait(run):
    queue("first", "donor-a")
    queue("second", "donor-b")

    result = run()

    assert "post:first" in result.commits and "link:first" in result.commits
    assert "post:second" not in result.commits
    assert "link:second" not in result.commits
    assert {i.meta.get("target_slug") or i.meta["slug"] for i in ledger.planned()} == {"second"}
