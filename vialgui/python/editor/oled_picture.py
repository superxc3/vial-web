# SPDX-License-Identifier: GPL-2.0-or-later
"""
Pictures and GIFs for the keyboard's OLED (VIALRGB 0x56): reading, converting to 1 bit, sending.

A picture starts as a SourcePicture: small greyscale frames. On the desktop Qt reads the file; on the web
the page does (the web build's Qt has no GIF support), see loadPicture() in index.html. ConvertedPicture
turns it into the OLED's raw layout, 32 bytes per row of 8 pixels, when a frame is asked for.
"""
import time
import zlib

from PyQt5.QtCore import Qt, QObject, QTimer, QBuffer, QByteArray, QSize, pyqtSignal
from PyQt5.QtGui import QImage, QImageReader, QPainter, QTransform

from protocol.constants import OLED_ANIM_MIN, OLED_ANIM_MAX, OLED_PICTURE_OP_BEGIN, OLED_PICTURE_OP_DATA, \
    OLED_PICTURE_DATA_MAX, OLED_PICTURE_IDLE, OLED_PICTURE_RECEIVING, OLED_PICTURE_DONE, \
    OLED_PICTURE_FAILED, OLED_PICTURE_SLAVE_FAILED

OLED_WIDTH = 32
# read at most this many frames, no larger than this; index.html has the same numbers
MAX_FRAMES = 127
MAX_SIDE = 128

FIT, FILL, STRETCH = range(3)


class PictureError(Exception):
    pass


class SourcePicture:

    def __init__(self, name, width, height, frames, duration_ms):
        """ frames: greyscale, width * height bytes each; duration_ms: of the whole animation """
        if not frames or width < 1 or height < 1 or any(len(f) != width * height for f in frames):
            raise PictureError("This file could not be read as a picture.")
        self.name = name
        self.width = width
        self.height = height
        self.frames = frames
        self.duration_ms = duration_ms


def grey_bytes(image):
    """ (width, height, bytes) of a QImage in greyscale, shrunk to MAX_SIDE, transparency on black """
    if max(image.width(), image.height()) > MAX_SIDE:
        image = image.scaled(QSize(MAX_SIDE, MAX_SIDE), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    flat = QImage(image.size(), QImage.Format_RGB32)
    flat.fill(Qt.black)
    qp = QPainter(flat)
    qp.drawImage(0, 0, image)
    qp.end()
    grey = flat.convertToFormat(QImage.Format_Grayscale8)
    w, h, stride = grey.width(), grey.height(), grey.bytesPerLine()
    bits = grey.constBits()
    bits.setsize(stride * h)
    raw = bytes(bits)
    return w, h, b"".join(raw[y * stride:y * stride + w] for y in range(h))


def read_picture(name, data):
    """ SourcePicture from the bytes of an image file (desktop) """
    array = QByteArray(data)
    buf = QBuffer(array)
    buf.open(QBuffer.ReadOnly)
    reader = QImageReader(buf)
    reader.setDecideFormatFromContent(True)
    step = max(1, -(-reader.imageCount() // MAX_FRAMES))
    frames, duration, size, index = [], 0, None, 0
    while len(frames) < MAX_FRAMES:
        image = reader.read()
        if image.isNull():
            break
        duration += max(reader.nextImageDelay(), 0)
        if index % step == 0:
            w, h, raw = grey_bytes(image)
            if size in (None, (w, h)):
                size = (w, h)
                frames.append(raw)
        index += 1
        if not reader.supportsAnimation():
            break
    if not frames:
        raise PictureError("This file could not be read as a picture.")
    return SourcePicture(name, size[0], size[1], frames, duration)


def mono_to_raw(image):
    """ OLED raw layout of a 32 px wide 1-bit QImage: byte = 8 pixels downwards, LSB on top """
    height, stride = image.height(), image.bytesPerLine()
    bits = image.constBits()
    bits.setsize(stride * height)
    data = bytes(bits)
    # either index may be the white one
    table = image.colorTable()
    flip = 0xFF if table and table[0] & 0xFF > 127 else 0
    out = bytearray(OLED_WIDTH * height // 8)
    for y in range(height):
        base = (y >> 3) * OLED_WIDTH
        bit = 1 << (y & 7)
        for xb in range(OLED_WIDTH // 8):
            v = data[y * stride + xb] ^ flip
            if v:
                for i in range(8):
                    if v & (0x80 >> i):
                        out[base + xb * 8 + i] |= bit
    return bytes(out)


class ConvertedPicture:
    """ A SourcePicture at a size and with the user's adjustments: a sequence of raw OLED frames """

    def __init__(self, source, rows, max_bytes, fit=FIT, rotate=0, light=0, dither=False, invert=False,
                 position=0.5):
        """ rotate: degrees clockwise; light: -100 (darker) to 100 (lighter); position: with FILL, which part
        of the picture to keep, 0 (top or left) to 1 (bottom or right) """
        self.source = source
        self.rows = rows
        self.fit = fit
        self.rotate = rotate
        self.dither = dither
        self.position = position
        count = max(1, min(len(source.frames), max_bytes // (OLED_WIDTH * rows)))
        self._picked = [i * len(source.frames) // count for i in range(count)]
        offset = light * 128 // 100
        table = [max(0, min(255, v + offset)) for v in range(256)]
        self._table = bytes(255 - v if invert else v for v in table)
        self._cache = {}

    def __len__(self):
        return len(self._picked)

    def __getitem__(self, index):
        raw = self._cache.get(index)
        if raw is None:
            raw = self._cache[index] = self._convert(self.source.frames[self._picked[index]])
        return raw

    def raw(self):
        return b"".join(self[i] for i in range(len(self)))

    def cropped(self):
        """ How many pixels FILL cuts off: (across, down). At most one of them is not 0. """
        if self.fit != FILL:
            return 0, 0
        w, h = self.source.width, self.source.height
        if self.rotate % 180:
            w, h = h, w
        scale = max(OLED_WIDTH / w, self.rows * 8 / h)
        return max(0, round(w * scale) - OLED_WIDTH), max(0, round(h * scale) - self.rows * 8)

    def frame_10ms(self):
        """ Frame time that plays the animation at its own speed, in the keyboard's units """
        if not self.source.duration_ms:
            return 10
        return max(OLED_ANIM_MIN, min(OLED_ANIM_MAX, round(self.source.duration_ms / len(self) / 10)))

    def _convert(self, grey):
        src = self.source
        grey = grey.translate(self._table)
        image = QImage(grey, src.width, src.height, src.width, QImage.Format_Grayscale8)
        target = QSize(OLED_WIDTH, self.rows * 8)
        if self.rotate:
            image = image.transformed(QTransform().rotate(self.rotate))
        mode = {FIT: Qt.KeepAspectRatio, FILL: Qt.KeepAspectRatioByExpanding, STRETCH: Qt.IgnoreAspectRatio}[self.fit]
        image = image.scaled(target, mode, Qt.SmoothTransformation)
        canvas = QImage(target, QImage.Format_RGB32)
        canvas.fill(Qt.black)
        qp = QPainter(canvas)
        position = self.position if self.fit == FILL else 0.5
        qp.drawImage(round((target.width() - image.width()) * position),
                     round((target.height() - image.height()) * position), image)
        qp.end()
        return mono_to_raw(canvas.convertToFormat(
            QImage.Format_Mono, Qt.MonoOnly | (Qt.DiffuseDither if self.dither else Qt.ThresholdDither)))


class StoredPicture:
    """ A picture as it is on the keyboard: a sequence of raw OLED frames """

    def __init__(self, raw, rows):
        self.raw = raw
        self.rows = rows
        size = OLED_WIDTH * rows
        self._frames = [raw[i:i + size] for i in range(0, len(raw), size)]

    def __len__(self):
        return len(self._frames)

    def __getitem__(self, index):
        return self._frames[index]


class PictureDownload(QObject):
    """ Reads the picture a screen has stored back from the keyboard, in the background """

    finished = pyqtSignal(object)   # StoredPicture, or None if it could not be read

    _SLICE_S = 0.012

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(8)
        self._timer.timeout.connect(self._tick)
        self._keyboard = None
        self.side = 0

    def active(self):
        return self._keyboard is not None

    def start(self, keyboard, side, status):
        """ status: that screen's picture status """
        self._keyboard = keyboard
        self.side = side
        self._status = status
        self._size = status['rows'] * OLED_WIDTH * status['frames']
        self._raw = bytearray()
        self._timer.start()

    def cancel(self):
        """ Stop without a word """
        self._timer.stop()
        self._keyboard = None

    def _finish(self, picture):
        self.cancel()
        self.finished.emit(picture)

    def _tick(self):
        end = time.monotonic() + self._SLICE_S
        try:
            while True:
                chunk = self._keyboard.read_oled_picture(self.side, len(self._raw))
                if not chunk:
                    self._finish(None)
                    return
                self._raw += chunk
                if len(self._raw) >= self._size:
                    break
                if time.monotonic() >= end:
                    return
        except RuntimeError:
            self._finish(None)
            return
        raw = bytes(self._raw[:self._size])
        ok = zlib.crc32(raw) & 0xFFFFFFFF == self._status['crc']
        self._finish(StoredPicture(raw, self._status['rows']) if ok else None)


class PictureUpload(QObject):
    """ Sends a picture a few packets at a time from a timer, so the app stays responsive (and works on the
    web, which cannot run a nested event loop). """

    progress = pyqtSignal(int, int)   # bytes sent, of
    finished = pyqtSignal(str)        # "" or what went wrong

    _SLICE_S = 0.025
    _TIMEOUT_S = 20

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(2)
        self._timer.timeout.connect(self._tick)
        self._keyboard = None

    def active(self):
        return self._keyboard is not None

    def start(self, keyboard, raw, rows, frames, side=0):
        """ frames 0 (and raw empty): remove the picture from the keyboard. side: 0 left, 1 right screen """
        self._keyboard = keyboard
        self.side = side
        self._raw = raw
        self._crc = zlib.crc32(raw) & 0xFFFFFFFF
        self._mark = None
        self._begun = False
        self._begin = bytes([OLED_PICTURE_OP_BEGIN, rows]) + frames.to_bytes(2, "little") \
            + self._crc.to_bytes(4, "little") + bytes([side])
        self._progress_time = time.monotonic()
        self._timer.start()

    def cancel(self):
        """ Stop without a word (the keyboard is gone) """
        self._timer.stop()
        self._keyboard = None

    def _finish(self, error):
        self.cancel()
        self.finished.emit(error)

    def _tick(self):
        end = time.monotonic() + self._SLICE_S
        try:
            while self._keyboard is not None and time.monotonic() < end:
                if not self._step():
                    break
        except RuntimeError:
            self._finish("The keyboard stopped answering. Please try again.")

    def _step(self):
        """ One packet. False: the keyboard is busy, come back later. """
        kb = self._keyboard
        if not self._begun:
            status = kb.oled_picture_command(self._begin)
            self._begun = True
        elif self._mark is not None and self._mark[0] == OLED_PICTURE_RECEIVING:
            offset = self._mark[1]
            chunk = self._raw[offset:offset + OLED_PICTURE_DATA_MAX]
            status = kb.oled_picture_command(bytes([OLED_PICTURE_OP_DATA]) + offset.to_bytes(2, "little")
                                             + bytes([len(chunk)]) + chunk)
        else:
            status = kb.reload_oled_picture(self.side)
        if status is None:
            self._finish("The keyboard's firmware cannot store pictures.")
            return False

        mark = (status['state'], status['received'])
        if mark != self._mark:
            self._progress_time = time.monotonic()
            if mark[1] and (self._mark is None or mark[1] != self._mark[1]):
                self.progress.emit(mark[1], len(self._raw))
        self._mark = mark
        state = status['state']
        if state == OLED_PICTURE_FAILED:
            self._finish("The picture did not arrive intact. Please try again.")
        elif state == OLED_PICTURE_DONE or (state == OLED_PICTURE_IDLE and not self._raw):
            kb.oled_pictures[self.side] = status
            half = "Saved on this half, but the other half did not get it. Check the cable between the " \
                   "halves and that both have the same firmware, then try again."
            self._finish(half if status['slave'] == OLED_PICTURE_SLAVE_FAILED else "")
        elif state == OLED_PICTURE_RECEIVING and status['crc'] != self._crc:
            self._finish("The keyboard is busy with another picture. Please try again.")
        elif time.monotonic() - self._progress_time > self._TIMEOUT_S:
            self._finish("The keyboard took too long. Please try again.")
        else:
            return state == OLED_PICTURE_RECEIVING
        return False
