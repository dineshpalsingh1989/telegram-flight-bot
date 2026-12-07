"""Flight search: Telegram bot + local settings dashboard. Python stdlib only.

Run:  python app.py   then open http://127.0.0.1:8000
Telegram:  chat normally ("cheapest flight KL to Perth next Friday") - a Gemini agent asks and searches
           /fly KUL PER 2027-01-15 [2027-01-22]  quick search without AI
           /reset                                forget the conversation
Data: SerpApi Google Flights (https://serpapi.com/google-flights-api). AI: Gemini API (pip install google-genai).
"""
import difflib, html, itertools, json, re, threading, time, traceback, urllib.parse, urllib.request
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import errors as genai_errors, types as genai_types
from pydantic import BaseModel, Field

PORT = 8000
SETTINGS_FILE = Path(__file__).with_name("settings.json")  # holds secrets: keep it private
DEFAULTS = {"bot_token": "", "serpapi_key": "", "currency": "MYR", "max_results": 8, "allowed_chat_ids": "", "gemini_key": "", "gemini_model": "gemini-3.5-flash-lite"}
GEMINI_MODELS = [  # (model id, label) from ai.google.dev/gemini-api/docs/models, checked Dec 2026
    ("gemini-3.5-flash-lite", "Flash-Lite 3.5 - best for free: 15 a minute, 500 a day"),
    ("gemini-3.8-flash", "Flash 3.8 - smarter, free only 20 a day"),
    ("gemini-flash-latest", "Flash latest - always Google's newest Flash"),
]
HELP = ("Just tell me your trip in your own words, e.g. \"KL to Perth 8 Dec for 5 days, direct, 2 adults\".\n"
        "You can also send a voice message. /home KUL sets your usual airport.\n"
        "Quick search: /fly KUL PER 2027-01-15 (add a return date for a return trip)\n/reset starts over.")

status = {"bot": "not started"}
history = []  # shortcut: in-memory, lost on restart; move to a file/db if you need it kept


def load_settings():
    s = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        s.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
    return s


def save_settings(s):
    SETTINGS_FILE.write_text(json.dumps(s, indent=2), "utf-8")


def http_json(url, data=None, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ---------- search ----------

def parse_query(text):
    """'/fly KUL PER 2027-01-15 [2027-01-22]' -> (origin, dest, out, ret|None). Raises ValueError."""
    parts = text.split()[1:] if text.startswith("/") else text.split()
    if len(parts) not in (3, 4):
        raise ValueError(HELP)
    origin, dest = parts[0].upper(), parts[1].upper()
    for code in (origin, dest):
        if len(code) != 3 or not code.isalpha():
            raise ValueError(f"'{code}' is not an airport code (3 letters, e.g. KUL).")
    if origin == dest:
        raise ValueError("From and to are the same airport. Where do you want to fly to?")
    try:
        out = date.fromisoformat(parts[2])
        ret = date.fromisoformat(parts[3]) if len(parts) == 4 else None
    except ValueError:
        raise ValueError("Dates must look like 2027-01-15.") from None
    if out < date.today() or (ret and ret < out):
        raise ValueError("Dates must be in the future, and return after departure.")
    return origin, dest, out.isoformat(), ret and ret.isoformat()


def search(origin, dest, out, ret, s, prefs=None):
    if not s["serpapi_key"]:
        raise RuntimeError("SerpApi key not set in the dashboard.")
    params = {"engine": "google_flights", "departure_id": origin, "arrival_id": dest,
              "outbound_date": out, "currency": s["currency"], "hl": "en",
              "type": 1 if ret else 2, "api_key": s["serpapi_key"]}
    for key in ("adults", "children"):
        if (prefs or {}).get(key):
            params[key] = prefs[key]
    if ret:
        params["return_date"] = ret
    data = http_json("https://serpapi.com/search.json?" + urllib.parse.urlencode(params))
    if "error" in data:
        if "returned any results" in data["error"]:  # SerpApi's way of saying "no flights"
            return [], data.get("search_metadata", {}).get("google_flights_url", "")
        raise RuntimeError(data["error"])
    options = data.get("best_flights", []) + data.get("other_flights", [])
    options.sort(key=lambda o: o.get("price") or float("inf"))
    link = data.get("search_metadata", {}).get("google_flights_url", "")
    return options, link


def matches(o, prefs):
    legs = o["flights"]
    if prefs.get("direct") and len(legs) > 1:
        return False
    if prefs.get("max_price") and (o.get("price") or float("inf")) > prefs["max_price"]:
        return False
    if prefs.get("time"):
        lo, hi = TIMES[prefs["time"]]
        if not lo <= int(legs[0]["departure_airport"]["time"][11:13]) < hi:
            return False
    return True


def prefs_txt(prefs, currency):
    bits = []
    if prefs.get("adults", 1) > 1:
        bits.append(f"{prefs['adults']} adults")
    if prefs.get("children"):
        bits.append(plural(prefs["children"], "child").replace("childs", "children"))
    if prefs.get("direct"):
        bits.append("direct only")
    if prefs.get("time"):
        bits.append(f"{prefs['time']} flights")
    if prefs.get("max_price"):
        bits.append(f"under {prefs['max_price']:,} {currency}")
    return ", ".join(bits)


def mins_txt(m):
    return f"{m // 60}h{m % 60:02d}m"


def option_parts(o, currency):
    legs = o["flights"]
    dep, arr = legs[0]["departure_airport"]["time"], legs[-1]["arrival_airport"]["time"]
    mins = o.get("total_duration")
    # some results have no "layovers" key: count the connections from the legs instead
    stops = o.get("layovers") or [{"id": l["arrival_airport"].get("id", "?")} for l in legs[:-1]]
    return {
        "price": f"{o['price']:,} {currency}" if o.get("price") else "price n/a",
        "airlines": " + ".join(dict.fromkeys(l.get("airline", "?") for l in legs)),
        "numbers": ", ".join(l.get("flight_number", "?") for l in legs),
        "dep": dep,
        "arr": arr[-5:] if arr[:10] == dep[:10] else arr,  # show date only when arriving another day
        "dur": mins_txt(mins) if mins else "n/a",
        "stops": stops_txt(stops),
        "times": f"{dep[-5:]} → {arr[-5:]}" + (f" ({n:+d})" if (n := day_diff(dep, arr)) else ""),
    }


def day_diff(a, b):
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def stops_txt(stops):
    """'direct' or '1 stop · 2h10m in SIN' (Google Flights style, with layover length)."""
    if not stops:
        return "direct"
    where = ", ".join(f"{mins_txt(l['duration'])} in {l.get('id', '?')}" if l.get("duration") else l.get("id", "?")
                      for l in stops)
    night = " (overnight)" if any(l.get("overnight") for l in stops) else ""
    return f"{len(stops)} stop{'s' if len(stops) > 1 else ''} · {where}{night}"


def nice_date(iso):
    d = date.fromisoformat(iso)
    return f"{d:%a} {d.day} {d:%b %Y}"


def format_option(i, o, currency):
    p = option_parts(o, currency)
    return f"{i}. {p['price']} · {p['airlines']} ({p['numbers']})\n   {p['times']} · {p['dur']} · {p['stops']}"


def run_search(query, s, prefs=None):
    prefs = prefs or {}
    origin, dest, out, ret = parse_query(query)
    everything, link = search(origin, dest, out, ret, s, prefs)
    options = [o for o in everything if matches(o, prefs)]
    wanted = prefs_txt(prefs, s["currency"])
    trip = (f"{origin} → {dest} · {nice_date(out)}" + (f" – {nice_date(ret)}, return" if ret else ", one way")
            + (f" · {wanted}" if wanted else ""))
    if everything and not options:
        raise ValueError(f"{plural(len(everything), 'flight')} found, but none match: {wanted}. "
                         "Try without that, e.g. say a higher budget or another time.")
    history.insert(0, {"time": time.strftime("%Y-%m-%d %H:%M"), "trip": trip, "found": len(options),
                       "cheapest": options[0].get("price") if options else None})
    del history[50:]
    return trip, options, link, ret


def search_text(query, s):
    return format_results(*run_search(query, s), s)


def format_results(trip, options, link, ret, s):
    if not options:
        return f"{trip}\nNo flights found."
    lines = [format_option(i, o, s["currency"]) for i, o in enumerate(options[: int(s["max_results"])], 1)]
    head = f"{trip}\n{plural(len(options), 'option')}, cheapest first" + (" (round-trip price)" if ret else "")
    return "\n\n".join([head, *lines, f"All options / book: {link}" if link else ""]).strip()


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def shown_options(options, s, budget=2800):
    """The options to list in Telegram: up to max_results, and never past Telegram's 4096-character limit
    (so the HTML is never cut in half and the link + buttons always fit)."""
    shown, size = [], 0
    for o in options[: int(s["max_results"])]:
        p = option_parts(o, s["currency"])
        size += len(p["price"]) + len(p["airlines"]) + len(p["stops"]) + 60
        if shown and size > budget:
            break
        shown.append(o)
    return shown


def tg_results(trip, options, link, ret, s):
    """Telegram (HTML) version of the results list."""
    e = html.escape
    if not options:
        return f"<b>{e(trip)}</b>\nNo flights found. Try other dates or a nearby airport."
    cur = s["currency"]
    lines = [f"✈ <b>{e(trip)}</b>",
             f"{plural(len(options), 'option')}, cheapest first" + (" · prices are for the round trip" if ret else ""), ""]
    for i, o in enumerate(shown_options(options, s), 1):
        p = option_parts(o, cur)
        stops = "Direct" if p["stops"] == "direct" else p["stops"]
        lines += [f"<b>{i}. {e(p['price'])}</b> · {e(p['airlines'])}",
                  f"     {p['times']} · {p['dur']}",
                  f"     {e(stops)}", ""]
    timed = [o for o in options if o.get("total_duration")]
    if timed:
        f = min(timed, key=lambda o: (o["total_duration"], o.get("price") or float("inf")))
        fp = option_parts(f, cur)
        lines.append(f"Fastest: {fp['dur']} with {e(fp['airlines'])} ({e(fp['price'])})")
    if link:
        lines.append(f'<a href="{e(link, quote=True)}">See all options and book on Google Flights</a>')
    lines.append("Tap a number below for flight details and layovers.")
    return "\n".join(lines)


def place(x):
    return f"{x['name']} ({x.get('id', '?')})" if x.get("name") else x.get("id", "?")


def details_text(o, currency, link, ret):
    """Google Flights-style breakdown of one option (Telegram HTML): every leg, layovers, aircraft."""
    e, p = html.escape, option_parts(o, currency)
    stops = "Direct" if p["stops"] == "direct" else p["stops"]
    lines = [f"<b>{e(p['price'])}</b>{' round trip' if ret else ''} · {e(p['airlines'])}",
             f"Total {p['dur']} · {e(stops)}"]
    lays = o.get("layovers", [])
    for i, leg in enumerate(o["flights"]):
        d, a = leg["departure_airport"], leg["arrival_airport"]
        extra = " · ".join(x for x in (leg.get("airplane"), leg.get("travel_class"), leg.get("legroom")) if x)
        when = lambda t: f"{nice_date(t[:10])[:-5]}, {t[-5:]}"  # "Sat 2 Jan, 11:15"
        lines += ["", f"<b>{e(leg.get('airline', '?'))} {e(leg.get('flight_number', ''))}</b>" + (f" · {e(extra)}" if extra else ""),
                  f"  Depart {when(d['time'])}  {e(place(d))}",
                  f"  Arrive {when(a['time'])}  {e(place(a))}",
                  f"  Flight time {mins_txt(leg['duration']) if leg.get('duration') else 'n/a'}"
                  + (" · often delayed 30+ min" if leg.get("often_delayed_by_over_30_min") else "")]
        if i < len(lays):
            l = lays[i]
            length = f" {mins_txt(l['duration'])}" if l.get("duration") else ""
            lines += ["", f"⏱ <b>Layover{length}</b> in {e(place(l))}"
                      + (" · overnight" if l.get("overnight") else "")]
    if ret:
        lines += ["", "This is the outbound flight. Pick your return flight on Google Flights."]
    if link:
        lines += ["", f'<a href="{e(link, quote=True)}">Book on Google Flights</a>']
    return "\n".join(lines)


def option_buttons(options, currency, sid):
    # sid = which search: an old message's buttons keep showing that search, not the newest one
    keys = [{"text": f"{i + 1} · {option_parts(o, currency)['price']}", "callback_data": f"d{sid}:{i}"}
            for i, o in enumerate(options)]
    return {"inline_keyboard": [keys[i:i + 2] for i in range(0, len(keys), 2)]}


# ---------- free local understanding (no AI tokens) ----------

CITIES = {  # name people type -> airport code; checked first, matched anywhere in a message
    # short codes that are also everyday words (per, sin, mel, pen) are left out: type them in CAPITALS
    "kuala lumpur": "KUL", "kl": "KUL", "klia": "KUL", "kul": "KUL", "perth": "PER",
    "penang": "PEN", "pulau pinang": "PEN", "langkawi": "LGK", "kota kinabalu": "BKI", "kk": "BKI",
    "kuching": "KCH", "johor bahru": "JHB", "jb": "JHB", "singapore": "SIN", "alor setar": "AOR",
    "kota bharu": "KBR", "kuala terengganu": "TGG", "kuantan": "KUA", "ipoh": "IPH", "miri": "MYY",
    "sibu": "SBW", "sandakan": "SDK", "tawau": "TWU", "labuan": "LBU",
    "bangkok": "BKK", "bkk": "BKK", "phuket": "HKT", "krabi": "KBV", "chiang mai": "CNX",
    "bali": "DPS", "denpasar": "DPS", "dps": "DPS", "jakarta": "CGK", "surabaya": "SUB", "medan": "KNO",
    "manila": "MNL", "cebu": "CEB", "hanoi": "HAN", "ho chi minh": "SGN", "saigon": "SGN",
    "melbourne": "MEL", "sydney": "SYD", "syd": "SYD", "brisbane": "BNE", "adelaide": "ADL",
    "gold coast": "OOL", "darwin": "DRW", "auckland": "AKL",
    "tokyo": "NRT", "osaka": "KIX", "seoul": "ICN", "hong kong": "HKG", "taipei": "TPE",
    "beijing": "PEK", "shanghai": "PVG", "guangzhou": "CAN", "shenzhen": "SZX",
    "delhi": "DEL", "new delhi": "DEL", "mumbai": "BOM", "chennai": "MAA", "colombo": "CMB", "dhaka": "DAC",
    "dubai": "DXB", "doha": "DOH", "jeddah": "JED", "madinah": "MED", "medina": "MED", "istanbul": "IST",
    "london": "LHR", "paris": "CDG", "rome": "FCO", "amsterdam": "AMS", "new york": "JFK",
}
_AIRPORTS_FILE = Path(__file__).with_name("airports.json")  # built by make_airports.py (OurAirports data)
WORLD = json.loads(_AIRPORTS_FILE.read_text("utf-8")) if _AIRPORTS_FILE.exists() else {"cities": {}, "codes": []}
_OUR_CODES = set(CITIES.values())
CODES = _OUR_CODES | set(WORLD["codes"])  # "KUL PER" in capitals is read as airport codes
# capital words that are also airport codes (DEC = Decatur, THE = Teresina...): need "to"/"from" before them
_CAPS_WORDS = set("""JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC MON TUE WED THU FRI SAT SUN THE AND FOR
    ONE TWO WAY PAX YES NOT ALL ANY CAN GET OUT NEW OLD BIG TOP BUY FLY AIR SEA DAY NOW HOW WHO WHY YOU HER SHE
    MAN BUS VIA LET SET RUN HOT ADD AGE ARM ART BED BOY DOG EAT FAR FUN LAW PEN PET ROW SON TEN TIE TOY WIN
    MYR USD SGD AUD AKU KAT MAU TAK BOS""".split())
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "mac": 3, "apr": 4, "may": 5, "mei": 5, "jun": 6, "jul": 7,
          "aug": 8, "ogos": 8, "sep": 9, "oct": 10, "okt": 10, "nov": 11, "dec": 12, "dis": 12}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _names_re(names):
    return re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")\b")


_CITY_RE = _names_re(CITIES)
_WORLD_RE = _names_re(n for n in WORLD["cities"] if n not in CITIES) if WORLD["cities"] else None
# words that follow "to"/"from" but are not places, so the typo fixer leaves them alone
_NOT_PLACES = {"book", "find", "check", "travel", "visit", "know", "make", "help", "home", "there", "where",
               "fly", "flight", "flights", "ticket", "tickets", "the", "my", "go", "see", "back", "balik",
               "pergi", "cari", "beli", "tiket", "next", "this", "that", "come"}
_FUZZY_NAMES = [n for n in list(CITIES) + list(WORLD["cities"]) if len(n) >= 4]
# whole month words only, so "2 separate" or "1 decent" are not dates
_MON = (r"(january|february|march|april|may|june|july|august|september|october|november|december"
        r"|januari|februari|mac|mei|julai|ogos|oktober|disember"
        r"|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|okt|nov|dec|dis)\b\.?")
_DATE_RE = re.compile(
    r"\b(?P<iso>\d{4}-\d{1,2}-\d{1,2})\b"
    r"|\b(?P<r1>\d{1,2})\s*(?:-|–|to|until|hingga|sampai)\s*(?P<r2>\d{1,2})(?:st|nd|rd|th)?\s+"
    + _MON.replace("(", "(?P<m4>", 1) + r"(?:\s+(?P<y4>\d{4}))?"
    r"|\b(?P<d1>\d{1,2})/(?P<m1>\d{1,2})(?:/(?P<y1>\d{2,4}))?\b"
    r"|\b(?P<d2>\d{1,2})(?:st|nd|rd|th)?\s+" + _MON.replace("(", "(?P<m2>", 1) + r"(?:\s+(?P<y2>\d{4}))?"
    r"|\b" + _MON.replace("(", "(?P<m3>", 1) + r"\s+(?P<d3>\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y3>\d{4}))?"
    r"|\b(?P<rel>today|tomorrow|esok|hari ini|lusa)\b"
    r"|\b(?P<wd>" + "|".join(DAYS) + r")\b")
_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "satu": 1, "dua": 2, "tiga": 3,
        "empat": 4, "lima": 5}
_LENGTH_RE = re.compile(r"\b(?:for\s+|selama\s+)?(\d{1,2}|a|an|one|two|three|four|five|satu|dua|tiga|empat|lima)\s*"
                        r"(days?|nights?|weeks?|hari|malam|minggu)\b|\b(seminggu|sebulan|weekend|hujung minggu)\b")
TIMES = {"morning": (5, 12), "afternoon": (12, 18), "evening": (18, 24)}  # departure hour ranges


def _day(day, month, year, today):
    d = date(int(year) + (2000 if len(year) == 2 else 0) if year else today.year, month, day)
    return d.replace(year=d.year + 1) if not year and d < today else d  # "8 dec" means the next 8 Dec


def _month(name):
    return MONTHS.get(name[:4]) or MONTHS[name[:3]]  # "ogos" needs 4 letters


def _next_weekday(name, after):
    return after + timedelta(days=(DAYS.index(name) - after.weekday() - 1) % 7 + 1)  # never the same day


def _dates_from(m, today):
    """One regex match -> list of dates (a range like '2-5 jan' gives two)."""
    g = m.groupdict()
    if g["iso"]:
        return [date.fromisoformat("-".join(f"{int(x):02d}" for x in g["iso"].split("-")))]
    if g["r1"]:
        month = _month(g["m4"])
        return [_day(int(g["r1"]), month, g["y4"], today), _day(int(g["r2"]), month, g["y4"], today)]
    if g["rel"]:
        return [today + timedelta(days={"today": 0, "hari ini": 0, "tomorrow": 1, "esok": 1, "lusa": 2}[g["rel"]])]
    if g["wd"]:
        return [_next_weekday(g["wd"], today)]
    month = int(g["m1"]) if g["m1"] else _month(g["m2"] or g["m3"])
    return [_day(int(g["d1"] or g["d2"] or g["d3"]), month, g["y1"] or g["y2"] or g["y3"], today)]


def _cue(low, start, end):
    before, after = low[max(0, start - 6):start], low[end:end + 6]
    if re.search(r"\b(from|dari)\s*$", before):
        return "origin"
    if re.search(r"(\bto|\bke|->|→|-)\s*$", before):
        return "dest"
    if re.match(r"\s*(to\b|ke\b|->|→|-)", after):  # "kl to ..." / "kl - ..."
        return "origin"
    return None


def _places(text, low):
    """(position, code, cue) for every place: our city list, world cities (when written with a capital or
    after to/from), airport codes in CAPITALS, and close spellings after to/from ("prth" -> Perth)."""
    found = {m.start(): (CITIES[m.group(1)], m.end()) for m in _CITY_RE.finditer(low)}
    # shortcut: one search per learned word; fine for a few thousand words, build one regex if it grows past that
    for word, info in list(BRAIN["places"].items()):  # place names the brain learned from customers
        for m in re.finditer(_word_re(word), low):
            found.setdefault(m.start(), (info["code"], m.end()))
    if _WORLD_RE:
        for m in _WORLD_RE.finditer(low):  # "nice" or "split" are words too, so ask for a capital or a cue
            capital = m.start() > 0 and text[m.start()].isupper()
            cued = re.search(r"\b(to|from|ke|dari|pergi|fly|visit)\s+$", low[max(0, m.start() - 8):m.start()])
            if capital or cued:
                found.setdefault(m.start(), (WORLD["cities"][m.group(1)], m.end()))
    shouting = not re.search(r"[a-z]", text)  # ALL CAPS: only our own list's codes count
    for m in re.finditer(r"\b[A-Z]{3}\b", text):
        code = m.group()
        cued = re.search(r"\b(to|from|ke|dari)\s+$", low[max(0, m.start() - 6):m.start()])
        if code in CODES and (cued or code not in _CAPS_WORDS) and (not shouting or code in _OUR_CODES):
            found.setdefault(m.start(), (code, m.end()))
    for m in re.finditer(r"\b(?:to|from|ke|dari|pergi)\s+([a-z]+)(?=(\s+[a-z]+)?)", low):  # typo fixer
        if m.start(1) in found or m.group(1) in _NOT_PLACES or len(m.group(1)) < 4:
            continue
        two = m.group(1) + (m.group(2) or "")  # "kuala lumpor" needs both words
        for phrase, end in ((two, m.end(1) + len(m.group(2) or "")), (m.group(1), m.end(1))):
            close = difflib.get_close_matches(phrase, _FUZZY_NAMES, n=1, cutoff=0.8)
            if close:
                found[m.start(1)] = (CITIES.get(close[0]) or WORLD["cities"][close[0]], end)
                break
    return [(pos, found[pos][0], _cue(low, pos, found[pos][1])) for pos in sorted(found)]


def _prefs(low, slots):
    """Passengers, direct only, budget, time of day. Returns True if any were found."""
    got = False
    if re.search(r"\b(direct|non-?stop|terus|no transit|tanpa transit|tak nak transit)\b", low):
        slots["direct"] = got = True
    for key, pattern, top in (("adults", r"\b(\d)\s*(adults?|pax|people|persons?|dewasa|orang)\b", 9),
                              ("children", r"\b(\d)\s*(child|children|kids?|kanak-kanak|budak|anak)\b", 8)):
        m = re.search(pattern, low)
        if m and 0 < int(m[1]) <= top:
            slots[key], got = int(m[1]), True
    m = re.search(r"\b(?:under|below|max|maximum|budget|bawah|kurang dari|tak lebih)\s*(?:rm|myr|\$|usd|aud|sgd)?\s*"
                  r"(\d[\d,]*)\s*(k\b)?", low)
    if m:
        slots["max_price"], got = int(m[1].replace(",", "")) * (1000 if m[2] else 1), True
    no_lengths = _LENGTH_RE.sub(" ", low)  # so "3 malam" (3 nights) is not "night time"
    for name, pattern in (("morning", r"\b(morning|pagi)\b"), ("afternoon", r"\b(afternoon|tengah ?hari)\b"),
                          ("evening", r"\b(evening|night|malam|petang)\b")):
        if re.search(pattern, no_lengths):
            slots["time"], got = name, True
    return got


def understand(text, slots, today=None):
    """Fill trip slots from plain words: origin, dest, out, ret, oneway, days, plus preferences.
    Returns True if anything was understood."""
    today = today or date.today()
    text = apply_brain(text)  # learned words first: "明天" becomes "tomorrow"
    low = text.lower()
    places = _places(text, low)
    cued = {cue for _, _, cue in places if cue}
    free = [code for _, code, cue in places if not cue]
    for _, code, cue in places:
        if cue:
            slots[cue] = code
    if len(free) >= 2:  # "kl perth": first is from, last is to
        slots["origin"], slots["dest"] = free[0], free[-1]
    elif free and free[0] not in (slots.get("origin"), slots.get("dest")):  # "kul" again just confirms it
        code = free[0]
        if "dest" in cued or ("dest" in slots and "origin" not in slots and "origin" not in cued):
            slots["origin"] = code
        else:  # a lone place is where they want to go: "perth", or a new destination
            slots["dest"] = code
    got = bool(places)
    for m in _DATE_RE.finditer(low):
        before = low[:m.start()][-16:]
        going = re.search(r"\b(go|pergi|depart|leave)\b", before)
        back = re.search(r"\b(return|returning|back|balik|pulang)\b", before)
        try:
            ds = _dates_from(m, today)
            if m["wd"] and "out" in slots and not going and (back or not slots.get("done")):
                ds = [_next_weekday(m["wd"], date.fromisoformat(slots["out"]))]  # "back thursday" = after departure
        except (ValueError, KeyError):
            continue
        for i, d in enumerate(ds):
            if len(ds) == 2:
                role = ("out", "ret")[i]
            elif back:
                role = "ret"
            elif going or "out" not in slots or slots.get("done"):  # after a search, a plain date = new departure
                role = "out"
            else:
                role = "ret"
            if role == "ret" and len(ds) == 1 and slots.get("ret") and d.isoformat() < slots["out"]:
                role = "out"  # a new earlier date after a full trip = changing the departure
            if role == "out" and slots.pop("done", False):
                slots.pop("ret", None)  # new departure: ask the return again (or use "days")
            if role == "ret":
                slots.pop("oneway", None)
            slots[role] = d.isoformat()
            got = True
    for m in _LENGTH_RE.finditer(low):
        word = m[3]
        if word in ("weekend", "hujung minggu"):
            if "out" not in slots:  # Friday to Sunday
                fri = _next_weekday("friday", today - timedelta(days=1))
                slots["out"], slots["ret"] = fri.isoformat(), (fri + timedelta(days=2)).isoformat()
        else:
            n = 7 if word == "seminggu" else 30 if word == "sebulan" else _NUM.get(m[1]) or int(m[1])
            slots["days"] = n * 7 if m[2] and m[2].startswith(("week", "minggu")) else n
        got = True
    if slots.get("days") and slots.get("out") and not slots.get("ret") and not slots.get("oneway"):
        slots["ret"] = (date.fromisoformat(slots["out"]) + timedelta(days=slots["days"])).isoformat()
    if re.search(r"\b(one ?way|sehala|satu hala|no return)\b", low):
        slots["oneway"], got = True, True
        slots.pop("ret", None)
    return _prefs(low, slots) or got


def next_question(slots):
    if "dest" not in slots:
        return "Where do you want to fly to?"
    if "origin" not in slots:
        return f"Flying to {slots['dest']}. Where are you flying from? (e.g. KL)"
    if "out" not in slots:
        return f"{slots['origin']} → {slots['dest']}. What date do you want to fly? (e.g. 8 Dec)"
    if "ret" not in slots and not slots.get("oneway"):
        return "Return trip? Tell me the date you fly back (e.g. 14 Dec), how long you stay (e.g. 5 days), or say one way."
    return None


PREF_KEYS = ("adults", "children", "direct", "max_price", "time")
HOMES_FILE = Path(__file__).with_name("homes.json")  # chat id -> usual departure airport
homes = json.loads(HOMES_FILE.read_text("utf-8")) if HOMES_FILE.exists() else {}
trips = {}  # chat_id -> trip slots being filled in
last = {}  # chat_id -> {search id: (options, link, ret)}, the last 5 searches, for the detail buttons
search_ids = itertools.count(1)
unknown = []  # messages the free brain did not understand, shown on the dashboard
# shortcut: unknown list is in memory (last 50), lost on restart; save to a file if you want to keep it


BRAIN_DIR = Path(__file__).with_name("brain")  # what the bot learned from customers' words
_brain_lock = threading.Lock()


# what a learned word can mean: the free brain already understands these, so a new word is swapped for one
MEANINGS = ("one way", "direct", "back", "to", "from", "today", "tomorrow", "lusa", "morning", "afternoon",
            "evening", "weekend", "ignore")  # ignore: filler like "我想" (I want), so it stops calling Gemini
_KINDS = ("places", "words")  # brain/places.json: word -> airport; brain/words.json: word -> meaning


def _load_brain():
    brain = {}
    for kind in _KINDS:
        f = BRAIN_DIR / f"{kind}.json"
        try:
            brain[kind] = json.loads(f.read_text("utf-8")) if f.exists() else {}
        except (OSError, ValueError):
            traceback.print_exc()
            brain[kind] = {}
    return brain


BRAIN = _load_brain()


def _save_brain(kind):
    BRAIN_DIR.mkdir(exist_ok=True)
    (BRAIN_DIR / f"{kind}.json").write_text(json.dumps(BRAIN[kind], ensure_ascii=False, indent=1), "utf-8")


def _word_re(word):
    return rf"\b{re.escape(word)}\b" if word.isascii() else re.escape(word)  # 去珀斯 has no gaps between words


def apply_brain(text):
    """Swap learned words for words the free brain knows: "单程" -> "one way", "回来" -> "back"."""
    for word in sorted(BRAIN["words"], key=len, reverse=True):
        text = re.sub(_word_re(word), f" {BRAIN['words'][word]['means']} ", text, flags=re.I)
    return text


def unexplained_foreign(text):
    """True if the message still has letters in another script that no learned word explains."""
    low = apply_brain(text).lower()
    for word in sorted(BRAIN["places"], key=len, reverse=True):
        low = low.replace(word, " ")
    return any(c.isalpha() and not c.isascii() for c in low)


def learn(word, means, source):
    """Save a customer's word with its meaning (an airport code, or one of MEANINGS / "5 days"), so next time
    the free brain understands it without Gemini. Returns the cleaned word, or None if it isn't safe to learn."""
    word = re.sub(r"\s+", " ", (word or "").strip().lower())
    means = re.sub(r"\s+", " ", (means or "").strip())
    if means.lower() == "ignore" and word.isascii():
        return None  # only other scripts: an English or Malay word wrongly ignored would hide real meaning
    if not (3 if word.isascii() else 1) <= len(word) <= 40 or re.search(r"[\d<>]", word) or word == means.lower():
        return None
    if word in _NOT_PLACES or word in MONTHS or word in DAYS or word in CITIES or word in MEANINGS or _DATE_RE.search(word):
        return None
    if re.fullmatch(r"[A-Za-z]{3}", means) and means.upper() in CODES:
        kind, entry = "places", {"code": means.upper()}
    elif means.lower() in MEANINGS or re.fullmatch(r"([1-9]|[1-5]\d) days", means.lower()):
        kind, entry = "words", {"means": means.lower()}
    else:
        return None
    with _brain_lock:
        BRAIN[kind][word] = dict(entry, **{"from": source, "time": time.strftime("%Y-%m-%d %H:%M")})
        _save_brain(kind)
    return word


def forget(word):
    with _brain_lock:
        for kind in _KINDS:
            if BRAIN[kind].pop(word, None):
                _save_brain(kind)


def remember_home(chat_id, code):
    homes[str(chat_id)] = code
    HOMES_FILE.write_text(json.dumps(homes), "utf-8")


USERS_DIR = Path(__file__).with_name("users")  # one folder per chat: profile.json + chat.jsonl (private data)
_users_lock = threading.Lock()


def log_chat(chat_id, who, text, sender=None):
    """Add one line to users/<chat id>/chat.jsonl and keep that customer's profile.json up to date."""
    folder = USERS_DIR / str(int(chat_id))
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with _users_lock:
            folder.mkdir(parents=True, exist_ok=True)
            with open(folder / "chat.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": now, "who": who, "text": text}, ensure_ascii=False) + "\n")
            pf = folder / "profile.json"
            p = json.loads(pf.read_text("utf-8")) if pf.exists() else {"id": int(chat_id), "first_seen": now, "messages": 0}
            if sender:
                name = " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x)
                p.update(name=name, username=sender.get("username", ""), language=sender.get("language_code", ""))
            p["messages"] += who == "user"
            p["last_seen"] = now
            pf.write_text(json.dumps(p, ensure_ascii=False), "utf-8")
    except (OSError, ValueError):  # a full disk must never stop the bot answering
        traceback.print_exc()


def load_users():
    users = []
    for pf in USERS_DIR.glob("*/profile.json"):
        try:
            users.append(json.loads(pf.read_text("utf-8")))
        except (OSError, ValueError):
            pass
    return sorted(users, key=lambda p: p.get("last_seen", ""), reverse=True)


def load_chat(chat_id, limit=500):
    f = USERS_DIR / str(int(chat_id)) / "chat.jsonl"
    if not f.exists():
        return []
    # shortcut: reads the whole file to show the last 500 lines; fine until a chat has many thousands of lines
    return [json.loads(line) for line in f.read_text("utf-8").splitlines()[-limit:] if line.strip()]


# ---------- Gemini: translator for what the free brain can't read, and voice notes ----------

class WordMeaning(BaseModel):
    text: str = Field(description="the word(s) exactly as written in the message")
    means: str = Field(description="an airport code, or one of the listed meanings")


class TripAI(BaseModel):
    origin: Optional[str] = Field(None, description="3-letter IATA code of the departure airport")
    destination: Optional[str] = Field(None, description="3-letter IATA code of the arrival airport")
    depart_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    return_date: Optional[str] = Field(None, description="YYYY-MM-DD")
    one_way: Optional[bool] = None
    adults: Optional[int] = None
    children: Optional[int] = None
    direct_only: Optional[bool] = None
    max_price: Optional[int] = Field(None, description="budget per booking, in the bot's currency")
    time_of_day: Optional[str] = Field(None, description="morning, afternoon or evening")
    reply: Optional[str] = Field(None, description="only when the message is not about a flight search")
    learned_words: Optional[list[WordMeaning]] = Field(None, description="words a simple keyword bot may not know")


AI_PROMPT = """You read messages sent to a flight-search bot. Today is {today}. The bot's currency is {currency}.
Already known about this trip: {known}.
Return only what THIS message says; leave everything else null.
- Airports: 3-letter IATA code; for a city use its main airport (Kuala Lumpur = KUL).
- Dates: YYYY-MM-DD, never in the past. Resolve words like "next Friday", "Chinese New Year", "school holidays" from today.
- one_way true only if they say one way. direct_only true only if they ask for direct / no transit.
- If the message is not about searching flights (a question, small talk), leave the trip fields null and put a
  short, friendly answer in the user's own language in reply. Never invent prices or flight times.
- learned_words: teach a simple keyword bot this message's words, copied exactly as written (any language,
  slang or spelling), one word or short phrase each, with what it means:
  a place name -> its 3-letter airport code; or one of: one way, direct, back (= the return trip), to, from,
  today, tomorrow, lusa (= the day after tomorrow), morning, afternoon, evening, weekend, "N days" (trip length).
  Use ignore for other non-English filler words with no trip meaning (like "I want", "please").
  Skip plain English words, and never teach "home" or "there"."""


_clients = {}


def gemini(s):
    # keep the client alive: a throwaway Client closes its connection before .models can use it
    if s["gemini_key"] not in _clients:
        _clients.clear()
        _clients[s["gemini_key"]] = genai.Client(api_key=s["gemini_key"])
    return _clients[s["gemini_key"]]


def generate(s, **kw):
    """One Gemini call; tries once more after 2 s when Google says it's busy (503 "high demand")."""
    for attempt in (1, 2):
        try:
            return gemini(s).models.generate_content(model=s["gemini_model"] or DEFAULTS["gemini_model"], **kw)
        except genai_errors.ServerError:
            if attempt == 2:
                raise
            time.sleep(2)


def ai_understand(text, slots, s, today=None, learned=None):
    """Ask Gemini to turn a message into trip details (small JSON answer: few tokens). Returns (got, reply)."""
    today = today or date.today()
    known = {k: v for k, v in slots.items() if k in ("origin", "dest", "out", "ret", "oneway")} or "nothing yet"
    resp = generate(
        s, contents=text,
        config=genai_types.GenerateContentConfig(
            system_instruction=AI_PROMPT.format(today=f"{today:%A} {today.isoformat()}", currency=s["currency"], known=known),
            response_mime_type="application/json", response_schema=TripAI))
    t = resp.parsed if isinstance(resp.parsed, TripAI) else TripAI.model_validate_json(resp.text or "{}")
    got = False

    def put(key, value):  # Gemini's answer is checked like any other outside input
        nonlocal got
        slots[key], got = value, True

    for key, code in (("origin", t.origin), ("dest", t.destination)):
        if code and re.fullmatch(r"[A-Za-z]{3}", code.strip()):
            put(key, code.strip().upper())
    for key, iso in (("out", t.depart_date), ("ret", t.return_date)):
        try:
            if iso and date.fromisoformat(iso) >= today:
                put(key, iso)
        except ValueError:
            pass
    if t.one_way:
        put("oneway", True)
        slots.pop("ret", None)
    if t.adults and 0 < t.adults <= 9:
        put("adults", t.adults)
    if t.children and 0 < t.children <= 8:
        put("children", t.children)
    if t.direct_only:
        put("direct", True)
    if t.max_price and t.max_price > 0:
        put("max_price", t.max_price)
    if t.time_of_day in TIMES:
        put("time", t.time_of_day)
    low = text.lower()
    for w in t.learned_words or []:
        word, means = (w.text or "").strip(), (w.means or "").strip()
        # learn only words really in this message, that the free brain doesn't know yet, and only when the
        # meaning agrees with what Gemini itself read from the message (so one odd answer can't teach nonsense)
        if not word or word.lower() not in low or understand(word, {}, today) or not _agrees(means, t, slots, today):
            continue
        if learn(word, means, "Gemini") and learned is not None:
            learned.append(f"{word.lower()} → {means.upper() if len(means) == 3 else means.lower()}")
    return got, (t.reply or "").strip()


def _agrees(means, t, slots, today):
    m = means.lower()
    offsets = {"today": 0, "tomorrow": 1, "lusa": 2}
    if m in offsets:
        return (today + timedelta(days=offsets[m])).isoformat() in (t.depart_date, t.return_date)
    if re.fullmatch(r"\d{1,2} days", m):
        try:
            return (date.fromisoformat(t.return_date) - date.fromisoformat(t.depart_date)).days == int(m.split()[0])
        except (TypeError, ValueError):
            return False
    checks = {"ignore": True, "one way": t.one_way, "direct": t.direct_only, "back": t.return_date, "to": t.destination,
              "from": t.origin, "weekend": t.depart_date, "morning": t.time_of_day == "morning",
              "afternoon": t.time_of_day == "afternoon", "evening": t.time_of_day == "evening"}
    if m in checks:
        return bool(checks[m])
    return len(m) == 3 and m.upper() in (slots.get("origin"), slots.get("dest"))


def transcribe(token, voice, s):
    """Voice note -> text, with Gemini (it hears Malay, English, Chinese, Tamil...)."""
    path = tg(token, "getFile", file_id=voice["file_id"])["file_path"]
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{token}/{path}", timeout=60) as r:
        audio = r.read()
    resp = generate(
        s, contents=[genai_types.Part.from_bytes(data=audio, mime_type=voice.get("mime_type") or "audio/ogg"),
                  "Write down exactly what is said in this voice message, in its own language. Only the words."])
    return (resp.text or "").strip()


# ---------- telegram bot ----------

def ai_error(e):
    if e.code == 429:  # free tier: Flash-Lite allows 15 a minute and 500 a day
        return ("I've hit my free AI limit for now. Please try again in a minute, or type it simply, "
                "e.g. \"KL to Perth 8 Dec\".")
    if e.code in (500, 503, 504):  # Google's side: "high demand", usually gone in a minute
        return ("My AI helper is busy right now. Please try again in a minute, or type it simply, "
                "e.g. \"KL to Perth 8 Dec\".")
    return f"AI error ({e.code}): check the Gemini key and model in the dashboard. /fly still works."


def tg(token, method, **params):
    r = http_json(f"https://api.telegram.org/bot{token}/{method}", params, timeout=40)
    return r["result"]


GREETING = re.compile(r"(hi|hello|hey|hai|helo|salam|assalamualaikum)\W*")


def trip_search(chat_id, slots, s, found):
    """Ask the next question, or search when the trip is complete. Returns (reply, as_html)."""
    note = ""
    if "dest" in slots and "origin" not in slots and str(chat_id) in homes:
        slots["origin"] = homes[str(chat_id)]
        note = f"From {slots['origin']}, your usual airport (say \"from ...\" to change it).\n"
    question = next_question(slots)
    if question:
        return note + question, False
    query = f"{slots['origin']} {slots['dest']} {slots['out']} {slots.get('ret', '')}"
    try:
        found.append(run_search(query, s, {k: slots[k] for k in PREF_KEYS if k in slots}))
    except ValueError as e:  # keep what they told us, so they only fix the wrong part
        raise ValueError(f"{e} Send the corrected detail, or /reset to start over.") from None
    slots["done"] = True  # keep the trip, so "back on 23 feb" or "what about bangkok" changes it
    remember_home(chat_id, slots["origin"])
    return html.escape(note) + tg_results(*found[-1], s), True


def handle(token, msg, s):
    chat_id, text = msg["chat"]["id"], (msg.get("text") or "").strip()

    def send(t, **kw):
        log_chat(chat_id, "bot", html.unescape(re.sub(r"<[^>]+>", "", t)) if kw.get("parse_mode") else t)
        return tg(token, "sendMessage", chat_id=chat_id, text=t, **kw)

    log_chat(chat_id, "user", text or ("[voice note]" if msg.get("voice") or msg.get("audio") else "[not text]"),
             msg.get("from"))
    allowed = {x.strip() for x in s["allowed_chat_ids"].split(",") if x.strip()}
    if allowed and str(chat_id) not in allowed:
        return send(f"Not allowed. Your chat ID is {chat_id}.")
    heard = ""
    voice = msg.get("voice") or msg.get("audio")
    if voice and not text:
        if not s["gemini_key"]:
            return send("Voice messages need the Gemini key (set it in the dashboard). Please type your trip instead.")
        if voice.get("duration", 0) > 60:
            return send("Please keep voice messages under one minute.")
        tg(token, "sendChatAction", chat_id=chat_id, action="typing")
        try:
            text = transcribe(token, voice, s)
        except Exception as e:
            if isinstance(e, genai_errors.APIError):
                return send(ai_error(e))
            return send(f"Sorry, I couldn't listen to that ({e}). Please type it instead.")
        if not text:
            return send("Sorry, I couldn't hear any words. Please try again or type it.")
        heard = f"🎤 I heard: {text}\n\n"
    low = text.lower()
    if not text or low in ("/start", "/help"):
        return send(f"Hi! Your chat ID: {chat_id}\n{HELP}")
    if low == "/reset":
        trips.pop(chat_id, None)
        return send("Okay, starting over. Where do you want to fly?")
    if low.startswith("/home"):
        m = re.fullmatch(r"/home\s+([a-z]{3})", low)
        if m:
            remember_home(chat_id, m[1].upper())
            return send(f"Saved: you usually fly from {m[1].upper()}.")
        return send(f"Your usual airport: {homes.get(str(chat_id), 'not set')}. Set it with /home KUL")
    tg(token, "sendChatAction", chat_id=chat_id, action="typing")
    found = []  # searches made while answering this message
    as_html = False
    try:
        if low.startswith("/fly"):
            found.append(run_search(text, s))
            reply, as_html = tg_results(*found[-1], s), True
        else:
            slots = trips.setdefault(chat_id, {})
            got = understand(text, slots)
            # words in another script the brain hasn't learned ("单程 esok"): let Gemini read them and teach us
            missed_place = unexplained_foreign(text)
            reply = None
            if not got and GREETING.fullmatch(low):
                reply = "Hi! " + HELP
            elif not got or (missed_place and s["gemini_key"]):
                entry = {"time": time.strftime("%Y-%m-%d %H:%M"), "text": text[:300],
                         "next": "sent to Gemini" if s["gemini_key"] else "help shown"}
                unknown.insert(0, entry)
                del unknown[50:]
                if s["gemini_key"]:
                    learned = []
                    got2, answer = ai_understand(text, slots, s, learned=learned)
                    got = got or got2
                    if learned:
                        entry["next"] = "Gemini understood · learned " + ", ".join(learned)
                    if not got:
                        reply = answer or ("Sorry, I didn't get that. " + HELP)
                elif not slots:
                    reply = "Sorry, I didn't understand that. " + HELP
            if reply is None:
                reply, as_html = trip_search(chat_id, slots, s, found)
    except (ValueError, RuntimeError) as e:
        reply = str(e)
    except genai_errors.APIError as e:  # bad key, unknown model name, free limit, Google busy
        reply = ai_error(e)
    except Exception as e:
        traceback.print_exc()
        reply = f"Something went wrong: {e}"
    extra = {}
    try:
        if found and found[-1][1]:
            trip, options, link, ret = found[-1]
            options = shown_options(options, s)
            sid = next(search_ids)
            saved = last.setdefault(chat_id, {})
            saved[sid] = (options, link, ret)
            for old in sorted(saved)[:-5]:  # remember the last 5 searches per chat
                del saved[old]
            extra["reply_markup"] = option_buttons(options, s["currency"], sid)
    except Exception as e:  # odd flight data must never leave the user without an answer
        traceback.print_exc()
        reply, as_html, extra = f"Something went wrong showing the results: {e}", False, {}
    if as_html:
        extra["parse_mode"] = "HTML"
        reply = html.escape(heard) + reply
    else:
        reply = (heard + reply)[:4000]  # plain text only: cutting HTML could break a tag
    send(reply, disable_web_page_preview=True, **extra)


def handle_button(token, cq, s):
    tg(token, "answerCallbackQuery", callback_query_id=cq["id"])
    chat_id = cq["message"]["chat"]["id"]
    allowed = {x.strip() for x in s["allowed_chat_ids"].split(",") if x.strip()}
    if allowed and str(chat_id) not in allowed:
        return
    m = re.fullmatch(r"d(\d+):(\d+)", cq.get("data", ""))
    saved = last.get(chat_id, {}).get(int(m[1])) if m else None
    if not saved or int(m[2]) >= len(saved[0]):
        return tg(token, "sendMessage", chat_id=chat_id, text="That search has expired. Please search again.")
    options, link, ret = saved
    text = details_text(options[int(m[2])], s["currency"], link, ret)
    log_chat(chat_id, "user", f"[tapped option {int(m[2]) + 1}]", cq.get("from"))
    log_chat(chat_id, "bot", html.unescape(re.sub(r"<[^>]+>", "", text)))
    tg(token, "sendMessage", chat_id=chat_id, text=text, parse_mode="HTML", disable_web_page_preview=True)


def bot_loop():
    offset, last_token = 0, None
    while True:
        s = load_settings()
        token = s["bot_token"]
        if not token:
            status["bot"] = "no bot token set"
            time.sleep(3)
            continue
        try:
            if token != last_token:  # update ids are per bot: reset when the token changes
                name, offset, last_token = tg(token, "getMe")["username"], 0, token
                status["bot"] = f"running as @{name}"  # don't wait for the 30 s long poll to show it
            updates = tg(token, "getUpdates", offset=offset, timeout=30)
            status["bot"] = f"running as @{name}"
            for u in updates:
                offset = u["update_id"] + 1
                if "message" in u:
                    handle(token, u["message"], s)
                elif "callback_query" in u:
                    handle_button(token, u["callback_query"], s)
        except Exception as e:
            unauthorized = getattr(e, "code", None) == 401
            if unauthorized:
                last_token = None  # retry getMe once the token is fixed
            status["bot"] = ("Telegram rejected the bot token: copy it again from @BotFather" if unauthorized
                             else f"error: {e}")
            traceback.print_exc()
            time.sleep(5)


# ---------- dashboard ----------

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Flight Bot</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:#eef2f8;color:#0f172a;font:16px/1.5 system-ui,"Segoe UI",sans-serif}}
header{{background:#0b2a5b;color:#fff;padding:20px max(4vw,16px);display:flex;flex-wrap:wrap;gap:16px;align-items:center;justify-content:space-between}}
h1{{margin:0;font-size:28px;line-height:1.1}} h2{{margin:0 0 14px;font-size:22px}}
.sub{{margin:2px 0 0;font-size:14px;color:#b9cbe8}}
.pill{{display:flex;align-items:center;gap:10px;background:#12386f;border-radius:999px;padding:8px 16px;font-size:14px}}
.dot{{width:10px;height:10px;border-radius:50%;background:{dot}}}
main{{max-width:1240px;margin:0 auto;padding:28px max(4vw,16px) 48px;display:flex;flex-wrap:wrap;gap:24px;align-items:flex-start}}
.side{{flex:1 1 340px;max-width:420px}} .wide{{flex:999 1 560px;display:flex;flex-direction:column;gap:24px}}
section{{background:#fff;border:1px solid #d6dee9;border-radius:12px;padding:24px}}
.f{{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}} label{{font-size:14px;font-weight:600}}
input,select{{font:16px system-ui,sans-serif;padding:10px 12px;border:1px solid #b8c4d6;border-radius:8px;width:100%}}
input:focus,button:focus-visible{{outline:3px solid #7cc4ff;outline-offset:1px}}
small{{font-size:13px;color:#475569}} .two{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}}
button{{min-height:44px;padding:0 22px;background:#0b5cd5;color:#fff;border:0;border-radius:8px;font:600 15px system-ui,sans-serif;cursor:pointer}}
button:hover{{background:#0a4fb8}}
.row{{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end}} .row .f{{flex:1 1 120px;margin:0}}
.ok{{background:#dcfce7;color:#14532d;padding:10px 14px;border-radius:8px;margin-bottom:14px;font-size:14px}}
.err{{background:#fee2e2;color:#7f1d1d;padding:10px 14px;border-radius:8px;margin-top:16px}}
.head{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;margin:22px 0 8px;font-weight:600}}
.opt{{display:grid;grid-template-columns:minmax(96px,auto) minmax(0,1fr) auto;gap:16px;align-items:center;padding:14px 4px;border-top:1px solid #e2e8f0}}
.price{{font-size:22px;font-weight:700;color:#0b2a5b;white-space:nowrap}} .meta{{font-size:14px;color:#334155}}
.tag{{font-size:13px;font-weight:600;padding:4px 10px;border-radius:999px;white-space:nowrap;background:#fef3c7;color:#78350f}}
.tag.d{{background:#dcfce7;color:#14532d}}
.scroll{{overflow-x:auto}} table{{width:100%;border-collapse:collapse;font-size:15px}}
th{{text-align:left;font-size:13px;color:#475569}} th,td{{padding:8px 6px;border-bottom:1px solid #e8edf4}} .n{{text-align:right}}
a{{color:#0b5cd5}}
@media(max-width:600px){{.opt{{grid-template-columns:1fr auto}}.opt .price{{grid-column:1/-1}}}}
</style></head><body>
<header><div><h1>Flight search bot</h1><p class="sub">Admin dashboard · only you can open this page</p></div>
<div class="pill"><span class="dot"></span><span>{bot}</span></div></header>
<main>
<section class="side"><h2>Settings</h2>{saved}
<form method="post" action="/settings">
<div class="f"><label for="bt">Telegram bot token</label><input id="bt" name="bot_token" type="password" value="{bot_token}"><small>From @BotFather → /newbot</small></div>
<div class="f"><label for="sk">SerpApi key</label><input id="sk" name="serpapi_key" type="password" value="{serpapi_key}"><small>From serpapi.com → Dashboard</small></div>
<div class="two"><div class="f"><label for="cur">Currency</label><input id="cur" name="currency" value="{currency}" maxlength="3"></div>
<div class="f"><label for="mr">Results per search</label><input id="mr" name="max_results" type="number" min="1" max="20" value="{max_results}"></div></div>
<div class="f"><label for="gk">Gemini API key (AI agent)</label><input id="gk" name="gemini_key" type="password" value="{gemini_key}"><small>From aistudio.google.com, Get API key. Lets the bot understand normal chat.</small></div>
<div class="f"><label for="gm">Gemini model</label><select id="gm" name="gemini_model">{model_options}</select><small>Start with Flash-Lite. Pick Flash if replies need to be smarter.</small></div>
<div class="f"><label for="ac">Allowed Telegram chat IDs</label><input id="ac" name="allowed_chat_ids" value="{allowed_chat_ids}">
<small>Comma-separated. Empty = anyone can use the bot and spend your API credits. Message the bot to see your ID.</small></div>
<button>Save settings</button></form></section>
<div class="wide">
<section><h2>Test search</h2><form method="post" action="/search"><div class="row">
<div class="f"><label for="o">From</label><input id="o" name="o" value="{f_o}" maxlength="3" required></div>
<div class="f"><label for="d">To</label><input id="d" name="d" value="{f_d}" maxlength="3" required></div>
<div class="f"><label for="od">Depart</label><input id="od" name="od" type="date" value="{f_od}" required></div>
<div class="f"><label for="rd">Return (optional)</label><input id="rd" name="rd" type="date" value="{f_rd}"></div>
<button>Search</button></div></form>{result}</section>
<section><h2>Recent searches</h2><div class="scroll"><table>
<tr><th>Time</th><th>Trip</th><th class="n">Options</th><th class="n">Cheapest</th></tr>{rows}</table></div></section>
<section><h2>Customers</h2>
<p><small>Everyone who messaged the bot. Each has a folder in <code>users/</code> with their profile and full chat.</small></p>
<div class="scroll"><table><tr><th>Name</th><th>Telegram</th><th>Chat ID</th><th>Flies from</th><th>Language</th>
<th class="n">Messages</th><th>Last seen</th><th></th></tr>{user_rows}</table></div></section>
<section id="brain"><h2>Brain: learned words</h2>
<p><small>Words the bot learned from customers (via Gemini) or from you: places, and words for one way, direct, return,
dates and times, in any language. Next time it understands them free, without Gemini. Saved in <code>brain/</code>.</small></p>
<form method="post" action="/teach" class="row" style="margin-bottom:12px">
<div class="f"><label for="tw">Word customers use</label><input id="tw" name="word" maxlength="40" placeholder="e.g. 珀斯 or kl sentral" required></div>
<div class="f"><label for="tc">Means</label><input id="tc" name="means" list="meanings" maxlength="20" placeholder="PER, one way, back, tomorrow..." required>
<datalist id="meanings">{meaning_options}<option value="5 days"></datalist></div>
<button>Teach</button></form>{teach_msg}
<div class="scroll"><table><tr><th>Word</th><th>Means</th><th>Learned from</th><th>When</th><th></th></tr>{brain_rows}</table></div></section>
<section><h2>Messages the bot didn't understand</h2>
<p><small>What people typed that the free brain couldn't read. Use it to see which words or cities to teach it.</small></p>
<div class="scroll"><table><tr><th>Time</th><th>Message</th><th>What happened</th></tr>{unknown_rows}</table></div></section>
</div></main></body></html>"""


def results_html(trip, options, link, ret, s):
    if not options:
        return f'<div class="head">{html.escape(trip)} · no flights found</div>'
    head = f"{trip} · {len(options)} options, cheapest first" + (" (round-trip price)" if ret else "")
    out = [f'<div class="head"><span>{html.escape(head)}</span>'
           + (f'<a href="{html.escape(link, quote=True)}" target="_blank" rel="noopener">All options / book</a>' if link else "")
           + "</div>"]
    for o in options[: int(s["max_results"])]:
        p = {k: html.escape(v) for k, v in option_parts(o, s["currency"]).items()}
        cls = "tag d" if p["stops"] == "direct" else "tag"
        out.append(f'<div class="opt"><div class="price">{p["price"]}</div><div><b>{p["airlines"]}</b> '
                   f'<span class="meta">({p["numbers"]})</span><div class="meta">{p["dep"]} → {p["arr"]} · {p["dur"]}</div></div>'
                   f'<span class="{cls}">{p["stops"][:1].upper() + p["stops"][1:]}</span></div>')
    return "".join(out)


def user_page(chat_id):
    esc = lambda v: html.escape(str(v), quote=True)
    p = next((u for u in load_users() if str(u.get("id")) == chat_id), {"id": chat_id})
    lines = "".join(f'<div class="m {"u" if c["who"] == "user" else "b"}"><div>{esc(c["text"])}</div>'
                    f'<small>{esc(c["time"])}</small></div>' for c in load_chat(chat_id)) or "<p>No messages yet.</p>"
    facts = [("Chat ID", p["id"]), ("Telegram", "@" + p["username"] if p.get("username") else "-"),
             ("Flies from", homes.get(chat_id, "-")), ("Language", p.get("language") or "-"),
             ("Messages", p.get("messages", 0)), ("First seen", p.get("first_seen", "-")), ("Last seen", p.get("last_seen", "-"))]
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{esc(p.get('name') or chat_id)} · Flight Bot</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
body{{margin:0;background:#eef2f8;color:#0f172a;font:16px/1.5 system-ui,"Segoe UI",sans-serif}}
header{{background:#0b2a5b;color:#fff;padding:20px max(4vw,16px)}} header a{{color:#b9cbe8}} h1{{margin:4px 0 0;font-size:26px}}
main{{max-width:820px;margin:0 auto;padding:24px 16px 48px}} section{{background:#fff;border:1px solid #d6dee9;border-radius:12px;padding:20px;margin-bottom:20px}}
dl{{display:grid;grid-template-columns:max-content 1fr;gap:6px 18px;margin:0}} dt{{font-weight:600;color:#475569}} dd{{margin:0}}
.m{{max-width:80%;margin:8px 0;padding:10px 14px;border-radius:14px;white-space:pre-wrap;overflow-wrap:anywhere}}
.u{{margin-left:auto;background:#dcfce7}} .b{{background:#f1f5f9}} small{{display:block;font-size:12px;color:#64748b;margin-top:4px}}
</style></head><body><header><a href="/">← Dashboard</a><h1>{esc(p.get('name') or 'Chat ' + chat_id)}</h1></header><main>
<section><dl>{"".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in facts)}</dl></section>
<section>{lines}</section></main></body></html>"""


class Dashboard(BaseHTTPRequestHandler):
    def page(self, result="", form=None, saved=False, teach_msg=""):
        s, form = load_settings(), form or {}
        rows = "".join(f"<tr><td>{h['time']}</td><td>{html.escape(h['trip'])}</td><td class=\"n\">{h['found']}</td>"
                       f"<td class=\"n\">{h['cheapest'] or '-'}</td></tr>" for h in history) \
            or '<tr><td colspan="4"><small>No searches yet.</small></td></tr>'
        esc = lambda v: html.escape(str(v), quote=True)
        body = PAGE.format(
            model_options="".join(
                f'<option value="{esc(m)}"{" selected" if m == s["gemini_model"] else ""}>{esc(label)}</option>'
                for m, label in GEMINI_MODELS + ([] if not s["gemini_model"] or s["gemini_model"] in dict(GEMINI_MODELS) else [(s["gemini_model"], s["gemini_model"])])),
            bot=esc(status["bot"]), dot="#3ddc84" if status["bot"].startswith("running") else "#f87171",
            saved='<div class="ok">Settings saved.</div><script>history.replaceState(null, "", "/")</script>' if saved else "", result=result, rows=rows,
            unknown_rows="".join(f"<tr><td>{esc(u['time'])}</td><td>{esc(u['text'])}</td><td>{esc(u['next'])}</td></tr>"
                                 for u in unknown) or '<tr><td colspan="3"><small>Nothing yet.</small></td></tr>',
            teach_msg=teach_msg, meaning_options="".join(f'<option value="{m}">' for m in MEANINGS),
            brain_rows="".join(
                f"<tr><td>{esc(w)}</td><td>{esc(i.get('code') or i.get('means'))}</td><td>{esc(i.get('from', ''))}</td><td>{esc(i.get('time', ''))}</td>"
                f'<td><form method="post" action="/forget"><input type="hidden" name="word" value="{esc(w)}">'
                f'<button style="min-height:32px;padding:0 12px;background:#64748b">Forget</button></form></td></tr>'
                for w, i in sorted([*BRAIN["places"].items(), *BRAIN["words"].items()], key=lambda x: x[1].get("time", ""), reverse=True))
            or '<tr><td colspan="5"><small>Nothing learned yet.</small></td></tr>',
            user_rows="".join(
                f"<tr><td>{esc(p.get('name') or '-')}</td><td>{esc('@' + p['username'] if p.get('username') else '-')}</td>"
                f"<td>{esc(p['id'])}</td><td>{esc(homes.get(str(p['id']), '-'))}</td><td>{esc(p.get('language') or '-')}</td>"
                f"<td class=\"n\">{esc(p.get('messages', 0))}</td><td>{esc(p.get('last_seen', ''))}</td>"
                f"<td><a href=\"/user?id={esc(p['id'])}\">Open chat</a></td></tr>" for p in load_users())
            or '<tr><td colspan="8"><small>No one yet.</small></td></tr>',
            f_o=esc(form.get("o", "KUL")), f_d=esc(form.get("d", "PER")),
            f_od=esc(form.get("od", "")), f_rd=esc(form.get("rd", "")),
            **{k: esc(v) for k, v in s.items()})
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def local_only(self):
        # the page shows your keys: refuse any Host but this PC (stops DNS-rebinding sites from reading it)
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            self.send_error(403)
            return False
        return True

    def do_GET(self):
        if not self.local_only():
            return
        path, _, query = self.path.partition("?")
        if path == "/":
            return self.page(saved=query == "saved=1")
        chat_id = urllib.parse.parse_qs(query).get("id", [""])[0]
        if path != "/user" or not re.fullmatch(r"-?\d{1,20}", chat_id):
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(user_page(chat_id).encode())

    def do_POST(self):
        if not self.local_only():
            return
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self.send_error(403)  # block other websites posting to this local dashboard
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return self.send_error(400)
        form = {k: v[0].strip() for k, v in urllib.parse.parse_qs(self.rfile.read(length).decode()).items()}
        if self.path == "/settings":
            s = load_settings()
            for k in DEFAULTS:
                s[k] = form.get(k, "")
            cur = s["currency"].upper()
            s["currency"] = cur if len(cur) == 3 and cur.isalpha() else "MYR"  # 3-letter code like MYR, AUD
            try:
                s["max_results"] = min(max(int(s["max_results"]), 1), 20)
            except ValueError:
                s["max_results"] = 8
            save_settings(s)
            self.send_response(303)
            self.send_header("Location", "/?saved=1")
            self.end_headers()
        elif self.path == "/teach":
            word = learn(form.get("word"), form.get("means"), "you")
            msg = (f'<div class="ok">Learned: {html.escape(word)} → {html.escape(form["means"])}</div>' if word else
                   '<div class="err">Not saved: the word can\'t be a number, date or a word the bot already knows, and '
                   '"means" must be an airport code (PER) or one of the suggestions.</div>')
            self.page(teach_msg=msg)
        elif self.path == "/forget":
            forget(form.get("word", ""))
            self.send_response(303)
            self.send_header("Location", "/#brain")
            self.end_headers()
        elif self.path == "/search":
            s = load_settings()
            q = " ".join(form.get(k, "") for k in ("o", "d", "od", "rd"))
            try:
                result = results_html(*run_search(q, s), s)
            except Exception as e:
                result = f'<div class="err">{html.escape(str(e))}</div>'
            self.page(result, form)
        else:
            self.send_error(404)


if __name__ == "__main__":
    threading.Thread(target=bot_loop, daemon=True).start()
    print(f"Dashboard: http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Dashboard).serve_forever()
