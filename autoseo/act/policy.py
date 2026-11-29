"""The limits that replaced the human gate.

A person tapping approve was, in practice, a rate limiter. Removing them without putting numbers in
their place is how an automated writer turns a site with eight real articles into a content farm —
which is the exact failure this site is still recovering from: 1,507 templated pages that earned 250
impressions and one click between them, and had to be pulled from the sitemap.

So the caps are conservative and they are enforced in code, not in a comment. Publishing is capped
per day *and* per week, because a weekly cap alone permits three posts in one morning.

`AUTOSEO_PAUSE=1`, or a file at `state/PAUSE`, stops everything. It is the one control worth keeping
after removing the rest: unattended systems need a switch that works without a deploy.
"""

from __future__ import annotations

import os

from autoseo.act import ledger
from autoseo.core.config import settings

# One a day again since 15 Sep 2026. Zero from 6 Sep to 14 Sep — set when three weeks of daily
# articles produced 42 impressions, 0 clicks and a falling indexed count, with the unblock
# condition written next to it: the blog cluster's indexed count rises off 97. The count, not the
# ratio, because the ratio moves whenever the denominator does.
#
# It fired, and kept firing. On a denominator held at 136: 96 on 7 Sep, 100 on the 8th, 102 on the
# 9th, 107-108 through 12-14 Sep. And the stronger signal underneath it: Google began indexing
# *new* URLs again. Four of the seven posts published after 27 Aug — best-diary-app-iphone,
# best-travel-journal-app, the Apple Journal comparison, what-is-the-best-way-to-run-ai-over-my-
# own-private-data — read "Submitted and indexed" on the 14 Sep inspection, after every one of
# them had spent a week or more as "Discovered - currently not indexed" or unknown to Google.
#
# What changed in between was subtraction, not waiting: 13 merges, 10 prunes and 5 meta fixes in
# the 30 days to 14 Sep; overall indexation 69% -> 80.6% over 34 readings. The zero was doing work.
#
# Re-close condition, same shape as before: if the blog cluster's indexed count stalls or falls
# across two weeks of 1/day publishing, this goes back to 0. The count, not the ratio.
MAX_POSTS_PER_DAY = 1
MAX_POSTS_PER_WEEK = 7


def posts_per_day() -> int:
    """The daily cap, or a one-run burst from AUTOSEO_POST_BURST.

    For catching up by hand, as on 2026-11-29 after three weeks with nothing written. The weekly
    cap still holds, so a burst cannot publish more than a week's worth.
    """
    try:
        return max(MAX_POSTS_PER_DAY, int(os.environ.get("AUTOSEO_POST_BURST") or 0))
    except ValueError:
        return MAX_POSTS_PER_DAY

# On-page fixes, per run and per week. Small for two reasons. Each one is a commit against a page
# that already earns impressions, so a bad batch is harder to unpick than a bad new page. And
# changing twenty titles in a week destroys the ability to attribute any movement to any of them —
# the whole point of these edits is to learn which ones worked.
MAX_ONPAGE_FIXES_PER_RUN = 2
MAX_ONPAGE_FIXES_PER_WEEK = 5

# Do not touch the same page again inside this window. Search takes weeks to react to a title
# change; rewriting it daily measures nothing and looks like churn to a crawler.
PAGE_COOLDOWN_DAYS = 30

# Reclaimed dead URLs, per run. A redirect is the one change a reader can notice going wrong, and a
# reclaim is decided from slug similarity rather than from shared queries — so two, and only for
# URLs that something outside the site still points at. Everything else is reported, not shipped.
MAX_REDIRECTS_PER_RUN = 2

# Links from an indexed page to one Google has not indexed. Added 2026-10-12, when the post arm ran
# dry for a week and the run's own report said why more posts would not help: 25 live blog pages
# sit unindexed, nine of them "Discovered - currently not indexed" — Google knows the URL and has
# not judged it worth a fetch. A link from a page it already recrawls is the one signal this loop
# can send about that; the sitemap and the /blog index already say "exists", not "matters".
#
# Two a run, eight a week: each is a commit to a page that earns impressions, and the effect is
# read off the inspection data a week later, which a flood would make unattributable. A page is
# linked to at most once a month, and a donor gives at most one link a month, so no page becomes a
# link farm and no target is propped up by repetition instead of by the page itself.
# Pages Google crawled and declined, folded into the indexed sibling on their topic. Separate from
# the one-a-run duplicate merge: those pages earn nothing, so there is no ranking to attribute, but
# each is still a permanent redirect.
MAX_DECLINED_MERGES_PER_RUN = 2

# Quick answers, from the diagnosis and from long Search Console queries. Each is an edit to a
# page that already ranks, so it sits inside the page cooldown like a retitle, and four a week
# keeps each one readable in the panel's next run.
MAX_STRENGTHEN_PER_RUN = 1
MAX_STRENGTHEN_PER_WEEK = 4

# Translations (act.localize). An article that already ranks, in a language the app now speaks: no
# new claims, and hreflang says it is the same page. Two a run, ten a week: the strongest English
# page reaches all five languages in under three days.
MAX_TRANSLATIONS_PER_RUN = 2
MAX_TRANSLATIONS_PER_WEEK = 10

MAX_LINKS_PER_RUN = 2
MAX_LINKS_PER_WEEK = 8
LINK_COOLDOWN_DAYS = 30


def paused() -> str:
    """Reason the loop is paused, or "" if it should run."""
    if os.environ.get("AUTOSEO_PAUSE", "").strip() not in ("", "0", "false"):
        return "AUTOSEO_PAUSE is set"
    pause_file = settings.state_dir / "PAUSE"
    if pause_file.exists():
        note = pause_file.read_text(encoding="utf-8").strip()
        return f"state/PAUSE exists{': ' + note if note else ''}"
    return ""


def post_budget() -> tuple[int, str]:
    """How many new posts may be planned right now, and the reason when that is zero.

    Counts what already shipped *and* what is planned but not yet applied. Without the second term,
    a plan run that queues three posts and an apply run that ships all three would satisfy every
    cap individually while publishing a week's worth in an hour.
    """
    today = ledger.shipped_today(ledger.Kind.POST)
    week = ledger.shipped_since(ledger.Kind.POST, days=7)
    queued = len(ledger.planned(ledger.Kind.POST))

    day_left = posts_per_day() - today - queued
    week_left = MAX_POSTS_PER_WEEK - week - queued
    budget = max(0, min(day_left, week_left))

    if budget:
        return budget, ""
    if queued:
        return 0, f"{queued} post(s) already composed and waiting to ship"
    if MAX_POSTS_PER_DAY == 0:
        return 0, ("publishing is stopped — see MAX_POSTS_PER_DAY. Google has not indexed a new "
                   "page since 27 Aug; measurement, grading and on-page fixes continue")
    if day_left <= 0:
        return 0, f"daily cap reached ({today}/{MAX_POSTS_PER_DAY} today)"
    return 0, f"weekly cap reached ({week}/{MAX_POSTS_PER_WEEK} in 7 days)"


def onpage_budget() -> int:
    """How many on-page fixes may be composed this run."""
    queued = len(ledger.planned(ledger.Kind.META)) + len(ledger.planned(ledger.Kind.FAQ))
    shipped_week = (ledger.shipped_since(ledger.Kind.META, days=7)
                    + ledger.shipped_since(ledger.Kind.FAQ, days=7))
    return max(0, min(MAX_ONPAGE_FIXES_PER_RUN - queued,
                      MAX_ONPAGE_FIXES_PER_WEEK - shipped_week - queued))


def cooling_down() -> set[str]:
    """Slugs edited recently enough that another edit would be noise."""
    return ledger.slugs_touched(
        (ledger.Kind.META, ledger.Kind.FAQ, ledger.Kind.POST, ledger.Kind.SECTION),
        days=PAGE_COOLDOWN_DAYS,
    )


def redirect_budget() -> int:
    """How many reclaim redirects may be planned this run. Queued ones count against it."""
    return max(0, MAX_REDIRECTS_PER_RUN - len(ledger.planned(ledger.Kind.REDIRECT)))


def link_budget() -> int:
    """How many internal links may be planned this run. Queued ones count against it."""
    queued = len(ledger.planned(ledger.Kind.LINK))
    week = ledger.shipped_since(ledger.Kind.LINK, days=7)
    return max(0, min(MAX_LINKS_PER_RUN - queued, MAX_LINKS_PER_WEEK - week - queued))


def strengthen_budget() -> int:
    """Quick answers that may be composed this run, from either source. Queued ones count."""
    from autoseo.act.strengthen import SOURCES
    queued = len([i for i in ledger.planned(ledger.Kind.SECTION)
                  if i.meta.get("source") in SOURCES])
    week = sum(1 for i in ledger.recent(limit=200)
               if i.kind == ledger.Kind.SECTION and i.meta.get("source") in SOURCES
               and i.status == ledger.Status.SHIPPED and _within(i.decided_at, 7))
    return max(0, min(MAX_STRENGTHEN_PER_RUN - queued, MAX_STRENGTHEN_PER_WEEK - week - queued))


def translation_budget() -> int:
    """Translations that may be composed this run. Queued ones count against it."""
    queued = len(ledger.planned(ledger.Kind.TRANSLATE))
    week = sum(1 for i in ledger.recent(limit=300)
               if i.kind == ledger.Kind.TRANSLATE and i.status == ledger.Status.SHIPPED
               and _within(i.decided_at, 7))
    return max(0, min(MAX_TRANSLATIONS_PER_RUN - queued, MAX_TRANSLATIONS_PER_WEEK - week - queued))


def translated() -> set[tuple[str, str]]:
    """(slug, lang) pairs already shipped or queued."""
    return {(i.meta.get("slug"), i.meta.get("lang")) for i in ledger.recent(limit=2000)
            if i.kind == ledger.Kind.TRANSLATE and i.status in (ledger.Status.SHIPPED,
                                                                 ledger.Status.PLANNED)}


def _within(ts: str | None, days: int) -> bool:
    import datetime as dt
    if not ts:
        return False
    return dt.datetime.fromisoformat(ts) >= dt.datetime.now(dt.UTC) - dt.timedelta(days=days)


def already_redirected() -> set[str]:
    """Paths a merge has already folded away. Permanent — a redirect is not a cooldown."""
    return ledger.redirected_sources()


def describe() -> str:
    budget, why = post_budget()
    lines = [
        f"  posts        {ledger.shipped_today(ledger.Kind.POST)}/{MAX_POSTS_PER_DAY} today, "
        f"{ledger.shipped_since(ledger.Kind.POST, 7)}/{MAX_POSTS_PER_WEEK} this week "
        f"-> budget {budget}{'  (' + why + ')' if why else ''}",
        f"  on-page      {onpage_budget()} fix(es) available now "
        f"(cap {MAX_ONPAGE_FIXES_PER_RUN}/run, {MAX_ONPAGE_FIXES_PER_WEEK}/week; "
        f"{ledger.shipped_since(ledger.Kind.META, 7) + ledger.shipped_since(ledger.Kind.FAQ, 7)} "
        f"shipped in 7 days)",
        f"  cooldown     {len(cooling_down())} page(s) inside the {PAGE_COOLDOWN_DAYS}-day window",
        f"  merged       {len(already_redirected())} path(s) already 301'd — never proposed again",
        f"  reclaim      {redirect_budget()} redirect(s) available now "
        f"(cap {MAX_REDIRECTS_PER_RUN}/run, confident targets with outside value only)",
        f"  links        {link_budget()} available now (cap {MAX_LINKS_PER_RUN}/run, "
        f"{MAX_LINKS_PER_WEEK}/week; {ledger.shipped_since(ledger.Kind.LINK, 7)} shipped in 7 days)",
    ]
    if reason := paused():
        lines.insert(0, f"  PAUSED       {reason}")
    return "\n".join(lines)
