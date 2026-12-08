# Limit probes

Scripts a test agent wrote to find where the bot breaks. They measure; they don't pass or fail. Every network call (Telegram, SerpApi, Gemini) is mocked and all files go to a temp folder, so they cost nothing and never touch your real data.

Run one from this folder, e.g. `python concurrency.py` (on Windows set `PYTHONIOENCODING=utf-8` first).

| Script | Measures |
|---|---|
| `concurrency.py` | 50 and 200 customers at once: total time, order per chat |
| `races.py` | Many threads changing shared data at once (brain, homes, chat logs, dashboard) |
| `tglimits.py` | Telegram rules: 4096-character messages, 64-byte button data, sending speed |
| `brain_scale.py` | Speed of the brain with 0 to 20,000 learned words |
| `storage.py` | File growth and dashboard speed with many customers |
| `memory.py` | Memory used per chat |
| `cost.py` | SerpApi and Gemini calls per customer action |
| `odd.py` | Odd input: stickers, huge numbers, 100 places, broken buttons, group chats |
| `common.py` | Shared mocks |

The findings, and what was fixed, are in the main README under [Limits](../../README.md#limits).
