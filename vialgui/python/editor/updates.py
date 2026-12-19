# SPDX-License-Identifier: GPL-2.0-or-later
"""Updates tab (web build only).

Tells the client whether newer firmware exists for their board and hands them the .uf2 with the
instructions to flash it. The board and its version come from the USB product string the keyboard
announces (see the naming rule and PRODUCT_RE in vial-web/firmware/make-manifest.py — keep them in
sync); the catalogue is firmware_manifest.json, preloaded by vial-web's build.

Also hosts the "Keymap mirrored?" fix for SoflePLUS2 and CornePLUS2 (mostly older batches): after an update the half with the
USB cable can come up as the wrong hand (EE_HANDS). The page cannot fire a keycode itself, so it puts
MAGIC_EE_HANDS_LEFT and QK_REBOOT on two keys for the client to press, and puts the original keycodes
back the next time the keyboard connects (see MirrorFix).
"""
import html
import json
import os
import pathlib
import re
import sys

from PyQt5.QtCore import Qt, QUrl, QRectF, QStandardPaths, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QPainter, QColor, QPen, QFont
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QDialog,
                             QPushButton, QComboBox, QScrollArea, QFrame, QSizePolicy, QToolButton)

from editor.basic_editor import BasicEditor
from editor.board_picture import BoardPicture, has_picture
from util import tr, persist_app_data
from vial_device import VialKeyboard

# Keep in sync with vial-web/firmware/make-manifest.py
PRODUCT_RE = re.compile(
    r"^(?P<family>SoflePLUS2?|CornePLUS2?)"
    r"(?: (?P<year>\(2025\)))?"
    r"(?: (?P<trackpad>TPS43|TPS65))?"
    r"(?: (?P<horizontal>Horizontal))?"
    r"(?: (?P<north>North))?"
    r" v(?P<version>\d+\.\d+(?:\.\d+)?[a-z]*)"
    r"(?: (?P<batch>Legendary RGB|Legendary|Signature RGB))?"
    r"(?: (?P<beta>Beta.*))?$"
)

# Older SoflePLUS2 firmware names the batch inconsistently (or not at all), so the board is only
# detected from v5.10 on; anything older gets the manual list.
_DETECT_FROM = (5, 10)

# SoflePLUS2 firmware enters update mode when the 3 outer top-row keys are held, from v5.11b on
# (the "h" in e.g. 5.11hb only marks the Horizontal build)
_CHORD_FROM = (5, 11, 0, "b")
_MIRROR_FAMILIES = ("SoflePLUS2", "CornePLUS2")   # split boards whose halves can come up as the wrong hand
# column of the two keys the mirror fix borrows: CornePLUS2 is often used as a 36-key board without the
# outer column, so it takes Q and A (one column in); SoflePLUS2 keeps the outer ` and Esc
# (the matrix column: the CornePLUS2 2025 PCB wires the left half's columns the other way round)
_MIRROR_COLUMN = {("CornePLUS2", ""): 1, ("CornePLUS2", "2025"): 4}

# Batches whose half with the USB cable can come up as the wrong hand after an update (EE_HANDS)

# (glyph, colour) per status; the same convention as app stores / browsers: green = fine,
# amber = needs attention, grey = cannot tell
_STATUS_STYLES = {
    "ok": ("✓", "#3cb371"),
    "update": ("⚠", "#e6a817"),
    "unknown": ("?", "#9e9e9e"),
    "info": ("•", ""),
}
_MUTED = "color: #9e9e9e"
_AMBER = "#e6a817"
_GREEN = "#3cb371"

_BATCH_HINT = ("“Batch” is the PCB generation of your keyboard (see your order or the XCMKB docs), "
               "not the firmware version. Not sure which SoflePLUS version you have? Check your batch in the "
               "<a href=\"{url}\">firmware changelog</a>. CornePLUS2: choose “2025, no disc” if your keyboard "
               "has no spinning disc.")

_FALLBACK_CHANGELOG = "https://xcmkb-docs.gitbook.io/doc/firmware-changelog"

_OVERRIDE_NOTE = ("Your keyboard reports “{product}”, but you chose “{board}”. The button below replaces the "
                  "firmware with that board's version. If a flash goes wrong it is always recoverable: double-press "
                  "the reset button and write the correct file to the RPI-RP2 drive.")

_STEPS = """Both halves must run the same version. Update one half, then the other.

1.  Click the blue Update button and confirm that your layout (.vil) is saved. The half with the USB cable restarts into update mode by itself (LED blinking, a drive named RPI-RP2 appears).
2.  Choose Write to RPI-RP2 drive: in the folder dialog select the drive named RPI-RP2 itself and click Select Folder (the firmware is already loaded, no driver needed). Or use Select keyboard (USB). The half restarts by itself when the write is done.
3.  Unplug the USB cable and plug it directly into the OTHER half (the cable between the halves does not carry the update). Click Reload page, press Start Vial, and repeat steps 1 and 2 on this tab.
4.  Finish: plug back into the half you normally use, reload, press Start Vial and load your .vil if needed.

If a half does not go into update mode by itself: unplug the cable, hold its top outer corner key (left half: `, right half: -) and plug the cable back in while holding it. On SoflePLUS2 v5.11b or newer the 3 top corner keys (` 1 2 or - 0 9) work too. Or double-press the reset button on the bottom of that half, about half a second apart.

Keys mirrored after an update (pressing Q types P)? Open More options → Keys mirrored?.

Without WebUSB (or if the update dialog cannot see the keyboard): More options → Download file, put the half into update mode by hand as above and copy the .uf2 onto the RPI-RP2 drive that appears."""


def _version_key(version):
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?([a-z]*)$", version)
    if not m:
        return (0, 0, 0, version)
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4)


def _has_chord(board, version):
    """Whether the running firmware enters update mode on the 3-key hold."""
    # the Legendary and Signature RGB batches keep the one corner key
    if not board or board["family"] != "SoflePLUS2" or board["batch"] or not version:
        return False
    key = _version_key(version)
    return key[:3] + (key[3].replace("h", ""),) >= _CHORD_FROM


def _wrapped(text="", bold=False, style=""):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    css = ["font-weight: bold"] if bold else []
    if style:
        css.append(style)
    if css:
        lbl.setStyleSheet("; ".join(css))
    return lbl


def _primary(button):
    button.setDefault(True)
    button.setStyleSheet("font-weight: bold")
    return button


def _show_modal(dialog):
    """How dialogs are shown on the web build (same as Keymap's reset/restore questions and About):
    no parent, application-modal, show(). exec_() needs a nested event loop the web build does not
    have ("compile with async support"), and a parented open() (window-modal) is drawn as an empty
    frame there."""
    dialog.setModal(True)
    dialog.adjustSize()
    dialog.show()


def _centered_scroll(inner_layout, width=None):
    """Same framing as the Trackpad/OLED tabs: natural (or fixed) width, centred, scrollable."""
    content = QWidget()
    content.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
    content.setLayout(inner_layout)
    if width:
        content.setFixedWidth(width)
    outer = QVBoxLayout()
    outer.addWidget(content)
    outer.setAlignment(content, Qt.AlignHCenter)
    w = QWidget()
    w.setLayout(outer)
    w.setObjectName("updatesInner")
    scroll = QScrollArea()
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setStyleSheet("QScrollArea { background-color: transparent; }")
    w.setStyleSheet("#updatesInner { background-color: transparent; }")
    scroll.setWidgetResizable(True)
    scroll.setWidget(w)
    return scroll


class MiniHalf(QWidget):
    """A small left half with some keys marked: {(row, column as seen): (colour, label)}. SoflePLUS2:
    6 x 4 keys; corne: 6 x 3 and the three thumb keys, placed as in the CornePLUS2 vial.json.
    Only a pointer to where the keys are, so it stays small (about a sixth of the Matrix tester)."""

    KEY = 20
    GAP = 4
    STAGGER = (3, 3, 0, -2, 0, 1)
    CORNE_STAGGER = (9, 9, 3, 0, 3, 6)
    # centre (in keys), rotation, height (in keys)
    CORNE_THUMBS = ((4.0, 3.75, 0, 1), (5.13, 3.9, 15, 1), (6.27, 4.13, 30, 1.5))

    def __init__(self, marks, corne=False, parent=None):
        super().__init__(parent)
        self.marks = marks
        self.corne = corne
        step = self.KEY + self.GAP
        if corne:
            self.setFixedSize(round(7.3 * step), round(5.15 * step) + 4)
        else:
            self.setFixedSize(6 * step + 2, 4 * step + 8)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        step = self.KEY + self.GAP
        font = QFont(p.font())
        font.setBold(True)
        font.setPixelSize(12)
        p.setFont(font)
        edge = QColor(self.palette().color(self.foregroundRole()))
        edge.setAlpha(90)
        plain = QPen(edge, 1)
        stagger = self.CORNE_STAGGER if self.corne else self.STAGGER
        for r in range(3 if self.corne else 4):
            for c in range(6):
                rect = QRectF(c * step + 1, r * step + 4 + stagger[c], self.KEY, self.KEY)
                mark = self.marks.get((r, c))
                if mark:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(mark[0]))
                else:
                    p.setPen(plain)
                    p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rect, 3, 3)
                if mark and mark[1]:
                    p.setPen(QColor("#1e1e1e"))
                    p.drawText(rect, Qt.AlignCenter, mark[1])
        if self.corne:
            p.setPen(plain)
            p.setBrush(Qt.NoBrush)
            for (x, y, turn, height) in self.CORNE_THUMBS:
                h = height * step - self.GAP
                p.save()
                p.translate(x * step + 1 - self.GAP / 2, y * step + 4 - self.GAP / 2)
                p.rotate(turn)
                p.drawRoundedRect(QRectF(-self.KEY / 2, -h / 2, self.KEY, h), 3, 3)
                p.restore()
        p.end()


class TrackpadShape(QWidget):
    """Outline of a trackpad, to tell the SoflePLUS2 variants apart by size and direction."""

    def __init__(self, width, height, parent=None):
        super().__init__(parent)
        self.setFixedSize(width + 2, height + 2)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        edge = QColor(self.palette().color(self.foregroundRole()))
        edge.setAlpha(170)
        p.setPen(QPen(edge, 1.5))
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 4, 4)
        p.end()


def _trackpad_guide():
    """Note under the board choice: which SoflePLUS2 trackpad is which."""
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(4)
    for r, (size, name, look) in enumerate([
        ((20, 20), "TPS43", tr("Updates", "small square")),
        ((24, 34), "TPS65", tr("Updates", "large rectangle, vertical (taller than wide)")),
        ((34, 24), "TPS65 Horizontal", tr("Updates", "large rectangle, horizontal (wider than tall)")),
    ]):
        grid.addWidget(TrackpadShape(*size), r, 0, Qt.AlignCenter)
        grid.addWidget(QLabel("<b>{}</b>: {}".format(name, look)), r, 1)
    grid.setColumnStretch(1, 1)
    w = QWidget()
    w.setLayout(grid)
    return w


class SaveLayoutCheck(QDialog):
    """Asked before every update: the flash can reset the keymap."""

    def __init__(self, keyboard, parent=None):
        super().__init__(parent)
        self.keyboard = keyboard
        self.setWindowTitle(tr("Updates", "Before updating"))
        self.setFixedWidth(460)     # lets the wrapped labels work out their height
        lay = QVBoxLayout(self)
        lay.addWidget(_wrapped(tr("Updates", "Have you saved your layout (.vil)?"), bold=True))
        lay.addWidget(_wrapped(tr("Updates", "Updating can reset your keymap. Save it first so you can load it "
                                             "back afterwards (File → Load saved layout…).")))
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton(tr("Updates", "Cancel"))
        cancel.clicked.connect(self.reject)
        self.btn_save = QPushButton(tr("Updates", "Save layout now…"))
        self.btn_save.clicked.connect(self._save)
        self.btn_go = _primary(QPushButton(tr("Updates", "Yes, continue")))
        self.btn_go.clicked.connect(self.accept)
        for b in (cancel, self.btn_save, self.btn_go):
            buttons.addWidget(b)
        lay.addLayout(buttons)

    def _save(self):
        if sys.platform != "emscripten":
            return
        import vialglue
        # same path as File → Save current layout…: the page opens the browser's save dialog
        vialglue.save_layout(self.keyboard.save_layout())
        self.btn_go.setText(tr("Updates", "Saved — continue"))
        self.btn_go.setFocus()
        self.layout().activate()


class MirrorFix:
    """Mostly older batches: after an update the half with the USB cable can think it is the right half
    (EE_HANDS handedness lost), so the left keys come out mirrored (Q types P). The fix puts
    MAGIC_EE_HANDS_LEFT on a top-row key and QK_REBOOT on the key below it, on layer 0, at the
    left-half position AND its right-half mirror (while mirrored the left half reports the right
    half's rows). The original keycodes are kept in the app data dir and written back on the next
    connect, before the other tabs read the keymap."""

    FILE = "mirror_fix_pending.json"
    SET_LEFT = "MAGIC_EE_HANDS_LEFT"
    REBOOT = "QK_REBOOT"

    @classmethod
    def _path(cls):
        directory = QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
        pathlib.Path(directory).mkdir(parents=True, exist_ok=True)
        return os.path.join(directory, cls.FILE)

    @staticmethod
    def positions(keyboard, col=0):
        """{(row, col): keycode} for the two marked keys and their mirrors, or None if the matrix is
        not split into two equal halves of rows (left rows first)."""
        rows = keyboard.rows
        if rows < 4 or rows % 2:
            return None
        half = rows // 2
        targets = {(0, col): MirrorFix.SET_LEFT, (half, col): MirrorFix.SET_LEFT,
                   (1, col): MirrorFix.REBOOT, (half + 1, col): MirrorFix.REBOOT}
        for (r, c) in targets:
            if (0, r, c) not in keyboard.layout:
                return None
        return targets

    @classmethod
    def apply(cls, keyboard, product, col=0):
        targets = cls.positions(keyboard, col)
        if targets is None:
            raise RuntimeError("unexpected matrix")
        pending = cls.load()
        if pending and pending.get("product") == product:
            originals = pending["keys"]     # applied before and not restored yet: keep the real originals
        else:
            originals = {}
        for (r, c) in targets:
            originals.setdefault("{},{}".format(r, c), keyboard.layout[(0, r, c)])
        with open(cls._path(), "w", encoding="utf-8") as outf:
            json.dump({"product": product, "keys": originals}, outf)
        persist_app_data()
        for (r, c), code in targets.items():
            keyboard.set_key(0, r, c, code)

    @classmethod
    def load(cls):
        try:
            with open(cls._path(), "r", encoding="utf-8") as inf:
                data = json.load(inf)
            return data if isinstance(data.get("keys"), dict) else None
        except (OSError, ValueError, AttributeError):
            return None

    @classmethod
    def restore(cls, keyboard, product):
        """Write the saved keycodes back if a fix is pending for this keyboard; True if it did."""
        pending = cls.load()
        if not pending or pending.get("product") != product:
            return False
        for pos, code in pending["keys"].items():
            r, c = (int(x) for x in pos.split(","))
            if (0, r, c) in keyboard.layout:
                keyboard.set_key(0, r, c, code)
        try:
            os.remove(cls._path())
        except OSError:
            pass
        persist_app_data()
        return True


class MirrorFixDialog(QDialog):

    def __init__(self, keyboard, product, col=0, corne=False, parent=None):
        super().__init__(parent)
        self.keyboard = keyboard
        self.product = product
        self.col = col          # matrix column of the two keys
        self.corne = corne
        self.applied = False
        self.setWindowTitle(tr("Updates", "Fix a mirrored keymap"))
        self.setFixedWidth(460)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(_wrapped(tr("Updates", "Fix a mirrored keymap"), bold=True))
        lay.addWidget(_wrapped(tr("Updates", "After an update the keymap can come out mirrored (mostly on older batches) when "
                                             "the USB cable is in the left half (pressing Q types {}). This tells the "
                                             "keyboard that the half with the cable is the left half.")
                               .format("U" if col == 4 else "P")))
        lay.addWidget(_wrapped(tr("Updates", "Make sure the USB cable is plugged into the LEFT half."), bold=True))

        seen = 1 if corne else 0
        pic = MiniHalf({(0, seen): (_AMBER, "A"), (1, seen): (_GREEN, "B")}, corne)
        lay.addWidget(pic, 0, Qt.AlignHCenter)

        self.lbl_steps = _wrapped(tr("Updates", "Click Set up keys: the page changes two keys of the left half for a "
                                                "moment (A and B in the picture)."))
        lay.addWidget(self.lbl_steps)
        self.lbl_error = _wrapped(style="color: " + _AMBER)
        self.lbl_error.hide()
        lay.addWidget(self.lbl_error)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.btn_cancel = QPushButton(tr("Updates", "Cancel"))
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_go = _primary(QPushButton(tr("Updates", "Set up keys")))
        self.btn_go.clicked.connect(self._go)
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_go)
        lay.addLayout(buttons)

    def _go(self):
        if not self.applied:
            try:
                MirrorFix.apply(self.keyboard, self.product, self.col)
            except Exception as e:
                self.lbl_error.setText(tr("Updates", "Could not change the keys ({}). Reload the page and try "
                                                     "again.").format(e))
                self.lbl_error.show()
                return
            self.applied = True
            where = tr("Updates", "where Q normally is") if self.corne else tr("Updates", "top-left corner")
            self.lbl_steps.setText(tr("Updates",
                                      "1.  Press key A ({}) once: the keyboard now knows it is the left half.\n"
                                      "2.  Press key B (just below it) once: the keyboard restarts by itself.\n"
                                      "3.  Click Reconnect, then Start Vial. Keys A and B go back to normal "
                                      "automatically.").format(where))
            self.btn_cancel.setText(tr("Updates", "Undo and close"))
            self.btn_go.setText(tr("Updates", "Reconnect"))
            self.adjustSize()
            return
        if sys.platform == "emscripten":
            import vialglue
            if hasattr(vialglue, "reload_page"):
                vialglue.reload_page()
                return
        self.lbl_error.setText(tr("Updates", "Reload this page (F5), then click Start Vial."))
        self.lbl_error.show()

    def _cancel(self):
        if self.applied:
            try:
                MirrorFix.restore(self.keyboard, self.product)
            except Exception:
                pass      # the keyboard already restarted: the keys are put back on the next connect
        self.reject()

    def closeEvent(self, ev):
        # closing with the window button leaves the fix in place: the keys come back on reconnect
        super().closeEvent(ev)


_WIDTH = 520                 # the tab's column, in px
_BLUE = "#0071e3"            # only the Update button and the chosen board card use it
_BTN_BLUE = ("QPushButton { background: %s; color: white; border: none; border-radius: 22px; min-height: 44px; "
             "font-size: 15px; font-weight: bold; padding: 0 24px; } "
             "QPushButton:hover { background: #0077ed; } QPushButton:pressed { background: #0062c4; }") % _BLUE
_BTN_QUIET = ("QPushButton { background: transparent; border: 1px solid rgba(128, 128, 128, 0.6); border-radius: 22px; "
              "min-height: 44px; font-size: 15px; padding: 0 24px; } "
              "QPushButton:hover { background: rgba(128, 128, 128, 0.12); } "
              "QPushButton:disabled { color: rgba(128, 128, 128, 0.9); border-color: rgba(128, 128, 128, 0.3); }")
_CARD = "QFrame#{0} {{ border: 1px solid rgba(128, 128, 128, 0.35); border-radius: 12px; }}"


def _card(name):
    frame = QFrame()
    frame.setObjectName(name)
    frame.setStyleSheet(_CARD.format(name))
    return frame


def _badge(text, small=False):
    """The board's note (North: "Integrated-plate 3D case frame only"), amber like the flash tool's."""
    lbl = QLabel(text)
    lbl.setStyleSheet("background: {}; color: #1e1e1e; border-radius: {}px; padding: {}; font-weight: {}; "
                      "font-size: {}px".format(_AMBER, 7 if small else 9, "1px 8px" if small else "2px 10px",
                                               "normal" if small else "bold", 11 if small else 12))
    lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lbl


def _title(board):
    """(name, smaller line under it). Drawn boards get the short name the client knows from the box."""
    if not has_picture(board):
        return board["name"], ""
    if board["family"] == "CornePLUS2":
        return "CornePLUS2 (disc)" + (" North" if board.get("north") else ""), board["trackpad"]
    pad = "TPS65 Horizontal" if board["horizontal"] else board["trackpad"]
    return "SoflePLUS2 " + pad, board["batch_label"]


def _summary(fw):
    """One line for "What's new": the manifest summary, else the first line of the notes."""
    if not fw:
        return ""
    text = fw.get("summary") or ""
    if not text and fw.get("notes"):
        text = fw["notes"].strip().splitlines()[0].lstrip("-* ").strip()
    return text


class _BoardCard(QFrame):
    """A picture card under "Which keyboard do you have?". A frame, not a button, so that its height comes
    from its contents: a button with a layout inside does not grow with it, and the cards overlapped on the
    web build, whose fonts are larger."""

    clicked = pyqtSignal()
    STYLE = ("QFrame#boardCard {{ border: {} solid {}; border-radius: 12px; }} "
             "QFrame#boardCard:hover {{ background: rgba(128, 128, 128, 0.10); }}")

    def __init__(self, board, width, parent=None):
        super().__init__(parent)
        self.board = board
        self.setObjectName("boardCard")
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedWidth(width)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Minimum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(3)
        pic = BoardPicture(width - 24)
        pic.set_board(board)
        lay.addWidget(pic)
        name, sub = _title(board)
        for text, css in ((name, "font-weight: bold"), (sub, _MUTED)):
            if text:
                lbl = QLabel(text)
                lbl.setWordWrap(True)
                lbl.setStyleSheet(css)
                lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
                lay.addWidget(lbl)
        if board.get("note"):
            badge = _badge(board["note"], small=True)
            badge.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(badge, 0, Qt.AlignLeft)
        lay.addStretch()
        self.setChecked(False)

    def setChecked(self, checked):
        self.checked = checked
        self.setStyleSheet(self.STYLE.format("2px" if checked else "1px",
                                             _BLUE if checked else "rgba(128, 128, 128, 0.35)"))

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.pos()):
            self.clicked.emit()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(ev)


class Updates(BasicEditor):

    def __init__(self, appctx):
        super().__init__()

        self.manifest = self._load_manifest(appctx)
        self.boards = self.manifest.get("boards", []) if self.manifest else []
        self.product = ""
        self.board = None        # manifest board the keyboard was matched (or chosen) to
        self.entry = None        # manifest firmware entry of the running version, if catalogued
        self.detected = False    # board came from the product string, not from the chooser
        self.override = False    # client asked to choose the board themselves (wrong-version troubleshooting)
        self.auto_board = None   # what the product string matched, kept while overriding
        self.auto_entry = None
        self.update_available = False
        self.mirror_restored = False
        self.reverse = False     # client said the cursor moves the wrong way round: offer the board's reverse_fix
        self.target = None       # version the Update button aims for

        inner = QVBoxLayout()
        inner.setContentsMargins(4, 4, 4, 4)
        inner.setSpacing(12)

        # 1. Your keyboard: picture, name, status and the one main action
        card = _card("kbCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 16)
        lay.setSpacing(6)
        lay.addWidget(_wrapped(tr("Updates", "Your keyboard"), style=_MUTED + "; font-size: 12px"))
        self.picture = BoardPicture(_WIDTH - 50)
        lay.addWidget(self.picture, 0, Qt.AlignHCenter)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.lbl_name = QLabel()
        self.lbl_name.setStyleSheet("font-weight: bold; font-size: 16px")
        name_row.addWidget(self.lbl_name)
        self.lbl_note = _badge("")
        name_row.addWidget(self.lbl_note)
        name_row.addStretch()
        lay.addLayout(name_row)
        self.lbl_sub = _wrapped(style=_MUTED)
        lay.addWidget(self.lbl_sub)
        self.lbl_status = _wrapped()
        lay.addWidget(self.lbl_status)
        self.lbl_reverse = _wrapped()
        lay.addWidget(self.lbl_reverse)
        lay.addSpacing(4)
        self.btn_update = QPushButton()
        self.btn_update.setCursor(Qt.PointingHandCursor)
        self.btn_update.setToolTip(tr("Updates", "Writes the selected version to the keyboard from this page "
                                                 "(Chrome/Edge)."))
        self.btn_update.clicked.connect(self._on_update_now)
        lay.addWidget(self.btn_update)
        self.lbl_mirror_done = _wrapped(style="color: " + _GREEN)
        lay.addWidget(self.lbl_mirror_done)
        inner.addWidget(card)

        # 2. What's new: one line
        self.news = _card("newsCard")
        lay = QVBoxLayout(self.news)
        lay.setContentsMargins(16, 10, 16, 12)
        lay.setSpacing(2)
        self.lbl_news_title = _wrapped(bold=True)
        lay.addWidget(self.lbl_news_title)
        self.lbl_news = _wrapped()
        lay.addWidget(self.lbl_news)
        inner.addWidget(self.news)

        # 3. How it works: three tiles
        self.how = QWidget()
        how = QVBoxLayout(self.how)
        how.setContentsMargins(0, 0, 0, 0)
        how.setSpacing(6)
        how.addWidget(_wrapped(tr("Updates", "How it works — both halves need the same version"), bold=True))
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        for n, text in enumerate([tr("Updates", "Save your layout"),
                                  tr("Updates", "Update the half with the cable"),
                                  tr("Updates", "Move the cable, update the other half")], 1):
            tile = _card("tile{}".format(n))
            t = QHBoxLayout(tile)
            t.setContentsMargins(10, 8, 10, 8)
            t.setSpacing(8)
            num = QLabel(str(n))
            num.setFixedSize(22, 22)
            num.setAlignment(Qt.AlignCenter)
            num.setStyleSheet("background: rgba(128, 128, 128, 0.25); border-radius: 11px; font-weight: bold")
            t.addWidget(num, 0, Qt.AlignTop)
            t.addWidget(_wrapped(text), 1)
            tiles.addWidget(tile, 1)
        how.addLayout(tiles)
        inner.addWidget(self.how)

        # 4. Which keyboard do you have? (not recognised, or "Not your keyboard?")
        self.chooser = QWidget()
        ch = QVBoxLayout(self.chooser)
        ch.setContentsMargins(0, 6, 0, 0)
        ch.setSpacing(8)
        ch.addWidget(_wrapped(tr("Updates", "Which keyboard do you have?"), bold=True, style="font-size: 15px"))
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = []
        card_w = (_WIDTH - 20) // 2
        for b in self.boards:
            if has_picture(b):
                c = _BoardCard(b, card_w)
                c.clicked.connect(lambda board=b: self._choose(board))
                grid.addWidget(c, len(self.cards) // 2, len(self.cards) % 2)
                self.cards.append(c)
        ch.addLayout(grid)
        older = [b for b in self.boards if not has_picture(b)]
        ch.addWidget(_wrapped(tr("Updates", "Older keyboards and batches"), bold=True))
        self.combo_older = QComboBox()
        self.combo_older.addItem(tr("Updates", "Choose…"), None)
        for b in older:
            self.combo_older.addItem(b["name"], b["id"])
        self.combo_older.currentIndexChanged.connect(self._on_older_chosen)
        ch.addWidget(self.combo_older)
        self.lbl_hint = _wrapped(style=_MUTED)
        self.lbl_hint.setTextFormat(Qt.RichText)
        self.lbl_hint.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.lbl_hint.setText(tr("Updates", _BATCH_HINT).format(url=html.escape(self._changelog_url(), quote=True)))
        self.lbl_hint.linkActivated.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        ch.addWidget(self.lbl_hint)
        ch.addWidget(_wrapped(tr("Updates", "SoflePLUS2 trackpads:"), style=_MUTED))
        ch.addWidget(_trackpad_guide())
        inner.addWidget(self.chooser)

        # 5. More options, folded away: plain text links, so nothing competes with the Update button
        self.btn_more = QToolButton()
        self.btn_more.setText(tr("Updates", "More options"))
        self.btn_more.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_more.setArrowType(Qt.RightArrow)
        self.btn_more.setCheckable(True)
        self.btn_more.setAutoRaise(True)
        self.btn_more.toggled.connect(self._on_more_toggled)
        inner.addWidget(self.btn_more)
        self.lbl_links = QLabel()
        self.lbl_links.setWordWrap(True)
        self.lbl_links.setTextFormat(Qt.RichText)
        self.lbl_links.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self.lbl_links.setContentsMargins(20, 0, 0, 0)
        self.lbl_links.linkActivated.connect(self._on_link)
        self.lbl_links.hide()
        inner.addWidget(self.lbl_links)

        self.versions = QWidget()       # "Other versions"
        v = QVBoxLayout(self.versions)
        v.setContentsMargins(20, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Updates", "Version:")))
        self.combo_version = QComboBox()
        self.combo_version.currentIndexChanged.connect(lambda _: self._show_selected())
        row.addWidget(self.combo_version, 1)
        v.addLayout(row)
        self.lbl_fallback = _wrapped()
        v.addWidget(self.lbl_fallback)
        self.versions.hide()
        inner.addWidget(self.versions)

        self.lbl_steps = _wrapped(tr("Updates", _STEPS))     # "Step-by-step help"
        self.lbl_steps.setContentsMargins(20, 0, 0, 0)
        self.lbl_steps.hide()
        inner.addWidget(self.lbl_steps)

        inner.addWidget(_wrapped(tr("Updates", "Firmware updates are in beta. Please report anything odd to XCMKB."),
                                 style=_MUTED + "; font-size: 11px"))

        self.addWidget(_centered_scroll(inner, _WIDTH))

    @staticmethod
    def _load_manifest(appctx):
        # Only the web build ships the catalogue; without it the tab stays hidden
        try:
            path = appctx.get_resource("firmware_manifest.json")
        except Exception:
            return None
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as inf:
                return json.load(inf)
        except (OSError, ValueError):
            return None

    def _changelog_url(self):
        return (self.manifest or {}).get("changelog_url") or _FALLBACK_CHANGELOG

    def _manual(self):
        """The chooser is shown: detection failed, or the client is troubleshooting a wrong version."""
        return not self.detected or self.override

    @property
    def keyboard(self):
        return self.device.keyboard if isinstance(self.device, VialKeyboard) else None

    # ---- detection ----

    def _detect(self, product):
        """(board, entry): an exact catalogue hit, a board matched by the naming rule, or (None, None)."""
        for b in self.boards:
            for fw in b["firmware"]:
                if fw["product"] == product:
                    return b, fw
        m = PRODUCT_RE.match(product)
        if not m:
            return None, None
        p = m.groupdict()
        if p["family"] == "SoflePLUS2" and _version_key(p["version"])[:2] < _DETECT_FROM:
            return None, None
        for b in self.boards:
            if (b["family"], b["trackpad"], b["horizontal"], b.get("north", False), b["batch"]) == \
                    (p["family"], p["trackpad"] or "", bool(p["horizontal"]), bool(p["north"]),
                     p["batch"] or ("2025" if p["year"] else "")):
                return b, None
        return None, None

    def _running_version(self):
        if self.entry:
            return self.entry["version"]
        m = PRODUCT_RE.match(self.product)
        return m.group("version") if m else ""

    @staticmethod
    def _firmware(board, version):
        for fw in board["firmware"]:
            if fw["version"] == version:
                return fw
        return None

    def _fallback_version(self):
        """The version to go back to if v5.13 gives trouble, or None: not a v5.13 board, or no older one."""
        if not self.board or _version_key(self.board["latest"])[:2] != (5, 13):
            return None
        for fw in self.board["firmware"]:
            if not fw["beta"] and _version_key(fw["version"])[:2] < (5, 13):
                return fw["version"]
        return None

    def _selected_firmware(self):
        if not self.board:
            return None
        return self._firmware(self.board, self.combo_version.currentData())

    def _set_status(self, kind, text):
        glyph, colour = _STATUS_STYLES[kind]
        self.lbl_status.setText(glyph + "  " + text)
        self.lbl_status.setStyleSheet("font-size: 14px" + ("; color: " + colour if colour else ""))

    def _show_selected(self):
        """The Update button and "What's new" follow the version chosen under Other versions."""
        fw = self._selected_firmware()
        running = self._running_version()
        if not fw:
            self.btn_update.setText(tr("Updates", "Choose your keyboard first"))
            self.btn_update.setStyleSheet(_BTN_QUIET)
            self.btn_update.setEnabled(False)
            self.news.hide()
            return
        version = fw["version"]
        self.btn_update.setEnabled(True)
        if self.entry is not None and running == version:
            # nothing to do: a quiet button, so blue always means "something to do"
            text, style = tr("Updates", "Install v{} again"), _BTN_QUIET
        elif version == self.target:
            text, style = tr("Updates", "Update to v{}"), _BTN_BLUE
        else:
            text, style = tr("Updates", "Install v{}"), _BTN_QUIET
        self.btn_update.setText(text.format(version))
        self.btn_update.setStyleSheet(style)
        summary = _summary(fw)
        self.news.setVisible(bool(summary))
        self.lbl_news_title.setText(tr("Updates", "What's new in v{}").format(version))
        self.lbl_news.setText(summary)

    def _links(self):
        """The More options row, as text links: (action, label) for what applies now."""
        links = []
        if self.auto_board is not None:
            links.append(("board", tr("Updates", "Use the detected keyboard") if self.override
                          else tr("Updates", "Not your keyboard?")))
        if self.board is not None and self.board.get("reverse_fix") and not self._on_fix():
            links.append(("reverse", tr("Updates", "Back to the normal version") if self.reverse
                          else tr("Updates", "Cursor moves the wrong way round?")))
        if self.board is not None:
            links.append(("versions", tr("Updates", "Other versions")))
            links.append(("download", tr("Updates", "Download file")))
        links.append(("changelog", tr("Updates", "Changelog")))
        mirror_board = self.auto_board or self.board
        if bool(mirror_board) and mirror_board["family"] in _MIRROR_FAMILIES and self.keyboard is not None \
                and MirrorFix.positions(self.keyboard, self._mirror_col()) is not None:
            links.append(("mirror", tr("Updates", "Keys mirrored?")))
        links.append(("steps", tr("Updates", "Step-by-step help")))
        return links

    def _on_fix(self):
        """The keyboard already runs its board's reversed-cursor version."""
        fix = (self.board or {}).get("reverse_fix")
        return bool(fix) and self.entry is not None and self._running_version() == fix

    def _refresh(self):
        self.update_available = False
        self.target = None
        running = self._running_version()
        reports = tr("Updates", "your keyboard reports “{}”").format(self.product) if self.product \
            else tr("Updates", "your keyboard reports no product name")

        self.combo_version.blockSignals(True)
        self.combo_version.clear()
        if self.board:
            latest = self.board["latest"]
            # a reverse_fix version (regular CornePLUS2 v5.14a) is only offered to a client whose cursor is
            # reversed, or kept for a keyboard that already runs it; it is never the board's latest
            fix = self.board.get("reverse_fix")
            fix_shown = bool(fix) and (self.reverse or self._on_fix())
            self.target = fix if fix_shown else latest
            for fw in self.board["firmware"]:
                if fw["version"] == fix and not fix_shown:
                    continue
                text = "v{}  ({})".format(fw["version"], fw["date"])
                if fw["beta"]:
                    text += "  beta"
                if fw["version"] == latest:
                    text += "  ← latest"
                if fw["version"] == fix:
                    text += "  ← for a reversed cursor"
                self.combo_version.addItem(text, fw["version"])
            self.combo_version.setCurrentIndex(max(0, self.combo_version.findData(self.target)))
            if self.override and self.auto_board is not None and self.board is not self.auto_board:
                self._set_status("update", tr("Updates", _OVERRIDE_NOTE).format(
                    product=self.product, board=self.board["name"]))
            elif self.entry and running == self.target:
                self._set_status("ok", tr("Updates", "Up to date (v{})").format(running))
            elif self.reverse:
                self._set_status("update", tr("Updates", "For a cursor that moves the wrong way round: v{}")
                                 .format(fix))
            elif self.entry:
                self.update_available = True
                self._set_status("update", tr("Updates", "A new version is ready: v{} → v{}").format(running, latest))
            elif running:
                self.update_available = True
                self._set_status("update", tr("Updates", "A new version is ready: v{} (yours, v{}, is not in "
                                                        "the list)").format(latest, running))
            else:
                self._set_status("info", tr("Updates", "Latest version: v{}").format(latest))
            name, sub = _title(self.board)
            how = tr("Updates", "Chosen by you") if self._manual() else tr("Updates", "Detected")
            self.lbl_name.setText(name)
            self.lbl_sub.setText(" · ".join(x for x in (sub, how, reports) if x))
        else:
            self._set_status("unknown", tr("Updates", "This keyboard could not be recognised from its firmware "
                                                    "(that needs v5.10 or newer). Choose it below."))
            self.lbl_name.setText(tr("Updates", "Not recognised"))
            self.lbl_sub.setText(reports[:1].upper() + reports[1:])
        self.combo_version.blockSignals(False)

        reverse_note = self.reverse and self.board is not None and not self._on_fix()
        self.lbl_reverse.setVisible(reverse_note)
        if reverse_note:
            self.lbl_reverse.setText(tr("Updates", "v{} adds a Mounting switch. Update both halves, then open the "
                                                   "Trackpad tab → Mounting and choose the other direction. "
                                                   "Your cursor is fine? Stay on v{}.")
                                     .format(self.board["reverse_fix"], self.board["latest"]))

        self.picture.set_board(self.board)
        note = (self.board or {}).get("note", "")
        self.lbl_note.setText(note)
        self.lbl_note.setVisible(bool(note))
        self.how.setVisible(self.board is not None)

        self.chooser.setVisible(self._manual())
        for c in self.cards:
            c.setChecked(c.board is self.board)
        self.combo_older.blockSignals(True)
        self.combo_older.setCurrentIndex(max(0, self.combo_older.findData((self.board or {}).get("id"))))
        self.combo_older.blockSignals(False)

        older = self._fallback_version()
        self.lbl_fallback.setVisible(older is not None)
        if older is not None:
            self.lbl_fallback.setText(tr("Updates", "v{} has fancier RGB lighting. If it is not stable on your "
                                                    "keyboard, go back to v{}: choose it in the list above. After "
                                                    "going back, pick an RGB effect again if the lights stay off.")
                                      .format(self.board["latest"], older))
        if self.board is None:
            self.versions.hide()

        self.lbl_mirror_done.setVisible(self.mirror_restored)
        self.lbl_mirror_done.setText(tr("Updates", "✓ Mirror fix done: keys A and B are back to normal. Still "
                                                   "mirrored? Use Keys mirrored? under More options again."))
        self.lbl_links.setText("&nbsp;&nbsp;·&nbsp;&nbsp;".join(
            '<a href="{}">{}</a>'.format(action, html.escape(label)) for action, label in self._links()))
        self._show_selected()

    # ---- slots ----

    def _on_more_toggled(self, shown):
        self.btn_more.setArrowType(Qt.DownArrow if shown else Qt.RightArrow)
        self.lbl_links.setVisible(shown)
        if not shown:
            self.versions.hide()
            self.lbl_steps.hide()

    def _on_link(self, action):
        if action == "board":
            self._on_troubleshoot()
        elif action == "versions":
            self.versions.setVisible(not self.versions.isVisible())
        elif action == "download":
            self._on_download()
        elif action == "changelog":
            self._on_changelog()
        elif action == "mirror":
            self._on_mirror()
        elif action == "steps":
            self.lbl_steps.setVisible(not self.lbl_steps.isVisible())
        elif action == "reverse":
            self.reverse = not self.reverse
            self._refresh()

    def _choose(self, board):
        if not self._manual():
            return
        self.board = board
        self.entry = self.auto_entry if board is self.auto_board else None
        self.reverse = False
        self._refresh()

    def _on_older_chosen(self, index):
        board_id = self.combo_older.itemData(index)
        for b in self.boards:
            if b["id"] == board_id:
                self._choose(b)
                return

    def _on_troubleshoot(self):
        self.override = not self.override
        self.reverse = False
        if not self.override:
            self.board, self.entry = self.auto_board, self.auto_entry
        self._refresh()

    def _mirror_col(self):
        board = self.auto_board or self.board
        return _MIRROR_COLUMN.get((board["family"], board["batch"]), 0) if board else 0

    def _on_mirror(self):
        if self.keyboard is None:
            return
        board = self.auto_board or self.board
        self._dialog = MirrorFixDialog(self.keyboard, self.product, self._mirror_col(),
                                       corne=bool(board) and board["family"] == "CornePLUS2")
        _show_modal(self._dialog)

    def _on_update_now(self):
        fw = self._selected_firmware()
        if not fw or sys.platform != "emscripten" or self.keyboard is None:
            return
        self._dialog = SaveLayoutCheck(self.keyboard)
        self._dialog.accepted.connect(lambda: self._start_flash(fw))
        _show_modal(self._dialog)

    def _start_flash(self, fw):
        import vialglue
        # the 3-key hold is a feature of the firmware running NOW, so it follows the detected board
        chord = _has_chord(self.auto_board, self._running_version())
        entry = {"board": self.board["name"], "version": fw["version"], "file": fw["file"],
                 "size": fw["size"], "sha256": fw["sha256"], "product": fw["product"],
                 "reboot_requested": True, "chord": chord}
        vialglue.flash_firmware(json.dumps(entry))
        # Ask the running firmware to restart into its bootloader (VIA id_bootloader_jump). Firmware
        # that refuses (Vial keeps it locked) just echoes the packet; the client holds the 3 keys or
        # double-presses reset instead. Nothing talks to the keyboard after this until the page reloads.
        try:
            self.keyboard.reset()
        except Exception:
            pass

    def _on_download(self):
        fw = self._selected_firmware()
        if not fw:
            return
        if sys.platform == "emscripten":
            import vialglue
            vialglue.download_file("firmware/" + fw["file"])

    def _on_changelog(self):
        url = (self.board or {}).get("changelog_url") or self._changelog_url()
        QDesktopServices.openUrl(QUrl(url))

    # ---- BasicEditor interface ----

    def valid(self):
        return sys.platform == "emscripten" and bool(self.boards) and isinstance(self.device, VialKeyboard)

    def tab_title(self):
        title = tr("MainWindow", "Updates (beta)")
        return title + " *" if self.update_available else title

    def restore_pending(self, device):
        """Called by the main window before any tab reads the keymap: puts back the keys a mirror fix
        changed, so the Keymap tab never shows them."""
        self.mirror_restored = False
        if sys.platform != "emscripten" or not isinstance(device, VialKeyboard):
            return
        try:
            self.mirror_restored = MirrorFix.restore(device.keyboard, device.desc.get("product_string", "") or "")
        except Exception:
            self.mirror_restored = False

    def rebuild(self, device):
        super().rebuild(device)
        if not self.valid():
            return
        self.product = device.desc.get("product_string", "") or ""
        self.board, self.entry = self._detect(self.product)
        self.auto_board, self.auto_entry = self.board, self.entry
        self.override = False
        self.reverse = False
        self.detected = self.board is not None
        self._refresh()
