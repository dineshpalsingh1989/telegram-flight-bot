"""Pretend to be real customers and print what the bot says. Offline: no Telegram, SerpApi or Gemini.
Run from the project folder:  PYTHONIOENCODING=utf-8 python tests/human/play.py   (add "probe" to only run the phrase probes)"""
import sys, tempfile
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import app

# same sandbox as test_app.py: never touch the real customer files or brain
app.HOMES_FILE = Path(tempfile.mkdtemp()) / "homes.json"
app.homes = {}
app.BRAIN_DIR = Path(tempfile.mkdtemp()) / "brain"
app.BRAIN = {"places": {}, "words": {}}
app.USERS_DIR = Path(tempfile.mkdtemp()) / "users"
app.USAGE_FILE, app.ai_usage = Path(tempfile.mkdtemp()) / "ai_usage.json", {}
app.LOG_FILE = Path(tempfile.mkdtemp()) / "logs" / "events.jsonl"  # never the real monitor log
app.STOP_FILE = app.LOG_FILE.with_name("STOPPED.json")
app.TAPS_FILE = app.LOG_FILE.with_name("taps.jsonl")  # nor the real tap counts
app.trips.clear()

leg = lambda a, n, d, dt, ar, at: {"airline": a, "flight_number": n,
                                   "departure_airport": {"id": d, "time": dt}, "arrival_airport": {"id": ar, "time": at}}
FLIGHTS = {"best_flights": [{"price": 890, "total_duration": 340, "flights": [leg("Malaysia Airlines", "MH 125", "KUL", "2027-01-15 09:00", "PER", "2027-01-15 14:40")]}],
           "other_flights": [{"price": 489, "total_duration": 600, "layovers": [{"id": "SIN", "duration": 120}],
                              "flights": [leg("Scoot", "TR 1", "KUL", "2027-01-15 22:00", "SIN", "2027-01-15 23:00"),
                                          leg("Scoot", "TR 2", "SIN", "2027-01-16 01:00", "PER", "2027-01-16 06:00")]}],
           "search_metadata": {"google_flights_url": "https://example.test"}}
CAL = {"prices": [{"outbound_date": "2026-12-15", "price": 300}, {"outbound_date": "2026-12-20", "price": 350},
                  {"outbound_date": "2027-01-05", "price": 280}]}
WEB = {"organic_results": [{"title": "AirAsia big sale", "link": "https://example.test/sale"}]}
calls = []


def fake_http(url, data=None, timeout=60):
    calls.append(url)
    if "google_flights_calendar" in url:
        return CAL
    if "google_flights" in url:
        return FLIGHTS
    return WEB


sent = []
fake_tg = lambda token, method, **kw: sent.append((method, kw)) or {}
S = dict(app.DEFAULTS, serpapi_key="x", gemini_key="", nearby_days=False)
HIDE = ("flex_range",)

CONVOS = [
    ("vague then answers", ["hi", "nak pergi perth", "dari kl", "esok", "balik 20hb"]),
    ("start then city", ["/start", "kl", "bangkok next friday", "one way"]),
    ("start then trip", ["/start", "penang to bangkok 20 dec"]),
    ("typo bangkok", ["kl to bangkock 20 dec one way"]),
    ("tmrw", ["kl to penang tmrw one way"]),
    ("change day", ["kl to bali 18 dec back 22 dec", "actually make it friday"]),
    ("pax", ["kl to perth 15 jan one way", "for 2 pax"]),
    ("pax malay", ["kl ke langkawi 20 dec sehala", "2 orang dewasa 1 budak"]),
    ("cheaper", ["kl to perth 15 jan one way", "cheaper?"]),
    ("anything cheaper", ["kl to perth 15 jan one way", "anything cheaper ah"]),
    ("what about penang", ["kl to bangkok 20 dec one way", "what about penang instead"]),
    ("how about origin", ["kl to bangkok 20 dec one way", "how about from penang"]),
    ("esok pagi", ["kl ke penang esok pagi sehala"]),
    ("japan next month", ["nak pergi jepun bulan depan"]),
    ("japan english next month", ["kl to japan next month"]),
    ("promo", ["promo"]),
    ("promo then city", ["promo", "kl", "bali"]),
    ("both ways", ["kl to perth 15 jan", "both ways", "5 days"]),
    ("thanks ok", ["kl to perth 15 jan one way", "thanks", "ok"]),
    ("sabtu ni", ["kl ke kuching sabtu ni sehala"]),
    ("this friday", ["kl to sg this friday one way"]),
    ("next week", ["kl to phuket next week"]),
    ("minggu depan", ["kl ke krabi minggu depan"]),
    ("hujung bulan", ["kl ke kk hujung bulan sehala"]),
    ("end of month", ["kl to kk end of month one way"]),
    ("20 haribulan", ["kl ke penang 20 haribulan sehala"]),
    ("balik date mid trip", ["kl to perth", "15 jan", "balik 22 jan"]),
    ("back friday", ["kl to perth 15 jan", "back friday"]),
    ("5 days", ["kl to perth 15 jan", "5 hari"]),
    ("change dest after search", ["kl to perth 15 jan one way", "bali pulak"]),
    ("new date after search", ["kl to perth 15 jan one way", "16 jan"]),
    ("emoji", ["✈️ kl ➡️ tokyo 3 feb 🙏", "one way pls"]),
    ("all caps", ["KL TO PERTH 15 JAN ONE WAY"]),
    ("budget", ["kl to perth 15 jan one way below rm500"]),
    ("budget malay", ["kl ke perth 15 jan sehala bajet rm500"]),
    ("budget words", ["kl to perth 15 jan one way", "my budget is 400"]),
    ("direct", ["kl to perth 15 jan one way", "direct only"]),
    ("flight from x to y", ["flight from penang to kl tomorrow one way"]),
    ("cheapest day", ["cheapest day to perth in march", "from kl", "one way"]),
    ("when cheap", ["bila murah ke bangkok", "kl"]),
    ("i'm in", ["i'm in penang, want to go hatyai on 20 dec one way"]),
    ("lowercase hatyai", ["kl to hat yai 20 dec one way"]),
    ("2 adults 2 kids", ["kl to bali 20 dec back 24 dec 2 adults 2 kids"]),
    ("wife and me", ["me and my wife kl to bali 20 dec back 24 dec"]),
    ("family of 4", ["kl to bali 20 dec back 24 dec family of 4"]),
    ("sorry wrong", ["kl to perth 15 jan", "sorry i mean 16 jan"]),
    ("change origin", ["kl to perth 15 jan one way", "from penang"]),
    ("return question answered no", ["kl to perth 15 jan", "no"]),
    ("return question answered no return", ["kl to perth 15 jan", "no need return"]),
    ("return question answered just go", ["kl to perth 15 jan", "pergi je"]),
    ("dates written dd/mm", ["kl to perth 15/1 - 20/1"]),
    ("range words", ["kl to perth 15 to 20 jan"]),
    ("range dash month", ["kl to perth 15 jan - 20 jan"]),
    ("weekend", ["kl to penang this weekend"]),
    ("hari raya", ["kl to kota bharu raya"]),
    ("morning slot later", ["kl to penang 20 dec one way", "morning flight pls"]),
    ("night", ["kl to penang 20 dec one way", "malam"]),
    ("tuesday", ["kl ke penang hari selasa sehala"]),
    ("reset", ["kl to perth 15 jan", "/reset", "bali"]),
    ("help mid trip", ["kl to perth", "huh?"]),
    ("lusa", ["kl ke penang lusa sehala"]),
    ("ticket price q", ["how much kl to penang tomorrow"]),
    ("I want 3 tickets", ["kl to penang 20 dec one way 3 tickets"]),
    ("1 adult", ["kl to penang 20 dec one way for 1 adult"]),
    ("trip of 2", ["kl to penang 20 dec one way, 2 people"]),
    ("berdua", ["kl ke penang 20 dec sehala berdua"]),
    ("year", ["kl to perth jan 2027"]),
    ("christmas", ["kl to perth christmas"]),
    ("next tuesday", ["kl to penang next tuesday one way"]),
    ("change to round", ["kl to perth 15 jan one way", "actually return, back 20 jan"]),
    ("go back on", ["kl to perth 15 jan, go back on 20 jan"]),
    ("from x on date", ["from penang on 20 dec to kl one way"]),
    ("singapore lowercase", ["sg to kl 20 dec one way"]),
    ("johor", ["jb to kk 20 dec one way"]),
    ("sabah", ["kl to sabah 20 dec one way"]),
    ("sarawak", ["kl to sarawak 20 dec one way"]),
    ("korea", ["kl to korea 20 dec back 27 dec"]),
    ("hokkaido", ["kl to hokkaido 20 dec"]),
    ("ok after question", ["kl to perth", "ok", "kl"]),
    ("change dep keeps return?", ["kl to perth 15 jan back 20 jan", "make it 16 jan"]),
    ("yes to return", ["kl to perth 15 jan", "yes"]),
    ("return word", ["kl to perth 15 jan", "return"]),
    ("tak", ["kl to perth 15 jan", "tak"]),
    ("in 2 weeks", ["kl to perth in 2 weeks one way"]),
    ("next weekend", ["kl to penang next weekend"]),
    ("both ways after one way search", ["kl to perth 15 jan one way", "both ways"]),
    ("hi with trip", ["hi, kl to perth 15 jan one way"]),
    ("salam", ["salam", "nak ke penang esok"]),
    ("thank you mid question", ["kl to perth", "thank you"]),
    ("promo to bali from kl", ["promo to bali from kl"]),
    ("cheapest no date", ["cheapest flight kl to perth"]),
    ("date first", ["20 dec kl penang one way"]),
    ("klia2", ["klia2 to penang 20 dec one way"]),
    ("20-12", ["kl to penang 20-12 one way"]),
]

PROBES = ["20hb", "20 hb", "balik 20hb", "20 haribulan", "bulan depan", "minggu depan", "next week", "next month",
          "end of month", "hujung bulan", "this friday", "sabtu ni", "sabtu ini", "jumaat ni", "pagi esok", "esok pagi",
          "esok malam", "malam esok", "tomorrow night", "tonight", "petang ni", "dec 20", "20th dec", "20.12", "20-12",
          "20/12/2026", "20 december", "20dec", "dec20", "on the 20th", "the 20th", "next fri", "friday next week",
          "in 2 weeks", "in 3 days", "2 weeks later", "under 500", "below rm500", "max rm 500", "rm500 je", "bajet 500",
          "budget rm1k", "tak lebih rm800", "bawah 300", "cheap", "murah", "2 pax", "2pax", "2 orang", "dua orang",
          "berdua", "bertiga", "kami 4 orang", "1 adult 1 child", "2 dewasa 1 kanak", "satu orang", "sorang",
          "my wife and i", "a couple", "family of 4", "direct", "flight terus", "no transit", "one way", "1way",
          "sehala", "pergi je", "no return", "pergi balik", "return", "round trip", "both way", "2 ways",
          "seminggu", "3 hari 2 malam", "3d2n", "4 days 3 nights", "a week", "for 10 days", "dua minggu",
          "kl", "klia2", "kul", "penang", "pnang", "bangkock", "bangkok", "langkawi", "lgk", "jepun", "korea selatan",
          "tokyo", "seoul", "hatyai", "hat yai", "sabah", "sarawak", "kota kinabalu", "kch", "pen", "PEN", "BKI",
          "medan", "lombok", "phuket", "jogja", "yogyakarta", "bandung", "hanoi", "da nang", "danang", "taipei",
          "kl-penang", "kl>penang", "kl -> penang", "kl to penang", "kl - penang", "penang-kl",
          "dari penang ke kl", "penang balik kl", "nak balik kampung kota bharu", "fly from kl", "from kul",
          "christmas", "new year", "raya", "cny", "deepavali", "school holiday", "cuti sekolah",
          "this weekend", "next weekend", "hujung minggu ni", "petang", "early morning", "late night", "red eye"]


def show(slots):
    return {k: v for k, v in slots.items() if k not in HIDE}


def play():
    with mock.patch.object(app, "http_json", side_effect=fake_http), mock.patch.object(app, "tg", side_effect=fake_tg):
        for n, (title, turns) in enumerate(CONVOS, 1):
            chat = 1000 + n
            print(f"\n=== #{n} {title} ===")
            for t in turns:
                before, paid = len(sent), len(calls)
                try:
                    app.handle("t", {"chat": {"id": chat}, "text": t, "from": {"first_name": "Ali"}}, S)
                except Exception as e:  # a crash is a finding, keep playing
                    print(f"  !! CRASH {type(e).__name__}: {e}")
                msgs = [kw.get("text", "") for m, kw in sent[before:] if m == "sendMessage"]
                reply = " | ".join(msgs).replace("\n", " ")
                print(f"  U: {t}\n  B: {reply[:200]}\n  S: {show(app.trips.get(chat, {}))}  [SerpApi calls: {len(calls) - paid}]")


def probe():
    print("\n=== understand() probes, fresh slots, today 2026-12-08 (Tue) ===")
    for p in PROBES:
        slots = {}
        got = app.understand(p, slots, date(2026, 12, 8))
        print(f"  {p!r:32} -> {got!s:5} {show(slots)}")


if __name__ == "__main__":
    if "probe" not in sys.argv:
        play()
    probe()
