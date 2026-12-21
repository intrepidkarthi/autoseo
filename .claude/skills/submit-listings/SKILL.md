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

## The list and the daily batch

`directories.csv` in this folder is the whole plan: 1,359 directories merged from five public
lists plus our own picks, each checked for liveness, sorted for fit and split into daily batches
of 50 (`batch`, `planned`). The `state` column says what to do with each row:

| state | Meaning |
|---|---|
| `todo` | Submit it in its batch |
| `submitted` | Form sent; check for the listing after a week |
| `live` | Listing found; `listing_url` holds it |
| `rejected` | The directory said no or removed it |
| `press: pitch` | A publication, not a directory. Goes to outreach, never a form |
| `channel: post` | A community or our own channel. One disclosed post, drafted for approval |
| `skip: ...` | Paid only, dead, or not a fit for an app. Leave it |

`method` says how the form is reached (`github PR`, `form`, `login:google`, `login:account`,
`check in browser`), and `flags` notes `captcha`, `badge` (wants our badge on the site) and
`paid?`. Within a batch, rows are grouped by method so one sign-in covers several.

The words and images for every form are in `COPY.md` and `assets/`.

### A day's run

1. `git pull`, then list today's batch: rows where `batch` is the lowest number that still has
   `todo` rows.
2. Ask Karthik to sign in to Google (and GitHub, for the PR rows) in Chrome once at the start.
   The approval for each "Sign in with Google" consent screen still comes per site, but it can be
   given for the day's list in one message that names the sites.
3. GitHub PR rows: fork, add one line in the list's own format, open the PR with a short
   description that says DailyVox is ours. Show the diff and PR text first.
4. Form rows: open the submit page in a new tab, fill from `COPY.md`, upload from `assets/`,
   screenshot the filled form, and wait for a yes before Submit.
5. After each submit, set `state` to `submitted` and `submitted_at` to today. If the page shows
   the listing URL, put it in `listing_url`.
6. A form that turns out to be paid, dead or a CAPTCHA wall: set `state` to `skip: <reason>`
   and move on.
7. Badge-gated boards (decided 21 Dec 2026): submit, then add the board's badge to the badge
   section of `/featured` only, with `rel="nofollow"` added and the image saved to our own site
   rather than hotlinked. Never the homepage or footer. Collect the day's badges into one PR on
   the site repo for Karthik to merge, then verify each badge with its board and set `state` to
   `badge: verify` until the board confirms. A board that insists on a homepage or followed
   badge is a skip.
8. Commit the CSV at the end of the session: `kit: batch <n>, <k> submitted`. No AI attribution.

A week after each batch, revisit its `submitted` rows. Live ones go to `live` with their URL and
get added to `/featured` in the site repo; gone ones go to `rejected`.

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

`directories.csv` is the record. Update the row's `state`, `submitted_at` and `listing_url` as
described in "A day's run", and commit it with `kit: batch <n>, <k> submitted`. No AI attribution
in the commit.

A week later, open each `submitted` row. If the listing is live, check that the link points to
getdailyvox.com and note whether it is `nofollow` in `link`. Then mark it `live`.

## 5. Report

List each target worked, the state reached, and what is waiting for Karthik. Name every skip with
its reason.
