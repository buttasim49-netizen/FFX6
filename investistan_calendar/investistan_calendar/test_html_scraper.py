"""
Tests ff_html_scraper.parse_day() against a synthetic HTML fixture built
from the CSS class names documented by several independent public FF
scrapers. This verifies the PARSING LOGIC is correct given that assumed
structure - it does NOT verify the assumption itself matches FF's live
markup today, which I have no way to check from this sandbox. Treat a
pass here as "the code does what I intended," not "this works against
the real site." Run: python test_html_scraper.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

FIXTURE_HTML = """
<html><body>
<table class="calendar__table">
<tbody>
<tr class="calendar__row calendar__row--day-breaker"></tr>
<tr class="calendar__row" data-event-id="1">
  <td class="calendar__cell calendar__time time">7:30pm</td>
  <td class="calendar__cell calendar__currency currency">AUD</td>
  <td class="calendar__cell calendar__impact impact">
    <span title="High Impact Expected" class="icon icon--ff-impact-red"></span>
  </td>
  <td class="calendar__cell calendar__event event">
    <span class="calendar__event-title">Cash Rate</span>
  </td>
  <td class="calendar__cell calendar__actual actual">4.35%</td>
  <td class="calendar__cell calendar__forecast forecast">4.35%</td>
  <td class="calendar__cell calendar__previous previous">4.35%</td>
</tr>
<tr class="calendar__row" data-event-id="2">
  <td class="calendar__cell calendar__time time"></td>
  <td class="calendar__cell calendar__currency currency">AUD</td>
  <td class="calendar__cell calendar__impact impact">
    <span title="High Impact Expected" class="icon icon--ff-impact-red"></span>
  </td>
  <td class="calendar__cell calendar__event event">
    <span class="calendar__event-title">RBA Rate Statement</span>
  </td>
  <td class="calendar__cell calendar__actual actual"></td>
  <td class="calendar__cell calendar__forecast forecast"></td>
  <td class="calendar__cell calendar__previous previous"></td>
</tr>
<tr class="calendar__row calendar__row--holiday" data-event-id="3">
  <td class="calendar__cell calendar__time time">All Day</td>
  <td class="calendar__cell calendar__currency currency">JPY</td>
  <td class="calendar__cell calendar__impact impact">
    <span title="Holiday" class="icon icon--holiday"></span>
  </td>
  <td class="calendar__cell calendar__event event">
    <span class="calendar__event-title">Bank Holiday</span>
  </td>
  <td class="calendar__cell calendar__actual actual"></td>
  <td class="calendar__cell calendar__forecast forecast"></td>
  <td class="calendar__cell calendar__previous previous"></td>
</tr>
<tr class="calendar__row" data-event-id="4">
  <td class="calendar__cell calendar__time time">8:30am</td>
  <td class="calendar__cell calendar__currency currency">USD</td>
  <td class="calendar__cell calendar__impact impact">
    <span title="Medium Impact Expected" class="icon icon--ff-impact-ora"></span>
  </td>
  <td class="calendar__cell calendar__event event">
    <span class="calendar__event-title">Core CPI m/m</span>
  </td>
  <td class="calendar__cell calendar__actual actual">0.2%</td>
  <td class="calendar__cell calendar__forecast forecast">0.2%</td>
  <td class="calendar__cell calendar__previous previous">0.0%</td>
</tr>
</tbody>
</table>
</body></html>
"""

from ff_html_scraper import parse_day, day_url
from datetime import date

d = date(2026, 8, 11)
events = parse_day(FIXTURE_HTML, d)
print(f"Parsed {len(events)} events")
assert len(events) == 4, f"expected 4 real event rows (day-breaker skipped), got {len(events)}"

cash_rate = events[0]
assert cash_rate["event"] == "Cash Rate"
assert cash_rate["impact"] == "High"
assert cash_rate["actual"] == "4.35%"
assert cash_rate["time_label"] == "7:30pm"
assert cash_rate["datetime"] is not None
print("Row 1 (Cash Rate) parsed correctly, including High impact and Actual value.")

# Blank-time carry-forward: row 2 has no time cell text, should inherit 7:30pm
rate_statement = events[1]
assert rate_statement["time_label"] == "7:30pm", \
    f"blank-time carry-forward failed: got {rate_statement['time_label']!r}"
assert rate_statement["actual"] is None, "empty string should normalize to None, not ''"
print("Row 2 blank-time carry-forward and empty-actual normalization correct.")

holiday = events[2]
assert holiday["impact"] == "Holiday", f"expected Holiday, got {holiday['impact']}"
assert holiday["event"] == "Bank Holiday"
print("Row 3 (Holiday) correctly detected via row class.")

cpi = events[3]
assert cpi["impact"] == "Medium"
assert cpi["actual"] == "0.2%"
# 8:30am US Eastern in August (EDT, UTC-4) -> 12:30 UTC
assert cpi["datetime"].hour == 12 and cpi["datetime"].minute == 30, \
    f"unexpected UTC conversion: {cpi['datetime']}"
print("Row 4 (Core CPI) parsed correctly, EDT->UTC conversion correct.")

assert day_url(d) == "https://www.forexfactory.com/calendar?day=aug11.2026"
print("day_url() format matches ff_feed_client's confirmed pattern.")

print("\nAll parsing-logic checks passed against the synthetic fixture.")
print("Reminder: this confirms the CODE is correct given the assumed markup -")
print("it does not confirm the assumed markup matches the live site today.")

# ----------------------------------------------------------------------
# Full-app integration: exercise the SUCCESS path end to end (scrape
# works, real Actual values render) via AppTest + the same fixture,
# mirroring the fallback-path test in test_offline_mock.py.
# ----------------------------------------------------------------------
print("\n--- Full app with successful scrape ---")
from unittest.mock import patch, MagicMock

mock_resp = MagicMock()
mock_resp.status_code = 200
mock_resp.text = FIXTURE_HTML

import streamlit as st
_captured_html = []
_orig_iframe = st.iframe


def _spy_iframe(html, *a, **kw):
    _captured_html.append(html)
    return _orig_iframe(html, *a, **kw)


with patch("ff_html_scraper.requests.get", return_value=mock_resp), \
     patch("streamlit.iframe", side_effect=_spy_iframe):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app.py")
    at.session_state["cal_date"] = d
    at.run(timeout=30)
    print("Exceptions with successful scrape:", list(at.exception))
    for e in at.exception:
        print("----EXC----")
        print(e)

    all_html = " ".join(_captured_html)
    all_markdown = " ".join(str(m.value) for m in at.markdown)
    assert "Live actuals from ForexFactory" in all_markdown, \
        "live-source status indicator not shown when scrape succeeds"
    assert "4.35" in all_html, "real Actual value (4.35%) missing from rendered table"
    print("Live-source status shown, and a real Actual value made it into the rendered table.")
