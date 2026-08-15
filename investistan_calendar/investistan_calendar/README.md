# Investistan | Economic Calendar

A ForexFactory-style live economic calendar, built as a Streamlit app in the
Investistan navy/gold theme. Single-day view with prev/today/next
navigation, impact color coding, and a live countdown.

## How data works now: two tiers

**Tier 1 (tried first): live scrape of FF's own day-view page.**
`ff_html_scraper.py` fetches `forexfactory.com/calendar?day=aug13.2026`
directly and parses the real HTML table — this is the only source that has
actual Actual values, because FF's page shows them but their free JSON
feed doesn't.

**Tier 2 (automatic fallback): FF's free JSON feed.**
If Tier 1 returns nothing usable — network error, or a response that
doesn't contain the calendar table (Cloudflare's challenge page can still
return HTTP 200, so status code alone isn't a reliable signal) —
`ff_feed_client.py` takes over. Proven reliable against real data, but
structurally has no Actual field, ever.

A status line above the table tells you which tier served the current
view: **"● Live actuals from ForexFactory"** (Tier 1) or **"○ Schedule
only"** (Tier 2, forecast/previous only). If it's Tier 2, an expander right
below it — **"Why is Tier 1 not working?"** — shows the actual HTTP status,
error, and a preview of the response body, so you can see whether it's
Cloudflare's challenge page ("Just a moment…" / "Attention Required" in the
preview), a network error, or something else, instead of just a generic
"didn't work." Either way, event names and the Actual cell (when still
empty) link to that day's real FF calendar page for a manual check.

## Read this before trusting Tier 1

I could not verify Tier 1 against the live site from my sandbox — two
separate gaps, not one:

1. **Network**: forexfactory.com isn't reachable from where I run, so I
   never made a live request to it with actual scraper code. Cloudflare
   protects that page; public scrapers using this exact approach are
   mixed on whether plain `requests` calls get through — some dated
   projects report success, others report getting blocked. Whether
   Streamlit Cloud's IPs get flagged, I have no way to predict.
2. **Markup**: my tools can only fetch pages as extracted text, not raw
   HTML with tags intact, so I couldn't inspect FF's current markup
   directly either. The CSS selectors in `ff_html_scraper.py`
   (`calendar__row`, `calendar__time`, `calendar__currency`,
   `calendar__impact`, `calendar__event-title`, `calendar__actual`,
   `calendar__forecast`, `calendar__previous`) come from cross-checking
   several independent, dated public scrapers that agree with each other
   — not verified by me against today's live markup. If FF changed
   something since those were written, Tier 1 will likely just return an
   empty list (the row-selection logic skips anything missing expected
   cells) rather than crash — but "silently empty" is still worth
   watching for.

Because both of those are real unknowns, Tier 1 is wrapped so any failure
falls straight through to Tier 2 instead of breaking the app. Worst case,
you're back to schedule-only with the "Check FF" link, which is
proven-reliable. Best case, you get real Actual values with green/red
coloring against forecast, same as the very first version of this app —
just sourced honestly this time.

## What's already been fixed

Two things, both real:

**The "Check FF" link bug.** An earlier version assumed the free JSON feed
had a per-event `url` field to link out with — it doesn't. That's the bug
that made every Actual cell show a blank dash regardless of whether an
event had already happened. Fixed by constructing FF's real day-view URL
directly instead of relying on a field that was never there.

**A test-isolation bug that masked itself.** `ff_feed_client.py` and
`ff_html_scraper.py` both `import requests` — same module object in both,
confirmed directly (`ff_feed_client.requests is ff_html_scraper.requests`
→ `True`). Patching `"ff_feed_client.requests.get"` and
`"ff_html_scraper.requests.get"` separately in the same test doesn't give
each client independent mock behavior — the second patch silently
overrides the first for *both*, since they're the same underlying
attribute. An earlier version of the fallback test looked like it verified
"JSON feed succeeds, HTML scrape fails" but was actually testing "both
fail, and `ff_feed_client`'s own try/except quietly swallows the error
into an empty list" — the assertions passed, but not for the reason
documented, and it never actually confirmed real fallback data rendered.
Fixed by dispatching a single mock on the request URL instead of trying to
patch each client's alias independently; all three test files now assert
that the *actual* expected event data (not just status text) shows up in
the rendered output.

## Layout

- Single-day view, `◄`/`►` navigation, "Today" jump button
- Search and Filter in small popovers, not a sprawling sidebar
- Table: **Time | Currency | Impact | Event | Actual | Forecast | Previous**
- Actual shows the real value (green/red vs forecast) when Tier 1 is
  live; a **"Check FF →"** link once an event's time has passed when it
  isn't
- A gold flash on any row where actual/forecast/previous changed between
  refreshes
- A slim "Next: … in Xh Xm Xs" countdown ticker above the table

## Run it locally

```
pip install -r requirements.txt
streamlit run app.py
```

No key, no `.env`, nothing to configure either way.

## Deploy: GitHub → Streamlit Community Cloud

1. GitHub Desktop → File → Add Local Folder → select this folder → Publish
   → commit and push
2. https://share.streamlit.io → sign in with GitHub → "New app"
3. Pick this repo, branch `main`, main file path `app.py` → Deploy

Still no Secrets box to fill in.

## Testing performed

Three test files, all included:

- `test_html_scraper.py` — parses a synthetic HTML fixture built from the
  documented CSS classes (verifies the parsing *logic* is correct given
  that assumed structure — not that the structure matches the live site),
  then runs the **entire app** through that same fixture end to end and
  confirms a real Actual value ("4.35%") lands in the rendered table with
  the live-source status showing.
- `test_offline_mock.py` — runs the entire app with Tier 1 deliberately
  failing (simulated connection error), confirming the app falls back to
  Tier 2 cleanly and shows the correct "Schedule only" status rather than
  crashing or showing a broken page.
- `test_real_payload.py` — validates Tier 2's field mapping against the
  **exact real JSON** pulled live from FF's feed on Aug 13, 2026 (13 real
  events, real edge cases: empty-string forecasts, a pipe-delimited value
  like `"3.64|2.9"`, a Holiday row), plus the exact day-URL format.

```
python test_html_scraper.py
python test_offline_mock.py
python test_real_payload.py
```

## What to check on your first real run

The status line above the table is the honest answer to "is this
actually working right now" — if it says "Live actuals," Tier 1 is
functioning and you're seeing real prints. If it says "Schedule only"
persistently across multiple refreshes, Tier 1 is likely blocked or the
markup assumptions are stale; the app still works, just without Actual
values, same as before. Either way nothing should crash — if something
does, that's a real bug, send me what you see.

## Files

- `app.py` — the Streamlit app (theme, nav, popovers, live table, tier fallback logic)
- `ff_html_scraper.py` — Tier 1: live HTML scrape, real Actual values, unverified against live markup
- `ff_feed_client.py` — Tier 2: free JSON feed, no Actual, proven against real data
- `fmp_client.py`, `finnhub_client.py` — kept but unused; both hit paywalls
  on their free tiers (402 and 403 respectively, confirmed live)
- `requirements.txt` — dependencies
- `.streamlit/config.toml` — native Streamlit theme (navy/gold)
- `test_html_scraper.py`, `test_offline_mock.py`, `test_real_payload.py` — test suite
