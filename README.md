# ✈️ Telegram Flight Bot

![A smiling cartoon plane flies from Kuala Lumpur to Perth while the bot answers a chat](assets/cartoon.svg)

Ask a Telegram bot for flights the way you'd ask a friend, in English, Malay, Chinese or any other language, and get every option it can find: prices, times, stops, layover lengths, the cheapest days and current promos.

<p align="center">
  <img src="assets/chat.png" width="380" alt="A chat with the bot: it greets Aisyah, asks which city she flies from, finds KL to Perth flights from 404 MYR with medals for the 3 cheapest, suggests cheaper days nearby, and lists deals with date buttons">
</p>
<p align="center"><sub>A real conversation with the bot's own code, using demo flight data.</sub></p>

## What it does

- **Talk normally.** No `/` commands needed. "KL to Bangkok next Friday for 5 days", "dari kl ke perth 2-5 jan" and "我想明天单程去珀斯" all work.
- **Friendly welcome.** On /start it greets people by name and asks which city they fly from, once.
- **Free understanding first.** A rule-based brain handles cities, dates, ranges, weekdays, trip length, Malay words, typos ("bangkock") and about 4,800 world cities. It costs nothing.
- **Gemini only when it's needed.** Hard messages, replies the free brain can't move forward (it would ask the same question again), and **voice notes** go to Gemini Flash-Lite, which reads the last few messages of the chat to know what the customer is answering. It has the best free tier (15 requests a minute, 500 a day). Without a Gemini key the bot still works.
- **A brain that learns.** Gemini teaches it Malay slang, Chinese and Tamil up front, and explains new words customers write, so next time no Gemini is needed (see [The brain](#the-brain)).
- **Cheapest day.** "cheapest day KL to Perth in January" or "bila paling murah ke Perth" compares every day of the month in one search and shows the 5 cheapest, with a button per day.
- **Promos and deals.** "promo to Bangkok" or "tawaran" shows the cheapest real fares for the next 30 days, plus airline sales found on the web. Gemini keeps the real ones; every link comes from the search, never from Gemini.
- **Cheaper days and full flights.** Every search also checks the 3 days either side, at the same time: "💡 save 180 MYR on Sunday", "⚠️ this day is much pricier, seats may be selling out", or "😕 no flights left, it may be full" with buttons for days that still have seats.
- **Remembers the conversation.** After a search you can just say "back on 23 Feb" or "what about Bangkok?" and it searches again.
- **Buttons for details.** Tap an option to see each leg, layover times, overnight stops and a "Book on Google Flights" link.
- **Many customers at once.** Up to 32 chats are served side by side; each customer's own messages are answered in order.
- **Local dashboard.** Settings, a test search, recent searches, every customer with their full chat, the brain, and the messages it didn't understand.

## How it works

```mermaid
flowchart TD
    U([Customer on Telegram]) -->|text or voice| B[Bot]
    B -->|voice note| V[Gemini: voice to text]
    V --> FB
    B --> FB{Free brain<br/>rules + learned words}
    FB -->|understood| T[Trip details]
    FB -->|"can't read it"| G[Gemini reads the message]
    G --> T
    G -->|new words it explained| BR[(brain/)]
    S[Gemini study:<br/>whole languages up front] --> BR
    BR --> FB
    T -->|something missing| Q[Ask: where to? when?]
    Q --> U
    T -->|one date| F[SerpApi: Google Flights]
    T -->|one date| C[SerpApi: nearby days calendar]
    T -->|cheapest day| C
    T -->|promo| C
    T -->|promo| W[SerpApi: web search] --> GP[Gemini keeps the real sales]
    F --> R[Reply with prices, medals, buttons]
    C --> R
    GP --> R
    R --> U
```

Searches that don't depend on each other (the flights and the nearby days, or the fares and the web sales) run at the same time, so the reply is as fast as the slowest one.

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

![The dashboard: settings, test search, recent searches, customers, the brain's learned words with Teach, Study with Gemini and Forget, and messages the bot didn't understand](assets/dashboard.png)
<p align="center"><sub>The dashboard, with demo data.</sub></p>

## Using the bot

Just type, or send a voice note (needs a Gemini key). Some things to try:

| Say | Gets you |
|---|---|
| `KL to Perth 20 Jan for 5 days, direct` | Flights, cheapest first, plus cheaper days nearby |
| `cheapest day to Bangkok in March` | The 5 cheapest days of the month |
| `promo to Bali` | Cheapest fares for 30 days + sales on the web |
| `back on 23 Feb` (after a search) | The same trip with a new return date |

| Command | Does |
|---|---|
| `/fly KUL PER 2026-12-08 2026-12-14` | Search directly (leave out the second date for one way) |
| `/home KUL` | Set the city you fly from |
| `/reset` | Forget the trip you're planning |
| `/help` | Show help and your chat ID |

## The brain

The free brain reads messages with rules. On top of that it keeps a list of learned words in `brain/places.json` and `brain/words.json`, which it swaps for words it knows before reading a message. It gets them three ways:

1. **Gemini study (up front).** On the dashboard, pick one of Malaysia's main languages (Malay slang, Chinese, Tamil) and click **Study with Gemini**. In one request Gemini writes the city names and trip words people type in that language. A real run for Chinese learned 82 words in 5 seconds, after which `我想后天从吉隆坡去曼谷单程` was read as KUL → BKK, the day after tomorrow, one way, with no Gemini call.
2. **From conversations.** When a customer writes something the free brain can't read, Gemini explains it, and each word is saved only if Gemini's own reading of the message agrees with it.
3. **From you.** **Teach** a word yourself (e.g. `kl sentral` → `KUL`), or **Forget** a wrong one.

| Word | Means |
|---|---|
| 吉隆坡 | KUL (Kuala Lumpur) |
| 单程 | one way |
| 后天 | the day after tomorrow |
| 最便宜 | cheapest |
| 我想 | ignore (filler: "I want") |

It can learn place names, one way, direct, back (return), to, from, today, tomorrow, the day after tomorrow, morning, afternoon, evening, weekend, cheapest and trip lengths ("5 days"). It never learns numbers, dates, words it already knows, or English words as "ignore".

## Customers

Every chat gets its own folder, `users/<chat id>/`, with `profile.json` (name, @username, language, first and last seen, message count) and `chat.jsonl` (every message both ways, and which flights they tapped) and `trip.json` (the trip being planned, so a restart never makes the bot forget it). When Gemini helps, it reads the last few messages of `chat.jsonl` so it knows what "5 days" or "both ways" is answering. The dashboard's **Customers** table lists them, and **Open chat** shows a whole conversation. Telegram doesn't give bots a user's country, so it shows the airport they fly from and their app language instead.

## Cost per message

| Customer does | SerpApi searches | Gemini requests |
|---|---|---|
| A normal search | 2 (1 if "check cheaper days nearby" is off) | 0 |
| Cheapest day | 1 | 0 |
| Promo | 2 | 1 |
| A message the free brain can't read | 0 | 1 |
| A voice note | 0 | 1 (+1 if it can't read the words) |
| Study one language (dashboard) | 0 | 1 |

## Limits

A test agent pushed the bot to its limits with the scripts in [`tests/limits/`](tests/limits/) (every network call mocked). Measured with each search taking 2 seconds:

| Load | Result |
|---|---|
| 50 customers at the same moment | all answered in 4.3 s |
| 200 customers at the same moment | all answered in 14.3 s (median 8.2 s) |
| A long message of unknown words | 57 ms |

**Fixed after the test:**
- Telegram "too many requests": the bot waits the time Telegram asks for and tries again, and never sends more than 25 messages a second.
- If Telegram refuses a formatted reply, the same words go out as plain text, so the customer always gets an answer. The chat log only records replies Telegram accepted.
- Long text is cut to Telegram's 4,096 limit the way Telegram counts it (an emoji counts 2), and voice transcripts are capped.
- A Gemini call that hangs gives up after 45 seconds instead of blocking the bot.
- Files are written all-or-nothing, so a crash can't leave a broken file that stops the bot starting. A broken brain file is set aside, not overwritten.
- Stickers and photos no longer restart the conversation; photo captions are read.
- 8 workers became 32, so 200 customers take 14 s instead of 51 s.

**Known limits:**
- **Free plans.** A typical customer (3 searches and a cheapest-day check) uses about 7 SerpApi searches. Check your SerpApi plan; turning off "check cheaper days nearby" saves about 40%. Gemini's free tier allows 15 requests a minute, so a burst of hard messages gets "try again in a minute".
- **Brain size.** Reading a message takes about 20 ms with 1,000 learned words, 125 ms with 5,000 and 490 ms with 20,000. Studying one language adds about 80 words.
- **Memory.** Each chat keeps its last 5 searches in memory, about 96 KB, until the bot restarts.
- **Dashboard with many customers.** The customer list reads every `profile.json`: about 0.1 s for 1,000 customers and 1.3 s for 10,000.
- **Group chats** share one trip between everyone in the group.


## Tests

```bash
python test_app.py
```

The tests mock every network call, so no keys are needed. On Windows, set `PYTHONIOENCODING=utf-8` first. They cover the brain in English, Malay and Chinese, Gemini's answers being checked, learning and study, cheapest days, promos, nearby days, the welcome, many chats at once, the dashboard, and every bug found by the test agents. `tests/human/play.py` replays about 90 customer-style conversations (English, Manglish, Malay) offline, to read the bot's answers like a customer would.

`tests/limits/` holds the load and limit probes described above; they measure rather than pass or fail.

`python tools/make_screenshots.py` rebuilds the two pictures above from the real code with demo data (needs Microsoft Edge).

## Files

| File | What |
|---|---|
| `app.py` | The bot, the language brain and the dashboard |
| `test_app.py` | Self-test |
| `airports.json` | World cities → airport codes |
| `make_airports.py` | Rebuilds `airports.json` from OurAirports |
| `tests/limits/` | Load and limit probes |
| `tools/make_screenshots.py` | Rebuilds the README pictures |

## Security

- Your keys live in `settings.json`, users' home airports in `homes.json`, customers' chats in `users/` and learned words in `brain/`. All stay on your machine and are git-ignored.
- Customer chats are personal data: tell your users their messages are saved.
- The dashboard only listens on `127.0.0.1` and rejects other hosts and cross-site posts.
- Put your own chat ID in **Allowed chat IDs**, or anyone who finds your bot can spend your SerpApi searches.

## Credits

- Flight data: [SerpApi Google Flights](https://serpapi.com/google-flights-api) and [Google Flights Calendar](https://serpapi.com/google-flights-calendar-api) APIs
- Language help: [Gemini API](https://ai.google.dev/)
- Airport data: [OurAirports](https://ourairports.com/data/) (public domain)
