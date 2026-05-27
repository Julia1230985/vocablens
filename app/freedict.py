"""Free Dictionary API lookup for examples and collocations.

Uses https://dictionaryapi.dev (free, no key required).
"""
import json
import ssl
import urllib.request

_API = "https://api.dictionaryapi.dev/api/v2/entries/en/"
_TIMEOUT = 3

try:
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = ssl.create_default_context()
    try:
        _SSL_CTX.load_default_certs()
    except Exception:
        _SSL_CTX = ssl._create_unverified_context()


def fetch_definition(word: str) -> tuple[str, str]:
    """Return (phonetic, definition_en) for a word or phrase from Free Dictionary API."""
    if not word:
        return "", ""
    url = _API + urllib.request.quote(word.strip().lower())
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VocabLens/1.0"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=_SSL_CTX) as resp:
            data = json.loads(resp.read())
    except Exception:
        return "", ""

    if not isinstance(data, list) or not data:
        return "", ""

    phonetic = data[0].get("phonetic", "")
    def_parts = []
    for m in data[0].get("meanings", []):
        pos = m.get("partOfSpeech", "")
        for d in m.get("definitions", [])[:2]:
            def_parts.append(f"({pos}) {d.get('definition', '')}")
    return phonetic, "\n".join(def_parts[:4])


def fetch_extras(word: str) -> tuple[list[str], list[str]]:
    """Return (examples, synonyms) for a word."""
    if not word or " " in word:
        return [], []
    url = _API + urllib.request.quote(word.strip().lower())
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VocabLens/1.0"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=_SSL_CTX) as resp:
            data = json.loads(resp.read())
    except Exception:
        return [], []

    examples: list[str] = []
    synonyms: list[str] = []
    seen_syn: set[str] = set()

    for entry in data if isinstance(data, list) else []:
        for meaning in entry.get("meanings", []):
            for s in meaning.get("synonyms", []):
                sl = s.lower()
                if sl not in seen_syn:
                    seen_syn.add(sl)
                    synonyms.append(s)
            for defn in meaning.get("definitions", []):
                ex = defn.get("example", "")
                if ex and ex not in examples:
                    examples.append(ex)
                for s in defn.get("synonyms", []):
                    sl = s.lower()
                    if sl not in seen_syn:
                        seen_syn.add(sl)
                        synonyms.append(s)

    return examples[:2], synonyms[:5]
