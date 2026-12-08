"""Shared setup: import app with everything redirected to temp dirs and all network mocked."""
import sys, tempfile, threading, time, json, collections, urllib.parse
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the project folder
import urllib.request
def _no_net(*a, **k):
    raise AssertionError("REAL NETWORK BLOCKED")
urllib.request.urlopen = _no_net  # safety net before app import
import app
TMP = Path(tempfile.mkdtemp(prefix="limits_"))
app.HOMES_FILE = TMP / "homes.json"
app.homes = {}
app.BRAIN_DIR = TMP / "brain"
app.BRAIN = {"places": {}, "words": {}}
app.USERS_DIR = TMP / "users"
app.USAGE_FILE, app.ai_usage = TMP / "ai_usage.json", {}
app.LOG_FILE = TMP / "logs" / "events.jsonl"  # never the real monitor log
app.SETTINGS_FILE = TMP / "settings.json"
app.gemini = lambda s: app.genai.Client(api_key=s["gemini_key"])

calls = collections.Counter()
_lock = threading.Lock()
SLEEP = {"serp": 0.0}

def leg(a, n, d, dt, ar, at):
    return {"airline": a, "flight_number": n, "departure_airport": {"id": d, "time": dt}, "arrival_airport": {"id": ar, "time": at}, "duration": 300}
def flights(n=10, airline="Malaysia Airlines"):
    return [{"price": 400 + i, "total_duration": 340, "flights": [leg(airline, f"MH {i}", "KUL", "2099-01-15 09:00", "PER", "2099-01-15 14:40")]} for i in range(n)]
FLIGHTS = {"best_flights": flights(), "other_flights": [], "search_metadata": {"google_flights_url": "https://example.test/x"}}
def cal_prices(start="2099-01-10", n=30):
    from datetime import date, timedelta
    d = date.fromisoformat(start)
    return {"prices": [{"outbound_date": (d + timedelta(i)).isoformat(), "price": 300 + (i * 37) % 200} for i in range(n)]}
ORGANIC = {"organic_results": [{"title": "T" * 300, "link": "https://ex.test/" + "a" * 300, "snippet": "S" * 2000, "date": "x"} for _ in range(10)]}

def fake_http(url, data=None, timeout=60):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    eng = q.get("engine", ["?"])[0]
    with _lock:
        calls["serp:" + eng] += 1
    if SLEEP["serp"]:
        time.sleep(SLEEP["serp"])
    if eng == "google_flights":
        return FLIGHTS
    if eng == "google_flights_calendar":
        return cal_prices(q["date_range_start"][0])
    if eng == "google":
        return ORGANIC
    raise AssertionError("unexpected url " + url[:60])

sent = []
def fake_tg(token, method, **kw):
    with _lock:
        calls["tg:" + method] += 1
        sent.append((time.perf_counter(), method, kw))
    if method == "getFile":
        return {"file_path": "voice/x.ogg"}
    return {"message_id": 1}

def gem_client(answer=None, text=None, counter_key="gemini"):
    c = mock.MagicMock()
    def gen(**kw):
        with _lock:
            calls[counter_key] += 1
        return mock.Mock(parsed=answer, text=text)
    c.models.generate_content.side_effect = gen
    return c

def patches(gem=None):
    """Context managers: tg, http_json, genai.Client all mocked."""
    import contextlib
    st = contextlib.ExitStack()
    st.enter_context(mock.patch.object(app, "tg", side_effect=fake_tg))
    st.enter_context(mock.patch.object(app, "http_json", side_effect=fake_http))
    st.enter_context(mock.patch.object(app.genai, "Client", return_value=gem or gem_client(app.TripAI())))
    return st

S = dict(app.DEFAULTS, serpapi_key="x", bot_token="t", nearby_days=False)
