# ✈️ Telegram Flight Bot

![A smiling cartoon plane flies from Kuala Lumpur to Perth while the bot answers a chat](assets/cartoon.svg)

Ask a Telegram bot for flights the way you'd ask a friend, in English or Malay, and get every option it can find: prices, times, stops and layover lengths, like Google Flights.

```
you:  nak pergi Perth esok
bot:  1. 489 MYR · direct
      14:10 → 19:55 · 5h45m
      2. 512 MYR · 1 stop · 2h10m in SIN
      ...
```

## What it does

- **Talk normally.** You don't need `/` commands. "KL to Bangkok next Friday for 5 days", "dari kl ke perth 2-5 jan", "cheapest direct flight to Tokyo in the morning" all work.
- **Free understanding first.** A rule-based brain handles cities, dates, ranges, weekdays, trip length, Malay words, typos ("bangkock") and about 4,800 world cities. It costs nothing.
- **Gemini only when it's needed.** If you add a Gemini key, hard messages and **voice notes** go to a cheap Gemini model. Without a key the bot still works.
- **It asks back.** If it's missing something (where from? when?), it asks, and it remembers your home airport.
- **Buttons for details.** Tap an option to see each leg, layover times, overnight stops and a "Book on Google Flights" link.
- **Local dashboard.** Set keys, currency, results per search and allowed users; run a test search; see recent searches and messages the bot didn't understand.

## Quick start

You need Python 3.10+ and:

| Key | Where to get it | Required |
|---|---|---|
| Telegram bot token | [@BotFather](https://t.me/BotFather) → `/newbot` | yes |
| SerpApi key | [serpapi.com](https://serpapi.com) (free plan available) | yes |
| Gemini API key | [Google AI Studio](https://aistudio.google.com/apikey) | no |

```bash
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:8000**, paste your keys, save, and message your bot.

## Using the bot

Just type, or send a voice note (needs a Gemini key). Commands also work:

| Command | Does |
|---|---|
| `/fly KUL PER 2026-12-08 2026-12-14` | Search directly (leave out the second date for one way) |
| `/home KUL` | Set your home airport |
| `/reset` | Forget the trip you're planning |
| `/help` | Show help |

## Tests

```bash
python test_app.py
```

The tests mock every network call, so no keys are needed. On Windows, set `PYTHONIOENCODING=utf-8` first.

## Files

| File | What |
|---|---|
| `app.py` | The bot, the language brain and the dashboard |
| `test_app.py` | Self-test |
| `airports.json` | World cities → airport codes |
| `make_airports.py` | Rebuilds `airports.json` from OurAirports |

## Security

- Your keys live in `settings.json` and users' home airports in `homes.json`. Both stay on your machine and are git-ignored.
- The dashboard only listens on `127.0.0.1` and rejects other hosts and cross-site posts.
- Put your own chat ID in **Allowed chat IDs**, or anyone who finds your bot can spend your SerpApi searches.

## Credits

- Flight data: [SerpApi Google Flights API](https://serpapi.com/google-flights-api)
- Airport data: [OurAirports](https://ourairports.com/data/) (public domain)
