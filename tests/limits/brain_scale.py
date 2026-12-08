import time, re
from common import *
from words import gen_words
msgs = ["kl to perth 15 jan one way", "我想去珀斯 明天 单程", "nak pergi bangkok esok balik 20/12 direct 2 adults"]
def t(f, reps):
    t0 = time.perf_counter()
    for _ in range(reps): f()
    return (time.perf_counter() - t0) / reps * 1000
for n in (0, 1000, 5000, 20000):
    ws = gen_words(n)
    app.BRAIN = {"places": {w: {"code": "PER"} for w in ws[: n // 2]}, "words": {w: {"means": "tomorrow"} for w in ws[n // 2:]}}
    re.purge()
    reps = 20 if n <= 1000 else 3
    row = []
    for name, f in (("apply_brain", lambda m: app.apply_brain(m)), ("_places", lambda m: app._places(m, m.lower())),
                    ("unexplained_foreign", lambda m: app.unexplained_foreign(m)), ("understand", lambda m: app.understand(m, {}))):
        row.append(f"{name}={max(t(lambda: f(m), reps) for m in msgs):.0f}ms")
    # one message = understand + unexplained_foreign (+ _places twice more on the ask_home path)
    per_msg = max(t(lambda: (app.understand(m, {}), app.unexplained_foreign(m)), reps) for m in msgs)
    print(f"words={n:>6}: " + ", ".join(row) + f" | per message ~{per_msg:.0f}ms")
    if n == 5000:
        app._save_brain("words"); t0 = time.perf_counter(); app.learn("zzzzzzzz", "PER", "x"); lt = (time.perf_counter() - t0) * 1000
        sz = sum((app.BRAIN_DIR / f"{k}.json").stat().st_size for k in ("places", "words"))
        print(f"   learn() at 5k words: {lt:.0f}ms, rewrites {(app.BRAIN_DIR/'places.json').stat().st_size/1024:.0f} KB file (brain total {sz/1024:.0f} KB)")
# typo fixer cost with no brain
app.BRAIN = {"places": {}, "words": {}}
for k in (1, 10, 50, 200):
    m = " ".join(f"to zxcv{chr(97 + i % 26)}b" for i in range(k))
    print(f"typo fixer: {k} x 'to <unknown word>' ({len(m)} chars) -> understand {t(lambda: app.understand(m, {}), 1):.0f}ms")
long = ("to qwerty " * 410)[:4096]
print(f"4096-char message of 'to qwerty' -> understand {t(lambda: app.understand(long, {}), 1)/1000:.1f}s")
