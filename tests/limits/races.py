import time, threading, random, json, io, collections
from common import *
errs = collections.Counter()
stop = threading.Event()
from words import gen_words; words = gen_words(300)
for w in words[:100]:
    app.learn(w, "tomorrow", "t")

def teacher():
    while not stop.is_set():
        w = random.choice(words)
        try:
            app.learn(w, random.choice(["tomorrow", "PER", "one way"]), "t") if random.random() < .6 else app.forget(w)
        except Exception as e: errs["learn/forget " + type(e).__name__ + ": " + str(e)[:60]] += 1
def reader():
    while not stop.is_set():
        t = " ".join(random.sample(words, 5)) + " kl to perth"
        for f in (lambda: app.apply_brain(t), lambda: app._places(t, t.lower()), lambda: app.unexplained_foreign(t),
                  lambda: app.understand(t, {})):
            try: f()
            except Exception as e: errs["reader " + type(e).__name__ + ": " + str(e)[:60]] += 1
ths = [threading.Thread(target=teacher) for _ in range(3)] + [threading.Thread(target=reader) for _ in range(5)]
[t.start() for t in ths]; time.sleep(10); stop.set(); [t.join() for t in ths]
print("brain race (10 s, 3 teachers / 5 readers):", dict(errs) or "no errors")
for k in ("places", "words"):
    f = app.BRAIN_DIR / f"{k}.json"
    on_disk = json.loads(f.read_text("utf-8"))
    print(f"  {k}.json valid, {len(on_disk)} entries; matches memory: {on_disk == app.BRAIN[k]}")

# remember_home from 200 threads
ths = [threading.Thread(target=app.remember_home, args=(i, "KUL")) for i in range(200)]
[t.start() for t in ths]; [t.join() for t in ths]
print("remember_home x200 threads ->", len(json.loads(app.HOMES_FILE.read_text())), "entries on disk")

# dashboard page() rendering while 30 threads write chats
class Stub:
    def __init__(s): s.wfile = io.BytesIO()
    def send_response(s, c): pass
    def send_header(s, *a): pass
    def end_headers(s): pass
for i in range(300): app.log_chat(i, "user", "hi", {"first_name": "A"})
stop.clear(); perr = collections.Counter(); seen = []
def writer(k):
    while not stop.is_set():
        app.log_chat(random.randrange(300), "user", "x" * 200, {"first_name": "B"})
        app.history.insert(0, {"time": "t", "trip": "x", "found": 1, "cheapest": 1}); del app.history[50:]
        app.unknown.insert(0, {"time": "t", "text": "x", "next": "n"}); del app.unknown[50:]
def render():
    while not stop.is_set():
        st = Stub()
        try:
            app.Dashboard.page(st); seen.append(st.wfile.getvalue().count(b"Open chat"))
        except Exception as e: perr[type(e).__name__ + ": " + str(e)[:80]] += 1
ths = [threading.Thread(target=writer, args=(k,)) for k in range(30)] + [threading.Thread(target=render) for _ in range(2)] + [threading.Thread(target=teacher)]
[t.start() for t in ths]; time.sleep(8); stop.set(); [t.join() for t in ths]
print(f"page() x{len(seen)} during writes: errors={dict(perr) or 0}; customers shown min={min(seen)} max={max(seen)} of 300")
# log_chat throughput (global lock)
t0 = time.perf_counter(); n = 0
def lw():
    global n
    for _ in range(200): app.log_chat(random.randrange(1000, 1100), "user", "hello there", None); n += 1
ths = [threading.Thread(target=lw) for _ in range(8)]; [t.start() for t in ths]; [t.join() for t in ths]
print(f"log_chat throughput, 8 threads: {n/(time.perf_counter()-t0):.0f} lines/s (all customers share one lock)")
