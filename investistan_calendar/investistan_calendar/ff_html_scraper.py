"""
ff_html_scraper.py
--------------------
Optional richer data source: scrapes ForexFactory's own day-view calendar
page directly (https://www.forexfactory.com/calendar?day=aug13.2026 style
- the Cloudflare-protected HTML page, NOT the free JSON feed) to get real
Actual values, which the free feed structurally cannot provide (see
ff_feed_client.py's docstring).

HONESTY CHECKPOINT - read before trusting this file:

1. NETWORK: I could not test a live request against forexfactory.com from
   my sandbox (that domain isn't reachable from there). Community reports
   are genuinely mixed on whether plain `requests` calls get through
   Cloudflare - several public scrapers using this exact approach are
   dated and presumably worked when written; others report getting
   blocked. I have no way to predict which your specific deployment will
   see. fetch_day_html() treats anything that doesn't contain the
   calendar table as a failure and returns None rather than garbage.

2. MARKUP: my tools can only fetch pages as extracted text, not raw HTML
   with tags intact, so I could not inspect FF's current markup directly
   either. The CSS selectors below (calendar__row, calendar__time,
   calendar__currency, calendar__impact, calendar__event-title,
   calendar__actual, calendar__forecast, calendar__previous) are drawn
   from several independent, dated public scrapers that agree with each
   other on these class names - not verified by me against live markup.
   If FF has changed their markup since those were written, parse_day()
   will likely return an empty list rather than crash (the row-selection
   guard skips anything missing expected cells) - but "silently returns
   nothing" is still a real failure mode to watch for.

Because of both of those, app.py tries this first and falls back to
ff_feed_client.py's free JSON feed (schedule only, no Actual, but proven
against real data) if this returns None - the app should degrade
gracefully rather than break if either assumption above turns out wrong.
"""

from __future__ import annotations

import re
from datetime import date as date_cls
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
import streamlit as st
from bs4 import BeautifulSoup

FF_EASTERN = ZoneInfo("America/New_York")  # FF's default display tz for unauthenticated visitors
UTC = ZoneInfo("UTC")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

CCY_FLAG = {
    "USD": "\U0001F1FA\U0001F1F8", "EUR": "\U0001F1EA\U0001F1FA",
    "GBP": "\U0001F1EC\U0001F1E7", "JPY": "\U0001F1EF\U0001F1F5",
    "AUD": "\U0001F1E6\U0001F1FA", "NZD": "\U0001F1F3\U0001F1FF",
    "CAD": "\U0001F1E8\U0001F1E6", "CHF": "\U0001F1E8\U0001F1ED",
    "CNY": "\U0001F1E8\U0001F1F3",
}

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*([ap]m)$", re.IGNORECASE)


def day_url(d: date_cls) -> str:
    """Same confirmed pattern as ff_feed_client.ff_day_url() - duplicated
    here so this module has no import dependency on that one."""
    month_abbr = d.strftime("%b").lower()
    return f"https://www.forexfactory.com/calendar?day={month_abbr}{d.day}.{d.year}"


@st.cache_data(ttl=180, show_spinner=False)
def fetch_day_html(d_iso: str) -> dict:
    """d_iso is an ISO date string (cache keys must be simple/hashable).

    Returns a dict with diagnostic info alongside the result, not just
    html-or-None - so a failure can actually be understood (network error?
    non-200? a 200 that doesn't contain the calendar table, which usually
    means a bot-challenge/block page, but Cloudflare pages return 200 too
    so status code alone can't tell them apart) instead of just silently
    falling back with no way to see why.
    """
    d = date_cls.fromisoformat(d_iso)
    url = day_url(d)
    result = {"html": None, "status_code": None, "error": None, "body_preview": "", "url": url}
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        # Defensively coerce to plain, guaranteed-picklable types - st.cache_data
        # pickles the return value, and anything unexpected here (e.g. a
        # test double, or some future requests-library edge case) should
        # degrade to a clear string rather than a silent cache crash.
        status = resp.status_code
        result["status_code"] = status if isinstance(status, int) else str(status)
        body_text = resp.text
        result["body_preview"] = body_text[:500] if isinstance(body_text, str) else str(body_text)[:500]
        if result["status_code"] != 200:
            result["error"] = f"HTTP {result['status_code']}"
            return result
        html = body_text
        if "calendar__table" not in html:
            result["error"] = (
                "Response didn't contain the calendar table - usually means a "
                "bot-challenge/block page, but could also mean FF's markup changed."
            )
            return result
        result["html"] = html
        return result
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result


def _row_impact(row, impact_cell) -> str:
    classes = " ".join(row.get("class", [])).lower()
    if "holiday" in classes:
        return "Holiday"
    if impact_cell is None:
        return "Low"
    title_elem = impact_cell.find(attrs={"title": True})
    title = title_elem.get("title", "") if title_elem else ""
    m = re.match(r"(\w+)\s+Impact", title)
    if m and m.group(1).title() in ("High", "Medium", "Low"):
        return m.group(1).title()
    if "holiday" in title.lower():
        return "Holiday"
    return "Low"


def parse_day(html: str, d: date_cls) -> list[dict]:
    """Parses one day-view page's HTML into the same event shape the rest
    of the app expects. Rows missing an expected currency or event-title
    cell are treated as non-event rows (day separators, ads, etc.) and
    skipped rather than raising."""
    soup = BeautifulSoup(html, "html.parser")
    rows = soup.select("tr.calendar__row")
    events: list[dict] = []
    last_time_text: str | None = None

    for row in rows:
        currency_cell = row.select_one("td.calendar__currency")
        event_cell = row.select_one("span.calendar__event-title")
        if not currency_cell or not event_cell:
            continue

        time_cell = row.select_one("td.calendar__time")
        time_text = time_cell.get_text(strip=True) if time_cell else ""
        if time_text:
            last_time_text = time_text
        else:
            # FF leaves the time cell blank on consecutive same-time rows -
            # carry the last seen time forward, matching FF's own display.
            time_text = last_time_text or ""

        currency = currency_cell.get_text(strip=True).upper()
        event_title = event_cell.get_text(strip=True)

        impact_cell = row.select_one("td.calendar__impact")
        impact = _row_impact(row, impact_cell)

        actual_cell = row.select_one("td.calendar__actual")
        forecast_cell = row.select_one("td.calendar__forecast")
        previous_cell = row.select_one("td.calendar__previous")
        actual = actual_cell.get_text(strip=True) if actual_cell else ""
        forecast = forecast_cell.get_text(strip=True) if forecast_cell else ""
        previous = previous_cell.get_text(strip=True) if previous_cell else ""

        dt = None
        m = _TIME_RE.match(time_text)
        if m:
            hour, minute, ampm = int(m.group(1)), int(m.group(2)), m.group(3).lower()
            if ampm == "pm" and hour != 12:
                hour += 12
            if ampm == "am" and hour == 12:
                hour = 0
            dt_local = datetime(d.year, d.month, d.day, hour, minute, tzinfo=FF_EASTERN)
            dt = dt_local.astimezone(UTC)

        events.append({
            "id": f"{d.isoformat()}_{event_title}_{currency}",
            "datetime": dt,
            "time_label": time_text or None,
            "currency": currency,
            "flag": CCY_FLAG.get(currency, "\U0001F3F3\uFE0F"),
            "event": event_title,
            "impact": impact,
            "actual": actual or None,
            "forecast": forecast or None,
            "previous": previous or None,
        })

    return events


def fetch_and_parse_day(d: date_cls) -> list[dict] | None:
    """Returns None (not []) if the scrape failed outright, so app.py can
    tell "blocked/broken" apart from "legitimately zero events today"."""
    result = fetch_day_html(d.isoformat())
    if result["html"] is None:
        return None
    return parse_day(result["html"], d)


def get_fetch_diagnostic(d: date_cls) -> dict:
    """Same cached call as fetch_and_parse_day() (cheap on a cache hit) -
    exposed separately so app.py can show *why* Tier 1 failed, not just
    that it did."""
    return fetch_day_html(d.isoformat())
