"""
Captures the currently selected text and surrounding context on macOS.

Primary method: Accessibility API (does not touch the clipboard).
Fallback: clipboard trick (Cmd+C, read, restore).
Screen-region OCR: for apps/PDFs/images where no selection is possible,
`get_text_from_screen_region()` uses `screencapture -i` + Apple's Vision
framework to recognize text from a user-dragged rectangle.
"""
import os
import re
import tempfile
import time
import subprocess


# ── Accessibility API ──────────────────────────────────────────────────────────

def _ax_selected_text():
    """
    Use macOS Accessibility API to read the selected text from the focused element.
    Returns (word, context) or (None, None) on failure.
    """
    try:
        from ApplicationServices import (  # type: ignore
            AXUIElementCreateSystemWide,
            AXUIElementCopyAttributeValue,
            kAXFocusedUIElementAttribute,
            kAXSelectedTextAttribute,
        )

        system_el = AXUIElementCreateSystemWide()
        err, focused = AXUIElementCopyAttributeValue(
            system_el, kAXFocusedUIElementAttribute, None
        )
        if err != 0 or focused is None:
            return None, None

        err, word = AXUIElementCopyAttributeValue(focused, kAXSelectedTextAttribute, None)
        if err != 0 or not word:
            return None, None

        word_str = str(word).strip()
        if not word_str:
            return None, None

        # Try to get surrounding sentence for context
        context = ""
        try:
            err, full_text = AXUIElementCopyAttributeValue(focused, "AXValue", None)
            if err == 0 and full_text:
                full = str(full_text)
                idx = full.lower().find(word_str.lower())
                if idx != -1:
                    start = max(0, idx - 120)
                    end = min(len(full), idx + len(word_str) + 120)
                    context = full[start:end].strip()
        except Exception:
            pass

        return word_str, context

    except Exception:
        return None, None


# ── Clipboard fallback ─────────────────────────────────────────────────────────

def _clipboard_selected_text():
    """
    Fallback: simulate Cmd+C, read clipboard, restore original clipboard content.
    Returns (word, context) where context is empty string.
    """
    try:
        import pyperclip  # type: ignore
        from pynput.keyboard import Key, Controller  # type: ignore

        kbd = Controller()

        # Save current clipboard
        try:
            original = pyperclip.paste()
        except Exception:
            original = ""

        # Simulate Cmd+C
        with kbd.pressed(Key.cmd):
            kbd.press("c")
            kbd.release("c")

        time.sleep(0.15)

        selected = pyperclip.paste().strip()

        # Restore clipboard
        try:
            pyperclip.copy(original)
        except Exception:
            pass

        if selected and selected != original:
            return selected, ""
        return None, None

    except Exception:
        return None, None


# ── Screen-region OCR (Vision framework) ──────────────────────────────────────

def _ocr_image(path: str) -> str:
    """Run Apple Vision OCR on a PNG file. Returns recognized text (possibly
    multi-line, joined with spaces) or empty string on failure."""
    try:
        from Vision import (  # type: ignore
            VNRecognizeTextRequest,
            VNImageRequestHandler,
        )
        from Quartz import (  # type: ignore
            CGImageSourceCreateWithURL,
            CGImageSourceCreateImageAtIndex,
        )
        from Foundation import NSURL  # type: ignore

        url = NSURL.fileURLWithPath_(path)
        src = CGImageSourceCreateWithURL(url, None)
        if src is None:
            return ""
        cg_image = CGImageSourceCreateImageAtIndex(src, 0, None)
        if cg_image is None:
            return ""

        request = VNRecognizeTextRequest.alloc().init()
        # 0 = VNRequestTextRecognitionLevelAccurate
        request.setRecognitionLevel_(0)
        request.setUsesLanguageCorrection_(True)

        handler = VNImageRequestHandler.alloc().initWithCGImage_options_(
            cg_image, None
        )
        ok, _err = handler.performRequests_error_([request], None)
        if not ok:
            return ""

        results = request.results() or []
        lines: list[str] = []
        for obs in results:
            candidates = obs.topCandidates_(1)
            if candidates and len(candidates) > 0:
                lines.append(str(candidates[0].string()))
        return " ".join(lines).strip()

    except Exception as exc:
        print(f"[VocabLens] OCR error: {exc}")
        return ""


def _screen_capture_region() -> str:
    """Show the native macOS region-selection crosshair; OCR the result.
    Returns recognized text or empty string (user pressed Esc, or OCR failed)."""
    fd, path = tempfile.mkstemp(suffix=".png", prefix="voclens_ocr_")
    os.close(fd)
    try:
        # -i interactive, -s force selection mode (no window), -x silent
        result = subprocess.run(
            ["screencapture", "-i", "-s", "-x", path],
            check=False,
        )
        if result.returncode != 0:
            return ""
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            # User cancelled with Esc — screencapture leaves a zero-byte file.
            return ""
        return _ocr_image(path)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# ── Text cleaning ─────────────────────────────────────────────────────────

def clean_selection(text: str) -> str:
    """Strip UI noise, navigation fragments, and other non-word/non-sentence
    junk from a captured selection.  Returns the cleaned string (may be empty
    if the whole selection was noise)."""
    if not text:
        return ""
    # Collapse whitespace (tabs, newlines, multiple spaces)
    text = re.sub(r"\s+", " ", text).strip()
    # Remove common UI / toolbar / menu artefacts
    # e.g. "▶  ✕  ☰  ⋮  ⌘  ⇧" and standalone emoji-style symbols
    text = re.sub(
        r"[\u2300-\u23FF\u2600-\u27BF\u2B50-\u2BFF\uFE00-\uFE0F"
        r"\U0001F300-\U0001F9FF]+",
        " ", text,
    )
    # Remove runs of punctuation-only or symbol-only fragments (≥2 chars)
    # like "---", "•••", "|||", ">>>", "///"
    text = re.sub(r"[^\w\s]{2,}", " ", text)
    # Remove isolated single characters that aren't "a" or "I"
    text = re.sub(r"(?<!\w)(?![aAI])[A-Za-z](?!\w)", " ", text)
    # Remove stray numbers not part of a word (e.g. page numbers, indices)
    text = re.sub(r"(?<!\w)\d+(?!\w)", " ", text)
    # Final whitespace cleanup
    text = re.sub(r"\s+", " ", text).strip()
    return text


def looks_like_sentence(text: str) -> bool:
    """Return True if *text* looks like a real English sentence or phrase
    (as opposed to UI noise, menu labels, or random fragments).

    Heuristic: at least 3 alphabetical words."""
    words = re.findall(r"[A-Za-z]{2,}", text or "")
    return len(words) >= 3


# ── Public API ─────────────────────────────────────────────────────────────────

def get_text_from_screen_region() -> tuple[str | None, str]:
    """Let the user drag a screen region, then OCR it. Returns (text, '').
    Returns (None, '') if cancelled or no text was found. BLOCKS until the
    user completes or cancels the selection — call from a background thread."""
    text = _screen_capture_region().strip()
    if not text:
        return None, ""
    return text, ""


def get_selected_text_with_context() -> tuple[str | None, str]:
    """
    Returns (selected_word_or_phrase, surrounding_context).
    Returns (None, '') if nothing is selected or capture fails.
    """
    word, context = _ax_selected_text()
    if word:
        return word, context

    word, context = _clipboard_selected_text()
    if word:
        return word, context

    return None, ""
