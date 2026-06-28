# VocabLens

Select any English word, hold **Option** — instant definition, automatically saved.

VocabLens is a vocabulary learning tool for English learners. Highlight any word on your Mac (in any app — browser, PDF, Word, Kindle, anything) and hold the Option key to see its definition in a floating popup. The word is saved to your cloud notebook for spaced repetition review.

## Features

- **Option-Hold Lookup** — Select any English word on your Mac, hold Option, get the definition instantly. Works system-wide across all apps
- **Dictionary** — Look up any English word with Chinese + English definitions, phonetics, synonyms, and example sentences
- **Notebook** — All saved words in one place, with search, import (paste / file upload), and review tracking
- **Zen Review** — Spaced repetition flashcards with text-to-speech, shadow reading, and air writing
- **Memory Palace** — Drag words onto a 2D canvas to build spatial associations
- **Knowledge Clusters** — Group related words and sentences into custom bundles

## Three ways to use it

### 1. Website

Visit the live site, create an account, and start learning. Works on any device with a browser.

- Search words in the dictionary
- Import word lists from text, PDF, or DOCX files
- Open `/m` on your phone for quick mobile capture of words, phrases, sentences, and paragraphs
- Review due words daily with Zen mode

The mobile capture page works as a small PWA. When your phone is online, captures sync to your cloud account. If the phone is temporarily offline, captures are queued in the browser and uploaded the next time the page is online and logged in.

### 2. Mac Desktop App

Download `VocabLens.zip` from [Releases](https://github.com/Julia1230985/vocablens/releases), unzip, and double-click.

On first launch:
1. Log in with your VocabLens account
2. Grant Accessibility permission when prompted (System Settings opens automatically)
3. Done

**Usage:** Select any English word on your Mac (in any app — browser, PDF reader, Word, etc.) and hold the **Option** key. A popup appears with the definition. The word is automatically saved to your cloud Notebook.

| Hotkey | Action |
|--------|--------|
| Hold Option | Look up selected word |
| Cmd+Shift+S | Screen region OCR capture |

If you also use the local notebook app, open Notebook and click **Sync Cloud Captures** after logging in with the desktop cloud login. This pulls phone and cloud captures into the local SQLite notebook and skips duplicates.

### 3. Chrome Extension (for non-Mac users)

Load the `extension/` folder as an unpacked extension in Chrome:

1. Go to `chrome://extensions/`
2. Enable Developer Mode
3. Click "Load unpacked" and select the `extension/` folder
4. Log in to VocabLens in your browser

Select any English word on a webpage to see its definition in a popup. Click "+ Save" to add it to your Notebook.

## Self-hosting

You can deploy your own instance:

### Prerequisites

- Python 3.11+
- PostgreSQL database

### Deploy to Render

1. Fork this repo
2. Create a new Blueprint on [Render](https://render.com) pointing to your fork
3. It will auto-create a PostgreSQL database and web service
4. Set the `ECDICT_URL` environment variable to the dictionary data download URL (see Releases)

### Run locally

```bash
pip install -r requirements.txt
export DATABASE_URL="postgresql://user:pass@localhost/vocablens"
python seed_dict.py   # import dictionary data
python wsgi.py        # start the server at http://localhost:5000
```

## Project structure

```
├── app/                 # Flask web application
│   ├── __init__.py      # App factory
│   ├── models.py        # Database models (User, Word, Sentence, etc.)
│   ├── auth.py          # Register / login / logout API
│   ├── api.py           # All vocabulary API endpoints
│   ├── views.py         # SPA HTML template
│   └── freedict.py      # Free Dictionary API client
├── desktop/             # macOS desktop client
│   ├── vocablens.py     # Main daemon (Option-hold lookup)
│   ├── login_gui.py     # Login dialog
│   ├── cloud_api.py     # Cloud API client
│   ├── capture.py       # macOS text capture (Accessibility + OCR)
│   └── popup.py         # Native popup window
├── extension/           # Chrome browser extension
│   ├── manifest.json
│   ├── content.js       # Content script (word selection detection)
│   └── popup.css        # Popup styles
├── config.py            # Server configuration
├── wsgi.py              # Gunicorn entrypoint
├── seed_dict.py         # Dictionary data importer
├── Procfile             # Render web process
└── render.yaml          # Render Blueprint config
```

## Tech stack

- **Backend:** Flask, SQLAlchemy, PostgreSQL
- **Frontend:** Vanilla JS single-page app
- **Desktop:** Python, pyobjc (macOS Accessibility + Vision framework)
- **Dictionary:** ECDICT (770k+ entries) + Free Dictionary API
- **Deployment:** Render (web + database)
