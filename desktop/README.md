# VocabLens Desktop (macOS)

System-wide vocabulary lookup: hold **Option** on any selected text to see its definition. Words are synced to your VocabLens cloud account.

## Setup

```bash
cd desktop
pip install -r requirements.txt
python login.py        # one-time: log in to your VocabLens account
python vocablens.py    # run the daemon
```

## First Run

macOS will ask for **Accessibility** permission. Go to:
System Settings → Privacy & Security → Accessibility → enable your terminal / Python.

## Hotkeys

| Hotkey | Action |
|--------|--------|
| Hold Option | Look up selected word (popup while held) |
| Cmd+Shift+S | Screen region OCR capture |

## How it works

- Monitors keyboard globally via `pynput`
- On Option hold: reads selected text via macOS Accessibility API
- Looks up definition from your VocabLens server
- Shows native macOS popup (non-activating, doesn't steal focus)
- Saves the word to your cloud Notebook automatically
