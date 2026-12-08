import re, html, urllib.error, io
from common import *
from unittest import mock
def vis(t, h=True):  # Telegram counts the text after HTML parsing, in UTF-16 units
    t = html.unescape(re.sub(r"<[^>]+>", "", t)) if h else t
    return len(t.encode("utf-16-le")) // 2
def cbmax(markup):
    return max((len(b["callback_data"].encode()) for row in markup["inline_keyboard"] for b in row), default=0), sum(len(r) for r in markup["inline_keyboard"])
s20 = dict(S, max_results=20)
L = lambda a, n, d, ar, name: {"airline": a, "flight_number": n, "airplane": "Airbus A350-900 XWB", "travel_class": "Premium economy", "legroom": "31 in",
    "departure_airport": {"id": d, "name": name, "time": "2099-01-15 09:00"}, "arrival_airport": {"id": ar, "name": name, "time": "2099-01-16 14:40"}, "duration": 300}
nm = "Sultan Abdul Aziz Shah International Airport Terminal 2 (Skypark)"
big = {"price": 123456, "total_duration": 3000, "layovers": [{"id": "SIN", "name": nm, "duration": 120, "overnight": True}] * 5,
       "flights": [L(f"Airline Number {k} Long Name Berhad", f"XX {k}", "KUL", "PER", nm) for k in range(6)]}
opts = [dict(big, price=100000 + i) for i in range(20)]
r = app.tg_results("KUL → PER · Fri 15 Jan 2099, one way · 2 adults, direct only", opts, "https://g.test/" + "x" * 2000, None, s20)
print("results (20 opts, 6 legs, 6 airlines each):", vis(r), "UTF-16 chars; shown", len(app.shown_options(opts, s20)))
one = [dict(big, flights=[L("A" * 3000, "X", "KUL", "PER", nm)])]
print("results with one option whose airline name is 3000 chars:", vis(app.tg_results("t", one, "", None, s20)))
print("details_text 6 legs, long names:", vis(app.details_text(big, "MYR", "https://g.test/x", "2099-01-20")))
found = [(f"2099-01-{d:02d}", "2099-01-25", 9999999) for d in range(1, 29)]
print("calendar_text:", vis(app.calendar_text("KUL", "PER", "2099-01-01", "2099-02-28", found, 5, {"adults": 9, "children": 8, "direct": True, "time": "evening", "max_price": 10**12}, "MYR")))
tip, pick = app.nearby_tip("2099-01-15", [{"price": 10**9}], found, "MYR"); print("nearby tip:", vis(tip, False))
print("HELP:", vis(app.HELP, False))
# promo with long web snippets (with and without Gemini)
for gem, label in ((gem_client(app.Promos(items=[app.Promo(index=i, line="🔥" * 500) for i in range(10)])), "Gemini lines (emoji)"), (None, "no Gemini")):
    s = dict(S, gemini_key="k" if gem else "")
    with patches(gem=gem):
        b = {}; t, _ = app.promo_reply(1, {"origin": "KUL", "dest": "PER"}, s, b)
    print(f"promo ({label}):", vis(t), "| buttons max cb bytes / count", cbmax(b["reply_markup"]))
# plain reply from Gemini truncated at [:4000] code points
for ch, lab in (("a", "ASCII"), ("😀", "emoji")):
    sent.clear()
    with patches(gem=gem_client(app.TripAI(reply=ch * 10000))):
        app.handle("t", {"chat": {"id": 7}, "text": "zzqq blorp"}, dict(S, gemini_key="k"))
    t = [kw for _, m, kw in sent if m == "sendMessage"][-1]["text"]
    print(f"Gemini reply 10000 {lab} -> sent {vis(t, False)} UTF-16 units ({'OVER 4096' if vis(t, False) > 4096 else 'ok'})")
# voice transcript loop + HTML results: heard is not truncated
vc = mock.MagicMock()
vc.models.generate_content.side_effect = lambda **kw: mock.Mock(parsed=None, text="kl to perth 15 jan 2099 one way " + "la " * 1500) if isinstance(kw["contents"], list) else mock.Mock(parsed=app.TripAI(), text=None)
AUD = mock.MagicMock(); AUD.__enter__.return_value.read.return_value = b"OggS"
sent.clear()
with patches(gem=vc), mock.patch.object(app.urllib.request, "urlopen", return_value=AUD):
    app.handle("t", {"chat": {"id": 8}, "voice": {"file_id": "f", "duration": 50}}, dict(S, gemini_key="k"))
t = [kw for _, m, kw in sent if m == "sendMessage"][-1]
print("voice: 4.5k-char transcript + results ->", vis(t["text"]), "UTF-16 chars, parse_mode", t.get("parse_mode"))
# callback data sizes
print("option buttons cb bytes at sid=10**12, 20 opts:", cbmax(app.option_buttons(opts, "MYR", 10**12)))
print("calendar buttons cb bytes:", cbmax(app.calendar_buttons("KUL", "PER", found)))
# Telegram errors in send()
def err(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"ok":false,"parameters":{"retry_after":5}}'))
for method, code in (("sendMessage", 429), ("sendMessage", 400), ("sendChatAction", 429)):
    sent.clear(); calls.clear()
    def ftg(token, m, **kw):
        calls["tg:" + m] += 1
        if m == method: raise err(code)
        sent.append((0, m, kw)); return {}
    with mock.patch.object(app, "tg", side_effect=ftg), mock.patch.object(app, "http_json", side_effect=fake_http):
        app.dispatch(55, lambda: app.handle("t", {"chat": {"id": 55}, "text": "kl to perth 15 jan 2099 one way"}, S))
        app.dispatch(55, lambda: app.handle("t", {"chat": {"id": 55}, "text": "/help"}, S))
        import time; time.sleep(1.5)
    log = (app.USERS_DIR / "55" / "chat.jsonl").read_text("utf-8").count('"who": "bot"')
    print(f"{method} raises HTTP {code}: sendMessage attempts={calls['tg:sendMessage']}, delivered={sum(1 for _, m, _k in sent if m=='sendMessage')}, serp calls={calls['serp:google_flights']}, bot lines in chat log so far={log}, next msg in queue still handled={not app._queues}")
