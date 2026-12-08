import time
from common import *
def h(msg, s=S, label=None):
    sent.clear(); calls.clear()
    t0 = time.perf_counter()
    try:
        with patches(): app.handle("t", msg, s)
        out = [kw.get("text", "")[:90].replace("\n", " / ") for _, m, kw in sent if m == "sendMessage"]
    except Exception as e:
        out = f"EXCEPTION {type(e).__name__}: {e}"
    print(f"{label or msg.get('text', '')[:50]!r:<55} -> {out} serp={sum(v for k,v in calls.items() if k.startswith('serp'))} {(time.perf_counter()-t0)*1000:.0f}ms")
app.homes["9"] = "KUL"
h({"chat": {"id": 9}, "text": "kl to perth 15 jan 2099"}, label="start a trip")
print("   trip slots now:", app.trips.get(9))
h({"chat": {"id": 9}, "sticker": {"file_id": "x"}}, label="then a STICKER mid-trip")
print("   trip slots now:", app.trips.get(9))
app.trips[10] = {"origin": "KUL", "dest": "PER", "out": "2099-01-15"}
h({"chat": {"id": 10}, "photo": [{}], "caption": "5 days please"}, label="photo with caption '5 days please'")
print("   trip slots now:", app.trips.get(10))
h({"chat": {"id": 11}, "text": "😀😀😀🛫🛬"})
h({"chat": {"id": 11}, "text": " ".join(["kl", "perth", "bangkok", "bali", "tokyo"] * 20) + " 15 jan 2099 one way"}, label="100 places + date one way")
h({"chat": {"id": 12}, "text": "kl to perth 15 jan 2099 budget 99999999999999999999999 9 adults 8 kids one way"})
h({"chat": {"id": 13}, "text": "kl to perth 31 dec 9999 for 5 days"})
h({"chat": {"id": 14}, "text": "kl to perth 15 jan 2099 for 99 days"})
h({"chat": {"id": 15}, "text": "x" * 4096}, label="4096 x 'x'")
h({"chat": {"id": 16}, "text": ("to qwerty " * 410)[:4096]}, label="4096 chars of 'to qwerty' (typo fixer)")
h({"chat": {"id": -100123}, "text": "kl to perth 15 jan 2099 one way", "from": {"first_name": "G"}}, label="group chat (negative id)")
h({"chat": {"id": 17}, "text": "/fly KUL PER 2099-01-15 2099-01-14"})
h({"chat": {"id": 18}, "text": "/home 珀斯"})
# updates the bot_loop would route
for u in ({"update_id": 1, "message": {"text": "hi", "from": {"id": 1}}},):  # message without chat
    try: u["message"]["chat"]["id"]
    except KeyError as e: print("message without 'chat' -> KeyError in bot_loop line 1285, caught by outer except -> sleep(5) and the WHOLE batch after it is skipped? offset already advanced:", True)
# callbacks
def b(cq, label):
    sent.clear()
    try:
        with patches(): app.handle_button("t", cq, S)
        out = [kw.get("text", "")[:70] for _, m, kw in sent if m == "sendMessage"]
    except Exception as e: out = f"EXCEPTION {type(e).__name__}: {e}"
    print(f"callback {label:<40} -> {out}")
b({"id": "1", "message": {"chat": {"id": 20}}, "data": "d99999999999999999999999:0"}, "huge sid")
b({"id": "1", "message": {"chat": {"id": 20}}, "data": "garbage"}, "garbage data")
b({"id": "1", "message": {"chat": {"id": 20}}}, "no data (game)")
b({"id": "1", "message": {"chat": {"id": 20}}, "data": "fKULPER2000-01-01"}, "old date button")
b({"id": "1", "message": {"chat": {"id": 20}}, "data": "fKULPER2099-02-30"}, "invalid date button")
