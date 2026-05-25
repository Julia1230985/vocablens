"""
Floating definition popup using native macOS NSPanel.
Non-activating: does not steal focus or switch Spaces.
"""
import threading
import tkinter as tk

from AppKit import (  # type: ignore
    NSPanel, NSBackingStoreBuffered, NSFloatingWindowLevel,
    NSWindowStyleMaskBorderless, NSColor, NSFont,
    NSTextField, NSMakeRect, NSScreen,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
)
from Quartz import CGEventCreate, CGEventGetLocation  # type: ignore

from config import POPUP_DURATION_MS

# NSWindowStyleMaskNonactivatingPanel = 1 << 7  (must be set at init time)
_MASK = NSWindowStyleMaskBorderless | (1 << 7)

_active_panel = None
_dismiss_timer: threading.Timer | None = None


def cursor_position() -> tuple[float, float]:
    """Return cursor (x, y) in raw Quartz coords (top-left origin)."""
    try:
        event = CGEventCreate(None)
        pt = CGEventGetLocation(event)
        return pt.x, pt.y
    except Exception:
        return 100.0, 100.0


def _make_label(text, font, color, frame):
    label = NSTextField.alloc().initWithFrame_(frame)
    label.setStringValue_(text)
    label.setFont_(font)
    label.setTextColor_(color)
    label.setBezeled_(False)
    label.setDrawsBackground_(False)
    label.setEditable_(False)
    label.setSelectable_(False)
    return label


def show_definition_popup(root: tk.Tk, word: str, definition: str,
                          position: tuple[float, float] | None = None,
                          phonetic: str = ""):
    """Show a non-activating floating popup near the cursor.
    Must be called from the main thread.
    """
    global _active_panel, _dismiss_timer
    dismiss_popup()

    qx, qy = position if position else cursor_position()

    screen = NSScreen.mainScreen()
    if screen is None:
        return
    screen_h = screen.frame().size.height
    screen_w = screen.frame().size.width

    # Layout constants
    pad = 14
    gap = 4
    word_h = 28
    phon_h = 18 if phonetic else 0
    phon_gap = 2 if phonetic else 0
    max_width = 420
    min_width = 200

    # Definition can contain explicit newlines (ECDICT multi-sense entries).
    avg_char_w = 8.0
    text_width = max_width - pad * 2
    def_lines = definition.split("\n") if definition else [""]
    num_lines = 0
    for line in def_lines:
        line_w = max(1, len(line)) * avg_char_w
        num_lines += max(1, int(line_w / text_width) + (1 if line_w % text_width else 0))
    num_lines = max(1, num_lines)
    def_h = num_lines * 20 + 4

    # Adapt width to the longest line in word/phonetic/definition.
    longest = max(
        (len(line) for line in def_lines),
        default=0,
    )
    longest = max(longest, len(word), len(phonetic))
    width = max(min_width, min(max_width, int(longest * avg_char_w + pad * 2 + 20)))

    total_h = pad + word_h + phon_gap + phon_h + gap + def_h + pad

    # Convert Quartz top-left coords to Cocoa bottom-left coords
    cocoa_x = qx + 12
    cocoa_y = (screen_h - qy) - total_h - 22

    # Keep on screen
    if cocoa_x + width > screen_w - 12:
        cocoa_x = screen_w - width - 12
    if cocoa_x < 12:
        cocoa_x = 12
    if cocoa_y < 12:
        cocoa_y = 12
    if cocoa_y + total_h > screen_h - 12:
        cocoa_y = screen_h - total_h - 12

    # Create non-activating panel
    panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(cocoa_x, cocoa_y, width, total_h),
        _MASK,
        NSBackingStoreBuffered,
        False,
    )
    panel.setLevel_(NSFloatingWindowLevel)
    panel.setFloatingPanel_(True)
    panel.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces
        | NSWindowCollectionBehaviorFullScreenAuxiliary
    )
    panel.setOpaque_(False)
    panel.setBackgroundColor_(
        NSColor.colorWithRed_green_blue_alpha_(0.11, 0.11, 0.12, 0.96)
    )
    panel.setHasShadow_(True)
    panel.setBecomesKeyOnlyIfNeeded_(True)

    content = panel.contentView()

    # Word label (top)
    word_y = pad + def_h + gap + phon_h + phon_gap
    word_label = _make_label(
        word,
        NSFont.boldSystemFontOfSize_(17),
        NSColor.whiteColor(),
        NSMakeRect(pad, word_y, width - pad * 2, word_h),
    )
    content.addSubview_(word_label)

    # Phonetic label (between word and definition)
    if phonetic:
        phon_label = _make_label(
            f"/{phonetic}/",
            NSFont.systemFontOfSize_(12),
            NSColor.colorWithWhite_alpha_(0.65, 1.0),
            NSMakeRect(pad, pad + def_h + gap, width - pad * 2, phon_h),
        )
        content.addSubview_(phon_label)

    # Definition label (bottom, auto-sized)
    def_label = _make_label(
        definition,
        NSFont.systemFontOfSize_(14),
        NSColor.colorWithWhite_alpha_(0.92, 1.0),
        NSMakeRect(pad, pad, width - pad * 2, def_h),
    )
    def_label.setUsesSingleLineMode_(False)
    try:
        def_label.cell().setWraps_(True)
    except Exception:
        pass
    content.addSubview_(def_label)

    # Show without activating
    panel.orderFrontRegardless()
    _active_panel = panel

    # Auto-dismiss after timeout (schedule on main thread via root.after)
    def _auto_dismiss():
        root.after(0, dismiss_popup)

    _dismiss_timer = threading.Timer(POPUP_DURATION_MS / 1000.0, _auto_dismiss)
    _dismiss_timer.daemon = True
    _dismiss_timer.start()


def dismiss_popup():
    """Dismiss the active popup if any. Safe to call from any state."""
    global _active_panel, _dismiss_timer
    if _dismiss_timer is not None:
        _dismiss_timer.cancel()
        _dismiss_timer = None
    if _active_panel is not None:
        try:
            _active_panel.orderOut_(None)
        except Exception:
            pass
        _active_panel = None
