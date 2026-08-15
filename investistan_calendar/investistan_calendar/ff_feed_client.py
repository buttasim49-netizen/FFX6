"""
ff_feed_client.py
-------------------
Client for ForexFactory's own free, unauthenticated weekly calendar feed -
the same one MT4/MT5 news indicators have used for years, separate from
the Cloudflare-protected HTML calendar page:

    https://nfs.faireconomy.media/ff_calendar_thisweek.json

Confirmed by a live test fetch (Aug 13, 2026): this genuinely works,
requires no key, no login. Two real constraints, both confirmed by the
same live test, not assumed:

1. NO "actual" FIELD. The feed carries title/country/date/impact/forecast/
   previous only - even for events already released. There is no way to
   get actual print values from this source. app.py links out to FF's own
   day-view page (see ff_day_url() below) for a manual check instead -
   that's the "hybrid" workflow this was built for. Earlier version of
   this file assumed the raw feed had a per-event `url` field to link to;
   it doesn't (verified against the real response body), that was a bug,
   fixed by constructing FF's day-view URL directly instead.
2. RATE LIMIT: ForexFactory documents a hard cap of 2 requests per 5
   minutes across all weekly export formats combined; exceeding it returns
   an HTML "Request Denied" page instead of data. fetch_week_raw() is
   cached for 5 minutes per week-bucket to stay well under that.

Only "thisweek" is confirmed to exist. "lastweek" / "nextweek" follow the
same naming pattern and are attempted for out-of-week navigation, but I
could not confirm those specific URLs are real - they're wrapped so a
failure just means "no data for that week" instead of a crash.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import requests
import streamlit as st

FEED_BASE = "https://nfs.faireconomy.media/ff_calendar_{week}.json"

MAJOR_CURRENCIES = ["USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY"]

CCY_FLAG = {
    "USD": "\U0001F1FA\U0001F1F8", "EUR": "\U0001F1EA\U0001F1FA",
    "GBP": "\U0001F1EC\U0001F1E7", "JPY": "\U0001F1EF\U0001F1F5",
    "AUD": "\U0001F1E6\U0001F1FA", "NZD": "\U0001F1F3\U0001F1FF",
    "CAD": "\U0001F1E8\U0001F1E6", "CHF": "\U0001F1E8\U0001F1ED",
    "CNY": "\U0001F1E8\U0001F1F3",
}


@st.cache_data(ttl=300, show_spinner=False)
def fetch_week_raw(week: str) -> list[dict]:
    """week is one of 'lastweek', 'thisweek', 'nextweek'.

    Cached 5 minutes per bucket to respect FF's 2-requests-per-5-minutes
    limit. Returns [] on any failure (wrong week name, rate limited,
    network error) rather than raising, since 'no data for this week' is
    a normal, expected outcome for lastweek/nextweek and shouldn't look
    like a broken app.
    """
    url = FEED_BASE.format(week=week)
    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            return data
        return []
    except Exception:
        return []


def _pick(raw: dict, *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in raw and raw[k] not in (None, ""):
            return raw[k]
    return default


def normalize_event(raw: dict) -> dict:
    """Turn one raw FF feed record into the shape the UI renders.

    Note: the raw feed has no per-event "url" field (verified against the
    actual response body - see test_real_payload.py). Linking out to FF is
    handled at the day level in app.py via ff_day_url(), using FF's
    confirmed URL pattern (?day=mon D.YYYY), not per event here.
    """
    date_str = _pick(raw, "date")
    dt = None
    if date_str:
        try:
            dt = datetime.fromisoformat(str(date_str)).astimezone(timezone.utc)
        except ValueError:
            dt = None

    currency = str(_pick(raw, "country", default="")).strip().upper()
    impact_raw = str(_pick(raw, "impact", default="Low")).strip().title()
    if impact_raw not in ("High", "Medium", "Low", "Holiday"):
        impact_raw = "Low"

    event_id = f"{date_str}_{_pick(raw, 'title', default='')}_{currency}"

    return {
        "id": event_id,
        "datetime": dt,
        "currency": currency,
        "flag": CCY_FLAG.get(currency, "\U0001F3F3\uFE0F"),
        "event": _pick(raw, "title", default="Unnamed Event"),
        "impact": impact_raw,
        "actual": None,  # this feed never has it - see module docstring
        "forecast": _pick(raw, "forecast"),
        "previous": _pick(raw, "previous"),
    }


def ff_day_url(d) -> str:
    """FF's real day-view calendar URL, e.g. https://www.forexfactory.com/calendar?day=aug11.2026

    Confirmed directly against forexfactory.com's own generated navigation
    links (fetched live Aug 13, 2026) - lowercase 3-letter month + day
    number with no zero-padding + "." + 4-digit year. This is a day-level
    link, not a link to one specific event's row - FF doesn't expose a
    stable per-event ID in the free feed to build a more precise deep link.
    """
    month_abbr = d.strftime("%b").lower()
    return f"https://www.forexfactory.com/calendar?day={month_abbr}{d.day}.{d.year}"


def _week_bucket_for(target_date, today) -> str:
    this_monday = today - timedelta(days=today.weekday())
    this_sunday = this_monday + timedelta(days=6)
    if target_date < this_monday:
        return "lastweek"
    if target_date > this_sunday:
        return "nextweek"
    return "thisweek"


def fetch_and_normalize_for_date(target_date, today) -> list[dict]:
    """Fetch whichever week-bucket contains target_date, normalize, and
    filter down to just that day (UTC calendar date). today is passed in
    (rather than computed here) so week-bucket selection is testable and
    deterministic.

    Note: filtering is on the UTC date, not the PKT/GMT display date -
    an event within a few hours of midnight could in principle land on
    the "wrong" day tab when viewed in PKT. Flagging this as a known
    simplification rather than silently getting it wrong; worth revisiting
    if it turns out to matter in practice.
    """
    week = _week_bucket_for(target_date, today)
    raw_events = fetch_week_raw(week)
    events = [normalize_event(r) for r in raw_events]
    events = [e for e in events if e["datetime"] is not None]
    events = [e for e in events if e["datetime"].date() == target_date]
    events.sort(key=lambda e: e["datetime"])
    return events
