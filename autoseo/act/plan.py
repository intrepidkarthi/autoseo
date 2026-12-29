"""Decide what to do, compose it, and hold it to the quality bar. Publishes nothing.

This half runs in the composing environment, which holds the model key and no repository
credential. It reads the open web — our own live pages, and Gemini's grounding results — so by
construction the worst outcome of anything it reads is a bad row in the ledger, not a commit.

Everything it produces has already cleared the gate by the time it lands in the ledger. `apply`
does not re-judge quality; it executes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from autoseo.act import ledger, onpage, policy
from autoseo.core.log import get_logger

log = get_logger(__name__)

# Stop after this many composition attempts fail in a row. They almost always fail for the same
# reason — a missing key, a model outage — and walking the rest of the list just spends quota
# reproducing one error.
MAX_CONSECUTIVE_FAILURES = 3

# How long a page stays relieved. A new article needs roughly this long before Search Console
# reports it at all, which is precisely the window in which the impressions test cannot see it —
# so this is the window the ledger has to cover on its own.
POST_INCUMBENT_COOLDOWN_DAYS = 30


@dataclass
class Planned:
    posts: int = 0
    meta: int = 0
    faq: int = 0
    pruned: int = 0            # pages to be switched off
    merged: int = 0            # duplicate pages to be folded into their better half
    sitemap_dropped: int = 0   # URLs to stop submitting
    redirected: int = 0        # dead URLs with outside value, 301'd onto their successor
    links: int = 0             # links from indexed pages to unindexed ones
    strengthened: int = 0      # Quick answers on weak pages and long-query pages
    translated: int = 0        # live articles in the app's other languages
    # Why a run with post budget to spend planned no post. Empty when it wrote one, or had no budget.
    post_stall: str = ""
    skipped: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self.skipped = self.skipped or []

    @property
    def total(self) -> int:
        return self.posts + self.meta + self.faq + self.links + self.strengthened + self.translated


def _live(url: str) -> bool:
    try:
        r = httpx.head(url, timeout=20.0, follow_redirects=True,
                       headers={"user-agent": "autoseo"})
        return r.status_code < 400
    except Exception:  # noqa: BLE001 — unreachable is not the same as absent; treat it as present
        return True


def run(days: int = 90, dry_run: bool = False) -> Planned:
    result = Planned()

    if reason := policy.paused():
        print(f"  paused — {reason}")
        result.skipped.append(f"paused: {reason}")
        return result

    # The duplication check is only real if the corpus is. An empty index passes everything.
    try:
        from autoseo.quality import plagiarism
        if n := plagiarism.refresh_from_live():
            print(f"  corpus: re-indexed {n} live page(s)")
    except Exception as exc:  # noqa: BLE001 — a stale corpus is survivable; a dead run is not
        log.warning("corpus refresh failed: %s", exc)

    _plan_hygiene(days, result, dry_run)
    _plan_reclaim(days, result, dry_run)
    _plan_onpage(days, result, dry_run)
    _plan_strengthen(result, dry_run)
    try:
        _plan_translations(result, dry_run)
    except Exception as exc:  # noqa: BLE001 — the newest arm must never cost the run its other work
        log.error("translations failed: %s", exc)
        result.skipped.append(f"translate: {str(exc)[:80]}")
    _plan_posts(days, result, dry_run)
    _plan_links(result, dry_run)
    return result


# --- subtraction ---------------------------------------------------------------------------------

def _plan_hygiene(days: int, result: Planned, dry_run: bool) -> None:
    """What to stop submitting and what to stop publishing.

    Detected here rather than in `apply` because working out whether a sitemap URL still resolves
    means fetching it, and `apply` holds the publishing credential and reads nothing from the web.
    The boundary is worth one extra ledger row.
    """
    from autoseo.decide import prune
    from autoseo.publish import sitemap as sm

    if ledger.planned(ledger.Kind.PRUNE) or ledger.planned(ledger.Kind.SITEMAP):
        return

    # --- clusters that earn nothing
    for cluster in prune.dead_clusters(days):
        paths = sorted(u.replace("https://getdailyvox.com", "") for u in cluster.urls)
        print(f"\n  prune /blog/{cluster.prefix}*")
        print(f"      {cluster.evidence}")
        result.pruned += cluster.pages
        if dry_run:
            continue
        ledger.plan(ledger.Item(
            kind=ledger.Kind.PRUNE, title=f"noindex /blog/{cluster.prefix}* ({cluster.pages} pages)",
            body="\n".join(paths), rationale=cluster.evidence,
            meta={"prefix": cluster.prefix, "paths": paths,
                  "urls": sorted(cluster.urls), "pages": cluster.pages},
        ))

    # --- duplicate pages. One per run: it is the only change a reader can notice going wrong,
    # and shipping several at once makes the effect of any of them unreadable.
    from autoseo.decide import consolidate
    if not ledger.planned(ledger.Kind.MERGE):
        # Filtered here rather than inside `candidates`, for the same reason the page cooldown is:
        # `consolidate` reports what Search Console says, `policy` decides what may be acted on.
        # Without this the 90-day window keeps re-proposing a merge that shipped weeks ago, because
        # GSC goes on reporting the redirected URL long after it stopped being a page.
        done = policy.already_redirected()
        merges = [m for m in consolidate.candidates(days) if m.loser_path not in done]
        if merges:
            m = merges[0]
            print(f"\n  merge {m.loser_path} -> {m.winner_path}")
            print(f"      {m.evidence}")
            result.merged += 1
            if not dry_run:
                ledger.plan(ledger.Item(
                    kind=ledger.Kind.MERGE,
                    title=f"301 {m.loser_path} -> {m.winner_path}",
                    body=m.evidence, rationale=m.evidence,
                    meta={"source": m.loser_path, "destination": m.winner_path,
                          "loser": m.loser, "shared_queries": m.shared_queries,
                          "shared_impressions": round(m.shared_impressions)},
                ))
        if len(merges) > 1:
            print(f"      ({len(merges) - 1} more duplicate pair(s) waiting for a later run)")

    _plan_declined(result, dry_run)

    # --- URLs that should not be in a sitemap at all
    #
    # Candidates come from the URL Inspection data rather than from probing every entry. Google has
    # already fetched all 148 of them and recorded what it got, so re-checking each one daily would
    # be 148 requests to learn something the database already holds — and Google's verdict is the
    # one that matters anyway. Only the handful it flagged get verified over HTTP before removal,
    # because a sitemap entry is not worth deleting on stale data.
    from autoseo.core.db import session as _session

    with _session() as conn:
        suspect = [
            r["url"] for r in conn.execute(
                """SELECT u.url FROM url_inventory u JOIN url_index_status i ON i.url = u.url
                   WHERE u.in_sitemap = 1 AND (
                         LOWER(i.coverage_state) LIKE '%not found%'
                      OR LOWER(i.coverage_state) LIKE '%redirect%'
                      OR LOWER(i.coverage_state) LIKE '%excluded%')"""
            )
        ]

    dead = {u for u in suspect if not _live(u)}

    # Pages the site itself marks noindex. Listing them asks Google to index what the page tells it
    # not to; on 2026-10-29 six blog pages noindexed on 12 Aug were still in sitemap-blog.xml.
    from autoseo.collect.audit import noindexed
    marked = noindexed()

    pagination: set[str] = set()
    for name in ("blog", "core"):
        try:
            xml = httpx.get(f"https://getdailyvox.com/sitemap-{name}.xml", timeout=30.0).text
        except Exception as exc:  # noqa: BLE001 — hygiene is not worth failing a run over
            log.warning("could not read sitemap-%s.xml: %s", name, str(exc)[:70])
            continue
        pagination |= {u for u in sm.urls(xml) if prune._PAGINATION.search(u)}

    if not (dead or pagination or marked):
        return

    reasons = []
    if dead:
        reasons.append(f"{len(dead)} URL(s) that no longer resolve")
    if pagination:
        reasons.append(f"{len(pagination)} paginated listing(s)")
    if marked:
        reasons.append(f"{len(marked)} page(s) marked noindex")
    dead |= marked
    rationale = (
        "A sitemap is a set of assertions that each URL is worth indexing. "
        + " and ".join(reasons)
        + " are wrong assertions, and Google reads a wrong assertion as a reason to trust the rest "
          "of the file less. Pagination is navigation, not content."
    )
    print(f"\n  sitemap: {', '.join(reasons)}")
    for u in sorted(dead | pagination)[:8]:
        print(f"      {u}")
    result.sitemap_dropped = len(dead) + len(pagination)
    if dry_run:
        return
    ledger.plan(ledger.Item(
        kind=ledger.Kind.SITEMAP, title=f"drop {result.sitemap_dropped} URL(s) from the sitemaps",
        body="\n".join(sorted(dead | pagination)), rationale=rationale,
        meta={"urls": sorted(dead | pagination), "dead": sorted(dead),
              "pagination": sorted(pagination)},
    ))


def _plan_declined(result: Planned, dry_run: bool) -> None:
    """Fold pages Google crawled and declined into the indexed sibling on the same topic.

    Separate from the merge above, which only ever sees pages Search Console reports: a declined
    page earns nothing, so it never qualifies there. Two a run — these pages carry no traffic to
    attribute, but each is a permanent redirect, and a bad batch should stay small enough to read.
    """
    from autoseo.decide import consolidate

    queued = [i for i in ledger.planned(ledger.Kind.MERGE) if i.meta.get("declined")]
    budget = policy.MAX_DECLINED_MERGES_PER_RUN - len(queued)
    if budget <= 0:
        return
    # Every queued merge, not only these: a page that today's ordinary merge is moving must not be
    # folded somewhere else as well, on either side.
    every = ledger.planned(ledger.Kind.MERGE)
    taken = (policy.already_redirected() | {i.meta.get("source") for i in every}
             | {i.meta.get("destination") for i in every})
    cooling = policy.cooling_down()
    try:
        found = consolidate.declined()
    except Exception as exc:  # noqa: BLE001 — a day without these merges costs nothing
        log.warning("declined-page merge planning failed: %s", exc)
        result.skipped.append(f"declined merges: {str(exc)[:80]}")
        return

    for m in found:
        if budget <= 0:
            break
        loser_slug = m.loser_path.rsplit("/", 1)[-1]
        # Never a page edited inside the cooldown (a retitle five days old has not been read yet),
        # and never a page already moving this run, on either side of the redirect.
        if loser_slug in cooling or m.loser_path in taken or m.winner_path in taken:
            continue
        print(f"\n  fold {m.loser_path} -> {m.winner_path}")
        print(f"      {m.evidence}")
        taken |= {m.loser_path, m.winner_path}
        result.merged += 1
        budget -= 1
        if dry_run:
            continue
        ledger.plan(ledger.Item(
            kind=ledger.Kind.MERGE, title=f"301 {m.loser_path} -> {m.winner_path}",
            body=m.evidence, rationale=m.evidence,
            meta={"source": m.loser_path, "destination": m.winner_path, "loser": m.loser,
                  "declined": True, "strict": True, "shared": m.shared,
                  "last_crawl": m.last_crawl},
        ))


# --- dead URLs that still carry value -----------------------------------------------------------

def _plan_reclaim(days: int, result: Planned, dry_run: bool) -> None:
    """Point dead URLs that something still links to at the page that replaced them.

    Planned here, not in `apply`, for the same reason as the sitemap hygiene above: knowing a URL is
    dead means fetching it, and the publishing half reads nothing from the web. Only URLs with an
    impression or an AI citation are checked at all — a dead URL nothing points at loses nothing by
    staying dead, and `autoseo reclaim` reports the rest for a person.

    Never fatal. A failure here costs a day of reclaim, not the posts and fixes planned after it.
    """
    from autoseo.decide import reclaim

    budget = policy.redirect_budget()
    if budget <= 0:
        result.skipped.append("reclaim: redirects already planned and waiting")
        return

    already = policy.already_redirected()
    queued = {i.meta.get("source") for i in ledger.planned(ledger.Kind.REDIRECT)}
    try:
        found = reclaim.build(days, valuable_only=True, already=already | queued)
    except Exception as exc:  # noqa: BLE001 — see the docstring
        log.warning("reclaim failed: %s", exc)
        result.skipped.append(f"reclaim: {str(exc)[:80]}")
        return

    autos = found.auto
    reported = len(found.findings) - len(autos)
    for f in autos[:budget]:
        s = f.suggestion
        rationale = (
            f"{f.path} returns {f.probe.status} but still has {f.candidate.evidence} in the last "
            f"{days} days. {s.target} is its successor: {s.why} (confidence {s.confidence:.2f}). "
            f"A 301 hands the impressions, citations and links on instead of landing them on a 404."
        )
        print(f"\n  reclaim {f.path} -> {s.target}")
        print(f"      {f.candidate.evidence}; confidence {s.confidence:.2f}")
        result.redirected += 1
        if dry_run:
            continue
        ledger.plan(ledger.Item(
            kind=ledger.Kind.REDIRECT, title=f"301 {f.path} -> {s.target}",
            body=rationale, rationale=rationale,
            meta={"source": f.path, "destination": s.target, "url": f.candidate.url,
                  "status": f.probe.status, "chain": f.probe.chain,
                  "confidence": s.confidence, "impressions": round(f.candidate.impressions),
                  "clicks": round(f.candidate.clicks), "citations": f.candidate.citations},
        ))
    if len(autos) > budget:
        print(f"      ({len(autos) - budget} more confident reclaim(s) waiting for a later run)")
    if reported:
        result.skipped.append(f"reclaim: {reported} dead URL(s) below the bar — `autoseo reclaim` "
                              f"lists them")


# --- fixes to pages that already exist ---------------------------------------------------------

def _plan_onpage(days: int, result: Planned, dry_run: bool) -> None:
    budget = policy.onpage_budget()
    if budget <= 0:
        result.skipped.append("on-page: fixes already composed and waiting")
        return

    cooling = policy.cooling_down()
    # An outage makes every candidate fail identically. Without this the run would walk the whole
    # list burning free-tier quota to produce the same error twenty times.
    failures = 0
    for c in onpage.candidates(days):
        if budget <= 0 or failures >= MAX_CONSECUTIVE_FAILURES:
            break
        if c.slug in cooling:
            continue
        try:
            live = onpage.live_page(c.url)
        except Exception as exc:  # noqa: BLE001 — one dead URL must not end the run
            log.warning("could not read %s: %s", c.url, str(exc)[:80])
            continue

        # GSC keeps reporting a redirected URL for weeks after it stops being a page, and the fetch
        # above follows the redirect — so without this check the fixer would judge the ghost's
        # candidacy on the *destination's* content, then edit a file the site no longer serves.
        # It did: /blog/best-journal-app-for-anxiety spent three weeks in the candidate list after
        # the 12 Aug fold, "already has an FAQ block" — the block it found belonged to the page it
        # was redirected to.
        if live.redirected:
            log.info("/blog/%s redirects on the live site — a ghost in GSC, nothing to edit", c.slug)
            result.skipped.append(f"onpage {c.slug}: the URL redirects — GSC is reporting a ghost")
            continue
        title, description, text = live.title, live.description, live.text

        if c.kind == "faq":
            # A page that already has an FAQ block has nothing left for this fixer to add. That is
            # a legitimate skip, but it was a *silent* one, and on 2026-09-01 all four candidates
            # that survived the cooldown hit this line — so the on-page arm printed nothing at all
            # and the run summary showed no reason why. Record it: an arm that ran out of work must
            # say so, or an exhausted loop reads as a healthy one.
            if live.has_faq:
                log.info("/blog/%s already has an FAQ block — nothing to add", c.slug)
                result.skipped.append(f"faq {c.slug}: the page already has an FAQ block")
                continue
            try:
                block = onpage.compose_faq(c, text)
            except Exception as exc:  # noqa: BLE001 — a model outage skips a fix, not the run
                log.error("faq compose failed for %s: %s", c.slug, exc)
                result.skipped.append(f"faq {c.slug}: {str(exc)[:80]}")
                failures += 1
                continue
            failures = 0
            if not block:
                result.skipped.append(f"faq {c.slug}: nothing cleared the checks")
                continue
            print(f"\n  FAQ for /blog/{c.slug}")
            print(f"      {c.evidence}")
            if dry_run:
                for line in block.splitlines()[:14]:
                    print(f"      {line}")
            else:
                ledger.plan(ledger.Item(
                    kind=ledger.Kind.FAQ, title=f"FAQ section for /blog/{c.slug}", body=block,
                    rationale=c.evidence,
                    meta={"slug": c.slug, "url": c.url, "query": c.query,
                          "block": block, "est_click_gain": round(c.est_click_gain, 1)},
                ))
            result.faq += 1
        else:
            try:
                composed = onpage.compose_meta(c, title, description, text)
            except Exception as exc:  # noqa: BLE001 — a model outage skips a fix, not the run
                log.error("meta compose failed for %s: %s", c.slug, exc)
                result.skipped.append(f"meta {c.slug}: {str(exc)[:80]}")
                failures += 1
                continue
            failures = 0
            if not composed:
                result.skipped.append(f"meta {c.slug}: nothing cleared the checks")
                continue
            new_title, new_desc = composed
            print(f"\n  retitle /blog/{c.slug}")
            print(f"      {c.evidence}")
            print(f"      was : {title}")
            print(f"      now : {new_title}")
            print(f"      desc: {new_desc}")
            if not dry_run:
                ledger.plan(ledger.Item(
                    kind=ledger.Kind.META, title=f"Retitle /blog/{c.slug}",
                    body=f"{new_title}\n{new_desc}", rationale=c.evidence,
                    meta={"slug": c.slug, "url": c.url, "query": c.query,
                          "title": new_title, "description": new_desc,
                          "was_title": title, "was_description": description,
                          "est_click_gain": round(c.est_click_gain, 1)},
                ))
            result.meta += 1
        budget -= 1


# --- new posts ---------------------------------------------------------------------------------

def _would_cannibalise(ours: list[tuple[str, float, float]], claimed: set[str]) -> str | None:
    """Why a new page for this query would compete with one of our own, or None if it would not.

    `ours` is (page, impressions, position) for every page of ours already appearing for the query,
    best first; `claimed` is the incumbents already spoken for this run.

    Checking the slug and the URL only catches a page with the same name; it does not catch a page
    with a different name written for the same query. Without a check here the loop published
    /blog/voice-journaling-app as the *third* page competing for "voice journaling app", the other
    two already sitting together at position 42.2.

    But "ranks at all" is the wrong test, and using it stalled the loop completely: between
    2026-08-30 and 2026-09-01 it rejected all 24 candidates, several on the strength of a page
    sitting at position 85. A page nobody will ever scroll to is not an incumbent worth protecting,
    and the brief says so itself — it files those queries under `too-far`, meaning "needs a
    dedicated page". The guard was vetoing the exact action the brief asked for.
    """
    if not ours:
        return None
    page = ours[0][0]
    short = page.replace("https://getdailyvox.com", "")
    best = min(p[2] for p in ours)

    # Close enough to edit: the on-page fixer is the cheaper move, and a second page would split a
    # signal that is already working. This stops on the same line the FAQ fixer does, deliberately —
    # past it, no amount of editing reaches page one.
    if best <= onpage.FAQ_MAX_POSITION:
        return f"{short} at position {best:.1f} — edit it instead"

    # Already a pile-up. Adding a third page to a query where two of ours compete makes worse the
    # exact thing this guard exists to prevent.
    if len(ours) >= 2:
        return f"{len(ours)} of our pages already compete for it"

    # One new page per incumbent. 'travel journal app', 'travel diary app', 'trip journal app' and
    # 'best travel journal app' are four rows in the brief and one article; without this the loop
    # would write all four and cannibalise on purpose. `claimed` spans this run *and* the recent
    # ledger, because a page published on Tuesday is still relieving its incumbent on Wednesday and
    # Search Console will not report it for a week.
    if page in claimed:
        return f"a recent post already covers {short}"
    return None


def _plan_posts(days: int, result: Planned, dry_run: bool) -> None:
    from autoseo.compose import blog as composer
    from autoseo.compose.blog import _slugify
    from autoseo.decide import brief

    budget, why = policy.post_budget()
    if budget <= 0:
        print(f"\n  no post this run — {why}")
        result.skipped.append(f"post: {why}")
        return

    # No corpus means the duplication check passes everything, and this site's whole problem was
    # 1,500 near-identical pages. Refuse to write rather than write unchecked. On-page fixes above
    # are unaffected: they edit a page rather than adding one.
    from autoseo.quality import plagiarism
    if not plagiarism.corpus_size():
        print("\n  no post this run — the duplication corpus is empty, so nothing can be checked")
        result.skipped.append("post: duplication corpus is empty (site fetch failed?)")
        return

    # A query where nothing of ours is close enough to edit is what deserves a new page. Where a
    # blog post already ranks between 10 and 40, the on-page fixer above is the cheaper move, and
    # writing a second article for the same query would put two of our pages in competition.
    written = ledger.slugs_touched((ledger.Kind.POST,), days=3650)
    gsc = [a for a in brief.build(days=days) if a.kind == "too-far" or "/blog/" not in a.target]
    # Question clusters (decide.questions): wordings too small alone to clear the brief's floor,
    # summed by topic. After the brief's own, which are better evidenced, one query each.
    try:
        from autoseo.decide import questions
        have = {a.query for a in gsc}
        gsc += [a for a in questions.gaps(days=days) if a.query not in have]
    except Exception as exc:  # noqa: BLE001 — a failed extra source costs its candidates, not the run
        log.warning("question gaps failed: %s", exc)
    aeo = brief.aeo_gaps(days=days)

    # Alternate. Google-measured demand is the better-evidenced channel and would win every ranking
    # forever, so after two GSC-driven posts the next one goes to an answer-engine gap. Two thirds
    # / one third, decided by what actually shipped rather than by a counter that can drift.
    recent = ledger.recent_sources(ledger.Kind.POST, limit=2)
    prefer_aeo = bool(aeo) and len(recent) >= 2 and all(s == "gsc" for s in recent)
    wanted = [*aeo, *gsc] if prefer_aeo else [*gsc, *aeo]
    if prefer_aeo:
        print("\n  last two posts came from Search Console — this one targets an answer-engine gap")

    failures = 0
    considered = 0
    why: dict[str, int] = {}
    # Seeded from the ledger, not empty. The per-run set was the whole guard for one day, and one
    # day is not the window that matters: a page published this morning to relieve an incumbent is
    # still relieving it tomorrow, and Search Console will not report it for a week.
    claimed: set[str] = ledger.incumbents_supported(days=POST_INCUMBENT_COOLDOWN_DAYS)
    # The pages that already own a topic. Read once; a post drafted this run joins it below, so a
    # second candidate on the same topic in the same morning is caught too.
    from autoseo.decide import topics
    owners = topics.live_pages()
    for action in wanted:
        if budget <= 0 or failures >= MAX_CONSECUTIVE_FAILURES:
            break
        considered += 1
        slug = _slugify(action.query)
        # Logged, not just skipped. This line was a bare `continue` until 2026-10-12, and for the
        # week before that every answer-engine gap hit it — each one already had a page — so the
        # arm announced "this one targets an answer-engine gap" every morning and then said nothing
        # at all about why it wrote nothing.
        if slug in written:
            log.info("/blog/%s was already written — skipping '%s'", slug, action.query[:60])
            result.skipped.append(f"post '{action.query[:40]}': already written as /blog/{slug}")
            why["already written"] = why.get("already written", 0) + 1
            continue
        if _live(f"https://getdailyvox.com/blog/{slug}"):
            log.info("/blog/%s is already live — skipping", slug)
            result.skipped.append(f"post '{action.query[:40]}': /blog/{slug} is already live")
            why["already live"] = why.get("already live", 0) + 1
            continue

        # Topical, before positional. Search Console says where our pages rank for this query; it
        # cannot say whether one of them was written for it. A page that owns the topic at
        # position 45 is still the page to strengthen — every post written beside one since
        # September was later folded into the other. See `decide.topics`.
        if owned := topics.owner(action.query, owners, exclude=slug):
            page, words = owned
            reason = (f"/blog/{page} is already about this ({', '.join(sorted(words))}) — "
                      f"strengthen it instead" if words else
                      "a head term every best-of page already competes for")
            log.info("skipping '%s': %s", action.query[:60], reason)
            result.skipped.append(f"post '{action.query[:40]}': {reason}")
            why["a page already about it"] = why.get("a page already about it", 0) + 1
            continue

        # An answer-engine question is never itself a Search Console query, so checking it as one
        # always found nothing of ours and the cannibalisation guard waved every gap through. Where
        # the panel names the query that grounds a question, that query is what a new page would
        # actually compete on.
        ours = brief.pages_ranking_for(action.proxy_query or action.query, days=days)
        if reason := _would_cannibalise(ours, claimed):
            log.info("skipping '%s': %s", action.query, reason)
            result.skipped.append(f"post '{action.query[:40]}': {reason}")
            key = "an existing page to edit" if "edit it" in reason else "our pages already competing"
            why[key] = why.get(key, 0) + 1
            continue
        incumbent = ours[0][0] if ours else ""

        source = "aeo" if action.kind == "aeo-gap" else "gsc"
        where = ("answer engines" if source == "aeo"
                 else f"Search Console, position {action.position:.1f}")
        print(f"\n  drafting for '{action.query[:70]}' ({where})")
        try:
            draft = composer.write(action)
        except Exception as exc:  # noqa: BLE001 — a model outage must not fail the whole run
            log.error("draft failed for '%s': %s", action.query, exc)
            result.skipped.append(f"post '{action.query}': {str(exc)[:80]}")
            why["draft errors"] = why.get("draft errors", 0) + 1
            failures += 1
            continue
        failures = 0
        if not draft:
            result.skipped.append(f"post '{action.query}': failed the quality gate twice")
            why["failed the quality gate"] = why.get("failed the quality gate", 0) + 1
            continue

        print(f"    {draft.title}")
        print(f"    {draft.verdict.summary()}")
        if dry_run:
            print(f"\n{draft.markdown[:600]}\n    ...")
            if incumbent:
                claimed.add(incumbent)
            result.posts += 1
            budget -= 1
            continue

        ledger.plan(ledger.Item(
            kind=ledger.Kind.POST, title=draft.title, body=draft.markdown[:3000],
            rationale=f"{action.evidence} | {draft.verdict.summary()}",
            meta={"slug": draft.slug, "query": action.query, "markdown": draft.markdown,
                  "description": draft.description, "evidence": action.evidence,
                  "verdict": draft.verdict.summary(), "source": source,
                  "incumbent": incumbent,
                  "est_click_gain": round(action.est_click_gain, 1)},
        ))
        if incumbent:
            claimed.add(incumbent)
        owners[draft.slug] = topics.topic(draft.slug)
        result.posts += 1
        budget -= 1

    if not result.posts:
        if failures >= MAX_CONSECUTIVE_FAILURES:
            result.post_stall = f"{failures} drafts failed in a row — see the errors above"
        elif not considered:
            result.post_stall = "no candidates at all — the brief and the answer-engine panel are both empty"
        else:
            counts = ", ".join(f"{n} {k}" for k, n in sorted(why.items(), key=lambda kv: -kv[1]))
            result.post_stall = f"all {considered} candidate(s) filtered out ({counts})"
        print(f"\n  no post this run — {result.post_stall}")


# --- strengthening pages that already own a lost question ----------------------------------

def _plan_strengthen(result: Planned, dry_run: bool) -> None:
    """A Quick answer at the top of a page that already ranks for a lost question. See act.strengthen."""
    from autoseo.act import strengthen

    budget = policy.strengthen_budget()
    if budget <= 0:
        return
    cooling = policy.cooling_down()
    try:
        found = strengthen.candidates()
    except Exception as exc:  # noqa: BLE001 — a source failure costs a day of these, not the run
        log.warning("strengthen: candidates failed: %s", exc)
        result.skipped.append(f"strengthen: {str(exc)[:80]}")
        return

    failures = 0
    for c in found:
        if budget <= 0 or failures >= MAX_CONSECUTIVE_FAILURES:
            break
        if c.slug in cooling:
            result.skipped.append(f"strengthen {c.slug}: edited inside the cooldown")
            continue
        try:
            live = onpage.live_page(c.url)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not read %s: %s", c.url, str(exc)[:80])
            continue
        if live.redirected or strengthen.HEADING.lower() in live.text.lower()[:3000]:
            continue
        try:
            block = strengthen.compose(c, live.text)
        except Exception as exc:  # noqa: BLE001 — a model outage skips a fix, not the run
            log.error("quick answer failed for %s: %s", c.slug, exc)
            result.skipped.append(f"strengthen {c.slug}: {str(exc)[:80]}")
            failures += 1
            continue
        failures = 0
        if not block:
            result.skipped.append(f"strengthen {c.slug}: nothing cleared the checks")
            continue
        print(f"\n  quick answer for /blog/{c.slug}")
        print(f"      {c.evidence}")
        result.strengthened += 1
        budget -= 1
        cooling.add(c.slug)
        if dry_run:
            for line in block.splitlines():
                print(f"      {line}")
            continue
        ledger.plan(ledger.Item(
            kind=ledger.Kind.SECTION, title=f"Quick answer on /blog/{c.slug}", body=block,
            rationale=c.evidence,
            meta={"slug": c.slug, "url": c.url, "block": block, "position": "lead",
                  "source": c.source, "question": c.question},
        ))


# --- translations into the app's other languages ---------------------------------------------

def _plan_translations(result: Planned, dry_run: bool) -> None:
    """The strongest English articles, in German, Spanish, French, Italian and Portuguese.

    Reads the public site over HTTP, never the site repo: this step runs in the compose job, which
    holds no site credential by design, and a repo read here failed the whole run on 2026-11-05.
    """
    from autoseo.act import localize
    from autoseo.publish import intl

    budget = policy.translation_budget()
    if budget <= 0:
        return
    try:
        found = localize.candidates(done=policy.translated())
    except Exception as exc:  # noqa: BLE001 — a failed query costs today's translations, not the run
        log.warning("translations: candidates failed: %s", exc)
        result.skipped.append(f"translate: {str(exc)[:80]}")
        return

    failures, english_of = 0, {}
    for c in found:
        if budget <= 0 or failures >= MAX_CONSECUTIVE_FAILURES:
            break
        if _live(intl.url(c.lang, c.slug)):
            continue                                   # shipped by hand, or before the ledger knew
        if c.slug not in english_of:
            english_of[c.slug] = _english_page(f"https://getdailyvox.com/blog/{c.slug}")
        english = english_of[c.slug]
        if english is None:
            continue
        try:
            got = localize.compose(c.slug, c.lang, english)
        except Exception as exc:  # noqa: BLE001 — a model outage skips one, not the run
            log.error("translation %s/%s failed: %s", c.lang, c.slug, exc)
            result.skipped.append(f"translate {c.lang}/{c.slug}: {str(exc)[:80]}")
            failures += 1
            continue
        failures = 0
        if not got:
            result.skipped.append(f"translate {c.lang}/{c.slug}: nothing cleared the checks")
            continue
        md, _ = got
        fm, _ = intl.parse(md)
        print(f"\n  translation /{c.lang}/blog/{c.slug}")
        print(f"      {fm.get('title', '')}")
        result.translated += 1
        budget -= 1
        if dry_run:
            print("\n".join(f"      {ln}" for ln in md.splitlines()[:14]))
            continue
        ledger.plan(ledger.Item(
            kind=ledger.Kind.TRANSLATE, title=f"/{c.lang}/blog/{c.slug}", body=md[:3000],
            rationale=((f"/blog/{c.slug} is listed in state/{localize.PRIORITY_FILE}. "
                        if c.first else f"/blog/{c.slug} had {c.impressions:.0f} impressions in "
                        f"{localize.DAYS} days. ")
                       + f"Translated into {intl.LANGS[c.lang]['english']}: links, "
                       f"numbers, headings and product names checked against the English; the "
                       f"English AI-ism rules do not apply to it."),
            meta={"slug": c.slug, "lang": c.lang, "markdown": md},
        ))


def _english_page(url: str) -> str | None:
    """The live English article's HTML, or None if it redirects or cannot be read."""
    import httpx
    try:
        r = httpx.get(url, timeout=45.0, follow_redirects=True,
                      headers={"user-agent": "autoseo (+https://github.com/intrepidkarthi/autoseo)"})
    except httpx.HTTPError as exc:
        log.warning("could not read %s: %s", url, exc)
        return None
    return r.text if r.status_code == 200 and not r.history else None


# --- links to pages Google has not indexed -----------------------------------------------------

def _plan_links(result: Planned, dry_run: bool) -> None:
    """Link unindexed pages from indexed ones that share their topic. See `decide.linking`.

    Runs every day, not only when the post arm comes up empty: a page Google has not indexed is
    worth nothing whether or not anything new was written that morning.
    """
    from autoseo.decide import linking

    budget = policy.link_budget()
    if budget <= 0:
        result.skipped.append("links: already planned and waiting, or the weekly cap is reached")
        return

    recent = ledger.link_targets(days=policy.LINK_COOLDOWN_DAYS)
    # Donors that gave a link recently, and pages inside the edit cooldown: a title change and a new
    # paragraph in the same fortnight would make the title change impossible to grade.
    exclude = (ledger.slugs_touched((ledger.Kind.LINK,), days=policy.LINK_COOLDOWN_DAYS)
               | policy.cooling_down())
    try:
        pool = linking.donors()
        targets = linking.targets()
    except Exception as exc:  # noqa: BLE001 — a missing table costs a day of links, not the run
        log.warning("link planning failed: %s", exc)
        result.skipped.append(f"links: {str(exc)[:80]}")
        return

    # A page about to be folded into another needs no link; `retire` repoints links once it goes.
    folding = {str(i.meta.get("source", "")).rsplit("/", 1)[-1]
               for i in ledger.planned(ledger.Kind.MERGE)}

    unpaired = 0
    for t in targets:
        if budget <= 0:
            break
        if t.slug in recent or t.slug in folding:
            continue
        try:
            live = onpage.live_page(t.url)
        except Exception as exc:  # noqa: BLE001 — one unreachable page must not end the arm
            log.warning("could not read %s: %s", t.url, str(exc)[:80])
            continue
        if live.redirected or not live.title:
            continue
        picked = linking.choose(t, live.title, pool, exclude)
        if not picked:
            unpaired += 1
            continue
        donor, shared = picked
        try:
            r = httpx.get(donor.url, timeout=30.0, follow_redirects=True,
                          headers={"user-agent": "autoseo"})
            r.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            log.warning("could not read donor %s: %s", donor.url, str(exc)[:80])
            exclude.add(donor.slug)
            continue
        from autoseo.publish import page as _page
        if r.history or _page.links_to(r.text, t.slug):
            # Already linked, or the donor is itself a redirect. Either way not this pairing.
            exclude.add(donor.slug)
            continue

        title = re.split(r"\s+[|–—]\s+DailyVox\b", live.title)[0].strip()
        rationale = (
            f"/blog/{t.slug} is \"{t.state}\" in Search Console's URL inspection. /blog/{donor.slug} "
            f"is indexed and earned {donor.impressions:.0f} impressions in the last "
            f"{linking.DONOR_WINDOW_DAYS} days; they share {', '.join(sorted(shared))}. A link from a "
            f"page Google already shows is the signal that the target matters."
        )
        print(f"\n  link /blog/{t.slug} from /blog/{donor.slug}")
        print(f"      {t.state}; shared: {', '.join(sorted(shared))}; donor {donor.impressions:.0f} imp")
        exclude.add(donor.slug)
        result.links += 1
        budget -= 1
        if dry_run:
            continue
        ledger.plan(ledger.Item(
            kind=ledger.Kind.LINK, title=f"Link /blog/{t.slug} from /blog/{donor.slug}",
            body=title, rationale=rationale,
            meta={"slug": donor.slug, "url": donor.url, "target_slug": t.slug,
                  "target_url": t.url, "target_title": title, "state": t.state,
                  "shared": sorted(shared), "donor_impressions": round(donor.impressions)},
        ))
    if unpaired:
        result.skipped.append(f"links: {unpaired} unindexed page(s) share no topic with any indexed "
                              f"page — left alone rather than linked from something unrelated")
