"""Cloud API client — looks up words and saves them via the VocabLens server."""
import json
import os
import requests

LOCAL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if LOCAL_ROOT not in os.sys.path:
    os.sys.path.insert(0, LOCAL_ROOT)
try:
    from ecdict_lookup import lookup as local_lookup
except Exception:
    local_lookup = None

CONFIG_PATH = os.path.expanduser("~/.vocablens_desktop.json")

_session = None
_server = None
_cache = {}  # word -> (phonetic, def_en, def_zh), max 2000 entries
_CACHE_MAX = 2000


def _get_session():
    global _session, _server
    if _session:
        return _session, _server

    if not os.path.exists(CONFIG_PATH):
        print("[VocabLens] Not logged in. Run: python login.py")
        return None, None

    with open(CONFIG_PATH) as f:
        config = json.load(f)

    _server = config.get("server", "https://vocablens.onrender.com")
    _session = requests.Session()
    for name, value in config.get("cookies", {}).items():
        _session.cookies.set(name, value)

    return _session, _server


def lookup(word: str) -> tuple[str, str, str]:
    """Look up a word for the Mac popup.

    Definitions intentionally come from local ECDICT only so the popup
    stays consistent. Saving still goes to the cloud via save_word/save_sentence.
    """
    word = (word or "").strip().lower()
    if not word:
        return "", "", ""
    if word in _cache:
        return _cache[word]

    if local_lookup is not None:
        try:
            result = local_lookup(word)
            if result and (result[1] or result[2]):
                if len(_cache) >= _CACHE_MAX:
                    _cache.clear()
                _cache[word] = result
                return result
        except Exception as e:
            print(f"[VocabLens] Local lookup error: {e}")

    return "", "", ""


def save_sentence(text: str) -> bool:
    """Save a sentence to the user's cloud notebook."""
    session, server = _get_session()
    if not session:
        return False
    try:
        res = session.post(f"{server}/api/sentences",
                           json={"text": text}, timeout=5)
        return res.status_code == 200
    except Exception as e:
        print(f"[VocabLens] Save sentence error: {e}")
        return False


def save_word(word: str) -> bool:
    """Save a word to the user's cloud notebook."""
    session, server = _get_session()
    if not session:
        return False

    try:
        res = session.post(f"{server}/api/import",
                           json={"words": [word]}, timeout=5)
        return res.status_code == 200
    except Exception as e:
        print(f"[VocabLens] Save error: {e}")
        return False
