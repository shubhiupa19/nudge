# nudge

On-device iMessage reply assistant for macOS. Nudge monitors your unread messages, detects conversations you haven't replied to, and generates style-matched reply suggestions — three tones, one click to copy.

**Everything runs on your Mac. No data ever leaves the machine.**

---

## How it works

1. Reads `~/Library/Messages/chat.db` (read-only, never writes)
2. Finds conversations where the last message is from someone else and hasn't been answered within a configurable threshold
3. Extracts your texting style from your sent messages to that contact — length, capitalization, punctuation, emoji usage, slang
4. Sends a structured prompt (style guide + conversation thread) to the configured LLM backend
5. Returns three reply options:
   - **Quick** — 1–5 words, fired off while distracted
   - **Normal** — 1–2 sentences, complete reply
   - **Engaged** — continues the conversation, adds detail or asks something back

---

## Running it

### Menu bar app (recommended)

```bash
python3.11 -m nudge.app
# or, if installed via pip:
nudge-app
```

A 💬 icon appears in your system menu bar. Click it to open the popover. The badge count updates automatically at the configured poll interval.

### CLI (quick check / scripting)

```bash
python3.11 -m nudge
# or:
nudge
```

```
✓ chat.db accessible
✓ Ollama running (llama3.1:8b)

3 unanswered messages:

  1. Mom (2h ago): "Did you eat dinner?"
  2. Alex (45min ago): "are we still on for saturday"
  3. Priya (3h ago): "look at this lol"

> Generate replies for? [1/2/3] (or q to quit): 2

Generating replies for Alex…

  [1] ya for sure
  [2] yea still on, same place as last time?
  [3] yes still down! were you thinking afternoon or evening
```

---

## Setup

### Prerequisites

- macOS 12 (Monterey) or later
- Python 3.11+
- One of:
  - [Ollama](https://ollama.com) installed and running *(fully local, no API key)*
  - An Anthropic API key *(Claude — faster, requires internet)*

### Install

```bash
git clone <repo>
cd nudge

python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .

cp .env.example .env
# edit .env to set your backend and preferences
```

### Permissions (one-time)

Run the guided setup script — it walks through Full Disk Access and Contacts:

```bash
bash scripts/setup_permissions.sh
```

Or grant them manually:

| Permission | Why | Where |
|---|---|---|
| **Full Disk Access** | Required to read `chat.db` | System Settings → Privacy & Security → Full Disk Access |
| **Contacts** | Resolves phone numbers to names | System Settings → Privacy & Security → Contacts |

Contacts access is optional — Nudge falls back to formatted numbers like `+1 (445) 205-7717` if denied.

---

## Configuration

Edit `.env`:

| Variable | Default | Description |
|---|---|---|
| `BACKEND` | `ollama` | `ollama` (local) or `claude` (Anthropic API) |
| `ANTHROPIC_API_KEY` | — | Required when `BACKEND=claude` |
| `CLAUDE_MODEL` | `claude-haiku-4-5` | Claude model to use |
| `OLLAMA_MODEL` | `llama3.1:8b` | Ollama model to use |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server address |
| `POLL_INTERVAL_MINUTES` | `30` | How often the menu bar app rescans |
| `REPLY_THRESHOLD_MINUTES` | `60` | Message must be at least this old to count as unanswered |
| `MAX_AGE_HOURS` | `48` | Ignore messages older than this (0 = no limit) |
| `INCLUDE_GROUP_CHATS` | `false` | Surface group chat messages |
| `BLOCKED_CONTACTS` | _(empty)_ | Comma-separated phone numbers / emails to always skip |

Settings changed in the UI (poll interval, reply threshold, blocked contacts) are written back to `.env` automatically.

### Ollama model recommendations

| Model | RAM | Speed | Notes |
|---|---|---|---|
| `llama3.1:8b` | ~6 GB | Fast | **Default — best balance** |
| `mistral:7b` | ~5 GB | Fast | Slightly more concise |
| `gemma2:9b` | ~7 GB | Medium | Very natural-sounding output |
| `llama3.1:70b` | ~48 GB | Slow | Best quality if you have the RAM |

```bash
ollama pull <model-name>
# then set OLLAMA_MODEL=<model-name> in .env
```

---

## Project structure

```
nudge/
├── pyproject.toml
├── .env.example
├── nudge/
│   ├── core.py           ← public API (start here)
│   ├── cli.py            ← CLI entry point
│   ├── app.py            ← menu bar app (rumps)
│   ├── server.py         ← local Flask API served to the UI
│   ├── window.py         ← pywebview popover window
│   ├── db.py             ← iMessage SQLite reader (read-only)
│   ├── contacts.py       ← phone/email → display name (CNContact + SQLite fallback)
│   ├── detector.py       ← unanswered message detection logic
│   ├── style.py          ← texting style extraction from sent messages
│   ├── generator.py      ← LLM calls (Ollama + Claude backends)
│   ├── config.py         ← settings loaded from .env
│   ├── prompts/
│   │   └── reply.txt     ← system prompt template
│   └── ui/
│       ├── index.html    ← popover UI
│       ├── app.js        ← frontend logic
│       └── styles.css    ← styling
└── scripts/
    └── setup_permissions.sh
```

### Architecture

```
menu bar icon (rumps)
    │
    ├── daemon thread: Flask server (localhost:5005)
    │       ├── GET  /api/messages  → detector + contacts
    │       ├── POST /api/replies   → style extractor + LLM
    │       ├── POST /api/copy      → pbcopy
    │       └── GET/POST /api/config
    │
    └── subprocess: pywebview window
            └── loads http://localhost:5005/
```

### Python API

```python
from nudge.core import Nudge

with Nudge() as nudge:
    status = nudge.check_health()
    # status.db_accessible, status.ollama_running, status.model_available

    messages = nudge.get_unanswered()
    for msg in messages:
        print(f"{msg.display_name} ({msg.time_elapsed_str}): {msg.message_text}")

    replies = nudge.generate_replies(messages[0])
    print(replies.quick)    # 1–5 words
    print(replies.normal)   # 1–2 sentences
    print(replies.engaged)  # continues the conversation
```

---

## Troubleshooting

**`chat.db not accessible`**
→ Grant Full Disk Access to your terminal app.
→ Quick path: `bash scripts/setup_permissions.sh`

**`Ollama not running`**
→ `ollama serve` (or open the Ollama desktop app)

**`Model not pulled`**
→ `ollama pull llama3.1:8b`

**Contact names show as phone numbers**
→ Grant Contacts access: System Settings → Privacy & Security → Contacts → enable your terminal app.
→ The permission prompt also appears automatically on first run.

**App shows "Python" in the menu bar / Dock icon visible**
→ Make sure you're launching with `nudge-app` or `python3.11 -m nudge.app`, not `python nudge/app.py` directly. The `LSUIElement` flag is set at the top of `app.py` before rumps initializes.

**Suggestions don't sound like me**
→ The style extractor needs enough sent messages to calibrate. Send more texts to that contact, or lower `STYLE_MIN_MESSAGES` in `config.py`. A larger model also helps.

---

## Privacy

- `chat.db` is opened read-only with a 5-second lock timeout — Nudge cannot modify your messages
- Reply suggestions exist only in memory and are discarded on close
- When using Ollama (`BACKEND=ollama`): zero network calls outside `localhost`
- When using Claude (`BACKEND=claude`): the conversation thread and style summary are sent to Anthropic's API; no other data leaves the machine
- Contacts lookup uses the local macOS Contacts framework or AddressBook SQLite — no external calls
