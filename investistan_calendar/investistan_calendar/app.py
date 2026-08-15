"""
Investistan | Economic Calendar
ForexFactory-style layout. Tries FF's own live day-view page first for real
Actual values (ff_html_scraper.py) - genuinely unverified against live
markup from this sandbox, see that file's docstring - and falls back to
FF's free, proven-reliable JSON feed (ff_feed_client.py, no Actual values,
but always works) if the scrape fails for any reason. Either way, the
Event name and the Actual cell (when still empty) link out to that day's
real ForexFactory page for a manual check.

Run: streamlit run app.py
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import streamlit as st
from streamlit_autorefresh import st_autorefresh

from ff_feed_client import MAJOR_CURRENCIES, fetch_and_normalize_for_date, ff_day_url
from ff_html_scraper import fetch_and_parse_day, get_fetch_diagnostic

# --------------------------------------------------------------------------
# Page config + theme
# --------------------------------------------------------------------------
st.set_page_config(
    page_title="Investistan | Economic Calendar",
    page_icon="\U0001F4CA",
    layout="wide",
)

NAVY = "#0B1226"
NAVY_LIGHT = "#141F3D"
GOLD = "#C9A24B"
IVORY = "#F4EFE3"
RED = "#E6484B"
ORANGE = "#F2994A"
YELLOW = "#F2C94C"
MUTED = "#8C8A7E"
GREEN = "#4CAF7D"

CUSTOM_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600;700&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap');

html, body, [class*="css"] {{ font-family: 'IBM Plex Sans', sans-serif; }}
.stApp {{
    background: radial-gradient(circle at top left, {NAVY_LIGHT} 0%, {NAVY} 55%);
    color: {IVORY};
}}
h1, h2, h3 {{ font-family: 'Cormorant Garamond', serif !important; color: {IVORY} !important; }}
.iv-wordmark {{
    font-family: 'IBM Plex Mono', monospace; font-size: 0.72rem; letter-spacing: 0.18em;
    text-transform: uppercase; color: {GOLD};
}}
.iv-title {{
    font-family: 'Cormorant Garamond', serif; font-weight: 700; font-size: 2rem;
    color: {IVORY}; margin-top: -6px;
}}
.iv-divider {{ border: none; border-top: 1px solid rgba(201,162,75,0.3); margin: 0.5rem 0 0.9rem 0; }}
.iv-datebar {{
    font-family: 'Cormorant Garamond', serif; font-size: 1.3rem; font-weight: 600;
    color: {IVORY}; text-align: center; padding-top: 4px;
}}
div[data-testid="stButton"] button {{
    background: rgba(201,162,75,0.08); border: 1px solid rgba(201,162,75,0.35); color: {IVORY};
}}
div[data-testid="stButton"] button:hover {{ border-color: {GOLD}; color: {GOLD}; }}
div[data-testid="stPopover"] button {{
    background: rgba(201,162,75,0.08); border: 1px solid rgba(201,162,75,0.35); color: {IVORY};
}}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# --------------------------------------------------------------------------
# Session state defaults
# --------------------------------------------------------------------------
st.session_state.setdefault("cal_date", date.today())
st.session_state.setdefault("impact_choice", ["High", "Medium", "Low"])
st.session_state.setdefault("currency_choice", list(MAJOR_CURRENCIES))
st.session_state.setdefault("search_text", "")
st.session_state.setdefault("tz_choice", "Pakistan (PKT, UTC+5)")
st.session_state.setdefault("refresh_label", "5 minutes")

# FF's JSON feed hard-limits to 2 requests/5min; the HTML scrape has no
# documented limit but faster polling risks tripping Cloudflare's rate-based
# bot detection, so kept moderate either way - genuine freshness benefit now
# that Actual values can update (when the scrape is working), unlike before.
REFRESH_MAP = {"2 minutes": 120, "5 minutes": 300, "10 minutes": 600, "30 minutes": 1800}

# --------------------------------------------------------------------------
# Header
# --------------------------------------------------------------------------
st.markdown(
    "<div class='iv-wordmark'>INVESTISTAN</div><div class='iv-title'>Economic Calendar</div>"
    "<hr class='iv-divider'/>",
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------
# Date navigation + filter/search popovers
# --------------------------------------------------------------------------
nav_cols = st.columns([0.5, 0.5, 2.2, 0.9, 4.4, 1.1, 1.1])

with nav_cols[0]:
    if st.button("\u25C4", use_container_width=True, key="prev_day"):
        st.session_state.cal_date -= timedelta(days=1)

with nav_cols[1]:
    if st.button("\u25BA", use_container_width=True, key="next_day"):
        st.session_state.cal_date += timedelta(days=1)

with nav_cols[2]:
    is_today = st.session_state.cal_date == date.today()
    d = st.session_state.cal_date
    label = f"Today: {d.strftime('%b')} {d.day}" if is_today \
        else f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}, {d.year}"
    st.markdown(f"<div class='iv-datebar'>{label}</div>", unsafe_allow_html=True)

with nav_cols[3]:
    if not is_today:
        if st.button("Today", use_container_width=True, key="jump_today"):
            st.session_state.cal_date = date.today()

with nav_cols[5]:
    with st.popover("\U0001F50D Search", use_container_width=True):
        st.session_state.search_text = st.text_input(
            "Event name contains", value=st.session_state.search_text
        )

with nav_cols[6]:
    with st.popover("\u2691 Filter", use_container_width=True):
        st.session_state.impact_choice = st.multiselect(
            "Impact", ["High", "Medium", "Low", "Holiday"], default=st.session_state.impact_choice
        )
        st.session_state.currency_choice = st.multiselect(
            "Currency", MAJOR_CURRENCIES, default=st.session_state.currency_choice
        )
        st.session_state.tz_choice = st.radio(
            "Display time in",
            ["Pakistan (PKT, UTC+5)", "GMT (UTC)"],
            index=0 if st.session_state.tz_choice.startswith("Pakistan") else 1,
        )
        st.session_state.refresh_label = st.selectbox(
            "Auto-refresh data every",
            list(REFRESH_MAP.keys()),
            index=list(REFRESH_MAP.keys()).index(st.session_state.refresh_label),
        )
        st.caption("Kept moderate on purpose - avoids hammering FF's servers.")
        if st.button("Refresh now", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

tz_offset_hours = 5 if st.session_state.tz_choice.startswith("Pakistan") else 0

st_autorefresh(interval=REFRESH_MAP[st.session_state.refresh_label] * 1000, key="calendar_data_refresh")

# --------------------------------------------------------------------------
# Fetch: try FF's live HTML page first (real Actual values, unverified
# against live markup - see ff_html_scraper.py), fall back to the free
# JSON feed (no Actual, but proven against real data) if that returns None.
# --------------------------------------------------------------------------
sel_date = st.session_state.cal_date
day_url = ff_day_url(sel_date)

scraped = fetch_and_parse_day(sel_date)
if scraped is not None:
    events = [e for e in scraped if e["datetime"] is not None]
    live_source = True
else:
    events = fetch_and_normalize_for_date(sel_date, date.today())
    live_source = False

# Track actual/forecast/previous changes across refresh cycles (session-
# local "flash") - catches a fresh Actual print landing (when live_source),
# or a forecast/previous revision (either source).
if "prev_values" not in st.session_state:
    st.session_state.prev_values = {}
for e in events:
    key = (e["actual"], e["forecast"], e["previous"])
    prev = st.session_state.prev_values.get(e["id"])
    e["revised"] = bool(prev is not None and prev != key)
    st.session_state.prev_values[e["id"]] = key

filtered = [
    e for e in events
    if e["impact"] in st.session_state.impact_choice
    and e["currency"] in st.session_state.currency_choice
    and (st.session_state.search_text.lower() in e["event"].lower() if st.session_state.search_text else True)
]

status_color = GREEN if live_source else MUTED
status_text = (
    "\u25CF Live actuals from ForexFactory" if live_source
    else "\u25CB Schedule only \u2014 FF's live page didn't respond this refresh, showing forecast/previous from the free feed"
)
st.markdown(
    f"<div style='font-family:\"IBM Plex Mono\",monospace; font-size:0.7rem; color:{status_color}; "
    f"margin-bottom:6px;'>{status_text}</div>",
    unsafe_allow_html=True,
)

if not live_source:
    diag = get_fetch_diagnostic(sel_date)
    with st.expander("Why is Tier 1 (live actuals) not working? \u2014 diagnostic"):
        st.code(
            f"URL:    {diag['url']}\n"
            f"Status: {diag['status_code']}\n"
            f"Error:  {diag['error']}\n\n"
            f"--- first 500 chars of response body ---\n"
            f"{diag['body_preview']}",
            language="text",
        )
        st.caption(
            "Look for \"Just a moment\u2026\" or \"Attention Required\" in the preview above "
            "\u2014 that's Cloudflare's bot-challenge page, meaning the request is being "
            "blocked before it ever reaches FF's actual calendar. Anything else (a timeout, "
            "a connection error, or real HTML that just doesn't say calendar__table) points "
            "to a different problem \u2014 paste this box back to me either way and I'll dig in."
        )

# --------------------------------------------------------------------------
# Inline "next release" ticker
# --------------------------------------------------------------------------
upcoming = [e for e in filtered if e["datetime"]]


def _events_payload(evts: list[dict]) -> str:
    payload = [
        {
            "id": e["id"],
            "iso": e["datetime"].isoformat(),
            "currency": e["currency"],
            "event": e["event"],
            "impact": e["impact"],
            "actual": "" if e["actual"] in (None, "") else str(e["actual"]),
            "forecast": "" if e["forecast"] in (None, "") else str(e["forecast"]),
            "previous": "" if e["previous"] in (None, "") else str(e["previous"]),
            "revised": e["revised"],
        }
        for e in evts
    ]
    return json.dumps(payload)


next_event = None
for e in upcoming:
    if e["datetime"]:
        next_event = e
        break

if next_event:
    NEXT_HTML = f"""
    <div style="font-family:'IBM Plex Mono',monospace; font-size:0.8rem; color:{GOLD};
         text-align:right; padding:2px 4px 8px 4px;">
      <span id="iv-next-label"></span>
    </div>
    <script>
    const nd = {_events_payload([next_event])}[0];
    const target = new Date(nd.iso);
    function tick() {{
        const now = new Date();
        let diff = Math.floor((target - now) / 1000);
        const el = document.getElementById('iv-next-label');
        let cd;
        if (diff <= 0 && diff > -120) {{ cd = '\u25CF LIVE NOW'; }}
        else if (diff <= -120) {{ cd = 'Released \u2014 check FF'; }}
        else {{
            const h = Math.floor(diff / 3600);
            const m = Math.floor((diff % 3600) / 60);
            const s = diff % 60;
            cd = (h > 0 ? h + 'h ' : '') + String(m).padStart(2,'0') + 'm ' + String(s).padStart(2,'0') + 's';
        }}
        el.innerHTML = 'Next: ' + nd.currency + ' \u2014 ' + nd.event + '&nbsp;&nbsp;in&nbsp;' + cd;
    }}
    setInterval(tick, 1000);
    tick();
    </script>
    """
    st.iframe(NEXT_HTML, height=34)

# --------------------------------------------------------------------------
# Calendar table
# --------------------------------------------------------------------------
impact_color_map = {"High": RED, "Medium": ORANGE, "Low": YELLOW, "Holiday": MUTED}

payload = _events_payload(filtered)
TABLE_HTML = f"""
<style>
  .iv-table-wrap {{ font-family:'IBM Plex Sans',sans-serif; color:{IVORY}; }}
  table.iv-cal {{ width:100%; border-collapse:collapse; font-size:0.86rem; }}
  table.iv-cal thead th {{
      text-align:left; font-family:'IBM Plex Mono',monospace; font-size:0.68rem;
      letter-spacing:0.08em; text-transform:uppercase; color:{GOLD};
      border-bottom:1px solid rgba(201,162,75,0.35); padding:8px 10px;
  }}
  table.iv-cal tbody td {{
      padding:8px 10px; border-bottom:1px solid rgba(244,239,227,0.07); vertical-align:middle;
  }}
  table.iv-cal tbody tr:hover {{ background:rgba(201,162,75,0.06); }}
  table.iv-cal a {{ color:{IVORY}; text-decoration:none; border-bottom:1px dotted rgba(244,239,227,0.4); }}
  table.iv-cal a:hover {{ color:{GOLD}; border-bottom-color:{GOLD}; }}
  .iv-check-link {{ color:{GOLD} !important; font-family:'IBM Plex Mono',monospace; font-size:0.76rem; border-bottom:none !important; }}
  .iv-impact-sq {{ display:inline-block; width:10px; height:10px; border-radius:2px; }}
  .iv-time {{ font-family:'IBM Plex Mono',monospace; color:{IVORY}; white-space:nowrap; }}
  .iv-flash {{ animation: ivflash 2.5s ease-out 1; }}
  @keyframes ivflash {{
      0% {{ background-color: rgba(201,162,75,0.55); }}
      100% {{ background-color: transparent; }}
  }}
  .iv-imminent td:first-child {{ box-shadow: inset 3px 0 0 {ORANGE}; }}
  .iv-live td:first-child {{ box-shadow: inset 3px 0 0 {RED}; }}
</style>
<div class="iv-table-wrap">
<table class="iv-cal">
  <thead>
    <tr>
      <th style="width:9%"><span id="iv-clock-header">--:--</span></th>
      <th style="width:8%">Currency</th>
      <th style="width:6%">Impact</th>
      <th>Event</th>
      <th style="width:12%">Actual</th>
      <th style="width:10%">Forecast</th>
      <th style="width:10%">Previous</th>
    </tr>
  </thead>
  <tbody id="iv-cal-body"></tbody>
</table>
<div id="iv-empty" style="padding:20px; color:{MUTED}; font-style:italic;"></div>
</div>
<script>
const ivEvents = {payload};
const dayUrl = {json.dumps(day_url)};
const tzOffsetHours = {tz_offset_hours};
const impactColor = {{'High': '{RED}', 'Medium': '{ORANGE}', 'Low': '{YELLOW}', 'Holiday': '{MUTED}'}};

function ivPad(n) {{ return n.toString().padStart(2, '0'); }}

function parseNum(v) {{
    if (!v) return null;
    const n = parseFloat(String(v).replace(/[^0-9.\\-]/g, ''));
    return isNaN(n) ? null : n;
}}

function actualColor(actual, forecast) {{
    const a = parseNum(actual), f = parseNum(forecast);
    if (a === null || f === null) return '{IVORY}';
    if (a > f) return '{GREEN}';
    if (a < f) return '{RED}';
    return '{IVORY}';
}}

function fmt12h(dateObj) {{
    const shifted = new Date(dateObj.getTime() + (tzOffsetHours*3600 - dateObj.getTimezoneOffset()*60) * 1000);
    let h = shifted.getHours();
    const ampm = h >= 12 ? 'pm' : 'am';
    h = h % 12; if (h === 0) h = 12;
    return h + ':' + ivPad(shifted.getMinutes()) + ampm;
}}

function renderClockHeader() {{
    const el = document.getElementById('iv-clock-header');
    if (el) el.innerHTML = fmt12h(new Date());
}}

function esc(s) {{
    const d = document.createElement('div');
    d.innerText = s || '';
    return d.innerHTML;
}}

function renderTable() {{
    const body = document.getElementById('iv-cal-body');
    const emptyEl = document.getElementById('iv-empty');
    if (ivEvents.length === 0) {{
        body.innerHTML = '';
        emptyEl.innerHTML = 'No events match the current filters for this day.';
        return;
    }}
    emptyEl.innerHTML = '';
    const now = new Date();
    body.innerHTML = ivEvents.map(function(e) {{
        const dt = new Date(e.iso);
        const diffSec = Math.floor((dt - now) / 1000);
        let rowClass = '';
        if (diffSec <= 0 && diffSec > -300) rowClass = 'iv-live';
        else if (diffSec > 0 && diffSec <= 900) rowClass = 'iv-imminent';
        const flashClass = e.revised ? 'iv-flash' : '';
        const eventCell = '<a href="' + dayUrl + '" target="_blank" rel="noopener">' + esc(e.event) + '</a>';
        const actualCell = e.actual
            ? '<span style="color:' + actualColor(e.actual, e.forecast) + '">' + esc(e.actual) + '</span>'
            : (diffSec <= 0
                ? '<a class="iv-check-link" href="' + dayUrl + '" target="_blank" rel="noopener">Check FF \u2192</a>'
                : '<span style="color:{MUTED}">\u2014</span>');
        return '<tr class="' + rowClass + ' ' + flashClass + '">' +
            '<td class="iv-time">' + fmt12h(dt) + '</td>' +
            '<td>' + esc(e.currency) + '</td>' +
            '<td><span class="iv-impact-sq" style="background:' + impactColor[e.impact] + ';" title="' + e.impact + ' impact"></span></td>' +
            '<td>' + eventCell + '</td>' +
            '<td>' + actualCell + '</td>' +
            '<td>' + esc(e.forecast || '\u2014') + '</td>' +
            '<td>' + esc(e.previous || '\u2014') + '</td>' +
        '</tr>';
    }}).join('');
}}

renderClockHeader();
renderTable();
setInterval(function() {{ renderClockHeader(); renderTable(); }}, 1000);
</script>
"""

table_height = min(760, 90 + 38 * max(len(filtered), 1))
st.iframe(TABLE_HTML, height=table_height)

st.markdown(
    f"<div style='margin-top:14px; font-family:\"IBM Plex Mono\",monospace; font-size:0.72rem; "
    f"color:{MUTED};'>"
    f"<span style='color:{RED};'>&#9632;</span> High&nbsp;&nbsp;"
    f"<span style='color:{ORANGE};'>&#9632;</span> Medium&nbsp;&nbsp;"
    f"<span style='color:{YELLOW};'>&#9632;</span> Low&nbsp;&nbsp;|&nbsp;&nbsp;"
    f"When the live scrape is working, Actual shows the real print (green/red vs "
    f"forecast). When it isn't, click an event or \"Check FF \u2192\" to see it on "
    f"ForexFactory's own page instead.</div>",
    unsafe_allow_html=True,
)
