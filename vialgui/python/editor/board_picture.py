# SPDX-License-Identifier: GPL-2.0-or-later
"""Drawings of the current XCMKB boards for the Updates tab.

Same geometry as XC's private flash tool (key units, 1 unit = 19 mm, from the layouts in vial.json):
staggered columns, thumb keys and two turned ones; on the left half the OLED (SoflePLUS2 only) and the
disc, on the right half the trackpad at its real size. CornePLUS2 shows the disc alone on the left half.

Only the current boards are drawn (see has_picture); older batches look different and stay a plain list.
"""
from PyQt5.QtCore import Qt, QRectF, QPointF, QSize
from PyQt5.QtGui import QPainter, QColor
from PyQt5.QtWidgets import QWidget, QSizePolicy

# rows, column stagger, plain thumb keys (x, y), turned keys (angle, pivot x, pivot y, dx, dy, height),
# OLED (x, y, w, h) or None, disc (x, y, r), drawing top and height in key units
SHAPES = {
    "sofle": dict(rows=4, stagger=(.3, .3, .15, 0, .15, .3), thumbs=((1.75, 4.3), (2.75, 4.15), (3.75, 4.15)),
                  turned=((15, 5, 4.3, 0, 0, 1), (30, 6.25, 4.3, .1, -.25, 1.5)),
                  oled=(6.15, .25, .95, 1.45), disc=(7.05, 2.7, .95), top=0.0, height=6.1),
    "corne": dict(rows=3, stagger=(.38, .38, .13, 0, .13, .25), thumbs=((3.5, 3.25),),
                  turned=((15, 4, 8.1, -.5, -4.85, 1), (30, 4.9, 8.3, -1.4, -5.05, 1.5)),
                  oled=None, disc=(7.05, 1.95, .95), top=-0.1, height=5.25),
}
PADS = {"tps43": (2.26, 2.1), "tps65": (2.6, 3.4), "tps65h": (3.4, 2.6)}     # width, height
WIDTH = 20.4        # both halves, in key units


def has_picture(board):
    """Current boards only: SoflePLUS2 Batch 3&4 and CornePLUS2 with disc (regular and North)."""
    return bool(board) and board.get("batch", "") == "" and board.get("family") in ("SoflePLUS2", "CornePLUS2")


def _shape(board):
    return SHAPES["corne" if board["family"] == "CornePLUS2" else "sofle"]


def _pad(board):
    key = (board.get("trackpad") or "TPS43").lower() + ("h" if board.get("horizontal") else "")
    return PADS.get(key, PADS["tps43"])


class BoardPicture(QWidget):
    """Both halves of a board, scaled to the widget's width. Colours follow the app theme."""

    def __init__(self, width=440, parent=None):
        super().__init__(parent)
        self.board = None
        self.unit = width / WIDTH
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setFixedSize(QSize(width, round(SHAPES["sofle"]["height"] * self.unit)))
        self.setAttribute(Qt.WA_TransparentForMouseEvents)    # clicks go to the card around it

    def set_board(self, board):
        self.board = board if has_picture(board) else None
        if self.board:
            self.setFixedHeight(round(_shape(self.board)["height"] * self.unit))
        self.setVisible(self.board is not None)
        self.update()

    def paintEvent(self, ev):
        if not self.board:
            return
        shape, (pw, ph) = _shape(self.board), _pad(self.board)
        fg = self.palette().color(self.foregroundRole())
        keys = QColor(fg)
        keys.setAlpha(55)
        part = QColor(fg)
        part.setAlpha(150)
        hub = QColor(self.palette().color(self.backgroundRole()))
        hub.setAlpha(170)

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.scale(self.unit, self.unit)
        p.translate(.2, -shape["top"])

        def key(x, y, h=1.0):
            p.drawRoundedRect(QRectF(x + .04, y + .04, .92, h - .08), .17, .17)

        def half():
            p.setBrush(keys)
            for c in range(6):
                for r in range(shape["rows"]):
                    key(c, r + shape["stagger"][c])
            for (x, y) in shape["thumbs"]:
                key(x, y)
            for (angle, ox, oy, dx, dy, h) in shape["turned"]:
                p.save()
                p.translate(ox, oy)
                p.rotate(angle)
                p.translate(-ox, -oy)
                key(ox + dx, oy + dy, h)
                p.restore()

        # left half: keys, OLED (SoflePLUS2), disc with its hub
        half()
        if shape["oled"]:
            ox, oy, ow, oh = shape["oled"]
            p.setBrush(part)
            p.drawRoundedRect(QRectF(ox, oy, ow, oh), .14, .14)
        dx, dy, dr = shape["disc"]
        p.setBrush(part)
        p.drawEllipse(QPointF(dx, dy), dr, dr)
        p.setBrush(hub)
        p.drawEllipse(QPointF(dx, dy), .36, .36)

        # right half: mirrored keys and the trackpad
        p.save()
        p.translate(20, 0)
        p.scale(-1, 1)
        half()
        py = max(.2, (shape["rows"] - ph) / 2 + .15)
        p.setBrush(part)
        p.drawRoundedRect(QRectF(6.15, py, pw, ph), .24, .24)
        p.restore()
        p.end()
