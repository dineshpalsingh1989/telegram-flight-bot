import time, io, json, os
from common import *
s = dict(S)
calls.clear()
# bytes per message: one real search exchange
with patches():
    app.handle("t", {"chat": {"id": 1}, "text": "kl to perth 15 jan 2099 one way", "from": {"first_name": "A", "username": "a"}}, s)
f = app.USERS_DIR / "1" / "chat.jsonl"
per = f.stat().st_size
print(f"one search message -> chat.jsonl +{per} bytes (user line + bot reply), profile.json {(app.USERS_DIR/'1'/'profile.json').stat().st_size} B rewritten 2x")
print(f"  10k messages in one chat ~ {per*10000/1e6:.1f} MB chat.jsonl")
# 10k log_chat lines in one chat: time + load_chat cost
t0 = time.perf_counter()
for i in range(10000): app.log_chat(2, "user" if i % 2 else "bot", "x" * 600, {"first_name": "B"})
print(f"10k log_chat calls: {time.perf_counter()-t0:.1f}s ({(time.perf_counter()-t0)/10:.2f} ms each); file {(app.USERS_DIR/'2'/'chat.jsonl').stat().st_size/1e6:.1f} MB")
t0 = time.perf_counter(); app.load_chat("2"); print(f"load_chat (dashboard user page) on it: {(time.perf_counter()-t0)*1000:.0f} ms")
t0 = time.perf_counter(); h = app.user_page("2"); print(f"user_page html: {(time.perf_counter()-t0)*1000:.0f} ms, {len(h)/1e3:.0f} KB")
class Stub:
    def __init__(s): s.wfile = io.BytesIO()
    def send_response(s, c): pass
    def send_header(s, *a): pass
    def end_headers(s): pass
for n in (1000, 10000):
    have = len(list(app.USERS_DIR.iterdir()))
    for i in range(have, n):
        d = app.USERS_DIR / str(10_000_000 + i); d.mkdir()
        (d / "profile.json").write_text(json.dumps({"id": 10_000_000 + i, "name": "N", "messages": 3, "last_seen": "2026-12-01 10:00:00"}))
    t0 = time.perf_counter(); app.load_users(); lu = (time.perf_counter() - t0) * 1000
    st = Stub(); t0 = time.perf_counter(); app.Dashboard.page(st); pg = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter(); app.user_page("2"); up = (time.perf_counter() - t0) * 1000
    print(f"{n} customer folders: load_users {lu:.0f} ms; dashboard page {pg:.0f} ms, {len(st.wfile.getvalue())/1e6:.1f} MB HTML; one user_page {up:.0f} ms")
