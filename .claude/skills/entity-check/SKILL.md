---
name: entity-check
description: Check that search engines and AI crawlers can reach getdailyvox.com and that every place describing DailyVox (site schema, app stores, GitHub, social profiles, Wikidata) states the same facts. Use weekly, after a site or store change, or when asked whether AI search can see DailyVox.
---

# Entity check

An answer engine recommends something it can fetch and recognise. Fetching fails quietly when a
crawler is blocked or gets a challenge page. Recognising fails quietly when the app store, the
GitHub repo and the site describe DailyVox differently. Nothing in the nightly loop checks either.
This skill does, read-only, and ends with a list of exact edits for the owner.

## 1. Can the crawlers get in?

Read the robots.txt the site actually serves, not a copy in a repo:
`curl -s https://getdailyvox.com/robots.txt`.

Sort the bots by purpose and report each group on its own line:

- Search and citation: Googlebot, Bingbot, OAI-SearchBot, Claude-SearchBot, PerplexityBot, Applebot.
- Fetches a person asked for: ChatGPT-User, Claude-User, Perplexity-User.
- Training only: GPTBot, ClaudeBot, Google-Extended, Applebot-Extended, CCBot.

A search or user bot that is disallowed is a failure. Training bots are the owner's choice, so
report their state and don't judge it. If a bot isn't named, it falls under `User-agent: *`.

Then fetch three pages (the home page, `/blog`, and the newest post) as each search bot:

```bash
for ua in Googlebot bingbot OAI-SearchBot Claude-SearchBot PerplexityBot; do
  printf "%-18s " $ua; curl -s -o /dev/null -w "%{http_code} %{size_download}\n" -A "Mozilla/5.0 (compatible; $ua)" https://getdailyvox.com/blog
done
```

Each should return 200 at about the same size. A 403, a 503, or a much smaller page means a
firewall or bot challenge is in the way. A made-up URL must return 404, not 200.

## 2. Are the facts in the HTML?

Most AI crawlers don't run JavaScript. In the raw HTML of the home page and one post, confirm:

- The JSON-LD is present (`Organization`, `SoftwareApplication` on the home page, `Article` on posts).
- `offers.price` is 0, and there's no `aggregateRating` unless it is copied from the store's real
  numbers. Never publish a rating nobody gave.
- `sameAs` lists every owned profile. The handles are inconsistent, so take them from the
  canonical table in memory (`dailyvox-social-accounts`), not from the pattern.
- The visible date on a post matches `datePublished` and `dateModified`.

## 3. Does everyone say the same thing?

The facts are `BRAND` in `autoseo/compose/blog.py`. Check each profile against them:

| Where | How to read it |
|---|---|
| App Store | `curl -s "https://itunes.apple.com/lookup?id=6760454642&country=us"` gives name, version, rating count and description |
| Google Play | the public listing page for `com.dailyvox.app` |
| GitHub | `curl -s https://api.github.com/repos/intrepidkarthi/dailyvox`, plus `/releases?per_page=1` |
| Social profiles | each URL from the memory table |
| Wikidata | `curl -s "https://www.wikidata.org/w/api.php?action=wbsearchentities&search=DailyVox&language=en&format=json"` |

For each one, record three things: the name matches, it links to getdailyvox.com directly (not an
old URL or a link page), and its facts agree with `BRAND`. Watch for three facts in particular.
"Free" must not drift into a price. "No account" must stay. "iPhone and Android" goes stale when
one listing still says iPhone only.

Also note:

- **The newest GitHub Release vs the app version.** A repo whose last release looks a year old
  reads as abandoned.
- **The App Store rating count.** A handful of ratings is the biggest store weakness, and the fix is
  in the app (asking at a good moment), not in this repo.
- **Wikidata.** If there's no item, the owner can create one. It's free, but it needs their own
  account. Include: instance of mobile app and free software, official website, source code
  repository, license, platforms, and the store IDs. Draft the statements, but never create it on
  their behalf.

## 4. Report

Write `state/kit/entity-check.md` with three sections: **Blocked** (failures from steps 1 and 2),
**Contradictions** (each with the exact text to change, and where), and **Missing** (profiles,
sameAs entries, Wikidata). Commit `state/` with `entity: check <date>`, with no AI attribution.

Don't edit the site, the stores or profiles from this skill. Changes to the site go through the
site repo, and changes to stores and profiles are made by the owner.
