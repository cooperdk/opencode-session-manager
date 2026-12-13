"""Day and night.

Two modes, no third.  The first run takes its cue from the operating system's
own light/dark setting and remembers the result; after that the button says
what it is.  Qt 6.8 and later carry the OS setting in
`QStyleHints.colorScheme()` and setting it overrides the platform.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

MODES = ("light", "dark")

SUN = "☀"          # the button carries this and nothing else

TIPS = {
    "light": "Day. Click for night.",
    "dark": "Night. Click for day.",
}

# The action button's border: darker against a light window, lighter against a
# dark one, so it reads as clickable either way.
ACTION_BORDER = {
    "light": "#0D47A1",
    "dark": "#64B5F6",
}

_SCHEME = {
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}

# Setting the colour scheme alone leaves widgets that already exist holding
# the palette they were built with, which is why switching appeared to change
# little more than the window behind everything.  Both palettes are written
# out here and applied to the application, and every widget is repolished, so
# the tables, headers, buttons, tooltips and faded text all follow.
_COLOURS = {
    "light": {
        "window": "#F0F0F0", "window_text": "#1A1A1A",
        "base": "#FFFFFF", "alternate": "#F5F7FA", "text": "#1A1A1A",
        "button": "#E6E6E6", "button_text": "#1A1A1A",
        "bright_text": "#FFFFFF",
        "highlight": "#1976D2", "highlight_text": "#FFFFFF",
        "tip_base": "#FFFFDC", "tip_text": "#1A1A1A",
        "placeholder": "#7A7A7A", "link": "#0B5FA5", "link_visited": "#6A3AB2",
        "light": "#FFFFFF", "midlight": "#E9E9E9", "mid": "#9E9E9E",
        "dark": "#707070", "shadow": "#505050",
        "disabled_text": "#9A9A9A",
    },
    "dark": {
        "window": "#2B2B2B", "window_text": "#E8E8E8",
        "base": "#1E1E1E", "alternate": "#262626", "text": "#E8E8E8",
        "button": "#3A3A3A", "button_text": "#E8E8E8",
        "bright_text": "#FFFFFF",
        "highlight": "#2D6CB5", "highlight_text": "#FFFFFF",
        "tip_base": "#3A3A3A", "tip_text": "#E8E8E8",
        "placeholder": "#9A9A9A", "link": "#64B5F6", "link_visited": "#B39DDB",
        "light": "#4A4A4A", "midlight": "#404040", "mid": "#8A8A8A",
        "dark": "#1A1A1A", "shadow": "#141414",
        "disabled_text": "#6E6E6E",
    },
}

_ROLES = (
    ("window", QPalette.Window), ("window_text", QPalette.WindowText),
    ("base", QPalette.Base), ("alternate", QPalette.AlternateBase),
    ("text", QPalette.Text), ("button", QPalette.Button),
    ("button_text", QPalette.ButtonText),
    ("bright_text", QPalette.BrightText),
    ("highlight", QPalette.Highlight),
    ("highlight_text", QPalette.HighlightedText),
    ("tip_base", QPalette.ToolTipBase), ("tip_text", QPalette.ToolTipText),
    ("placeholder", QPalette.PlaceholderText),
    ("link", QPalette.Link), ("link_visited", QPalette.LinkVisited),
    ("light", QPalette.Light), ("midlight", QPalette.Midlight),
    ("mid", QPalette.Mid), ("dark", QPalette.Dark),
    ("shadow", QPalette.Shadow),
)

_DISABLED = (QPalette.WindowText, QPalette.Text, QPalette.ButtonText,
             QPalette.HighlightedText, QPalette.Link, QPalette.LinkVisited,
             QPalette.PlaceholderText)


def palette_for(mode: str) -> QPalette:
    """The whole palette for a mode, every role named."""
    colours = _COLOURS[normalise(mode)]
    palette = QPalette()
    for key, role in _ROLES:
        palette.setColor(role, QColor(colours[key]))
    faded = QColor(colours["disabled_text"])
    for role in _DISABLED:
        palette.setColor(QPalette.Disabled, role, faded)
    palette.setColor(QPalette.Disabled, QPalette.Highlight,
                     QColor(colours["mid"]))
    # a window that is not the active one should not go grey on us
    for group in (QPalette.Active, QPalette.Inactive):
        palette.setColor(group, QPalette.Highlight,
                         QColor(colours["highlight"]))
        palette.setColor(group, QPalette.HighlightedText,
                         QColor(colours["highlight_text"]))
    return palette


def tab_bar_sheet(mode: str, height: int) -> str:
    """The tab bar's own rules.

    A QTabBar with any stylesheet at all stops painting from the palette and
    paints from the stylesheet's defaults instead, which are light -- so the
    tabs stayed light while everything else went dark.  Since a stylesheet is
    needed for the tab height, it names the colours too, taken from the mode.
    """
    colours = _COLOURS[normalise(mode)]
    return (
        "QTabWidget::pane { border: 1px solid %(mid)s; background: %(window)s; }"
        "QTabBar::tab { min-height: %(height)dpx; padding: 2px 14px;"
        " margin-right: 2px; color: %(window_text)s;"
        " background: %(button)s;"
        " border: 1px solid %(mid)s; border-bottom: none;"
        " border-top-left-radius: 4px; border-top-right-radius: 4px; }"
        "QTabBar::tab:selected { background: %(base)s; color: %(text)s;"
        " border-bottom: 2px solid %(highlight)s; }"
        "QTabBar::tab:hover:!selected { background: %(midlight)s; }"
        % {**colours, "height": height}
    )


def repolish(root=None) -> None:
    """Make every widget read the new palette.

    Three things keep a running window on its old colours, and all three have
    to be undone: a widget holds the palette it was built with, the style has
    already polished it, and a widget with a stylesheet has had any
    `palette(...)` in it resolved once -- which is why the tab bar and the
    grey hint text stayed as they were when only the colour scheme changed.
    Setting the stylesheet again makes Qt resolve it against the new palette.
    """
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance()
    if app is None:
        return
    style = app.style()
    palette = app.palette()
    widgets = (app.allWidgets() if root is None
               else [root] + root.findChildren(QWidget))
    for widget in widgets:
        try:
            widget.setPalette(palette)
            sheet = widget.styleSheet()
            if sheet:
                widget.setStyleSheet("")
                widget.setStyleSheet(sheet)
            if style is not None:
                style.unpolish(widget)
                style.polish(widget)
            widget.update()
        except (RuntimeError, TypeError):
            continue


def from_os() -> str:
    """What the operating system is set to, for the very first run."""
    hints = QGuiApplication.styleHints()
    if hints is not None and hints.colorScheme() == Qt.ColorScheme.Dark:
        return "dark"
    return "light"


def normalise(mode: str) -> str:
    return mode if mode in MODES else from_os()


def apply(mode: str) -> None:
    mode = normalise(mode)
    hints = QGuiApplication.styleHints()
    if hints is not None:
        hints.setColorScheme(_SCHEME[mode])
    app = QGuiApplication.instance()
    if app is not None:
        app.setPalette(palette_for(mode))


def toggle(mode: str) -> str:
    return "dark" if normalise(mode) == "light" else "light"


def is_dark(mode: str | None = None) -> bool:
    if mode is not None:
        return normalise(mode) == "dark"
    hints = QGuiApplication.styleHints()
    return hints is not None and hints.colorScheme() == Qt.ColorScheme.Dark


def border_colour(mode: str | None = None) -> str:
    return ACTION_BORDER["dark" if is_dark(mode) else "light"]
