# kik

A personal agent that runs on your laptop and talks to you from Telegram.

It has real tools: files, web, memory, a scheduler, Gmail and Calendar and Drive on your own account, image generation, voice replies. It also has senses on the machine: a camera it can look through, a microphone it records from and speaks through, image editing, and video built with ffmpeg. Memory is markdown files on your disk under git. You choose the model with one line in `.env`.

Anything that changes something outside the laptop, an email, a draft, an appointment, waits for you to confirm it in chat first.

It is built on open components (Pydantic AI, python-telegram-bot, APScheduler, SQLite, Google APIs). It is not a copy of a paid product.

## Running it

Python 3.10 or newer, on Windows 10/11, Linux or macOS. ffmpeg is needed only for voice replies.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows.  source .venv/bin/activate on Linux and macOS
pip install -r requirements.txt
cp .env.example .env              # then fill in what you have
python run.py doctor              # what is installed, what is missing, and how to install it
python run.py dryrun              # the whole pipeline on a stub model: no keys, no network
python run.py setup               # Telegram, Google, voice, one pass
python run.py bot                 # start it
```

`AGENT_MODEL` in `.env` picks the brain. `stub` is a fake model for trying the thing without any key. `ollama:qwen2.5:7b` runs on the laptop. The cloud providers each take their own key, and any key you don't have is skipped instead of failing the start.

Optional backends have their own requirements files: `requirements-vision.txt` for camera and microphone, `requirements-meetings.txt` for the browser and meeting recording, `requirements-stt.txt` for local transcription, `requirements-embeddings.txt` for semantic memory search, `requirements-voice.txt` for a local Piper voice. `doctor` tells you which one a missing feature needs.

## What it does

- Files and web: a confined workspace, page fetch, search.
- Memory: markdown notes in `data/memory/`, committed to git. Keyword search by default, semantic search when the embeddings extra is installed.
- Schedule: APScheduler with its own SQLite store. `run.py jobs` lists them.
- Google: Gmail search, read, draft, send; Calendar read and create; Drive read and download, through OAuth on your account.
- Approvals: every write outside the laptop becomes a pending action. `run.py pending`, then `/confirm` or `/cancel`.
- Voice: replies as ogg voice notes with edge-tts, which needs no key, or fully offline with Piper.
- Senses: a photo from the laptop camera and a question about it, microphone to transcription to a spoken answer, local edits with Pillow, video assembled with ffmpeg.
- Documents: PDF through Chromium with Arabic RTL, Word through python-docx, PowerPoint and Excel in Arabic.
- Study: a lecture timetable with reminders that survive a closed laptop, a morning brief, spaced-repetition cards, and a from-zero learning plan that checks its own progress.
- Meetings: joins, announces itself, records, transcribes with timestamps, and writes a report.
- Offline: a local model when the network drops, a queue for work that was waiting, and a line under each reply saying who answered, local or cloud.
- Self-development: it proposes a change, the gate applies it to a copy, runs the tests, and asks you before it lands.
- Quality check before delivery: templates, filler, repetition. A long reply that reads like a template gets rewritten once.
- Skills: a folder of markdown files that say when to use them, each with completion criteria. Teaching it something new is a file, not a code change.
- Work ledger with four presets (poultry, shop, services, crops), competitor monitoring, undo, and a daily spend ceiling.

## What is not finished

- One user. There are no roles or permissions.
- No streaming. Replies are turn-based.
- Google runs in Testing mode, so tokens expire and there is no public verification.
- No automatic mail sync. It reads Gmail when you ask.
- The self-development gate proves the code runs, not that the change is good.
- Telegram has no automated tests. Testing it needs a real bot token.
- Purchases are deliberately not connected.
- Camera and microphone were never run on real hardware while this was built. The tests use fakes. Your first run is the real test.
- Video from a text description is a documented hook, not connected.
- Meetings were never run on a real meeting. The Meet selectors will drift.
- Zoom and Teams have the interface only. Joining them in code needs an SDK and a registered app.
- Speaker separation is by silence, not by voiceprint.
- The course portal was never tried on a real portal. Anything behind heavy JavaScript or SSO needs an interactive browser session.
- Without a keyring backend the secret store is a 0600 file, not an encrypted one.

## Docs

`docs/manual.ar.md` is the full manual in Egyptian Arabic: installation on Windows, Linux and macOS, the Google setup step by step, every optional backend, the model router, offline mode, the file map and the full phase list. The example config in `.env.example` is commented in Arabic too.

## Tests

```bash
python -m pytest -q
```

1025 tests. On a machine with no keyring backend, the two secret-store tests in `tests/test_lms.py` fail with `NoKeyringError`; that is the environment, not the code.
