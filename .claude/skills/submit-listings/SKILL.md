---
name: submit-listings
description: Work through the DailyVox submission kit in the owner's browser, one listing at a time, with the owner's approval at every account and every Submit. Use when asked to submit DailyVox to directories, launch sites or awesome lists, or to check which listings are live.
---

# Submit listings

`autoseo kit` already knows where DailyVox should be listed, checks which listings exist, and
writes the copy to `state/kit/submissions.md`. Nothing has ever been submitted, because every
listing needs an account in Karthik's name. This skill is the submitting half. It drives the
owner's signed-in browser, fills what can be filled, and stops wherever a person has to decide.

The public record of where DailyVox is listed is https://getdailyvox.com/featured (131 listings
on 11 Dec 2026, 40 checked live). Before submitting anywhere, search that page for the domain. A
domain already there is done, whatever the kit says.

The full target list is `.claude/skills/submit-listings/directories.csv`: 1,359 directories merged from five public
lists plus our own picks, with each site's liveness checked. Work rows where `state` is `todo`, in
file order (open source and awesome lists first, AI-tool and old web directories last). When a submission
goes through, change that row's `state` to `submitted`, then `live` once the listing shows.
Rows marked `skip: paid only` stay skipped unless Karthik approves spending on that one.

Besides the CSV, the kit is the only list of new targets. To add a place, add it to `autoseo/decide/kit.py` with its
evidence, never to this file. A target named in a skill outlives the reason it was added.

## 0. Refresh the kit

```bash
git pull --rebase -q origin main
rm -f state/autoseo.db && .venv/bin/autoseo restore
.venv/bin/autoseo kit
```

Read `state/kit/submissions.md`. Work only rows still marked `[ ]`.

## 1. Before each target

Check all of these, and skip the target with a one-line reason if any fails:

- The domain resolves and is the real site, reached by typing it, not through a link on another page.
- The listing is free. A paid-only listing, a "featured" upsell to get indexed, or a listing that
  stays only while our site shows their badge is a skip. Log it as skipped, with the reason.
- DailyVox is not already there under another name. Search the site for "DailyVox" and for the
  App Store name "DailyVox: Voice Journal Diary".
- For an awesome-list pull request, read the list's CONTRIBUTING file and its last three merged
  PRs first, and copy their format exactly. Say in the PR that it is our own app.

## 2. Fill

Use the copy from the kit for that target. Pick the length the field asks for and do not stretch
a short field or pad a long one. Rules for every field:

- Facts come from `BRAND` in `autoseo/compose/blog.py` and nothing else. Free, on the phone, no
  account, iPhone and Android, MIT licensed. Never "best", "#1" or a rating.
- The link is `https://getdailyvox.com/?utm_source=<target-slug>&utm_medium=listing`. One source
  per target, so a visit can be traced to the listing that sent it.
- Category: journaling or productivity. Never a health or mental-health category, which reads as
  a clinical claim.
- Leave hidden fields empty. A hidden field on a form is a bot trap.
- If the form is embedded from another service, open it in its own tab.

## 3. Stop for the owner

These belong to Karthik, every time, with no carry-over from an earlier approval:

- Creating an account or signing in. The owner types any password; never fill one.
- Accepting terms or a cookie banner (decline the optional cookies).
- Clicking Submit, Publish, Launch or Open pull request. Show the filled form first and wait
  for a plain yes in chat.
- Any CAPTCHA. Stop and say so; never try to get past it.

Product Hunt and Show HN post from a personal account, so draft those and the owner posts
them. Never ask anyone to upvote, on any site.

## 4. Record

After a submission goes through, add a row to `state/kit/submissions-log.csv`
(`date,target,url,state,note`), where state is `submitted`, `live`, `skipped` or `rejected`.
Rerun `autoseo kit`, which moves a live listing to done on its own. Commit `state/` with
`kit: <target> <state>`. No AI attribution in the commit.

A week later, open each `submitted` row. If the listing is live, check that the link points to
getdailyvox.com and note whether it is `nofollow`. Then mark it `live`.

## 5. Report

List each target worked, the state reached, and what is waiting for Karthik. Name every skip with
its reason.
