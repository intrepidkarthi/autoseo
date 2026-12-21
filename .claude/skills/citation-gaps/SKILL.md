---
name: citation-gaps
description: Turn the AEO probe's record of what answer engines cite, and what they say about DailyVox, into a ranked to-do list. Use when asked why answer engines don't recommend DailyVox, what to do about AI search, or to review AEO results.
---

# Citation gaps

`autoseo aeo` asks answer engines the fixed buyer questions in `autoseo/aeo/panel.yaml`. It stores
each answer in `aeo_probe` and each source the answer cited in `aeo_citation`. That says *whether*
DailyVox shows up. This skill says *what to do about it*. Every domain that gets cited instead of
us gets one action. Every wrong claim about DailyVox gets one fix.

## 0. Is the data fresh?

```bash
rm -f state/autoseo.db && .venv/bin/autoseo restore
.venv/bin/python -c "import sqlite3; print(sqlite3.connect('state/autoseo.db').execute('select max(ts), count(*) from aeo_probe').fetchone())"
```

If the newest probe is more than 14 days old, say so first. Running the analysis on old answers
is still useful, but the report must give the date of the data.

## 1. Rank who gets cited

```bash
.venv/bin/python - <<'EOF'
import sqlite3
c = sqlite3.connect("state/autoseo.db")
for d, n, q in c.execute("""SELECT replace(domain,'www.',''), COUNT(*), COUNT(DISTINCT question_id)
    FROM aeo_citation WHERE ts >= (SELECT date(max(ts),'-60 day') FROM aeo_citation)
    GROUP BY 1 ORDER BY 2 DESC LIMIT 40"""):
    print(f"{n:4d} {q:3d}q  {d}")
EOF
```

Spread across questions matters more than raw count. A domain cited for 8 questions is something
the engines see as the authority on the topic.

## 2. Classify each domain, one action each

Open one cited URL per domain (`select url, title from aeo_citation where domain = ...`) and
decide which kind it is:

| Kind | Action |
|---|---|
| Roundup or review on a third-party site | Add it to the outreach list: `autoseo outreach`, then `autoseo pitches`. One honest pitch, no payment. |
| A competitor's own site | Check a `dailyvox-vs-<name>` or alternative page exists and is indexed. If not, that is the next article. |
| An OS vendor's docs (Apple, Google) | The engine wants the platform fact. Make sure the matching DailyVox page states it plainly near the top. |
| Video | Note it. Video is parked; say so rather than plan one. |
| Our own page | Keep it. Check the facts on it still match `BRAND`. |
| Forum or Q&A (Reddit, Quora) | Note the thread. Karthik answers from the DailyVox account, disclosed as the maker, one reply per thread. Draft it; never post it unapproved. |

Skip domains cited only once.

## 3. Check what the engines say about us

Search the answers that mention DailyVox for claims that contradict `BRAND` in
`autoseo/compose/blog.py`:

```bash
.venv/bin/python - <<'EOF'
import sqlite3, re
c = sqlite3.connect("state/autoseo.db")
bad = re.compile(r"(subscription|paid|premium|\$\d|account|sign ?up|cloud|server|iphone only|ios only|not on android|web app|desktop)", re.I)
for q, e, ts, a in c.execute("""SELECT question_id, engine, ts, answer FROM aeo_probe
    WHERE mentioned = 1 ORDER BY ts DESC LIMIT 200"""):
    for s in re.split(r"(?<=[.!?])\s+", a):
        if "dailyvox" in s.lower() and bad.search(s):
            print(ts[:10], q, "|", s.strip()[:220])
EOF
```

Read each hit. Mark it accurate, stale, or false. For a false or stale claim, find the source the
answer leaned on (its citations for that question) and fix the page that should own the fact,
ours first, then the third-party listing. Check again after the next probe run.

## 4. Report

One table: domain, kind, questions cited, action. Then the list of wrong claims, each with the
sentence word for word, the engine, the date and the fix. Write it to
`state/kit/citation-gaps.md` and commit `state/` with `aeo: citation gaps <date>`. No AI
attribution in the commit.

Never turn this into a visibility score. A single number hides which question moved.
