---
name: daily-article
description: Write one researched DailyVox blog post from a Search Console long-tail gap, gate it, and queue it for the nightly publish. Use when asked to write today's article, or when the daily-article routine fires.
---

# One article a day

The nightly GitHub run (`seo.yml`, 00:30 UTC) publishes whatever is queued in `state/`. It cannot
write well on its own: the planner's topic pool ran dry on 29 Nov 2026, and its composer is a
single prompt with no research. This skill is the writing half. It picks a topic, researches it,
writes it, gates it, queues it and commits `state/`. Publishing stays with the nightly run.

Hand-picked and hand-researched is the point. Ten posts written this way on 11 Dec 2026 all passed
the gate at 0% duplication. The ones that went wrong went wrong on facts, not prose. So most of the
care below is about facts.

## 0. Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -q -e .
git pull --rebase -q origin main
rm -f state/autoseo.db && .venv/bin/autoseo restore     # empty results without this
.venv/bin/autoseo status
```

## 1. Should anything be written today?

Stop, and report why, if any of these is true:

- `status` prints PAUSED, or `state/PAUSE` exists.
- A post is already waiting in the ledger. One post publishes per day at most, so writing while one
  waits only builds a backlog that publishes days after its `date:`. Check it with:
  `.venv/bin/python -c "from autoseo.act import ledger; print(len(ledger.planned(ledger.Kind.POST)))"`
- `.venv/bin/autoseo index-corpus --from-live` indexes 0 pages. Without the corpus the duplication
  check passes everything, so nothing gets written unchecked.

If you stop here, still run `.venv/bin/autoseo index-corpus --from-live` and
`git push --dry-run origin main`, and report both results. A broken environment (no network to the
site, no push access) should show up on a quiet day, not on the day there is an article to ship.

## 2. Pick the topic

Topics come from queries people already search that reach this site, where no page is dedicated
to them. Two filters from Search Console, both over the last 120 days of `gsc_query_daily`:

- five words or more: `^(\S+\s){4,}\S+$`
- question-shaped: `^(how|what|why|when|where|which|who|can|should|is|are|does|do)\b`

```bash
.venv/bin/python - <<'EOF'
import sqlite3, re
c = sqlite3.connect("state/autoseo.db")
long = re.compile(r"^(\S+\s){4,}\S+$")
ask = re.compile(r"^(how|what|why|when|where|which|who|can|should|is|are|does|do)\b")
rows = c.execute("""SELECT query, SUM(impressions), SUM(clicks),
    ROUND(SUM(position*impressions)/SUM(impressions),1) FROM gsc_query_daily
    WHERE date >= date('now','-120 day') GROUP BY query""").fetchall()
rows = [r for r in rows if (long.match(r[0]) or ask.match(r[0])) and "-site:" not in r[0]]
for q, i, k, p in sorted(rows, key=lambda r: -r[1])[:150]:
    best = c.execute("""SELECT page, ROUND(AVG(position),1) FROM gsc_page_query WHERE query=?
        GROUP BY page ORDER BY SUM(impressions) DESC LIMIT 1""", (q,)).fetchone()
    print(f"{int(i):4d} {p:5.1f} | {q} | {best[0].split('.com')[1] if best else '-'}")
EOF
```

Group wordings of the same question and sum their impressions. Most long queries are AI-assistant
prompts ("sign me up for...", "compare top-rated..."). They are real demand for the underlying
question. Then take the biggest cluster that survives every check:

- No live page is about it. List the live posts with
  `curl -s https://getdailyvox.com/sitemap-blog.xml https://getdailyvox.com/sitemap-articles.xml | grep -o 'getdailyvox.com/[^<]*'`
  and read the slugs. A page that merely ranks for it with a different subject does not own it. A
  page whose subject it is does. If one owns it, the work there is improving that page, which is
  not this skill.
- Not written before. Check the slug and title against the `post` rows in `state/queue_item.csv`,
  including dropped and merged ones. The ledger's merges are in the same file.
- On topic for a voice journaling app. Not therapy-practice software, travel photo albums, per-country
  templates ("...in lithuania") or non-English queries. Google stretches the site to those. They are
  its guesses, not our readers' questions.

Write down the cluster, its total impressions and current best position. That becomes `--why`.

## 3. Facts about DailyVox

The allowed claims are `BRAND` in `autoseo/compose/blog.py`. If the article needs anything beyond
that, check it against the app's own README:
`curl -s https://raw.githubusercontent.com/intrepidkarthi/dailyvox/main/README.md`.

Never state that DailyVox lacks something unless BRAND or the README says so. On 11 Dec three
drafts said it had no lock, no goals and no reminders. It has all three. Saying nothing is safe.
Guessing an absence is not.

Never mention pricing beyond "free", or acquisition or exit intent.

## 4. Research everything else

Every claim about another product, an OS feature or a law gets checked with WebSearch or WebFetch
before it goes in. What cannot be confirmed comes out or is softened to "check the listing".

- No competitor prices. They change, and the post goes stale the day they do.
- No statistics, studies, user counts or reviews you did not read at a source.
- No invented anecdotes ("when I drop my kid at school"). There is no first-person history to draw on.
- Laws (recording consent, health data) stay general and point the reader at their own jurisdiction.

## 5. Write it

Copy the shape of a recent hand-written post. The `markdown` field of the newest `post` row in
`state/queue_item.csv` with `"source": "hand"` is one. The shape:

```markdown
---
slug: kebab-case-under-60-chars
date: YYYY-MM-DD            # today, UTC
title: "Sentence case, the question in the searcher's words"
meta_description: "Under 160 characters. The answer, not a teaser."
target_queries: ["the main wording", "a second wording"]
voice: karthik
cluster: voice | privacy | twin | compare | howto
---

# Same as the title

Direct answer in the first 100 words. Someone who reads only this paragraph has the answer.

## Sections that each do one job
...one honest DailyVox section, with a plain list of its limits for this reader...
...real alternatives, named and treated fairly...

## FAQ

### Three questions people ask alongside this one
```

750 to 1000 words. Write to `drafts/<slug>.md` in the repo root. It is gitignored scratch, not committed.

Answer engines quote passages, not pages, so write each section to stand on its own:

- Each H2 opens with a sentence or two that answers it. A reader who sees only that passage gets the point.
- A passage names its subject. "Apple Journal encrypts..." can be quoted; "It encrypts..." cannot.
- At least one H2 uses the searcher's question word for word.
- Comparisons with three or more options go in a table. Steps go in a numbered list.
- Before writing, name what this post adds that the pages ranking for the query don't. A tested
  setting, a checked limit, or a fact from the source counts. More detail doesn't. If there's
  nothing, pick another topic.
- Look at what kind of page ranks for the query: a list, a comparison, or a how-to. Write that kind.

These are habits, not scores. Never add words, keywords or "moreover"s to hit a number.

The voice is Karthik's. It reads like a builder explaining something to a peer. Lead with the claim.
Sentence lengths vary hard. "Is" beats "serves as". One honest limitation buys more trust than three
benefits. Have an opinion and mark it as one. Never use: emoji, hashtags, em dashes, "delve",
"leverage", "robust", "seamless", "unlock", "elevate", "game-changer", "testament to", "in today's
world", "it's not just X, it's Y", "let's dive in", an inspirational closer, or performed emotion.

## 6. Gate it (this is the write-like-me check)

`autoseo/quality/gate.py` is the write-like-me rule set as code, and `vendor/scan_marks.py` is the
skill's own invisible-character scanner. Both run inside `post-draft`. Run them first while you can
still edit:

```bash
.venv/bin/python -c "
import sys; from autoseo.quality import gate
v = gate.evaluate(open(sys.argv[1]).read(), context='post')
print(v.summary()); [print('  ', r) for r in [*v.reasons, *v.warnings]]" drafts/<slug>.md
python3 vendor/scan_marks.py drafts/<slug>.md
```

Iterate until it says PASS with no warnings. The one exception is low type-token ratio, which
nearly every ~1000-word post trips. Fix the others by rewriting, not by synonym-swapping:

- colon reveal: "The hard part is consent: ask first." Make it two sentences.
- bold overuse: two bold spans at most.
- title-case heading: sentence case for H1, H2 and H3.

## 7. Queue and commit

Pick one donor: the live, indexed post closest in subject, to carry a link to the new one. It must
serve 200 itself, not redirect. Check with `curl -s -o /dev/null -w '%{http_code}' URL`.

```bash
.venv/bin/autoseo post-draft drafts/<slug>.md --link-from <donor-slug> \
  --why "<cluster, impressions, best position>; written by the daily-article routine"
.venv/bin/autoseo snapshot
git add state && git commit -m "queue: <title>" && git push origin main
```

If the push is rejected, the nightly run committed first. Run `git pull --rebase origin main` and
push again. Never force-push.

The commit has no AI attribution, no `Co-Authored-By` line and no "Generated with" line. That rule
holds in every repo this project touches.

Do not run `autoseo apply`. It needs the site token, and the nightly run does it. Do not edit code.
If something in the tool looks broken, say so in the report and stop.

## 8. Report

End with the title and slug, the cluster and its numbers, the donor, the gate summary, and every
external claim with the URL that confirmed it. On a stop, give the reason from step 1.
