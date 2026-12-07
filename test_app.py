"""Run: python test_app.py  (no network, no keys needed)"""
import re
import json, tempfile
from pathlib import Path
from unittest import mock
import app
app.HOMES_FILE = Path(tempfile.mkdtemp()) / "homes.json"  # never the real one
app.homes = {}
app.gemini = lambda s: app.genai.Client(api_key=s["gemini_key"])  # no client cache, so each test can mock Client
app.BRAIN_DIR = Path(tempfile.mkdtemp()) / "brain"  # never the real brain
app.BRAIN = {"places": {}, "words": {}}
app.USERS_DIR = Path(tempfile.mkdtemp()) / "users"  # never the real customer folders

assert app.parse_query("/fly kul per 2099-01-15") == ("KUL", "PER", "2099-01-15", None)
assert app.parse_query("/fly KUL PER 2099-01-15 2099-01-22")[3] == "2099-01-22"
for bad in ("/fly KUL", "/fly KL1 PER 2099-01-15", "/fly KUL PER 2000-01-01", "/fly KUL PER 2099-01-22 2099-01-15"):
    try:
        app.parse_query(bad)
        raise AssertionError(bad)
    except ValueError:
        pass

leg = lambda a, n, d, dt, ar, at: {"airline": a, "flight_number": n,
                                   "departure_airport": {"id": d, "time": dt}, "arrival_airport": {"id": ar, "time": at}}
fake = {"best_flights": [{"price": 890, "total_duration": 340, "flights": [leg("Malaysia Airlines", "MH 125", "KUL", "2099-01-15 09:00", "PER", "2099-01-15 14:40")]}],
        "other_flights": [{"price": 489, "total_duration": 600, "layovers": [{"id": "SIN", "duration": 120}],
                           "flights": [leg("Scoot", "TR 1", "KUL", "2099-01-15 22:00", "SIN", "2099-01-15 23:00"),
                                       leg("Scoot", "TR 2", "SIN", "2099-01-16 01:00", "PER", "2099-01-16 06:00")]}],
        "search_metadata": {"google_flights_url": "https://example.test"}}
s = dict(app.DEFAULTS, serpapi_key="x")
with mock.patch.object(app, "http_json", return_value=fake):
    out = app.search_text("/fly KUL PER 2099-01-15", s)
print(out)
assert out.index("489") < out.index("890"), "cheapest first"
assert "1 stop · 2h00m in SIN" in out and "direct" in out and "22:00 → 06:00 (+1)" in out and "5h40m" in out
assert app.history[0]["cheapest"] == 489

with mock.patch.object(app, "http_json", return_value=fake):
    page = app.results_html(*app.run_search("KUL PER 2099-01-15", s), s)
assert page.index("489 MYR") < page.index("890 MYR") and "tag d" in page and "1 stop · 2h00m in SIN" in page

# free local understanding (today = Monday 7 Dec 2026)
from datetime import date
T = date(2026, 12, 7)
def u(*msgs):
    slots = {}
    for m in msgs:
        app.understand(m, slots, T)
    return slots
assert u("kl to perth 8 dec, back 14 dec") == {"origin": "KUL", "dest": "PER", "out": "2026-12-08", "ret": "2026-12-14"}
assert u("from perth to kl on 2027-01-05 one way") == {"origin": "PER", "dest": "KUL", "out": "2027-01-05", "oneway": True}
assert u("nak pergi perth", "dari kl", "esok", "balik 20/12") == {"dest": "PER", "origin": "KUL", "out": "2026-12-08", "ret": "2026-12-20"}
assert u("KUL PER 5 jan")["out"] == "2027-01-05", "past month rolls to next year"
assert u("perth next friday")["out"] == "2026-12-11"
assert u("bali 3 ogos sehala") == {"dest": "DPS", "out": "2027-08-03", "oneway": True}
assert app.next_question(u("perth")).startswith("Flying to PER. Where are you flying from")
assert app.next_question(u("kl to perth 8 dec")).startswith("Return trip?")
assert app.next_question(u("kl to perth 8 dec one way")) is None
assert not app.understand("hello there", {}, T)

# telegram: plain words -> questions -> search, no AI key needed
sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or {}
with mock.patch.object(app, "http_json", return_value=fake), mock.patch.object(app, "tg", side_effect=fake_tg):
    app.handle("t", {"chat": {"id": 5}, "text": "I want to fly to Perth"}, s)
    assert "Where are you flying from" in sent[-1][1]["text"]
    app.handle("t", {"chat": {"id": 5}, "text": "from KL, 15 jan 2099 one way"}, s)
    assert "489 MYR" in sent[-1][1]["text"] and "reply_markup" in sent[-1][1]
    app.handle("t", {"chat": {"id": 5}, "text": "hi"}, s)
    assert sent[-1][1]["text"].startswith("Hi!")

# Gemini translator: fake Gemini answers with trip JSON; bad values are dropped, good ones fill the trip
def fake_gemini(answer=None, text=None):
    client = mock.Mock()
    client.models.generate_content.return_value = mock.Mock(parsed=answer, text=text)
    return client
s_ai = dict(s, gemini_key="k")
ai = app.TripAI(origin="kul", destination="P3R", depart_date="2099-02-03", return_date="2001-01-01",
                adults=2, children=0, direct_only=True, max_price=900, time_of_day="noon")
slots = {}
with mock.patch.object(app.genai, "Client", return_value=fake_gemini(ai)):
    got, answer = app.ai_understand("我想2月3号去珀斯", slots, s_ai)
assert got and slots == {"origin": "KUL", "out": "2099-02-03", "adults": 2, "direct": True, "max_price": 900}, slots
with mock.patch.object(app.genai, "Client", return_value=fake_gemini(None, '{"reply": "Perth is usually cheapest in May."}')):
    got, answer = app.ai_understand("when is perth cheap?", {}, s_ai)
assert not got and answer == "Perth is usually cheapest in May."

# telegram + Gemini: free brain can't read it -> Gemini fills the trip -> bot asks the rest; message is logged
sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or ({"file_path": "voice/1.oga"} if method == "getFile" else {})
with mock.patch.object(app, "tg", side_effect=fake_tg), \
     mock.patch.object(app.genai, "Client", return_value=fake_gemini(app.TripAI(destination="PER"))):
    app.handle("t", {"chat": {"id": 77}, "text": "saya mahu ke 珀斯"}, s_ai)
assert "Flying to PER. Where are you flying from" in sent[-1][1]["text"], sent[-1]
assert app.unknown[0]["text"] == "saya mahu ke 珀斯" and app.unknown[0]["next"] == "sent to Gemini"

# the brain learns: Gemini reads a new place word once, then the free brain knows it (no Gemini next time)
pw = app.TripAI(destination="PER", depart_date="2099-02-03", learned_words=[app.WordMeaning(text="珀斯", means="PER"),
                app.WordMeaning(text="home", means="PER"), app.WordMeaning(text="Bangkok", means="BKK")])
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app.genai, "Client", return_value=fake_gemini(pw)):
    app.handle("t", {"chat": {"id": 80}, "text": "我想2月3号去珀斯"}, s_ai)
assert set(app.BRAIN["places"]) == {"珀斯"} and app.BRAIN["places"]["珀斯"]["code"] == "PER", app.BRAIN
assert app.unknown[0]["next"] == "Gemini understood · learned 珀斯 → PER"
assert json.loads((app.BRAIN_DIR / "places.json").read_text("utf-8"))["珀斯"]["code"] == "PER", "saved in brain/"
no_ai = mock.Mock(side_effect=AssertionError("Gemini must not be called"))
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app.genai, "Client", no_ai):
    app.handle("t", {"chat": {"id": 81}, "text": "nak pergi 珀斯"}, s_ai)
assert "Flying to PER" in sent[-1][1]["text"], sent[-1]
# a known date but an unknown foreign place still goes to Gemini (it used to stop at "where to?")
with mock.patch.object(app, "tg", side_effect=fake_tg), \
     mock.patch.object(app.genai, "Client", return_value=fake_gemini(app.TripAI(destination="BKK", learned_words=[app.WordMeaning(text="曼谷", means="BKK")]))):
    app.handle("t", {"chat": {"id": 82}, "text": "esok ke 曼谷"}, s_ai)
assert app.trips[82]["dest"] == "BKK" and "曼谷" in app.BRAIN["places"]
for word, code in (("15 jan", "PER"), ("perth", "PER"), ("xx", "ZZZ"), ("to", "PER"), ("<b>", "PER")):
    assert app.learn(word, code, "you") is None, word
assert app.learn("KL Sentral", "kul", "you") == "kl sentral" and app.understand("kl sentral to perth", {}, T)
app.forget("kl sentral")
assert "kl sentral" not in app.BRAIN["places"]
# it learns any trip word, not only places: Gemini explains "单程/明天/回来", the free brain uses them next time
today = app.date.today()
tmr = (today + app.timedelta(days=1)).isoformat()
ai = app.TripAI(destination="PER", depart_date=tmr, one_way=True, learned_words=[
    app.WordMeaning(text="单程", means="one way"), app.WordMeaning(text="明天", means="tomorrow"),
    app.WordMeaning(text="直飞", means="direct"),  # Gemini didn't set direct_only: disagrees, so not learned
    app.WordMeaning(text="早上", means="lunch"),  # not a meaning we know: not learned
    app.WordMeaning(text="去", means="ignore")])  # filler in another script: learned, so it stops calling Gemini
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app.genai, "Client", return_value=fake_gemini(ai)):
    app.handle("t", {"chat": {"id": 84}, "text": "明天 单程 直飞 早上 去珀斯"}, s_ai)
assert set(app.BRAIN["words"]) == {"单程", "明天", "去"}, app.BRAIN["words"]
assert app.unknown[0]["next"] == "Gemini understood · learned 单程 → one way, 明天 → tomorrow, 去 → ignore"
assert not app.unexplained_foreign("明天 单程 去珀斯") and app.unexplained_foreign("明天 我想 去珀斯")
assert app.learn("please", "ignore", "you") is None
assert json.loads((app.BRAIN_DIR / "words.json").read_text("utf-8"))["单程"]["means"] == "one way"
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app, "http_json", return_value=fake), \
     mock.patch.object(app.genai, "Client", no_ai):
    app.handle("t", {"chat": {"id": 85}, "text": "kl 明天 单程 珀斯"}, s_ai)  # all learned: no Gemini needed
assert app.trips[85] == {"origin": "KUL", "dest": "PER", "out": tmr, "oneway": True, "done": True}, app.trips[85]
assert app.understand("nak balik 回来 5 jan", {"out": "2027-01-01"}, T) and app.learn("回来", "back", "you") == "回来"
assert app.understand("回来 5 jan", sl := {"out": "2026-12-20", "dest": "PER"}, T) and sl["ret"] == "2027-01-05"
assert app.learn("一周", "7 days", "you") == "一周" and app.understand("kl to perth 8 dec 一周", sl := {}, T) and sl["ret"] == "2026-12-15"
assert app.learn("xyz", "fly me", "you") is None and app.learn("esok", "tomorrow", "you") is None
app.forget("一周")
assert "一周" not in app.BRAIN["words"]
# free tier limit: a friendly message, not a raw error
limited = mock.Mock()
limited.models.generate_content.side_effect = app.genai_errors.ClientError(429, {"error": {"message": "quota"}})
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app.genai, "Client", return_value=limited):
    app.handle("t", {"chat": {"id": 83}, "text": "zzz qqq"}, s_ai)
assert "free AI limit" in sent[-1][1]["text"], sent[-1]
limited.models.generate_content.side_effect = app.genai_errors.ServerError(503, {"error": {"message": "high demand"}})
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app.genai, "Client", return_value=limited):
    app.handle("t", {"chat": {"id": 83}, "text": "zzz qqq"}, s_ai)
assert "AI helper is busy" in sent[-1][1]["text"], sent[-1]

# voice note: no key -> asks to type; with key -> transcribed, then the free brain searches
with mock.patch.object(app, "tg", side_effect=fake_tg):
    app.handle("t", {"chat": {"id": 78}, "voice": {"file_id": "f", "duration": 4}}, s)
assert "Voice messages need the Gemini key" in sent[-1][1]["text"]
heard = mock.Mock(parsed=None, text="dari KL ke Perth 15 jan 2099 sehala")
voice_client = mock.Mock()
voice_client.models.generate_content.return_value = heard
audio = mock.MagicMock()
audio.__enter__.return_value.read.return_value = b"OggS..."
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app, "http_json", return_value=fake), \
     mock.patch.object(app.genai, "Client", return_value=voice_client), \
     mock.patch.object(app.urllib.request, "urlopen", return_value=audio):
    app.handle("t", {"chat": {"id": 79}, "voice": {"file_id": "f", "duration": 4, "mime_type": "audio/ogg"}}, s_ai)
assert sent[-1][1]["text"].startswith("🎤 I heard: dari KL ke Perth") and "489 MYR" in sent[-1][1]["text"]
assert sent[-1][1]["parse_mode"] == "HTML" and "reply_markup" in sent[-1][1]

# telegram: /fly reply carries option buttons; tapping one shows legs + layover
fake["other_flights"][0]["layovers"] = [{"id": "SIN", "name": "Changi Airport", "duration": 120, "overnight": True}]
sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or {}
with mock.patch.object(app, "http_json", return_value=fake), mock.patch.object(app, "tg", side_effect=fake_tg):
    app.handle("t", {"chat": {"id": 9}, "text": "/fly KUL PER 2099-01-15"}, s)
    msg = sent[-1][1]
    buttons = msg["reply_markup"]["inline_keyboard"]
    tap0 = buttons[0][0]["callback_data"]
    assert buttons[0][0]["text"] == "1 · 489 MYR" and re.fullmatch(r"d\d+:0", tap0) and len(buttons[0]) == 2
    assert msg["parse_mode"] == "HTML" and "<b>1. 489 MYR</b> · Scoot" in msg["text"]
    assert "2h00m in SIN (overnight)" in msg["text"] and "Fastest: 5h40m with Malaysia Airlines" in msg["text"]
    assert 'href="https://example.test"' in msg["text"] and "Thu 15 Jan 2099, one way" in msg["text"]
    app.handle_button("t", {"id": "q", "message": {"chat": {"id": 9}}, "data": tap0}, s)
    detail = sent[-1][1]["text"]
    print(detail)
    assert "Layover 2h00m</b> in Changi Airport (SIN) · overnight" in detail and "Fri 16 Jan, 01:00" in detail and "TR 2" in detail
    app.handle_button("t", {"id": "q", "message": {"chat": {"id": 1}}, "data": tap0}, s)
    assert "expired" in sent[-1][1]["text"], "another chat cannot open this chat's search"
# ---------- edge-case probes (Dec 2026). Passing behaviour is asserted; open bugs go in KNOWN_BUGS ----------
import re
KNOWN_BUGS = []
def bug(name, present):
    if present:
        KNOWN_BUGS.append(name)

# understand(): behaviours that already work
assert u("dari kl ke bali 3 ogos sehala") == {"origin": "KUL", "dest": "DPS", "out": "2027-08-03", "oneway": True}
assert u("kl - perth 2/1 to 5/1") == {"origin": "KUL", "dest": "PER", "out": "2027-01-02", "ret": "2027-01-05"}
assert u("perth next friday back sunday") == {"dest": "PER", "out": "2026-12-11", "ret": "2026-12-13"}
assert u("I'm in KL, going Perth on 25 dec for 1 week") == {"origin": "KUL", "dest": "PER", "out": "2026-12-25", "days": 7, "ret": "2027-01-01"}
assert u("KL TO PERTH 8 DEC depart 21:55 2 adults") == {"origin": "KUL", "dest": "PER", "out": "2026-12-08", "adults": 2}, "times/counts are not dates"
assert u("kl to perth 31/2") == {"origin": "KUL", "dest": "PER"}, "invalid date ignored, no crash"
assert u("kl perth 28 dec - 3 jan")["ret"] == "2027-01-03"

# understand(): open bugs
bug("'per person' is read as Perth (PER) and overwrites origin", u("kl to bali 8 dec one way, price per person").get("origin") != "KUL")
bug("repeating a city in a later message overwrites origin (KUL->PER becomes PER->PER)", u("kl to perth 8 dec", "perth next friday").get("origin") != "KUL")
bug("date range '2-5 jan' loses the 2: out should be 2 Jan, ret 5 Jan", u("kl to perth 2-5 jan").get("out") != "2027-01-02")
bug("dotted time 'at 10.12' is read as 10 Dec return date", "ret" in u("kl to perth 8 dec at 10.12"))
bug("'1.5 hours' is read as 1 May", "out" in u("kl perth 1.5 hours layover max"))
bug("'2 separate tickets' is read as 2 Sep (month prefix match)", "out" in u("kl to perth 2 separate tickets"))
bug("weekday return is counted from today, not from departure (back thursday < out friday)",
    (lambda x: x["ret"] < x["out"])(u("perth next friday back thursday")))
bug("typo dest 'kl to prth' makes KL the destination", u("kl to prth 8 dec").get("dest") == "KUL")
try:
    app.parse_query("/fly KUL KUL 2099-01-15")
    bug("parse_query accepts the same origin and destination", True)
except ValueError:
    pass

# formatting: open bugs
west = {"price": 1, "total_duration": 600, "flights": [leg("United", "UA 1", "SYD", "2099-01-17 10:00", "HNL", "2099-01-16 22:00")]}
bug("arriving the previous calendar day shows '(+-1)'", "(+-1)" in app.option_parts(west, "MYR")["times"])
nodur = {"price": 450, "flights": [leg("Jetstar", "JQ 1", "KUL", "2099-01-15 06:00", "PER", "2099-01-15 11:00")]}
bug("missing total_duration shows '0h00m' instead of n/a", app.option_parts(nodur, "MYR")["dur"] == "0h00m")
nolay = {"price": 300, "total_duration": 700, "flights": [leg("Scoot", "TR 1", "KUL", "2099-01-15 06:00", "SIN", "2099-01-15 07:00"),
                                                          leg("Scoot", "TR 2", "SIN", "2099-01-15 12:00", "PER", "2099-01-15 17:40")]}
bug("2 legs but no 'layovers' key is shown as direct", app.option_parts(nolay, "MYR")["stops"] == "direct")
twostop = {"price": 250, "total_duration": 3000, "layovers": [{"id": "SIN", "duration": 120}, {"id": "CGK"}],
           "flights": [leg("A", "1", "KUL", "2099-01-15 06:00", "SIN", "2099-01-15 07:00"), leg("B", "2", "SIN", "2099-01-15 09:00", "CGK", "2099-01-15 10:00"),
                       leg("C", "3", "CGK", "2099-01-16 09:00", "PER", "2099-01-17 04:00")]}
assert app.option_parts(twostop, "MYR")["times"] == "06:00 → 04:00 (+2)" and app.option_parts(twostop, "MYR")["stops"].startswith("2 stops")
bug("layover without duration renders '<b>Layover </b>'", "Layover </b>" in app.details_text(twostop, "MYR", "", None))
bug("one result says '1 options'", "1 options" in app.tg_results("T", [nodur], "", None, s))

# formatting: HTML escaping and Telegram keyboard rules hold
amp = {"price": 512, "total_duration": 900, "layovers": [{"id": "SIN", "name": "Changi <T1>", "duration": 60}],
       "flights": [leg("AirAsia & <X>", "AK 1", "KUL", "2099-01-15 22:00", "SIN", "2099-01-15 23:00"), leg("Qantas", "QF 2", "SIN", "2099-01-16 00:00", "PER", "2099-01-16 05:00")]}
t = app.tg_results("<b>trip</b>", [amp], "https://x?a=1&b=2", None, s) + app.details_text(amp, "MYR", "https://x?a=1&b=2", None)
assert "AirAsia &amp; &lt;X&gt;" in t and "Changi &lt;T1&gt;" in t and "<b>trip</b>" not in t and "a=1&amp;b=2" in t
kb = app.option_buttons([amp, nodur] * 10, "MYR", 123456789)["inline_keyboard"]
assert all(b["text"] and len(b["callback_data"].encode()) <= 64 for r in kb for b in r) and all(len(r) <= 2 for r in kb)
h = app.results_html("<script>", [amp], 'x" onclick="y', None, s)
assert "<script>" not in h and '" onclick' not in h and "&lt;X&gt;" in h

# telegram flow
sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or {}
meta = {"search_metadata": {"google_flights_url": "https://g.test"}}
with mock.patch.object(app, "tg", side_effect=fake_tg):
    with mock.patch.object(app, "http_json", return_value=dict(meta, best_flights=[nodur])):
        app.handle("t", {"chat": {"id": 300}, "text": "/fly KUL PER 2099-01-15"}, s)
    first_tap = sent[-1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    with mock.patch.object(app, "http_json", return_value=dict(meta, best_flights=[amp])):
        app.handle("t", {"chat": {"id": 300}, "text": "/fly KUL SIN 2099-01-15"}, s)
    for data in ("dX", "d99", "", "d"):
        app.handle_button("t", {"id": "q", "message": {"chat": {"id": 300}}, "data": data}, s)
        assert "expired" in sent[-1][1]["text"], data
    app.handle_button("t", {"id": "q", "message": {"chat": {"id": 300}}, "data": "d-1"}, s)
    bug("button data 'd-1' shows the last option instead of 'expired'", "expired" not in sent[-1][1]["text"])
    app.handle_button("t", {"id": "q", "message": {"chat": {"id": 300}}, "data": first_tap}, s)  # tapped on the first (Jetstar) message
    bug("a button on an older results message shows the newer search's flight (last[] is per chat, not per message)",
        "AirAsia" in sent[-1][1]["text"])
    with mock.patch.object(app, "http_json", return_value={"error": "Google Flights hasn't returned any results for this query."}):
        app.handle("t", {"chat": {"id": 300}, "text": "/fly KUL PER 2099-01-15"}, s)
    assert "No flights found" in sent[-1][1]["text"] and "reply_markup" not in sent[-1][1], "SerpApi 'no results' is not an error"
    with mock.patch.object(app, "http_json", return_value=dict(meta)):
        app.handle("t", {"chat": {"id": 300}, "text": "/fly KUL PER 2099-01-15"}, s)
    assert "No flights found" in sent[-1][1]["text"] and "reply_markup" not in sent[-1][1]
    app.handle("t", {"chat": {"id": 300}, "text": "/fly KUL PER 2099-1-5"}, s)
    bug("/fly with a bad date shows Python's raw 'Invalid isoformat string' error", "isoformat" in sent[-1][1]["text"])
    app.handle("t", {"chat": {"id": 301}, "text": "hi"}, dict(s, allowed_chat_ids="1, 2"))
    assert sent[-1][1]["text"] == "Not allowed. Your chat ID is 301."
    with mock.patch.object(app, "http_json", return_value=dict(meta, best_flights=[nodur])):
        app.handle("t", {"chat": {"id": 302}, "text": "perth next friday back thursday"}, s)
        app.handle("t", {"chat": {"id": 302}, "text": "from kl"}, s)
    bug("trip slots are forgotten when the search fails (user must start over)", "return after departure" in sent[-1][1]["text"] and 302 not in app.trips)
    n = len(sent)
    noair = {"price": 1, "flights": [{"departure_airport": {"id": "KUL", "time": "2099-01-15 06:00"}, "arrival_airport": {"id": "PER", "time": "2099-01-15 11:00"}}]}
    try:
        with mock.patch.object(app, "http_json", return_value=dict(meta, best_flights=[noair])):
            app.handle("t", {"chat": {"id": 303}, "text": "/fly KUL PER 2099-01-15"}, s)
    except KeyError:
        pass
    bug("an option without 'airline' (or a layover without 'id') crashes handle() outside its try: no reply sent",
        sent[-1][0] != "sendMessage" or len(sent) == n + 1)
    broken = 0
    for pad in range(0, 400, 7):  # long airline names, 20 results: where does reply[:4000] land?
        big = dict(twostop, flights=[dict(l, airline="Air & Co" + "x" * pad) for l in twostop["flights"]])
        msg_html = app.tg_results("x", [big] * 20, "https://www.google.com/travel/flights?" + "t" * 300, None, dict(s, max_results=20))
        broken += len(msg_html) > 4096 or msg_html.count("<b>") != msg_html.count("</b>") or "Tap a number" not in msg_html
    bug("Telegram results can exceed 4096 chars or lose the footer", broken > 0)

assert u("kl to perth", "bali") == {"origin": "KUL", "dest": "DPS"}, "a new lone city changes the destination"
assert u("KUL PER 8 dec")["dest"] == "PER" and "dest" not in u("price per pax"), "codes only in CAPITALS"
assert "origin" not in u("my e-mel is x"), "'e-mel' (email) is not Melbourne"


# ---------- brain upgrade (Dec 2026): typos, world cities, trip length, preferences, home airport ----------
assert u("kl to prth 8 dec")["dest"] == "PER" and u("dari kl ke bangkock esok")["dest"] == "BKK", "typo fixer"
assert u("fly to Paris 3 mar")["dest"] == "CDG" and u("from KL to Doha")["dest"] == "DOH", "world cities"
assert u("I want to go Hanoi")["dest"] == "HAN" and u("pergi istanbul")["dest"] == "IST"
assert "dest" not in u("a nice flight please") and "dest" not in u("want to book a ticket"), "words are not cities"
assert u("kl to perth 8 dec for 5 days")["ret"] == "2026-12-13"
assert u("kl perth 8 dec seminggu")["ret"] == "2026-12-15" and u("kl perth 8 dec 2 weeks")["ret"] == "2026-12-22"
assert u("perth for 3 malam", "dari kl", "esok")["ret"] == "2026-12-11", "length is used once the date comes"
wk = u("kl to perth this weekend")
assert (wk["out"], wk["ret"]) == ("2026-12-11", "2026-12-13"), wk
p = u("kl to perth 8 dec one way, direct only, 2 adults 1 child, under rm2k, morning")
assert {k: p.get(k) for k in ("direct", "adults", "children", "max_price", "time")} == \
    {"direct": True, "adults": 2, "children": 1, "max_price": 2000, "time": "morning"}, p
assert "time" not in u("kl perth 8 dec 3 malam"), "'3 malam' = 3 nights, not night time"
assert u("nak flight malam ke perth")["time"] == "evening"
assert app.understand("2 adults", {}, T), "preferences alone count as understood"

# filters + labels (fixture: Scoot 489 22:00 1 stop, MAS 890 09:00 direct)
fake["other_flights"][0]["flights"][0]["departure_airport"]["time"] = "2099-01-15 22:00"
with mock.patch.object(app, "http_json", return_value=fake):
    trip, opts, _, _ = app.run_search("KUL PER 2099-01-15", s, {"direct": True, "adults": 2})
    assert [o["price"] for o in opts] == [890] and "2 adults, direct only" in trip
    assert app.http_json.call_args[0][0].count("adults=2") == 1, "passengers go to Google Flights"
    assert [o["price"] for o in app.run_search("KUL PER 2099-01-15", s, {"time": "evening"})[1]] == [489]
    try:
        app.run_search("KUL PER 2099-01-15", s, {"max_price": 100})
        raise AssertionError("no flight under 100 should explain itself")
    except ValueError as e:
        assert "2 flights found, but none match: under 100 MYR" in str(e)

# home airport: remembered after a search, used next time, /home sets it
sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or {}
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app, "http_json", return_value=fake):
    app.handle("t", {"chat": {"id": 501}, "text": "kl to perth 15 jan 2099 one way"}, s)
    assert app.homes["501"] == "KUL"
    app.handle("t", {"chat": {"id": 501}, "text": "/reset"}, s)
    app.handle("t", {"chat": {"id": 501}, "text": "perth 16 jan 2099 sehala"}, s)
    assert "your usual airport" in sent[-1][1]["text"] and "489 MYR" in sent[-1][1]["text"]
    app.handle("t", {"chat": {"id": 502}, "text": "/home pen"}, s)
    assert app.homes["502"] == "PEN" and "PEN" in sent[-1][1]["text"]
    app.handle("t", {"chat": {"id": 503}, "text": "blah blah"}, s)
    assert app.unknown[0] == {"time": app.unknown[0]["time"], "text": "blah blah", "next": "help shown"}
assert json.loads(app.HOMES_FILE.read_text("utf-8"))["502"] == "PEN", "saved to the (test) homes file"

# the bot remembers the last trip: follow-ups change it instead of starting over
sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or {}
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app, "http_json", return_value=fake):
    msg = lambda t: app.handle("t", {"chat": {"id": 601}, "text": t, "from": {"first_name": "Ali", "username": "ali_k", "language_code": "ms"}}, s)
    msg("kl to perth 23 jan 2099 one way")
    msg("return back on 23 feb 2099")
    assert app.trips[601]["ret"] == "2099-02-23" and app.trips[601]["out"] == "2099-01-23", app.trips[601]
    assert "489 MYR" in sent[-1][1]["text"], "searched again with the return date"
    msg("what about bangkok")
    assert app.trips[601]["dest"] == "BKK" and app.trips[601]["ret"] == "2099-02-23"
    msg("1 mar 2099")  # new departure: return asked again
    assert app.trips[601]["out"] == "2099-03-01" and "ret" not in app.trips[601] and "Return trip?" in sent[-1][1]["text"]
    msg("kul")  # repeating the origin must not make it the destination
    assert app.trips[601]["dest"] == "BKK"
    msg("10 mar 2099")
    assert app.trips[601]["ret"] == "2099-03-10"
assert u("return back on 23 feb") == {"ret": "2027-02-23"}, "a return date is never read as the departure"
assert u("perth", "back 20 dec", "10 dec") == {"dest": "PER", "ret": "2026-12-20", "out": "2026-12-10"}

# every chat gets its own folder; the dashboard lists customers and shows their chat, escaped
p = json.loads((app.USERS_DIR / "601" / "profile.json").read_text("utf-8"))
assert p["name"] == "Ali" and p["username"] == "ali_k" and p["language"] == "ms" and p["messages"] == 6
chat = app.load_chat(601)
assert chat[0] == {"time": chat[0]["time"], "who": "user", "text": "kl to perth 23 jan 2099 one way"}
assert chat[1]["who"] == "bot" and "489 MYR" in chat[1]["text"] and "<b>" not in chat[1]["text"]
app.log_chat(601, "user", "<img src=x>")
assert "&lt;img" in app.user_page("601") and "<img src=x>" not in app.user_page("601") and "@ali_k" in app.user_page("601")

# dashboard lists not-understood messages, escaped
app.unknown.insert(0, {"time": "now", "text": "<script>x</script>", "next": "help shown"})
d = app.Dashboard.__new__(app.Dashboard)
d.wfile, d.send_response, d.send_header, d.end_headers = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
with mock.patch.object(app, "load_settings", return_value=s):
    d.page()
page_html = d.wfile.write.call_args[0][0].decode()
assert "Brain: learned words" in page_html and "珀斯" in page_html
assert "Open chat" in page_html and "ali_k" in page_html
assert "Messages the bot didn't understand" in page_html and "&lt;script&gt;x" in page_html and "<script>x" not in page_html

# every bug the test agent found is fixed: if one comes back, the test run fails
assert not KNOWN_BUGS, "REGRESSIONS:\n- " + "\n- ".join(KNOWN_BUGS)
print("OK")
