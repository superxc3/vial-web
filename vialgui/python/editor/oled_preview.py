# SPDX-License-Identifier: GPL-2.0-or-later
"""
A drawing of the keyboard's portrait OLED (32 x 128 px) for the OLED tab.

The picture is built the way the firmware builds it (xcmkb/sofleplus2 tps65 keymap, print_status_narrow
and display_*): a 512-byte buffer in the OLED's raw layout, 16 rows of 32 bytes, one byte = 8
vertical pixels with the LSB on top, text in QMK's 6x8 font (5 characters per row). Live values the app
cannot know (OS, Num Lock, trackpad state, WPM, Caps Lock) are shown with sample values.

set_bitmap() shows any other 32 x 128 picture in the same raw layout instead (for example an image to
upload later); set_bitmap(None) goes back to the status screen.
"""
from PyQt5.QtCore import Qt, QTimer, QRect, QSize, pyqtSignal
from PyQt5.QtGui import QPainter, QImage, QColor, QPen, QTransform, qRgb
from PyQt5.QtWidgets import QWidget, QSizePolicy

from editor import oled_preview_data as data
from protocol.constants import OLED_SETTINGS_DEFAULTS, OLED_DEFAULT_LAYOUT, OLED_ROW_HIDDEN, OLED_B_NAME, \
    OLED_B_OS, OLED_B_NUMLK, OLED_B_GESTURE, OLED_B_MODE, OLED_B_DPI, OLED_B_SCR, OLED_B_LAYER, OLED_B_DIGIT, \
    OLED_B_WPM, OLED_B_CAPS, OLED_B_PICTURE

OLED_WIDTH = 32
OLED_HEIGHT = 128
OLED_ROWS = OLED_HEIGHT // 8
OLED_BUFFER_SIZE = OLED_WIDTH * OLED_ROWS   # 512 bytes
_CHARS_PER_ROW = OLED_WIDTH // data.FONT_WIDTH

# sample values for what only the keyboard knows
SAMPLE_WPM = 42
_WPM_BAR_MAX = 150   # OLED_WPM_BAR_MAX in the firmware

_BEZEL = 6
_BEZEL_COLOR = QColor(24, 24, 24)
_OFF_COLOR = qRgb(0, 0, 0)
_HIGHLIGHT_COLOR = QColor(255, 150, 0)


class OledBuffer:
    """ The firmware's view of the screen: oled_set_cursor / oled_write / oled_write_raw on 512 bytes """

    def __init__(self):
        self.buf = bytearray(OLED_BUFFER_SIZE)

    def write(self, col, row, text, invert=False):
        pos = row * OLED_WIDTH + col * data.FONT_WIDTH
        for ch in text:
            if pos + data.FONT_WIDTH > (row + 1) * OLED_WIDTH:
                break   # the firmware wraps; no row here needs that
            code = ord(ch) - data.FONT_FIRST
            if not 0 <= code < len(data.FONT) // data.FONT_WIDTH:
                code = 0   # not in the font: blank
            glyph = data.FONT[code * data.FONT_WIDTH:(code + 1) * data.FONT_WIDTH]
            for i, b in enumerate(glyph):
                self.buf[pos + i] = b ^ 0xFF if invert else b
            pos += data.FONT_WIDTH

    def write_raw(self, row, raw):
        pos = row * OLED_WIDTH
        raw = raw[:OLED_BUFFER_SIZE - pos]
        self.buf[pos:pos + len(raw)] = raw


def _placeholder(oled, top, rows):
    """ The picture is on the keyboard, or not chosen yet: a box saying so """
    oled.write_raw(top, b"\xff" + b"\x01" * 30 + b"\xff")
    for row in range(top + 1, top + rows):
        oled.write_raw(row, b"\xff" + b"\x00" * 30 + b"\xff")
    for x in range(OLED_WIDTH):
        oled.buf[(top + rows - 1) * OLED_WIDTH + x] |= 0x80
    if rows >= 3:
        oled.write(1, top + rows // 2, "PIC")


def render_status(settings, row1="SOFLE", layer_name="L0", ptp=False, user_picture=None):
    """ 512-byte raw buffer of the left OLED's status screen for these runtime settings (layer 0).
    ptp: as on Windows, where the trackpad is a Precision Touchpad and the firmware shows only "PTP" for
    it; otherwise as on macOS (mouse mode: gesture icon, mode, DPI and scroll speed).
    user_picture: raw frame of the user's picture; None draws a box in its place. """
    oled = OledBuffer()
    if settings.get('off'):
        return bytes(oled.buf)
    layout = settings.get('layout', OLED_DEFAULT_LAYOUT)

    def text(block, value):
        if value and layout[block] != OLED_ROW_HIDDEN:
            oled.write(0, layout[block], value[:_CHARS_PER_ROW])

    def picture(block, raw):
        if layout[block] != OLED_ROW_HIDDEN:
            oled.write_raw(layout[block], raw)

    text(OLED_B_NAME, row1)
    text(OLED_B_OS, " WIN " if ptp else " MAC ")
    text(OLED_B_MODE, " PTP " if ptp else "CURSR")
    if ptp:
        text(OLED_B_NUMLK, "NUMLK")   # macOS has no Num Lock
    else:
        picture(OLED_B_GESTURE, data.GESTURE_CURSOR)
        text(OLED_B_DPI, "DPI3")
        text(OLED_B_SCR, "SCR4")
    text(OLED_B_LAYER, layer_name)
    picture(OLED_B_DIGIT, data.DIGIT_0)
    wpm = layout[OLED_B_WPM]
    if wpm != OLED_ROW_HIDDEN:
        oled.write(0, wpm, " WPM ")
        oled.write(0, wpm + 1, " {:3d} ".format(SAMPLE_WPM))
        fill = min(SAMPLE_WPM, _WPM_BAR_MAX) * 28 // _WPM_BAR_MAX
        oled.write_raw(wpm + 2, bytes(0xFF if x in (0, 31) else 0x81 | (0x3C if 2 <= x < 2 + fill else 0)
                                      for x in range(32)))
    text(OLED_B_CAPS, "CAPS")
    top = layout[OLED_B_PICTURE]
    if top != OLED_ROW_HIDDEN:
        rows = settings.get('pic_rows', OLED_SETTINGS_DEFAULTS['pic_rows'])
        if user_picture is None:
            _placeholder(oled, top, rows)
        else:
            oled.write_raw(top, user_picture[:rows * OLED_WIDTH])
    return bytes(oled.buf)


def raw_to_image(raw):
    """ 1-bit QImage (32 x 128, colour 0 = off, 1 = on) of a raw buffer """
    rows = bytearray(OLED_HEIGHT * 4)
    for y in range(OLED_HEIGHT):
        base = (y >> 3) * OLED_WIDTH
        bit = 1 << (y & 7)
        for xb in range(4):
            v = 0
            for i in range(8):
                if raw[base + xb * 8 + i] & bit:
                    v |= 0x80 >> i
            rows[y * 4 + xb] = v
    img = QImage(bytes(rows), OLED_WIDTH, OLED_HEIGHT, 4, QImage.Format_Mono).copy()
    img.setColorTable([_OFF_COLOR, qRgb(255, 255, 255)])
    return img


class Spaceship:
    """ The firmware's render_space(): a ship in front of a moving starfield, 128 x 32 px """

    _STEPS = 256   # the starfield repeats

    def __init__(self):
        def pixels(raw, width):
            for row in range(4):
                for x in range(width):
                    b = raw[row * width + x]
                    for bit in range(8):
                        yield x, row * 8 + bit, bool(b & (1 << bit))

        white, black = QColor(Qt.white), QColor(Qt.black)
        self._stars = QImage(384, 32, QImage.Format_RGB32)
        self._stars.fill(black)
        for x, y, on in pixels(data.SPACE, 384):
            if on:
                self._stars.setPixelColor(x, y, white)
        self._ship = QImage(128, 32, QImage.Format_ARGB32)
        self._ship.fill(Qt.transparent)
        for x, y, on in pixels(data.MASK, 128):
            if not on:
                self._ship.setPixelColor(x, y, black)
        for x, y, on in pixels(data.SHIP, 128):
            if on:
                self._ship.setPixelColor(x, y, white)
        self._at = 0

    def step(self):
        self._at = (self._at + 1 + SAMPLE_WPM // 15) % self._STEPS

    def image(self):
        """ The current frame turned upright, as the screen lies on the keyboard: 32 x 128 px """
        img = self._stars.copy(self._at, 0, OLED_HEIGHT, OLED_WIDTH)
        qp = QPainter(img)
        qp.drawImage(SAMPLE_WPM // 4, 0, self._ship)
        qp.end()
        return img.transformed(QTransform().rotate(90))


class OledPreview(QWidget):
    """ Scaled drawing of the portrait OLED. Feed it the runtime settings with set_settings() and the
    labels with set_labels(); it animates the picture itself while it is visible. """

    row_clicked = pyqtSignal(int)        # screen row 0-15
    dragged = pyqtSignal(int, int, int)  # row where the drag began, OLED pixels moved since: right, down

    def __init__(self, scale=4, parent=None):
        super().__init__(parent)
        self._scale = scale
        self._settings = dict(OLED_SETTINGS_DEFAULTS)
        self._row1 = "SOFLE"
        self._layer_name = "L0"
        self._ptp = False
        self._bitmap = None
        self._highlight = None
        self._picture = None
        self._pic_frame = 0
        self._images = {}   # raw buffer -> QImage; the status screen has few distinct pictures

        self._ship = None   # Spaceship, made when first shown
        self._ship_anim = QTimer(self)
        self._ship_anim.setInterval(50)   # as often as the keyboard redraws
        self._ship_anim.timeout.connect(self._next_ship_frame)
        self._pic_anim = QTimer(self)
        self._pic_anim.timeout.connect(self._next_pic_frame)

        self._press = None   # (row, position) where the mouse button went down

        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set_scale(scale)

    @staticmethod
    def height_at(scale):
        return OLED_HEIGHT * scale + 2 * _BEZEL

    def set_scale(self, scale):
        """ Screen pixels per OLED pixel """
        self._scale = scale
        self.setFixedSize(QSize(OLED_WIDTH * scale + 2 * _BEZEL, self.height_at(scale)))
        self.update()

    # ---- inputs ----

    def set_settings(self, settings):
        self._settings.update(settings)
        self._update_animation()
        self.update()

    def set_labels(self, row1, layer_name):
        self._row1 = row1 or ""
        self._layer_name = layer_name or ""
        self.update()

    def set_ptp(self, ptp):
        """ True: preview as on Windows (Precision Touchpad), False: as on macOS """
        self._ptp = bool(ptp)
        self.update()

    def set_picture(self, frames):
        """ The user's picture: a sequence of raw frames, or None """
        self._picture = frames
        self._pic_frame = 0
        self._images.clear()
        self._update_animation()
        self.update()

    def set_highlight(self, rows):
        """ Frame some rows: (first row, number of rows), or None """
        if rows != self._highlight:
            self._highlight = rows
            self.update()

    def set_bitmap(self, raw):
        """ Show a 512-byte raw buffer (OLED layout, see the module doc) instead of the status screen;
        None goes back to the status screen. """
        if raw is not None:
            raw = bytes(raw)
            if len(raw) != OLED_BUFFER_SIZE:
                raise ValueError("OLED bitmap must be {} bytes".format(OLED_BUFFER_SIZE))
        self._bitmap = raw
        self._update_animation()
        self.update()

    def buffer(self):
        """ The raw buffer currently shown (before rotation) """
        if self._bitmap is not None:
            return self._bitmap
        return render_status(self._settings, self._row1, self._layer_name, self._ptp,
                             self._picture[self._pic_frame] if self._picture else None)

    # ---- animation ----

    def _shows_ship(self):
        return self._bitmap is None and bool(self._settings.get('ship')) and not self._settings.get('off')

    def _update_animation(self):
        if self._shows_ship() and self.isVisible():
            if not self._ship_anim.isActive():
                self._ship_anim.start()
        else:
            self._ship_anim.stop()
        if self.isVisible() and not self._shows_ship() and self._bitmap is None and self._picture and len(self._picture) > 1 \
                and not self._settings.get('off') and self._settings['layout'][OLED_B_PICTURE] != OLED_ROW_HIDDEN:
            # no faster than the keyboard, which redraws every 50 ms
            self._pic_anim.setInterval(max(50, int(self._settings.get('pic_frame_10ms', 10)) * 10))
            if not self._pic_anim.isActive():
                self._pic_anim.start()
        else:
            self._pic_anim.stop()

    def _next_ship_frame(self):
        if self._ship is not None:
            self._ship.step()
        self.update()

    def _next_pic_frame(self):
        self._pic_frame = (self._pic_frame + 1) % len(self._picture)
        self.update()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._update_animation()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._ship_anim.stop()
        self._pic_anim.stop()

    # ---- mouse ----

    def mousePressEvent(self, ev):
        row = (ev.pos().y() - _BEZEL) // (8 * self._scale)
        self._press = None
        if 0 <= row < OLED_ROWS:
            row = OLED_ROWS - 1 - row if self._settings.get('flip') else row
            self._press = row, ev.pos()
            self.row_clicked.emit(row)

    def mouseMoveEvent(self, ev):
        if self._press is not None and ev.buttons() & Qt.LeftButton:
            row, start = self._press
            turn = -1 if self._settings.get('flip') else 1
            moved = ev.pos() - start
            self.dragged.emit(row, turn * round(moved.x() / self._scale), turn * round(moved.y() / self._scale))

    # ---- drawing ----

    def _image(self, raw):
        img = self._images.get(raw)
        if img is None:
            if len(self._images) > 64:
                self._images.clear()
            img = raw_to_image(raw)
            self._images[raw] = img
        return img

    def paintEvent(self, ev):
        ship = self._shows_ship()
        if ship:
            if self._ship is None:
                self._ship = Spaceship()
            img = self._ship.image()
        else:
            img = self._image(self.buffer())
        if self._settings.get('flip'):
            img = img.mirrored(True, True)   # 180 degrees
        else:
            img = img.copy()
        # brightness 0-255 shown as a dimmer or brighter white (the real panel changes less than this)
        level = 90 + int(self._settings.get('brightness', 100)) * 165 // 255
        if ship:
            qp = QPainter(img)
            qp.setCompositionMode(QPainter.CompositionMode_Multiply)
            qp.fillRect(img.rect(), QColor(level, level, level))
            qp.end()
        else:
            img.setColorTable([_OFF_COLOR, qRgb(level, level, level)])

        qp = QPainter(self)
        qp.fillRect(self.rect(), _BEZEL_COLOR)
        target = QRect(_BEZEL, _BEZEL, OLED_WIDTH * self._scale, OLED_HEIGHT * self._scale)
        qp.drawImage(target, img)
        if self._highlight is not None:
            first, rows = self._highlight
            if self._settings.get('flip'):
                first = OLED_ROWS - first - rows
            h = 8 * self._scale
            fill = QColor(_HIGHLIGHT_COLOR)
            fill.setAlpha(70)
            qp.setPen(QPen(_HIGHLIGHT_COLOR, 2))
            qp.setBrush(fill)
            qp.drawRect(QRect(_BEZEL - 2, _BEZEL + first * h - 1, target.width() + 4, rows * h + 2))
        qp.end()
