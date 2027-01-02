"""Make the README's dashboard pictures (assets/dash-*.png) and assets/how-it-works.png from the real page code with made-up data.
No keys, customers or network: everything runs in a temp folder. Needs Microsoft Edge.  Run:  python tools/make_dashboard.py [folder]"""
import json, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "assets").resolve()
OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp())
app.SETTINGS_FILE, app.HOMES_FILE, app.USERS_DIR, app.BRAIN_DIR, app.USAGE_FILE, app.BACKUP_DIR = (
    tmp / x for x in ("settings.json", "homes.json", "users", "brain", "ai.json", "backups"))
logs = tmp / "logs"
for folder in (logs, app.USERS_DIR, app.BRAIN_DIR):
    folder.mkdir()
for name, file in {"LOG_FILE": "events.jsonl", "AA_FILE": "airasia.json", "MH_FILE": "mh.json", "TH_FILE": "threads.json", "TAPS_FILE": "taps.jsonl", "REVIEW_FILE": "review.json",
                   "DAILY_FILE": "daily.json", "AA_ROUTES_FILE": "routes.json", "CODES_FILE": "codes.json", "STOP_FILE": "STOPPED.json", "RUNS_FILE": "runs.json"}.items():
    setattr(app, name, logs / file)
day = time.strftime("%Y-%m-%d")
month = f"{int(day[:4]) + (day[5:7] > '05')}-06"  # the next June
put = lambda file, x: file.write_text(json.dumps(x), "utf-8")
app.homes, app.BRAIN, app.status["bot"] = {}, {"places": {}, "words": {}}, "running as @your_flight_bot"
app.ai_usage = {day: {"gemini-3.5-flash-lite": {"calls": 42, "tokens": 18230, "failed": 0, "last_used": "14:05"}}}
app.health.update({n: {"ok": True, "detail": x, "time": "15:00"} for n, x in (("Telegram", "@your_flight_bot"), ("SerpApi", "212 searches left"), ("Gemini", "key works"))})
app.TH_PICS = (ROOT / "assets/brand").as_uri() + "/"

for i, n in enumerate(("Demo Aisyah", "Demo Wei Ming", "Demo Kumar")):
    f = app.USERS_DIR / str(1001 + i)
    f.mkdir()
    put(f / "profile.json", {"id": 1001 + i, "name": n, "messages": 9, "first_seen": day + " 09:00", "last_seen": day + " 12:00", "language": "ms"})
    (f / "chat.jsonl").write_text("\n".join(json.dumps(x) for x in (
        {"time": day + " 12:00:00", "who": "user", "text": "promo to japan"},
        {"time": day + " 12:01:00", "who": "bot", "text": f"✈️ KUL → {'NRT' if i else 'BKK'} · Tue 8 Jun {month[:4]} – Tue 15 Jun {month[:4]}, return\n🔥 From 1,412 MYR · 9 options"})) + "\n", "utf-8")
photo = app.TH_PHOTOS["PDG"]
fare = ("Clock towers, rendang and hills all around 😍\n\n🔥 KL → Padang from RM139\n✈️ AirAsia's own lowest fare\n📉 Usually about RM210\n\n"
        "Prices change fast, check before you book.\n👉 Find yours: https://t.me/your_flight_bot")
trip = lambda price, **days: {"at": day + " 15:00", "price": price, "days": days}
put(app.TH_FILE, {"problem": "", "looked": day + " 11:00", "result": "found 3, the AI passed 1", "drafts": {
    "1": {"src": "fare:KUL-PDG", "text": fare, "img": photo["url"], "banner": photo["url"], "credit": photo["credit"], "topic": "travelthreads", "made": day + " 11:00", "status": "draft",
          "ai": {"score": 9, "why": "Clear fare, well below usual, easy to book.", "ok": True}, "error": ""}},
    "wanted": {f"KUL-NRT:{month}": {"at": day + " 11:00", "ok": True, "note": "", "out": month + "-08", "price": 450, "usual": 690, "airline": "AirAsia X"}},
    "watch": {f"KUL-NRT:{month}": trip(455, a=520, b=455), f"KUL-BKK:{month}": trip(130, a=130), f"KUL-DPS:{month}": trip(243, a=262, b=243)},
    "reading": {"your posts": {"at": day + " 15:00", "n": 3, "state": "ok"}, "mention": {"at": day + " 15:00", "n": 1, "state": "ok"}, "topic travelthreads": {"at": day + " 15:00", "n": 12, "state": "ok"}}})
said = lambda who, text, topic, status, reply="", **k: {"who": who, "text": text, "at": day + " 12:10", "topic": topic, "status": status, "reply": reply, "post": "https://www.threads.com/", **k}
put(app.BRAIN_DIR / "talk.json", {
    "1": said("demo_aisyah", "Bali bulan 6 berapa ya dari KL?", "price", "answered", "Jun memang best untuk Bali!\n✈️ KL → Bali: lately from about RM243 one way\n\n🤖 TiketMurah AI bot", by="bot", answered=day + " 12:12", link="https://www.threads.com/"),
    "2": said("demo_kumar", "My booking refund is still not in, can you help?", "complaint", "owner", "Sorry to hear that! Refunds are handled by the airline, please check with them."),
    "3": said("demo_wm", "nice one 🔥", "thanks", "left")})
put(app.RUNS_FILE, {k: {"at": day + " 15:00", "secs": 3, "problem": ""} for k in ("alerts", "deals", "aa", "mh", "watch", "poster", "comments", "helpers", "night")})
for kind, text in (("airasia", "new sale: Enjoy MYR 200 OFF to China"), ("promo code", "new: SALE50, RM50 off"), ("threads", "posted: KL to Padang from RM139"),
                   ("price watch", "KL → Tokyo (Narita), June: fell from about RM520 to RM455. Live price RM450, a real deal"), ("comment", "answered @demo_aisyah: Bali bulan 6 berapa ya dari KL?")):
    app.record(kind, text)
app.helper_make({"owner_chat_id": "1"}, "watch KL to Bali in June and tell me when below 200")  # a plain price watch: no Gemini

page = app.Dashboard.__new__(app.Dashboard)
page.wfile = mock.Mock()
for m in ("send_response", "send_header", "end_headers"):
    setattr(page, m, mock.Mock())
settings = dict(app.DEFAULTS, dashboard_user="owner", dashboard_pass="x", threads={"token": "demo", "user": "your_account", "renewed": day})
with mock.patch.object(app, "load_settings", return_value=settings):
    page.page()
(tmp / "page.html").write_text(page.wfile.write.call_args[0][0].decode().replace("/logo.png", (ROOT / "assets/brand/avatar.png").as_uri())
                               .replace("bell(); setInterval(bell, 30000);", ""), "utf-8")


def shot(a):
    name, url, w, h = a
    subprocess.run([r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
                    f"--user-data-dir={tmp / name}", f"--window-size={w},{h}", f"--screenshot={OUT / (name + '.png')}", url], timeout=60, capture_output=True, check=True)


dash = (tmp / "page.html").as_uri()
with ThreadPoolExecutor(4) as ex:
    list(ex.map(shot, [("dash-overview", dash + "#overview", 1280, 800), ("dash-bots", dash + "#bots", 1280, 1180), ("dash-comments", dash + "#comments", 1280, 1480),
                       ("dash-wanted", dash + "#wanted", 1280, 800), ("dash-posts", dash + "#threads", 1280, 1180),
                       ("how-it-works", (ROOT / "assets/how-it-works.html").as_uri(), 1400, 1040)]))
print("wrote", OUT)
