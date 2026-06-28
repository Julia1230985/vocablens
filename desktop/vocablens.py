"""
VocabLens Desktop — macOS system-wide vocabulary lookup.

Hotkeys:
  Hold Option    → look up selected text (popup while held)
  Cmd+Shift+S    → screen-region OCR capture
  Ctrl+C         → quit
"""
import ctypes
import ctypes.util
import queue
import sys
import threading
import time
import tkinter as tk

# ── pyobjc AXIsProcessTrusted workaround ────────────────────────────────────
try:
    import HIServices
    if not hasattr(HIServices, "AXIsProcessTrusted"):
        _appserv = ctypes.cdll.LoadLibrary(
            ctypes.util.find_library("ApplicationServices")
        )
        _appserv.AXIsProcessTrusted.restype = ctypes.c_bool
        HIServices.AXIsProcessTrusted = _appserv.AXIsProcessTrusted
except ImportError:
    pass

from pynput import keyboard as kb

from cloud_api import lookup, save_word, save_sentence
from capture import get_selected_text_with_context, get_text_from_screen_region, clean_selection, looks_like_sentence
from popup import show_definition_popup, dismiss_popup, cursor_position
try:
    from local_bridge import start_local_bridge
except Exception:
    start_local_bridge = None

# ── Event queue ──────────────────────────────────────────────────────────────
_queue: queue.Queue = queue.Queue()

# ── Option-key state ────────────────────────────────────────────────────────
_opt_down_time: float = 0.0
_opt_triggered: bool = False
_opt_lookup_gen: int = 0
_opt_other_key: bool = False
_HOLD_THRESHOLD = 0.35
_OPT_KEYS = {kb.Key.alt, kb.Key.alt_l, kb.Key.alt_r, kb.Key.alt_gr}

_cmd_down: bool = False
_shift_down: bool = False


def _on_press(key):
    global _opt_down_time, _opt_triggered, _opt_other_key, _cmd_down, _shift_down
    if key in _OPT_KEYS:
        if _opt_down_time == 0:
            _opt_down_time = time.time()
            _opt_triggered = False
            _opt_other_key = False
    elif _opt_down_time > 0:
        _opt_other_key = True

    if key in (kb.Key.cmd, kb.Key.cmd_l, kb.Key.cmd_r):
        _cmd_down = True
    elif key in (kb.Key.shift, kb.Key.shift_l, kb.Key.shift_r):
        _shift_down = True
    elif _cmd_down and _shift_down:
        try:
            if hasattr(key, 'char') and key.char == 's':
                _queue.put("screen_capture")
        except AttributeError:
            pass


def _on_release(key):
    global _opt_down_time, _opt_triggered, _opt_lookup_gen, _cmd_down, _shift_down
    if key in _OPT_KEYS:
        was_triggered = _opt_triggered
        _opt_down_time = 0.0
        _opt_triggered = False
        if was_triggered:
            _opt_lookup_gen += 1
            _queue.put("dismiss")
    if key in (kb.Key.cmd, kb.Key.cmd_l, kb.Key.cmd_r):
        _cmd_down = False
    elif key in (kb.Key.shift, kb.Key.shift_l, kb.Key.shift_r):
        _shift_down = False


# ── Lookup ───────────────────────────────────────────────────────────────────

def _looks_like_url(text: str) -> bool:
    text = (text or "").strip().lower()
    return text.startswith(("http://", "https://", "www.")) or ".com/" in text or ".onrender.com" in text

def _do_lookup_bg(root: tk.Tk, selection: str, position: tuple[float, float], gen: int):
    selection = clean_selection(selection)
    if not selection:
        return

    token_count = len(selection.split())

    if _looks_like_url(selection):
        root.after(
            0,
            lambda: show_definition_popup(root, "Skipped URL", selection[:120], position, ""),
        )
        return

    # Single word or short phrase: look up definition
    if token_count <= 6:
        word = selection.lower()
        phonetic, def_en, def_zh = lookup(word)

        if def_zh or def_en:
            definition = def_zh or def_en
            root.after(
                0,
                lambda: show_definition_popup(root, word, definition, position, phonetic),
            )
            save_word(word)
            return

        if token_count == 1:
            root.after(
                0,
                lambda: show_definition_popup(root, word, "No definition found", position, ""),
            )
            return

    # Multi-word selection: save as sentence
    if token_count >= 2 and looks_like_sentence(selection) and token_count <= 80:
        save_sentence(selection)
        root.after(
            0,
            lambda: show_definition_popup(root, "Sentence saved", selection[:80], position, ""),
        )


def _start_lookup(root: tk.Tk):
    word, _context = get_selected_text_with_context()
    if not word or not word.strip():
        return
    word = word.strip()
    if len(word.split()) > 80:
        return

    position = cursor_position()
    gen = _opt_lookup_gen
    threading.Thread(
        target=_do_lookup_bg,
        args=(root, word, position, gen),
        daemon=True,
    ).start()


def _screen_capture_lookup_bg(root: tk.Tk):
    text, _ = get_text_from_screen_region()
    if not text:
        return
    text = clean_selection(text)
    if not text or len(text.split()) > 80:
        return

    def _continue():
        position = cursor_position()
        gen = _opt_lookup_gen
        threading.Thread(
            target=_do_lookup_bg,
            args=(root, text, position, gen),
            daemon=True,
        ).start()

    root.after(0, _continue)


# ── Queue processor ─────────────────────────────────────────────────────────

def _process_queue(root: tk.Tk):
    global _opt_triggered

    if _opt_down_time > 0 and not _opt_triggered and not _opt_other_key:
        if time.time() - _opt_down_time >= _HOLD_THRESHOLD:
            _opt_triggered = True
            _start_lookup(root)

    try:
        while True:
            event = _queue.get_nowait()
            if event == "dismiss":
                dismiss_popup()
            elif event == "screen_capture":
                threading.Thread(
                    target=_screen_capture_lookup_bg,
                    args=(root,),
                    daemon=True,
                ).start()
    except queue.Empty:
        pass
    root.after(80, _process_queue, root)


# ── Entry point ──────────────────────────────────────────────────────────────

def _check_accessibility():
    """Check if Accessibility is granted. If not, open System Settings and wait."""
    try:
        _lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("ApplicationServices"))
        _lib.AXIsProcessTrusted.restype = ctypes.c_bool
        if _lib.AXIsProcessTrusted():
            return True

        # Not trusted — open the Accessibility pane
        import subprocess
        subprocess.Popen([
            "open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
        ])

        # Wait up to 60 seconds for user to grant permission
        print("Waiting for Accessibility permission...")
        for _ in range(60):
            time.sleep(1)
            if _lib.AXIsProcessTrusted():
                print("Permission granted.")
                return True

        print("Accessibility permission not granted. Exiting.")
        return False
    except Exception:
        return True  # can't check, try anyway


def _start_daemon():
    """Start the keyboard listener and main loop."""
    if not _check_accessibility():
        return

    root = tk.Tk()
    root.withdraw()

    try:
        from AppKit import NSApp
        NSApp.setActivationPolicy_(2)
    except Exception:
        pass

    if start_local_bridge is not None:
        start_local_bridge()

    listener = kb.Listener(on_press=_on_press, on_release=_on_release)
    listener.daemon = True
    listener.start()

    print("VocabLens Desktop running.")
    print("  Hold Option   → look up selected text")
    print("  Cmd+Shift+S   → screen-region OCR capture")
    print("  Ctrl+C        → quit")

    root.after(80, _process_queue, root)
    root.mainloop()


def main():
    from login_gui import is_logged_in, show_login_dialog

    if is_logged_in():
        _start_daemon()
    else:
        show_login_dialog(on_success=_start_daemon)


if __name__ == "__main__":
    main()
