"""Local-only helper API for cloud Shadow Listening.

The deployed website cannot reliably fetch YouTube transcripts from Render
because YouTube often blocks cloud IPs. This bridge runs on the user's Mac and
serves transcript JSON to the browser at 127.0.0.1 only.
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HOST = "127.0.0.1"
PORT = 8765

_STOP_WORDS = frozenset(
    "the a an is are was were been have has had and or but in on at to for of "
    "with about that this it they he she we you i my his her its our their "
    "do does did will would can could should might may shall not no by from "
    "as if so than be am there here when what who how which where".split()
)
_COMMON_WORDS: set[str] | None = None
_ALLOWED_ORIGINS = {
    "https://vocablens.onrender.com",
    "http://127.0.0.1:5057",
    "http://localhost:5057",
}


def _origin_allowed(origin: str) -> bool:
    return not origin or origin in _ALLOWED_ORIGINS or origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:")


def _lemmatize(word: str) -> str:
    word = (word or "").lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s"):
        return word[:-1]
    return word


def _get_common_words() -> set[str]:
    global _COMMON_WORDS
    if _COMMON_WORDS is not None:
        return _COMMON_WORDS
    try:
        import os
        import sys

        local_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        if local_root not in sys.path:
            sys.path.insert(0, local_root)
        from ecdict_lookup import _get_conn

        conn = _get_conn()
        rows = conn.execute(
            "SELECT word FROM entries WHERE length(word) <= 6 AND word NOT LIKE '%-%'"
        ).fetchall()
        _COMMON_WORDS = {r[0].lower() for r in rows} | _STOP_WORDS
    except Exception:
        _COMMON_WORDS = set(_STOP_WORDS)
    return _COMMON_WORDS


def _extract_video_id(url: str) -> str | None:
    m = re.search(
        r"(?:youtube\.com/watch\?.*v=|youtu\.be/|youtube\.com/embed/)([A-Za-z0-9_-]{11})",
        url or "",
    )
    return m.group(1) if m else None


def _fetch_youtube_transcript(url: str) -> list[dict[str, Any]]:
    video_id = _extract_video_id(url)
    if not video_id:
        raise ValueError("Invalid YouTube URL")
    from youtube_transcript_api import YouTubeTranscriptApi

    ytt = YouTubeTranscriptApi()
    snippets = ytt.fetch(video_id)
    return [{"text": s.text, "start": s.start, "duration": s.duration} for s in snippets]


def _build_segments_with_words(snippets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    common = _get_common_words()
    segments = []
    for i, snip in enumerate(snippets):
        snip_start = float(snip["start"])
        snip_dur = float(snip.get("duration") or 0)
        raw_text = re.sub(r"\s+", " ", snip.get("text", "")).strip()
        if not raw_text:
            continue
        toks = raw_text.split()
        words = []
        for ti, raw in enumerate(toks):
            norm = re.sub(r"[^a-z']", "", raw.lower()).strip("'")
            w_start = snip_start + (ti / max(len(toks), 1)) * snip_dur
            lemma = _lemmatize(norm) if norm else norm
            is_stop = (not norm) or (norm in _STOP_WORDS)
            is_hard = bool(norm) and not is_stop and norm not in common and lemma not in common
            words.append({
                "raw": raw,
                "norm": norm,
                "start": round(w_start, 2),
                "is_stop": is_stop,
                "is_hard": is_hard,
            })
        if words:
            seg_end = snippets[i + 1]["start"] if i + 1 < len(snippets) else snip_start + snip_dur
            segments.append({
                "start": round(snip_start, 1),
                "end": round(float(seg_end), 1),
                "text": raw_text,
                "words": words,
            })
    return segments


def _transcript_response(url: str, text: str = "") -> dict[str, Any]:
    video_id = _extract_video_id(url) if url else None
    if text:
        raw_words = text.split()
        snippets = []
        for i in range(0, len(raw_words), 20):
            snippets.append({
                "text": " ".join(raw_words[i:i + 20]),
                "start": i * 0.5,
                "duration": 10.0,
            })
    else:
        snippets = _fetch_youtube_transcript(url)
    segments = _build_segments_with_words(snippets)
    duration = 0
    if snippets:
        last = snippets[-1]
        duration = round(float(last["start"]) + float(last.get("duration") or 0), 1)
    return {
        "segments": segments,
        "duration": duration,
        "video_id": video_id,
        "title": f"YouTube video ({video_id})" if video_id else "Manual transcript",
        "channel": "Local Mac transcript bridge",
        "source": "local_bridge",
    }


class _Handler(BaseHTTPRequestHandler):
    server_version = "VocabLensLocalBridge/1.0"

    def _send_headers(self, status: int, origin: str = "", content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if _origin_allowed(origin):
            self.send_header("Access-Control-Allow-Origin", origin or "*")
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS, GET")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _json(self, status: int, payload: dict[str, Any], origin: str = "") -> None:
        self._send_headers(status, origin)
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def do_OPTIONS(self) -> None:
        origin = self.headers.get("Origin", "")
        self._send_headers(204, origin)

    def do_GET(self) -> None:
        origin = self.headers.get("Origin", "")
        if self.path == "/health":
            self._json(200, {"ok": True, "service": "vocablens-local-bridge"}, origin)
            return
        self._json(404, {"error": "Not found"}, origin)

    def do_POST(self) -> None:
        origin = self.headers.get("Origin", "")
        if not _origin_allowed(origin):
            self._json(403, {"error": "Origin not allowed"}, origin)
            return
        if self.path != "/api/shadow/transcript":
            self._json(404, {"error": "Not found"}, origin)
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length).decode("utf-8") if length else "{}"
            data = json.loads(body or "{}")
            url = (data.get("url") or "").strip()
            text = (data.get("text") or "").strip()
            if not url and not text:
                self._json(400, {"error": "Provide a URL or text"}, origin)
                return
            self._json(200, _transcript_response(url, text), origin)
        except Exception as exc:
            self._json(400, {"error": str(exc)}, origin)

    def log_message(self, format: str, *args: Any) -> None:
        return


def start_local_bridge() -> None:
    def _serve() -> None:
        try:
            server = ThreadingHTTPServer((HOST, PORT), _Handler)
            print(f"[VocabLens] Local transcript bridge running at http://{HOST}:{PORT}")
            server.serve_forever()
        except OSError as exc:
            print(f"[VocabLens] Local transcript bridge not started: {exc}")
        except Exception as exc:
            print(f"[VocabLens] Local transcript bridge error: {exc}")

    threading.Thread(target=_serve, daemon=True).start()
