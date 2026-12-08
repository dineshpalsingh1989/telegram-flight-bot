import time, threading, random, json, io, traceback, sys
from common import *

def run_burst(n, nearby, sleep=2.0, text="kl to perth 15 jan 2099 one way"):
    SLEEP["serp"] = sleep
    s = dict(S, nearby_days=nearby)
    calls.clear(); sent.clear()
    t0 = time.perf_counter()
    with patches():
        for i in range(n):
            cid = 100000 + i + (1000 if nearby else 0) + n * 10
            m = {"chat": {"id": cid}, "text": text, "from": {"first_name": "U"}}
            app.dispatch(cid, lambda m=m: app.handle("t", m, s))
        while calls["tg:sendMessage"] < n and time.perf_counter() - t0 < 600:
            time.sleep(0.02)
    el = time.perf_counter() - t0
    times = sorted(t - t0 for t, meth, kw in sent if meth == "sendMessage")
    print(f"burst n={n} nearby={nearby} serp_sleep={sleep}s: all answered in {el:.1f}s; first reply {times[0]:.1f}s, median {times[len(times)//2]:.1f}s, last {times[-1]:.1f}s; serp calls={sum(v for k,v in calls.items() if k.startswith('serp'))}")
    # max sendMessage per second
    per = {}
    for t in times: per[int(t)] = per.get(int(t), 0) + 1
    print("   peak sendMessage/s:", max(per.values()))

run_burst(50, False)
run_burst(200, False)
run_burst(50, True)
# no-search burst (e.g. 200 x /start): how fast do sends go out? (tg mocked as instant)
SLEEP["serp"] = 0
calls.clear(); sent.clear()
t0 = time.perf_counter()
with patches():
    for i in range(400):
        cid = 900000 + i
        app.dispatch(cid, lambda cid=cid: app.handle("t", {"chat": {"id": cid}, "text": "/start"}, S))
    while calls["tg:sendMessage"] < 400: time.sleep(0.01)
print(f"400 x /start with instant Telegram: {time.perf_counter()-t0:.2f}s -> {400/(time.perf_counter()-t0):.0f} msg/s (Telegram global cap ~30/s)")

# order: one chat sends 30 messages while 100 others search
SLEEP["serp"] = 0.2
calls.clear(); sent.clear()
with patches():
    for i in range(100):
        cid = 500000 + i
        app.dispatch(cid, lambda cid=cid: app.handle("t", {"chat": {"id": cid}, "text": "kl to perth 15 jan 2099 one way"}, S))
    for k in range(30):
        app.dispatch(42, lambda k=k: app.handle("t", {"chat": {"id": 42}, "text": f"/home k{k:02d}x"[:9] if False else f"/home {'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[k%26]}{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[k//26]}A"}, S))
    t0 = time.perf_counter()
    while app._queues and time.perf_counter() - t0 < 120: time.sleep(0.05)
lines = [json.loads(l)["text"] for l in (app.USERS_DIR / "42" / "chat.jsonl").read_text("utf-8").splitlines() if '"user"' in l]
exp = [f"/home {'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[k%26]}{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[k//26]}A" for k in range(30)]
print("one chat's order held under load:", lines == exp, "| final home:", app.homes.get("42"), "(expected", exp[-1][-3:].upper(), ")")

# head-of-line: 8 chats whose Gemini call hangs -> does everybody else stop?
SLEEP["serp"] = 0
hang = threading.Event()
c = mock.MagicMock()
c.models.generate_content.side_effect = lambda **kw: hang.wait(8) and None
calls.clear(); sent.clear()
sg = dict(S, gemini_key="k")
with patches(gem=c):
    for i in range(8):
        app.dispatch(700 + i, lambda i=i: app.handle("t", {"chat": {"id": 700 + i}, "text": "zzqq blorp"}, sg))
    time.sleep(0.3)
    t0 = time.perf_counter()
    app.dispatch(799, lambda: app.handle("t", {"chat": {"id": 799}, "text": "/help"}, sg))
    while not any(kw.get("chat_id") == 799 and m == "sendMessage" for _, m, kw in sent): time.sleep(0.01)
    print(f"8 slow Gemini calls (8 s each) -> an unrelated /help waited {time.perf_counter()-t0:.1f}s")
    hang.set()
