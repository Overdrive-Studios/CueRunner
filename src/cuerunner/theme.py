"""Dark theme for the show window."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

# The look every window shares. One place, so a dialog never drifts away from the show
# window: a window adds its own rules on top of this rather than starting over.
BASE_QSS = """
/* A layered dark scheme rather than one flat grey: the window is the darkest thing,
   panels sit on it, and controls sit on those. Depth comes from those steps and from
   spacing, not from drawing a line around everything. */

/* ---- the base ---- */
QWidget { background: #16161a; color: #eceef2; font-size: 13px; }
QLabel { background: transparent; color: #eceef2; }
QLabel:disabled, QCheckBox:disabled, QRadioButton:disabled { color: #5f616b; }
QMainWindow, QDialog { background: #0e0e11; }
QWidget#mainWindow { background: #0e0e11; }

/* ---- menus ---- */
QMenuBar { background: #0e0e11; color: #c8cad3; padding: 2px 4px; }
QMenuBar::item { padding: 5px 10px; border-radius: 5px; background: transparent; }
QMenuBar::item:selected { background: #26262d; color: #ffffff; }
QMenu { background: #1d1d22; color: #eceef2; border: 1px solid #2b2b33; padding: 5px; }
QMenu::item { padding: 6px 22px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background: #4c8dff; color: #ffffff; }
QMenu::separator { height: 1px; background: #2b2b33; margin: 5px 8px; }

/* ---- buttons ---- */
QPushButton {
    background: #26262d; color: #dfe1e8; border: none;
    border-radius: 6px; padding: 7px 14px; font-size: 13px;
}
QPushButton:hover { background: #30303a; color: #ffffff; }
QPushButton:pressed { background: #1f1f26; }
QPushButton:disabled { background: #1b1b21; color: #55575f; }
QPushButton:focus { outline: none; }
QPushButton:default { background: #4c8dff; color: #ffffff; }
QPushButton:default:hover { background: #5f9bff; }

/* ---- fields ---- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit {
    background: #0f0f13; color: #eceef2; border: 1px solid #2b2b33;
    border-radius: 6px; padding: 6px 9px; selection-background-color: #4c8dff;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QComboBox:focus, QKeySequenceEdit:focus { border-color: #4c8dff; }
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled,
QComboBox:disabled, QKeySequenceEdit:disabled { background: #141418; color: #55575f; border-color: #22222a; }
QLineEdit:read-only { background: #141418; color: #a8aab4; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background: #1d1d22; color: #eceef2; selection-background-color: #4c8dff;
    border: 1px solid #2b2b33; padding: 4px; outline: none;
}

/* ---- ticks ---- */
QCheckBox, QRadioButton { background: transparent; color: #dfe1e8; spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; }
QCheckBox::indicator { border: 1px solid #44464f; border-radius: 4px; background: #0f0f13; }
QCheckBox::indicator:hover { border-color: #5c5f6b; }
QCheckBox::indicator:checked { background: #4c8dff; border-color: #4c8dff; }
QCheckBox::indicator:disabled { border-color: #2b2b33; background: #141418; }
QRadioButton::indicator { border: 1px solid #44464f; border-radius: 8px; background: #0f0f13; }
QRadioButton::indicator:checked { background: #4c8dff; border-color: #4c8dff; }

/* ---- tabs ---- */
QTabWidget::pane { border: none; background: transparent; }
QTabBar { background: transparent; }
QTabBar::tab {
    background: transparent; color: #8e909b; border: none;
    padding: 7px 14px; margin-right: 2px; border-radius: 6px; font-size: 12px;
}
QTabBar::tab:hover { background: #22222a; color: #dfe1e8; }
QTabBar::tab:selected { background: #26262d; color: #ffffff; font-weight: 600; }

/* ---- lists and scrolling ---- */
QListWidget {
    background: #0f0f13; color: #eceef2; border: 1px solid #2b2b33;
    border-radius: 6px; padding: 4px; outline: none;
}
QListWidget::item { padding: 6px 8px; border-radius: 5px; }
QListWidget::item:hover { background: #1f1f26; }
QListWidget::item:selected { background: #26262d; color: #ffffff; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QFrame#inspectorPage, QWidget#inspectorBar { background: #16161a; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle { background: #35353f; border-radius: 4px; min-height: 28px; min-width: 28px; }
QScrollBar::handle:hover { background: #45454f; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---- faders and bars ---- */
QSlider::groove:vertical { background: #0f0f13; width: 6px; border-radius: 3px; }
QSlider::sub-page:vertical { background: #0f0f13; border-radius: 3px; }
QSlider::add-page:vertical { background: #3a6fc4; border-radius: 3px; }
QSlider::handle:vertical {
    background: #dfe1e8; height: 14px; margin: 0 -6px; border-radius: 4px;
}
QSlider::handle:vertical:hover { background: #ffffff; }
QProgressBar { background: #0f0f13; border: none; border-radius: 4px; text-align: center; }
QProgressBar::chunk { background: #4c8dff; border-radius: 4px; }
/* A cue that is not running shows no track at all, so an idle list stays quiet. */
QProgressBar#rowProgress { background: transparent; }
QProgressBar#rowProgress[running="true"] { background: #1d1d24; }
QProgressBar#rowProgress::chunk { background: #1f9d4f; border-radius: 3px; }
/* ---- the cue bar ---- */
QScrollArea#cueBar { background: #1d1d22; border: none; border-radius: 8px; }
QScrollArea#cueBar > QWidget > QWidget { background: transparent; }
QToolButton#cueButton {
    background: transparent; color: #a8aab4; border: none; border-radius: 6px;
    padding: 4px 2px 3px 2px; font-size: 10px;
}
QToolButton#cueButton:hover { background: #2a2a31; color: #ffffff; }
QToolButton#cueButton:pressed { background: #35353f; }
QToolTip {
    background: #1d1d22; color: #eceef2; border: 1px solid #35353f;
    border-radius: 6px; padding: 6px 8px;
}

"""

# Kept under its old name for anything that still asks for it.
STYLESHEET = BASE_QSS


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(0x16, 0x16, 0x1a))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(0xec, 0xee, 0xf2))
    palette.setColor(QPalette.ColorRole.Base, QColor(0x0f, 0x0f, 0x13))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(0x17, 0x17, 0x1c))
    palette.setColor(QPalette.ColorRole.Text, QColor(0xec, 0xee, 0xf2))
    palette.setColor(QPalette.ColorRole.Button, QColor(0x26, 0x26, 0x2d))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(0xdf, 0xe1, 0xe8))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(0x4c, 0x8d, 0xff))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(0xff, 0xff, 0xff))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(0x1d, 0x1d, 0x22))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(0xec, 0xee, 0xf2))
    app.setPalette(palette)
    app.setStyleSheet(BASE_QSS)
