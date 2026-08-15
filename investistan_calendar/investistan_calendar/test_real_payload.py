"""
Validates against the EXACT real response body fetched live from
nfs.faireconomy.media/ff_calendar_thisweek.json on Aug 13, 2026 - not
synthetic data. Catches real edge cases: empty-string forecasts, pipe-
delimited bond-auction values ("3.64|2.9"), Holiday impact rows, etc.
Run: python test_real_payload.py
"""

import os
import sys
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(__file__))

REAL_PAYLOAD = [{"title":"Bank Lending y/y","country":"JPY","date":"2026-08-09T19:50:00-04:00","impact":"Low","forecast":"5.7%","previous":"5.7%"},{"title":"BOJ Summary of Opinions","country":"JPY","date":"2026-08-09T19:50:00-04:00","impact":"Low","forecast":"","previous":""},{"title":"Current Account","country":"JPY","date":"2026-08-09T19:50:00-04:00","impact":"Low","forecast":"2.50T","previous":"3.06T"},{"title":"Economy Watchers Sentiment","country":"JPY","date":"2026-08-10T01:00:00-04:00","impact":"Low","forecast":"44.6","previous":"44.0"},{"title":"Sentix Investor Confidence","country":"EUR","date":"2026-08-10T04:30:00-04:00","impact":"Low","forecast":"-0.7","previous":"-3.1"},{"title":"Cleveland Fed Inflation Expectations","country":"USD","date":"2026-08-10T09:45:00-04:00","impact":"Low","forecast":"","previous":"3.7%"},{"title":"FOMC Member Hammack Speaks","country":"USD","date":"2026-08-10T15:00:00-04:00","impact":"Low","forecast":"","previous":""},{"title":"Bank Holiday","country":"JPY","date":"2026-08-10T19:00:00-04:00","impact":"Holiday","forecast":"","previous":""},{"title":"Cash Rate","country":"AUD","date":"2026-08-11T00:30:00-04:00","impact":"High","forecast":"4.35%","previous":"4.35%"},{"title":"German 30-y Bond Auction","country":"EUR","date":"2026-08-12T05:33:00-04:00","impact":"Low","forecast":"","previous":"3.64|2.9"},{"title":"Core CPI m/m","country":"USD","date":"2026-08-12T08:30:00-04:00","impact":"High","forecast":"0.2%","previous":"0.0%"},{"title":"GDP m/m","country":"GBP","date":"2026-08-13T02:00:00-04:00","impact":"High","forecast":"0.0%","previous":"0.1%"},{"title":"Unemployment Claims","country":"USD","date":"2026-08-13T08:30:00-04:00","impact":"Medium","forecast":"202K","previous":"199K"}]

mock_resp = MagicMock()
mock_resp.json.return_value = REAL_PAYLOAD
mock_resp.raise_for_status.return_value = None

# Same collision as test_offline_mock.py: ff_feed_client and ff_html_scraper
# share the same `requests` module object, so patching only
# "ff_feed_client.requests.get" also silently redirects ff_html_scraper's
# calls to the same mock. For the fetch_week_raw()/normalize_event() calls
# below (not going through app.py), that's harmless - ff_html_scraper is
# never invoked in this narrower scope. For the full-app AppTest section
# further down, it matters and is patched explicitly with URL dispatch.
with patch("ff_feed_client.requests.get", return_value=mock_resp):
    from ff_feed_client import fetch_week_raw, normalize_event
    from datetime import date

    fetch_week_raw.clear()  # bypass st.cache_data across runs
    raw = fetch_week_raw("thisweek")
    print(f"Raw events fetched: {len(raw)}")
    assert len(raw) == 13, f"expected 13, got {len(raw)}"

    normalized = [normalize_event(r) for r in raw]
    for n in normalized:
        assert n["datetime"] is not None, f"failed to parse date for {n['event']}"
        assert n["actual"] is None, "actual should always be None from this feed"

    # Spot-check the tricky pipe-delimited bond auction value survives untouched
    bond = next(n for n in normalized if "Bond Auction" in n["event"])
    assert bond["previous"] == "3.64|2.9", f"unexpected: {bond['previous']}"

    # Spot-check empty-string forecast normalizes to None, not ""
    boj = next(n for n in normalized if "BOJ Summary" in n["event"])
    assert boj["forecast"] is None, f"expected None, got {boj['forecast']!r}"

    # Spot-check timezone conversion: 2026-08-12T08:30:00-04:00 -> 12:30 UTC
    cpi = next(n for n in normalized if n["event"] == "Core CPI m/m")
    assert cpi["datetime"].hour == 12 and cpi["datetime"].minute == 30, \
        f"unexpected UTC conversion: {cpi['datetime']}"

    # Spot-check Holiday impact passes through correctly
    holiday = next(n for n in normalized if n["impact"] == "Holiday")
    assert holiday["event"] == "Bank Holiday"

    print("All field-mapping and timezone-conversion checks passed.")

    # Regression check for the "Check FF" link bug: the raw feed has no
    # per-event url, so normalize_event must NOT emit a "url" key at all
    # (silently defaulting to "" is exactly what let the bug through
    # undetected the first time - so this now fails loudly instead).
    assert "url" not in bond, "normalize_event should not emit a url field"

    from ff_feed_client import ff_day_url
    from datetime import date as date_cls

    test_url = ff_day_url(date_cls(2026, 8, 11))
    assert test_url == "https://www.forexfactory.com/calendar?day=aug11.2026", \
        f"unexpected day URL: {test_url}"
    # Single-digit day should NOT be zero-padded (confirmed against FF's
    # own generated links).
    test_url2 = ff_day_url(date_cls(2026, 8, 5))
    assert test_url2 == "https://www.forexfactory.com/calendar?day=aug5.2026", \
        f"unexpected day URL: {test_url2}"
    print("ff_day_url() format checks passed.")

    from streamlit.testing.v1 import AppTest

    def _mock_get(url, *args, **kwargs):
        if "faireconomy" in url:
            return mock_resp
        if "forexfactory.com" in url:
            raise ConnectionError("simulated: forexfactory.com not reachable in this test")
        raise AssertionError(f"unexpected URL requested in test: {url}")

    with patch("requests.get", side_effect=_mock_get):
        _captured_html = []
        import streamlit as st
        _orig_iframe = st.iframe

        def _spy_iframe(html, *a, **kw):
            _captured_html.append(html)
            return _orig_iframe(html, *a, **kw)

        with patch("streamlit.iframe", side_effect=_spy_iframe):
            at = AppTest.from_file("app.py")
            # Pin the selected date to one that's actually in REAL_PAYLOAD's
            # range (Aug 13 has "Unemployment Claims") rather than relying on
            # whatever "today" happens to be when this test runs - otherwise
            # this assertion would pass vacuously on any day outside that range.
            at.session_state["cal_date"] = date_cls(2026, 8, 13)
            at.run(timeout=30)
            print("App exceptions with real payload:", list(at.exception))
            for e in at.exception:
                print("----EXC----")
                print(e)

            all_html = " ".join(_captured_html)
            all_markdown = " ".join(str(m.value) for m in at.markdown)
            assert "Schedule only" in all_markdown, \
                "expected fallback status (HTML scrape simulated as unreachable)"
            assert "Unemployment Claims" in all_html, \
                "real FF payload event data missing from rendered table"
            print("Full app renders real FF payload data correctly through the fallback path.")
