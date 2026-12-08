"""Make the README pictures (assets/chat.png, assets/dashboard.png) from the real app code with demo data.
No real keys, users or network: everything runs in a temp folder with fake flights. Needs Microsoft Edge.
Run:  python tools/make_screenshots.py"""
import html, json, re, subprocess, sys, tempfile, threading, time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "assets"
tmp = Path(tempfile.mkdtemp())
app.SETTINGS_FILE = tmp / "settings.json"
app.SETTINGS_FILE.write_text(json.dumps({"bot_token": "demo", "serpapi_key": "demo", "gemini_key": "demo"}), "utf-8")
app.HOMES_FILE, app.USERS_DIR, app.BRAIN_DIR = tmp / "homes.json", tmp / "users", tmp / "brain"
app.USAGE_FILE, app.ai_usage = tmp / "ai_usage.json", {}
app.LOG_FILE = tmp / "logs" / "events.jsonl"  # never the real monitor log
from datetime import date as _d
app.ai_usage = {_d.today().isoformat(): {  # demo numbers for the dashboard's "Gemini use today"
    "gemini-3.5-flash-lite": {"calls": 42, "tokens": 18230, "failed": 0, "last_used": "14:05"},
    "gemini-4-hydrogen": {"calls": 3, "tokens": 4100, "failed": 1, "last_used": "13:50", "last_error": "503 at 12:10"},
    "gemini-3.1-flash-lite": {"calls": 5, "tokens": 2210, "failed": 0, "last_used": "12:11"}}}
app.homes, app.BRAIN = {}, {"places": {}, "words": {}}
app.PORT = 8765
app.status["bot"] = "running as @your_flight_bot"

leg = lambda a, n, d, dt, ar, at, dur: {"airline": a, "flight_number": n, "duration": dur,
                                        "departure_airport": {"id": d, "time": dt}, "arrival_airport": {"id": ar, "time": at}}
flights = {"best_flights": [
    {"price": 404, "total_duration": 345, "flights": [leg("AirAsia", "D7 236", "KUL", "2027-01-20 21:55", "PER", "2027-01-21 03:40", 345)]},
    {"price": 489, "total_duration": 600, "layovers": [{"id": "SIN", "name": "Changi Airport", "duration": 130}],
     "flights": [leg("Scoot", "TR 457", "KUL", "2027-01-20 09:10", "SIN", "2027-01-20 10:20", 70),
                 leg("Scoot", "TR 8", "SIN", "2027-01-20 12:30", "PER", "2027-01-20 17:55", 325)]},
    {"price": 612, "total_duration": 335, "flights": [leg("Batik Air", "OD 125", "KUL", "2027-01-20 08:15", "PER", "2027-01-20 13:50", 335)]},
    {"price": 890, "total_duration": 340, "flights": [leg("Malaysia Airlines", "MH 125", "KUL", "2027-01-20 09:00", "PER", "2027-01-20 14:40", 340)]}],
    "other_flights": [], "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights"}}
cal = {"prices": [{"outbound_date": f"2027-01-{d:02d}", "price": p} for d, p in
                  ((17, 380), (18, 455), (19, 431), (20, 404), (21, 399), (22, 520), (23, 610))]}
web = {"organic_results": [{"title": "Batik Air Year End Sale", "link": "https://example.com/sale",
                            "snippet": "KL to Perth from RM399 one way, travel Jan to Mar", "date": "2 days ago"}]}
promos = app.Promos(items=[app.Promo(index=0, airline="Batik Air", line="Year End Sale: KL → Perth from RM399, travel Jan to Mar")])
china_promos = app.Promos(items=[app.Promo(index=0, airline="AirAsia", line="Big Sale: KL → Guilin from RM299, book by 15 Dec")])
ai = mock.Mock()
ai.models.generate_content.side_effect = lambda **kw: mock.Mock(
    parsed=china_promos if "China" in kw["config"].system_instruction else promos, text=None)
china = {"destinations": [{"name": n, "country": "China", "destination_airport": {"code": c}, "start_date": o, "end_date": r,
                           "flight_price": p, "number_of_stops": 0} for n, c, o, r, p in (
    ("Guilin", "KWL", "2027-01-09", "2027-01-16", 751), ("Shanghai", "PVG", "2027-03-02", "2027-03-11", 822),
    ("Guangzhou", "CAN", "2027-01-07", "2027-01-15", 826), ("Chengdu", "TFU", "2027-04-25", "2027-05-04", 1032))]}


def route(url, *a, **k):
    if "travel_explore" in url:
        return china
    if "calendar" not in url:
        return web if "engine=google&" in url else flights
    start = app.urllib.parse.parse_qs(app.urllib.parse.urlparse(url).query)["date_range_start"][0]
    if start == "2027-01-17":  # the nearby-days check around 20 Jan
        return cal
    d = app.date.fromisoformat(start)  # promo: 3 parts of 2 months, a few prices in each (March is cheapest)
    return {"prices": [{"outbound_date": (d + app.timedelta(days=x)).isoformat(),
                        "price": 420 + (x * 7 % 90) - (150 if (d + app.timedelta(days=x)).month == 3 else 0)}
                       for x in (5, 20, 35, 50)]}

chat, sent = [], []
fake_tg = lambda token, method, **kw: (sent.append(kw), chat.append(("bot", kw))) if method == "sendMessage" else {}
s = dict(app.load_settings(), nearby_days=True)
who = {"first_name": "Aisyah", "username": "aisyah", "language_code": "ms"}
with mock.patch.object(app, "tg", side_effect=fake_tg), mock.patch.object(app, "http_json", side_effect=route), \
     mock.patch.object(app.genai, "Client", return_value=ai):
    for text in ("/start", "KL", "nak pergi Perth 20 jan sehala", "promo to perth", "how about china?"):
        chat.append(("user", {"text": text}))
        app.handle("t", {"chat": {"id": 1001}, "text": text, "from": who}, s)
    for i, (name, user) in enumerate((("Wei Ming", "weiming"), ("Kumar", ""), ("Sarah Lee", "sarahl"))):
        app.log_chat(1002 + i, "user", "hi", {"first_name": name, "username": user, "language_code": ["zh", "ta", "en"][i]})
        app.homes[str(1002 + i)] = ["PEN", "KUL", "SIN"][i]
for w, c in (("吉隆坡", "KUL"), ("珀斯", "PER"), ("曼谷", "BKK")):
    app.learn(w, c, "Gemini study: Chinese")
for w, m in (("单程", "one way"), ("明天", "tomorrow"), ("最便宜", "cheapest")):
    app.learn(w, m, "Gemini")
app.unknown[:] = [{"time": "2027-01-08 10:02", "text": "我想明天单程去珀斯", "next": "Gemini understood · learned 单程 → one way, 明天 → tomorrow"}]


def bubble(kind, kw):
    t = kw["text"]
    body = t if kw.get("parse_mode") else html.escape(t)
    body = body.replace("\n", "<br>")
    keys = "".join("<div class=row>" + "".join(f"<span class=key>{html.escape(b['text'])}</span>" for b in r) + "</div>"
                   for r in (kw.get("reply_markup") or {}).get("inline_keyboard", []))
    return f'<div class="msg {kind}">{body}</div>' + (f'<div class=keys>{keys}</div>' if keys else "")


page = """<!DOCTYPE html><html><head><meta charset=utf-8><style>
body{margin:0;background:#8fb98b url();font:15px/1.45 'Segoe UI',system-ui,sans-serif;color:#0f172a}
.top{background:#fff;padding:12px 18px;font-weight:600;display:flex;gap:10px;align-items:center;border-bottom:1px solid #ddd}
.av{width:36px;height:36px;border-radius:50%;background:#e2557a;color:#fff;display:grid;place-items:center}
.wrap{padding:14px 16px;display:flex;flex-direction:column;gap:8px;background:#9cc59a}
.msg{max-width:78%;padding:9px 13px;border-radius:14px;background:#fff;box-shadow:0 1px 1px #0002;white-space:normal}
.user{align-self:flex-end;background:#e1fec6}
a{color:#2b7bd6;text-decoration:none}
.keys{max-width:78%;display:flex;flex-direction:column;gap:4px}
.row{display:flex;gap:4px}.key{flex:1;text-align:center;background:#5f8f6acc;color:#fff;border-radius:8px;padding:6px;font-size:13px}
</style></head><body><div class=top><div class=av>✈</div><div>Flight Bot<br><small style="font-weight:400;color:#64748b">bot</small></div></div>
<div class=wrap>""" + "".join(bubble(k, kw) for k, kw in chat) + "</div></body></html>"
(tmp / "chat.html").write_text(page, "utf-8")

server = app.ThreadingHTTPServer(("127.0.0.1", app.PORT), app.Dashboard)
threading.Thread(target=server.serve_forever, daemon=True).start()
edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
for name, url, size in (("chat.png", (tmp / "chat.html").as_uri(), "520,2490"),
                        ("dashboard.png", f"http://127.0.0.1:{app.PORT}/", "1280,2250")):
    subprocess.run([edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={size}",
                    f"--screenshot={OUT / name}", url], check=True, timeout=60, capture_output=True)
    print("wrote", OUT / name)
server.shutdown()
