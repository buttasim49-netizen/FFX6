"""
Offline smoke test - runs the app against sample data shaped exactly like
FF's real feed response (captured from a live fetch on Aug 13, 2026), so
you can verify rendering, filters, and layout without hitting the network
or worrying about the 2-requests-per-5-minutes limit. Run:
    python test_offline_mock.py
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(__file__))

now = datetime.now(timezone.utc)


def fake_events(*args, **kwargs):
    # Same shape as a real nfs.faireconomy.media response: title, country
    # (currency), date (ISO with real UTC offset), impact, forecast,
    # previous. No "actual" key - matches the live feed exactly.
    def iso(dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%S-04:00")

    return [
        {
            "title": "Non-Farm Payrolls",
            "country": "USD",
            "date": iso(now + timedelta(minutes=5)),
            "impact": "High",
            "forecast": "180K",
            "previous": "175K",
        },
        {
            "title": "BOE Rate Decision",
            "country": "GBP",
            "date": iso(now - timedelta(minutes=10)),
            "impact": "High",
            "forecast": "4.25%",
            "previous": "4.50%",
        },
        {
            "title": "Tankan Manufacturing Index",
            "country": "JPY",
            "date": iso(now + timedelta(hours=3)),
            "impact": "Medium",
            "forecast": "5",
            "previous": "3",
        },
        {
            "title": "Bank Holiday",
            "country": "JPY",
            "date": iso(now + timedelta(hours=1)),
            "impact": "Holiday",
            "forecast": "",
            "previous": "",
        },
    ]


mock_resp = MagicMock()
mock_resp.json.return_value = fake_events()
mock_resp.raise_for_status.return_value = None

# Capture what actually gets passed to st.iframe() - this is the only
# reliable way to check rendered HTML content, since AppTest's element
# tree doesn't expose custom-component/iframe internals at all (confirmed:
# there is no at.iframe or generic at.get("iframe") that works).
import streamlit as st
_captured_html = []
_orig_iframe = st.iframe


def _spy_iframe(html, *a, **kw):
    _captured_html.append(html)
    return _orig_iframe(html, *a, **kw)


# IMPORTANT: ff_feed_client and ff_html_scraper both `import requests`,
# which is the SAME module object in both - patching
# "ff_feed_client.requests.get" and "ff_html_scraper.requests.get"
# separately does NOT give each client independent behavior, the second
# patch silently overrides the first for both. (Confirmed this directly -
# an earlier version of this test had exactly that bug: it looked like it
# was testing "JSON feed succeeds, HTML scrape fails" but was actually
# testing "both fail, ff_feed_client's own try/except swallows it into an
# empty list" - assertions passed, but not for the documented reason.)
# Dispatching on the URL through one single patch is the correct way to
# give the two data sources genuinely independent mock behavior.
def _mock_get(url, *args, **kwargs):
    if "faireconomy" in url:
        return mock_resp
    if "forexfactory.com" in url:
        raise ConnectionError("simulated block")
    raise AssertionError(f"unexpected URL requested in test: {url}")


with patch("requests.get", side_effect=_mock_get), \
     patch("streamlit.iframe", side_effect=_spy_iframe):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app.py")
    at.run(timeout=30)
    print("Initial exceptions (fallback path):", list(at.exception))
    for e in at.exception:
        print("----EXC----")
        print(e)

    nav_buttons = [b for b in at.button if b.label in ("\u25C4", "\u25BA")]
    print("Nav buttons found:", [b.label for b in nav_buttons])
    if len(nav_buttons) >= 2:
        nav_buttons[1].click().run(timeout=30)
    print("After next-day click exceptions:", list(at.exception))

    # Regression check: confirm the day-view link actually made it into the
    # rendered iframe HTML, not just that the app didn't crash. This is the
    # class of check that would have caught the "Check FF" link bug earlier -
    # rendering fine while a feature is silently empty inside it.
    all_html = " ".join(_captured_html)
    assert "forexfactory.com/calendar?day=" in all_html, \
        "day-view link missing from rendered table HTML"
    print("Day-view link present in rendered output: confirmed.")

    # Confirm the app correctly reports fallback mode when the scraper is
    # blocked - this status line is how the reliability caveat actually
    # reaches the user, not just something documented in a README.
    all_markdown = " ".join(str(m.value) for m in at.markdown)
    assert "Schedule only" in all_markdown, \
        "fallback status indicator not shown when scrape is blocked"
    print("Fallback status indicator correctly shown when scrape fails.")

    # Confirm the diagnostic expander actually surfaces the real failure
    # reason (here: the simulated ConnectionError), not just a generic
    # "didn't work" message - this is what replaces guessing with evidence.
    all_code = " ".join(str(c.value) for c in at.code)
    assert "ConnectionError" in all_code and "simulated block" in all_code, \
        "diagnostic expander did not surface the actual error"
    print("Diagnostic expander correctly surfaces the real failure reason.")

    # The check that was actually missing before: confirm the JSON feed's
    # fake event data genuinely made it into the rendered table - not just
    # that the app didn't crash while both sources silently returned nothing.
    assert "Non-Farm Payrolls" in all_html, \
        "fallback JSON-feed event data missing from rendered table - " \
        "fallback path may not actually be pulling real data"
    print("Fallback JSON-feed event data confirmed present in rendered table.")
