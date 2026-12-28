"""Watchdog for the flight bot: run every 2 minutes by flightbot-watchdog.timer (see deploy/setup.sh).

Checks the bot is alive and answering. Fixes what it can (restarts a frozen bot, makes the bot answer a customer
who was left waiting) and tells the owner on Telegram (owner_chat_id in the dashboard settings).
Stdlib only. Remembers what it already reported in logs/watchdog.json, so each problem is told once."""
import json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DASH = "http://127.0.0.1:8000"
WAIT = 120          # a customer with no reply for this long = stuck
SLOW = 60           # a reply slower than this = lag
PENDING_MAX = 180   # Telegram messages nobody has read for this long = the bot stopped reading
PROMISE = re.compile(r"\b(let me (check|look|search|find)|i'?ll (check|look|search|find)|checking (now|again|for you)|"
                     r"give me a (moment|sec)|sekejap|tunggu kejap|jap ya)\b", re.I)


def tg(token, method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=urllib.parse.urlencode(params).encode())
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def http(url, form=None, timeout=15):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode() if form else None)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def restart():
    subprocess.run(["sudo", "-n", "systemctl", "restart", "flightbot"], check=False, timeout=60)


def stamp(text):
    return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))


def waiting_customers(users, now):
    """[(chat id, name, what happened, their last message, minutes)] for chats where the bot left someone hanging
    in the last hour: no reply at all, or a reply that promised a search that never came."""
    found = []
    for f in users.glob("*/chat.jsonl"):
        try:
            chat = [json.loads(line) for line in f.read_text("utf-8").splitlines()[-6:] if line.strip()]
            age = now - stamp(chat[-1]["time"])
        except (OSError, ValueError, KeyError, IndexError):
            continue
        last = chat[-1]
        if not WAIT <= age <= 3600:
            continue
        if last["who"] == "user":
            kind = "got no reply"
        elif PROMISE.search(last["text"]) and len(last["text"]) < 300:
            kind = f"was told \"{last['text'][:80]}\" but nothing came"
        else:
            continue
        said = next((c["text"] for c in reversed(chat) if c["who"] == "user"), "")
        name = (json.loads((f.parent / "profile.json").read_text("utf-8")).get("name") if (f.parent / "profile.json").exists()
                else None) or f"Chat {f.parent.name}"
        found.append((f.parent.name, name, kind, said[:120], int(age // 60), last["time"]))
    return found


def slow_replies(users, now, window=600):
    """Seconds each reply took, for customer messages in the last `window` seconds."""
    gaps = []
    for f in users.glob("*/chat.jsonl"):
        try:
            chat = [json.loads(line) for line in f.read_text("utf-8").splitlines()[-20:] if line.strip()]
        except (OSError, ValueError):
            continue
        for a, b in zip(chat, chat[1:]):
            try:
                if a["who"] == "user" and b["who"] == "bot" and now - stamp(a["time"]) <= window:
                    gaps.append(stamp(b["time"]) - stamp(a["time"]))
            except (KeyError, ValueError):
                pass
    return gaps


def new_errors(log, state):
    """Error and problem events written since the last run (reads only the new part of the log)."""
    try:
        size = log.stat().st_size
    except OSError:
        return []
    start = state.get("log_pos", size)  # first run: start from now, not the whole history
    if start > size:  # the log was rotated
        start = 0
    with open(log, "rb") as f:
        f.seek(start)
        chunk = f.read().decode("utf-8", "replace")
    state["log_pos"] = size
    out = []
    for line in chunk.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("kind") in ("error", "problem"):
            out.append(e)
    return out


def check(here=HERE, now=None, tg=tg, http=http, restart=restart):
    """One round. Returns the messages it sent (or would send) to the owner."""
    now = now or time.time()
    s = json.loads((here / "settings.json").read_text("utf-8"))
    state_file = here / "logs" / "watchdog.json"
    state = json.loads(state_file.read_text("utf-8")) if state_file.exists() else {}
    lan = (os.environ.get("DASHBOARD_LAN", "").split(",")[0].strip() or "127.0.0.1")
    page = f"http://{lan}:8000/user?id="
    tell = []

    try:  # 1. the bot's own web server answers (a frozen bot doesn't)
        http(DASH + "/bell")
        state.pop("down", None)
    except Exception as e:
        restart()
        if not state.get("down"):
            tell.append(f"🚨 The bot wasn't responding ({type(e).__name__}). I restarted it.")
        state["down"] = now

    try:  # 2. Telegram messages piling up unread = the bot stopped reading them
        pending = tg(s["bot_token"], "getWebhookInfo")["result"].get("pending_update_count", 0)
        if pending and now - state.setdefault("pending_since", now) > PENDING_MAX:
            restart()
            tell.append(f"🚨 {pending} customer message(s) were waiting unread for {int((now - state['pending_since']) // 60)} min. "
                        "I restarted the bot.")
            state["pending_since"] = now
        elif not pending:
            state.pop("pending_since", None)
    except Exception as e:
        if not state.get("tg_down"):
            tell.append(f"⚠️ Can't reach Telegram ({type(e).__name__}): the internet may be down.")
        state["tg_down"] = now
    else:
        state.pop("tg_down", None)

    first_run = "handled" not in state  # start from now: don't message customers about chats from before
    handled = state.get("handled", [])  # 3. customers left hanging: make the bot answer again, once
    for cid, name, kind, said, minutes, when in waiting_customers(here / "users", now):
        key = f"{cid}:{when}"
        if key in handled or first_run:
            handled.append(key)
            continue
        handled.append(key)
        retried = state.setdefault("retried", {})
        if now - retried.get(cid, 0) < 1800:  # answering again didn't help: a person should look (no retry loop)
            fixed = "Answering again didn't help: please reply from the dashboard."
        else:
            retried[cid] = now
            try:
                http(DASH + "/retry", {"id": cid})
                fixed = "I made the bot answer their last message again."
            except Exception:
                fixed = "I couldn't make the bot answer: reply from the dashboard."
        tell.append(f"⏳ {name} {kind} ({minutes} min) after: \"{said}\"\n{fixed}\n{page}{cid}")
    state["handled"] = handled[-200:]

    gaps = slow_replies(here / "users", now)  # 4. lag: at most one message an hour
    slow = [g for g in gaps if g > SLOW]
    if len(slow) >= 2 and now - state.get("lag_told", 0) > 3600:
        tell.append(f"🐢 The bot is slow: {len(slow)} of {len(gaps)} replies in the last 10 min took over {SLOW} s "
                    f"(slowest {int(max(slow))} s). Gemini or SerpApi may be busy.")
        state["lag_told"] = now

    errors = new_errors(here / "logs" / "events.jsonl", state)  # 5. new errors since last time
    if errors:
        first = errors[-1]["text"].strip().splitlines()
        tell.append(f"❗ {len(errors)} new error(s)/problem(s). Latest: {first[-1][:200] if first else '?'}\n"
                    f"Ask Claude to \"check the agent\" for details.")

    owner = str(s.get("owner_chat_id") or "").strip()
    for text in tell:
        print(text, flush=True)  # also in: journalctl -u flightbot-watchdog
        if owner and s.get("bot_token"):
            try:
                tg(s["bot_token"], "sendMessage", chat_id=owner, text="🐕 Bot watchdog\n" + text, disable_web_page_preview="true")
            except Exception as e:
                print("could not tell the owner:", e, file=sys.stderr)
    state_file.parent.mkdir(exist_ok=True)
    state_file.write_text(json.dumps(state), "utf-8")
    return tell


if __name__ == "__main__":
    check()
