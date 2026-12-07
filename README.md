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
- **Gemini only when it's needed.** If you add a Gemini key, hard messages and **voice notes** go to Gemini Flash-Lite, which has the best free tier (15 requests a minute, 500 a day). Without a key the bot still works. If Google is busy or the free limit runs out, customers get a friendly "try again in a minute".
- **It learns.** When Gemini reads words the free brain didn't know, the bot saves them in the `brain/` folder, so next time no Gemini is needed (see [The brain](#the-brain)).
- **It remembers the conversation.** It asks for what's missing (where from? when?) and remembers your home airport. After a search you can just say "back on 23 Feb" or "what about Bangkok?" and it searches again.
- **Buttons for details.** Tap an option to see each leg, layover times, overnight stops and a "Book on Google Flights" link.
- **Local dashboard.** Set keys, currency, results per search and allowed users; run a test search; see recent searches, the messages the bot didn't understand, everything the brain learned, and every customer with their full chat.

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

## The brain

1. A customer writes something the free brain can't fully read, e.g. `我想明天单程去珀斯` ("I want a one-way flight to Perth tomorrow").
2. Gemini reads it and explains each word.
3. The bot saves the words, then understands them free next time:

| Word | Means |
|---|---|
| 明天 | tomorrow |
| 单程 | one way |
| 去 | to |
| 珀斯 | PER (Perth) |
| 我想 | ignore (filler) |

It can learn place names, plus one way, direct, back (return), to, from, today, tomorrow, the day after tomorrow, morning, afternoon, evening, weekend and trip lengths ("5 days"). A word is only saved when Gemini's own reading of the message agrees with it, and never if it's a number, a date or a word the bot already knows.

The words live in `brain/places.json` and `brain/words.json`. On the dashboard you can see them all, **Teach** your own (e.g. `kl sentral` → `KUL`) and **Forget** a wrong one.

## Customers

Every chat gets its own folder, `users/<chat id>/`, with `profile.json` (name, @username, language, first and last seen, message count) and `chat.jsonl` (every message both ways, and which flights they tapped). The dashboard's **Customers** table lists them, and **Open chat** shows a whole conversation. Telegram doesn't give bots a user's country, so it shows the airport they fly from and their app language instead.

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

- Your keys live in `settings.json`, users' home airports in `homes.json`, customers' chats in `users/` and learned words in `brain/`. All stay on your machine and are git-ignored.
- Customer chats are personal data: tell your users their messages are saved.
- The dashboard only listens on `127.0.0.1` and rejects other hosts and cross-site posts.
- Put your own chat ID in **Allowed chat IDs**, or anyone who finds your bot can spend your SerpApi searches.

## Credits

- Flight data: [SerpApi Google Flights API](https://serpapi.com/google-flights-api)
- Airport data: [OurAirports](https://ourairports.com/data/) (public domain)
