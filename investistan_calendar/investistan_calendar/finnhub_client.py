"""
finnhub_client.py
------------------
Thin client around Finnhub's Economic Calendar endpoint:
https://finnhub.io/api/v1/calendar/economic

Free-tier alternative to fmp_client.py (FMP's economic-calendar endpoint
requires a paid Starter+ plan; several third-party Finnhub wrapper
libraries list the economic-calendar endpoint as included in Finnhub's
free key, unlike a few endpoints they explicitly flag [Premium] - but I
could not make a live test call from this sandbox to confirm it myself,
so treat that as "likely, not certain" until you've tested with a real key.

Field names are read defensively (several possible spellings tried per
field) for the same reason - adjust the `pick(...)` calls in
normalize_event() if a real response uses different keys.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import requests
import streamlit as st

FINNHUB_BASE_URL = "https://finnhub.io/api/v1/calendar/economic"

# Assumption: Finnhub timestamps are UTC. If, once you're testing with a
# live key, the times don't line up with ForexFactory, this is the first
# thing to flip.
DATA_TZ = "UTC"

# Country -> currency, for feeds that return a country code instead of ccy.
COUNTRY_TO_CCY = {
    "US": "USD", "USA": "USD", "UNITED STATES": "USD",
    "EU": "EUR", "EMU": "EUR", "EUROZONE": "EUR", "EA": "EUR",
    "DE": "EUR", "FR": "EUR", "IT": "EUR", "ES": "EUR", "NL": "EUR",
    "GB": "GBP", "UK": "GBP", "UNITED KINGDOM": "GBP",
    "JP": "JPY", "JAPAN": "JPY",
    "AU": "AUD", "AUSTRALIA": "AUD",
    "NZ": "NZD", "NEW ZEALAND": "NZD",
    "CA": "CAD", "CANADA": "CAD",
    "CH": "CHF", "SWITZERLAND": "CHF",
    "CN": "CNY", "CHINA": "CNY",
    "PK": "PKR", "PAKISTAN": "PKR",
}

CCY_FLAG = {
    "USD": "\U0001F1FA\U0001F1F8", "EUR": "\U0001F1EA\U0001F1FA",
    "GBP": "\U0001F1EC\U0001F1E7", "JPY": "\U0001F1EF\U0001F1F5",
    "AUD": "\U0001F1E6\U0001F1FA", "NZD": "\U0001F1F3\U0001F1FF",
    "CAD": "\U0001F1E8\U0001F1E6", "CHF": "\U0001F1E8\U0001F1ED",
    "CNY": "\U0001F1E8\U0001F1F3", "PKR": "\U0001F1F5\U0001F1F0",
}

MAJOR_CURRENCIES = ["USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY", "PKR"]


def get_api_key() -> str | None:
    """Look for the key in Streamlit secrets first, then the environment."""
    key = None
    try:
        key = st.secrets.get("FINNHUB_API_KEY")  # type: ignore[attr-defined]
    except Exception:
        key = None
    if not key:
        key = os.environ.get("FINNHUB_API_KEY")
    return key or None


@st.cache_data(ttl=45, show_spinner=False)
def fetch_economic_calendar_raw(date_from: str, date_to: str, api_key: str) -> list[dict]:
    """Fetch raw JSON events from Finnhub for a date range (YYYY-MM-DD, inclusive).

    Raises requests.HTTPError / RuntimeError on failure so the caller can
    show a clear message instead of a blank table.
    """
    params = {"token": api_key, "from": date_from, "to": date_to}
    resp = requests.get(FINNHUB_BASE_URL, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    if isinstance(data, dict):
        err = data.get("error")
        if err:
            raise RuntimeError(err)
        events = data.get("economicCalendar")
        if events is None:
            events = data.get("data")
        if events is None:
            events = []
        return events
    if isinstance(data, list):
        return data
    return []


def _pick(raw: dict, *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in raw and raw[k] not in (None, ""):
            return raw[k]
    return default


def _parse_dt(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    date_str = str(date_str).strip()
    fmts = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d")
    for fmt in fmts:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def normalize_event(raw: dict) -> dict:
    """Turn one raw Finnhub record into the shape the UI renders."""
    dt = _parse_dt(_pick(raw, "time", "date", "datetime"))

    currency = _pick(raw, "currency", "ccy")
    country = _pick(raw, "country", "countryCode", default="")
    if not currency:
        currency = COUNTRY_TO_CCY.get(str(country).strip().upper(), str(country)[:3].upper() or "\u2014")

    impact_raw = str(_pick(raw, "impact", "importance", default="Low")).strip().title()
    if impact_raw not in ("High", "Medium", "Low"):
        impact_map = {"3": "High", "2": "Medium", "1": "Low", "0": "Low"}
        impact_raw = impact_map.get(impact_raw, "Low")

    event_id = f"{_pick(raw, 'time', 'date', default='')}_{_pick(raw, 'event', default='')}_{country}"

    return {
        "id": event_id,
        "datetime": dt,
        "date_str": _pick(raw, "time", "date", default=""),
        "country": country,
        "currency": currency,
        "flag": CCY_FLAG.get(currency, "\U0001F3F3\uFE0F"),
        "event": _pick(raw, "event", "eventName", default="Unnamed Event"),
        "impact": impact_raw,
        "actual": _pick(raw, "actual"),
        "forecast": _pick(raw, "estimate", "forecast", "consensus"),
        "previous": _pick(raw, "prev", "previous"),
        "unit": _pick(raw, "unit", default=""),
    }


def fetch_and_normalize(date_from: str, date_to: str, api_key: str) -> list[dict]:
    raw_events = fetch_economic_calendar_raw(date_from, date_to, api_key)
    events = [normalize_event(r) for r in raw_events]
    events = [e for e in events if e["datetime"] is not None]
    events.sort(key=lambda e: e["datetime"])
    return events
