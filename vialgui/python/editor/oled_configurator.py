# SPDX-License-Identifier: GPL-2.0-or-later
import os
import sys

from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                             QLabel, QLineEdit, QPushButton, QGroupBox,
                             QScrollArea, QFrame, QSizePolicy, QTabWidget,
                             QSlider, QCheckBox, QComboBox, QSpinBox, QListWidget,
                             QProgressBar, QFileDialog, QButtonGroup)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal

from editor.basic_editor import BasicEditor
from editor import oled_layout
from editor.oled_gallery import GALLERY
from editor.oled_picture import ConvertedPicture, PictureDownload, PictureError, PictureUpload, StoredPicture, SourcePicture, read_picture, \
    FIT, FILL, STRETCH
from editor.oled_preview import OledPreview
from protocol.constants import OLED_SETTINGS_DEFAULTS, OLED_CAP_BRIGHTNESS, OLED_CAP_BLOCKS, \
    OLED_CAP_OVERLAY, OLED_CAP_FLIP, OLED_CAP_OFF, OLED_CAP_SHIP, OLED_SCREEN_ROWS, OLED_ROW_HIDDEN, \
    OLED_ANIM_MIN, OLED_ANIM_MAX, OLED_OVERLAY_MAX_S, OLED_B_NAME, OLED_B_OS, OLED_B_NUMLK, OLED_B_GESTURE, \
    OLED_B_MODE, OLED_B_DPI, OLED_B_SCR, OLED_B_LAYER, OLED_B_DIGIT, OLED_B_WPM, OLED_B_CAPS, \
    OLED_B_PICTURE
from vial_device import VialKeyboard

_PATCH = "Patch: F47A"
_MAX_CHARS = 5
# Display page: changes go to the keyboard at most this often while a slider is dragged
_APPLY_DELAY_MS = 80

_BLOCK_NAMES = {
    OLED_B_NAME: "Keyboard name", OLED_B_OS: "OS name", OLED_B_LAYER: "Layer name",
    OLED_B_DIGIT: "Layer number", OLED_B_MODE: "Trackpad mode", OLED_B_WPM: "Typing speed (WPM)",
    OLED_B_CAPS: "Caps Lock", OLED_B_GESTURE: "Gesture icon",
    OLED_B_PICTURE: "My picture or GIF", OLED_B_DPI: "Pointer speed", OLED_B_SCR: "Scroll speed", OLED_B_NUMLK: "Num Lock",
}
# The tick boxes, in columns, grouped by the computer they show up on
_BLOCK_COLUMNS = [
    [("Windows and macOS", [OLED_B_NAME, OLED_B_OS, OLED_B_LAYER, OLED_B_DIGIT, OLED_B_MODE, OLED_B_WPM,
                            OLED_B_CAPS, OLED_B_PICTURE])],
    [("macOS only", [OLED_B_GESTURE, OLED_B_DPI, OLED_B_SCR]),
     ("Windows only", [OLED_B_NUMLK])],
]


def _percent(contrast):
    return "{}%".format(round(contrast * 100 / 255))


def _rows(n):
    return "1 row" if n == 1 else "{} rows".format(n)


def _make_scrollable(inner_layout):
    w = QWidget()
    w.setLayout(inner_layout)
    w.setObjectName("oledInner")
    scroll = QScrollArea()
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setStyleSheet("QScrollArea { background-color: transparent; }")
    w.setStyleSheet("#oledInner { background-color: transparent; }")
    scroll.setWidgetResizable(True)
    scroll.setWidget(w)
    return scroll


def _centered_scroll(inner_layout):
    """Content constrained to natural width, centred horizontally."""
    content = QWidget()
    content.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Maximum)
    content.setLayout(inner_layout)
    outer = QVBoxLayout()
    outer.addWidget(content)
    outer.setAlignment(content, Qt.AlignHCenter)
    return _make_scrollable(outer)


def _make_char_field(placeholder=""):
    """QLineEdit limited to 5 printable ASCII characters with live counter."""
    row = QWidget()
    row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    hl = QHBoxLayout(row)
    hl.setContentsMargins(0, 0, 0, 0)
    hl.setSpacing(6)

    edit = QLineEdit()
    edit.setMaxLength(_MAX_CHARS)
    edit.setFixedWidth(80)
    edit.setPlaceholderText(placeholder)

    counter = QLabel("0/5")
    counter.setFixedWidth(28)

    def _on_change(text):
        counter.setText("{}/{}".format(len(text), _MAX_CHARS))

    edit.textChanged.connect(_on_change)
    hl.addWidget(edit)
    hl.addWidget(counter)
    hl.addStretch()

    row._edit = edit
    return row


class _Page(QWidget):

    resized = pyqtSignal(int)   # new height
    shown = pyqtSignal()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.shown.emit()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.resized.emit(ev.size().height())


# The page scrolls, and the mouse wheel must not change a setting it happens to pass over
class _ComboBox(QComboBox):

    def wheelEvent(self, ev):
        ev.ignore()   # left to the page


class _SpinBox(QSpinBox):

    def wheelEvent(self, ev):
        ev.ignore()


class _Slider(QSlider):

    def wheelEvent(self, ev):
        ev.ignore()


_SIDE_NAMES = ("left", "right")

# a ready-made picture is not put next to the other items with less room than this
_MIN_SCENE_ROWS = 3


class OledConfigurator(BasicEditor):

    def __init__(self):
        super().__init__()
        self.keyboard = None

        tabs_widget = QTabWidget()

        # ── Labels tab ────────────────────────────────────────────────────────
        inner = QVBoxLayout()
        inner.setContentsMargins(4, 4, 4, 4)
        inner.setSpacing(10)

        note = QLabel(
            "Text shown on the keyboard's OLED (on TPS65 boards it is on the left half).\n"
            "Maximum 5 characters — the OLED display width limit.\n"
            "Layer names are set per-layer in the Keymap tab.\n"
            "Changes take effect immediately after clicking Apply.\n"
            "OLED sleep time is synced with the Lighting (RGB) sleep time — kindly adjust it on the Lighting tab."
        )
        note.setWordWrap(True)
        inner.addWidget(note)

        # Keyboard name (row 1)
        kb_group = QGroupBox("Keyboard Name  (OLED row 1)")
        kb_layout = QHBoxLayout()
        kb_layout.setContentsMargins(8, 8, 8, 8)
        self.row1_field = _make_char_field("SOFLE")
        kb_layout.addWidget(QLabel("Display name:"))
        kb_layout.addWidget(self.row1_field)
        kb_layout.addStretch()
        kb_group.setLayout(kb_layout)
        inner.addWidget(kb_group)

        inner.addStretch()

        # Apply button
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_apply = QPushButton("Apply to Keyboard")
        self.btn_apply.setMinimumWidth(200)
        self.btn_apply.clicked.connect(self._on_apply)
        btn_row.addWidget(self.btn_apply)
        inner.addLayout(btn_row)

        # Only shown for firmware without the Display page
        self.labels_page = QWidget()
        lp_layout = QVBoxLayout(self.labels_page)
        lp_layout.setContentsMargins(0, 0, 0, 0)
        lp_layout.addWidget(_centered_scroll(inner))
        tabs_widget.addTab(self.labels_page, "Labels")

        # ── Display tab (runtime OLED settings, VIALRGB 0x55) ─────────────────
        # Added in rebuild() only when the firmware has them.
        self._loading = False
        self._apply_timer = QTimer()
        self._apply_timer.setSingleShot(True)
        self._apply_timer.timeout.connect(self._send_display_settings)
        self.display_page = self._build_display_page()
        self.tabs_widget = tabs_widget
        tabs_widget.currentChanged.connect(self._on_tab_changed)

        self.addWidget(tabs_widget)

        version_lbl = QLabel(_PATCH)
        version_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.addWidget(version_lbl)

    @property
    def preview(self):
        """ The preview of the screen being edited """
        return self.previews[self._side]

    def _build_display_page(self):
        self._side = 0      # the screen being edited: 0 left (or the only one), 1 right
        self._parked = {}   # side -> the picture chosen for it, while the other side is edited; see _park()
        self.previews = [OledPreview(scale=4), OledPreview(scale=4)]

        controls = QVBoxLayout()
        controls.setContentsMargins(4, 4, 4, 4)
        controls.setSpacing(10)

        note = QLabel("Changes show on the OLED right away and are saved on the keyboard automatically.\n"
                      "Layer names are set on the Keymap tab, the sleep time on the Lighting tab.")
        note.setWordWrap(True)
        controls.addWidget(note)

        # Keyboard name: sent with a button, as every send is written to the keyboard's memory
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Keyboard name:"))
        self.name_field = _make_char_field("SOFLE")
        self.name_field._edit.textChanged.connect(lambda _: self._update_preview_labels())
        self.name_field._edit.returnPressed.connect(self._on_set_name)
        name_row.addWidget(self.name_field)
        self.btn_set_name = QPushButton("Set name")
        self.btn_set_name.clicked.connect(self._on_set_name)
        name_row.addWidget(self.btn_set_name)
        name_row.addStretch()
        controls.addLayout(name_row)

        # Whole screen off
        self.off_check = QCheckBox("Turn the OLED off completely")
        self.off_check.stateChanged.connect(self._on_display_changed)
        controls.addWidget(self.off_check)

        # Spaceship animation
        self.ship_check = QCheckBox("Spaceship on the whole screen (flies faster as you type)")
        self.ship_check.stateChanged.connect(self._on_display_changed)
        controls.addWidget(self.ship_check)

        # Brightness: the panel's contrast, 0-255. Not linear, and 0 is dimmest rather than off.
        self.brightness_row = QWidget()
        hl = QHBoxLayout(self.brightness_row)
        hl.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Brightness:")
        self.brightness_slider = _Slider(Qt.Horizontal)
        self.brightness_slider.setRange(0, 255)
        self.brightness_value = QLabel("")
        self.brightness_value.setFixedWidth(40)
        self.brightness_slider.setToolTip("0% is the dimmest the screen can go, not off.")
        self.brightness_slider.valueChanged.connect(
            lambda v: self.brightness_value.setText(_percent(v)))
        self.brightness_slider.valueChanged.connect(self._on_display_changed)
        hl.addWidget(lbl)
        hl.addWidget(QLabel("Dimmest"))
        hl.addWidget(self.brightness_slider)
        hl.addWidget(QLabel("Brightest"))
        hl.addWidget(self.brightness_value)
        controls.addWidget(self.brightness_row)

        # Blocks shown
        self._layout = OLED_SETTINGS_DEFAULTS['layout']
        self._pic_rows = OLED_SETTINGS_DEFAULTS['pic_rows']
        self._seq = oled_layout.to_sequence(self._layout, self._pic_rows)   # what the order list shows
        self._hidden_from = {}   # block -> its place in the list when it was hidden, to put it back there
        self.blocks_group = QGroupBox("Show on the screen")
        vl = QVBoxLayout()
        vl.setContentsMargins(8, 8, 8, 8)
        cols = QHBoxLayout()
        cols.setSpacing(16)
        self.block_checks = {}
        for groups in _BLOCK_COLUMNS:
            col = QVBoxLayout()
            for title, blocks in groups:
                head = QLabel(title)
                font = head.font()
                font.setBold(True)
                head.setFont(font)
                col.addWidget(head)
                for block in blocks:
                    chk = QCheckBox(self._block_title(block))
                    chk.toggled.connect(lambda on, block=block: self._on_block_toggled(block, on))
                    col.addWidget(chk)
                    self.block_checks[block] = chk
                col.addSpacing(8)
            col.addStretch()
            cols.addLayout(col)
        vl.addLayout(cols)
        self.rows_label = QLabel("")
        self.rows_label.setWordWrap(True)
        vl.addWidget(self.rows_label)
        self.blocks_group.setLayout(vl)
        controls.addWidget(self.blocks_group)

        # Order of the blocks, top to bottom. Buttons, not drag and drop: a Qt drag runs a nested event
        # loop, which the web build cannot do.
        self.order_group = QGroupBox("Order on the screen")
        order = QHBoxLayout()
        order.setContentsMargins(8, 8, 8, 8)
        self.order_list = QListWidget()
        self.order_list.setFixedHeight(190)
        self.order_list.currentRowChanged.connect(lambda _: self._on_order_selected())
        order.addWidget(self.order_list)
        col = QVBoxLayout()
        self.btn_up = QPushButton("Move up")
        self.btn_up.clicked.connect(lambda: self._on_move_block(-1))
        self.btn_down = QPushButton("Move down")
        self.btn_down.clicked.connect(lambda: self._on_move_block(1))
        self.btn_remove = QPushButton("\u2212 Remove")
        self.btn_remove.setToolTip("Takes the selected item off the screen. What is below it moves up.")
        self.btn_remove.clicked.connect(lambda: self._remove_item(self.order_list.currentRow(), keep_selected=True))
        self.btn_empty = QPushButton("+ Empty row")
        self.btn_empty.setToolTip("Adds an empty row above the selected item. Needs a free row: remove something first if there is none.")
        self.btn_empty.clicked.connect(self._on_add_empty)
        for btn in (self.btn_up, self.btn_down, self.btn_remove, self.btn_empty):
            col.addWidget(btn)
        col.addStretch()
        order.addLayout(col)
        self.order_group.setLayout(order)
        controls.addWidget(self.order_group)

        self._build_picture_group()
        controls.addWidget(self.picture_group)

        # Overlay, orientation
        grid_box = QGroupBox("Other settings")
        grid = QGridLayout()
        grid.setContentsMargins(8, 8, 8, 8)

        self.overlay_label = QLabel("Info screen time:")
        self.overlay_spin = _SpinBox()
        self.overlay_spin.setRange(0, OLED_OVERLAY_MAX_S)
        self.overlay_spin.setSuffix(" s")
        self.overlay_spin.setSpecialValueText("Off")
        self.overlay_spin.valueChanged.connect(self._on_display_changed)
        self.overlay_hint = QLabel("How long the info screen stays up on the other half (0 = off)")
        self.overlay_hint.setWordWrap(True)
        grid.addWidget(self.overlay_label, 2, 0)
        grid.addWidget(self.overlay_spin, 2, 1)
        grid.addWidget(self.overlay_hint, 3, 0, 1, 3)

        self.flip_label = QLabel("Screen orientation:")
        self.flip_combo = _ComboBox()
        self.flip_combo.addItem("Normal", 0)
        self.flip_combo.addItem("Upside-down", 1)
        self.flip_combo.currentIndexChanged.connect(self._on_display_changed)
        grid.addWidget(self.flip_label, 4, 0)
        grid.addWidget(self.flip_combo, 4, 1, 1, 2)

        grid.setColumnStretch(1, 1)
        grid_box.setLayout(grid)
        self.other_group = grid_box
        controls.addWidget(grid_box)

        controls.addStretch()

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_display_reset = QPushButton("Reset to defaults")
        self.btn_display_reset.clicked.connect(self._on_display_reset)
        btn_row.addWidget(self.btn_display_reset)
        controls.addLayout(btn_row)

        # Preview
        preview_box = QVBoxLayout()
        preview_box.setSpacing(4)
        cap = QLabel("Preview (sample values)")
        cap.setAlignment(Qt.AlignHCenter)
        preview_box.addWidget(cap)
        # The firmware shows different trackpad rows per host; this only changes the preview
        self.preview_os = _ComboBox()
        self.preview_os.addItem("Windows", True)
        self.preview_os.addItem("macOS", False)
        self.preview_os.setToolTip("Only changes the preview. The keyboard picks this by itself.")
        self.preview_os.currentIndexChanged.connect(
            lambda _: [p.set_ptp(self.preview_os.currentData()) for p in self.previews])
        for p in self.previews:
            p.set_ptp(self.preview_os.currentData())
        preview_box.addWidget(QLabel("Preview as:"))
        preview_box.addWidget(self.preview_os)
        screens = QGridLayout()
        screens.setHorizontalSpacing(16)
        self.side_labels = []
        for side, preview in enumerate(self.previews):
            label = QLabel(_SIDE_NAMES[side].capitalize())
            self.side_labels.append(label)
            screens.addWidget(label, 0, side, Qt.AlignHCenter)
            screens.addWidget(preview, 1, side, Qt.AlignHCenter)
            preview.row_clicked.connect(lambda row, side=side: self._on_preview_clicked(side, row))
            preview.dragged.connect(lambda row, dx, dy, side=side: self._on_preview_dragged(side, row, dx, dy))
        preview_box.addLayout(screens)
        self.highlight_check = QCheckBox("Highlight selected")
        self.highlight_check.setToolTip("Marks the item selected under \"Order on the screen\" on this preview.\n"
                                        "The keyboard's screen never shows it.")
        self.highlight_check.setChecked(True)
        self.highlight_check.toggled.connect(lambda _: self._update_highlight())
        preview_box.addWidget(self.highlight_check)
        preview_box.addStretch()

        controls_w = QWidget()
        controls_w.setLayout(controls)
        controls_w.setFixedWidth(440)

        # Only the controls scroll; the preview beside them stays in view, and shrinks in a low window
        def scroll_area(widget):
            area = QScrollArea()
            area.setWidget(widget)
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setStyleSheet("QScrollArea { background-color: transparent; }")
            widget.setObjectName("oled_w")
            widget.setStyleSheet("#oled_w { background-color: transparent; }")
            return area

        scroll = scroll_area(controls_w)
        scroll.setFixedWidth(440 + scroll.verticalScrollBar().sizeHint().width() + 4)
        preview_w = QWidget()
        preview_w.setLayout(preview_box)
        preview_scroll = scroll_area(preview_w)
        self._preview_scroll = preview_scroll
        self._preview_w = preview_w

        # Which screen, on keyboards with two; stays above the scrolling controls
        self.side_bar = QWidget()
        bar = QVBoxLayout(self.side_bar)
        bar.setContentsMargins(4, 4, 4, 0)
        row = QHBoxLayout()
        self.side_buttons = QButtonGroup(self.side_bar)
        for side, name in enumerate(_SIDE_NAMES):
            btn = QPushButton(name.capitalize() + " screen")
            btn.setCheckable(True)
            self.side_buttons.addButton(btn, side)
            row.addWidget(btn)
        self.side_buttons.button(0).setChecked(True)
        self.side_buttons.buttonClicked.connect(lambda btn: self._select_side(self.side_buttons.id(btn)))
        row.addStretch()
        self.btn_copy_side = QPushButton("Copy to the other screen")
        self.btn_copy_side.setToolTip("Makes the other screen the same as this one, except for its orientation.")
        self.btn_copy_side.clicked.connect(self._on_copy_side)
        row.addWidget(self.btn_copy_side)
        bar.addLayout(row)
        self.side_note = QLabel("")
        self.side_note.setWordWrap(True)
        bar.addWidget(self.side_note)
        self.side_note.hide()
        left = QWidget()
        left.setFixedWidth(scroll.width())
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.side_bar)
        ll.addWidget(scroll)
        self._show_sides(1)

        page = _Page()
        page.resized.connect(self._fit_preview)
        page.shown.connect(self._load_stored)
        pl = QHBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(16)
        pl.addStretch()
        pl.addWidget(left)
        pl.addWidget(preview_scroll)
        pl.addStretch()
        return page

    def _fit_preview(self, height):
        """ The biggest preview that fits with its labels """
        room = height - (130 if self.previews[1].isHidden() else 155)
        for preview in self.previews:
            preview.set_scale(next((s for s in (4, 3) if OledPreview.height_at(s) <= room), 2))
        layout = self._preview_w.layout()
        layout.invalidate()
        self._preview_scroll.setFixedWidth(layout.sizeHint().width() + 24)

    # ── Two screens ───────────────────────────────────────────────────────────

    def _show_sides(self, count):
        """ Controls for one screen or two """
        self.side_bar.setVisible(count > 1)
        self.previews[1].setVisible(count > 1)
        for label in self.side_labels:
            label.setVisible(count > 1)
        self._fit_preview(self.display_page.height() if hasattr(self, 'display_page') else 1000)

    def _side_settings(self):
        return self.keyboard.oled_sides[self._side]

    def _picture_status(self):
        """ The keyboard's picture status for this screen, None if it cannot store any """
        pictures = getattr(self.keyboard, 'oled_pictures', None)
        return pictures[self._side] if pictures else None

    def _flush_display(self):
        """ Send a change that still waits for the timer """
        if self._apply_timer.isActive():
            self._apply_timer.stop()
            self._send_display_settings()

    def _convert_widgets(self):
        return self.fit_combo, self.rotate_combo, self.light_slider, self.dither_check, self.invert_check, \
            self.gallery_combo

    def _park(self):
        """ The picture chosen for this screen and how it is converted """
        return {'source': self._source, 'crop': self._crop_pos, 'before_full': self._before_full,
                'sent': self._sent, 'note': self._picture_note,
                'widgets': [w.currentIndex() if isinstance(w, QComboBox) else
                            w.isChecked() if isinstance(w, QCheckBox) else w.value()
                            for w in self._convert_widgets()]}

    def _unpark(self, state):
        for w, value in zip(self._convert_widgets(), state['widgets']):
            w.blockSignals(True)
            if isinstance(w, QComboBox):
                w.setCurrentIndex(value)
            elif isinstance(w, QCheckBox):
                w.setChecked(value)
            else:
                w.setValue(value)
            w.blockSignals(False)
        self._source, self._before_full, self._sent = state['source'], state['before_full'], state['sent']
        self._set_crop(state['crop'])

    _NOT_CHOSEN = {'source': None, 'crop': 0.5, 'before_full': None, 'sent': None, 'note': "",
                   'widgets': [0, 0, 0, False, False, 0]}

    def _select_side(self, side):
        """ Edit the other screen """
        if not self.keyboard or side == self._side or side >= len(self.keyboard.oled_sides) \
                or self._upload.active():
            self.side_buttons.button(self._side).setChecked(True)
            return
        self._flush_display()
        self._parked[self._side] = self._park()
        self.preview.set_highlight(None)
        self._side = side
        state = self._parked.pop(side, self._NOT_CHOSEN)
        self._unpark(state)
        self._set_side_note("")
        self._populate_display()
        self._picture_note = state['note']
        self._update_picture()

    def _set_side_note(self, text):
        self.side_note.setText(text)
        self.side_note.setVisible(bool(text))

    def _on_copy_side(self):
        if not self.keyboard or len(self.keyboard.oled_sides) < 2 or self._upload.active():
            return
        self._flush_display()
        other = 1 - self._side
        settings = self._display_settings()
        settings['flip'] = self.keyboard.oled_sides[other]['flip']   # how that screen is built in
        self.keyboard.set_oled_settings(settings, other)
        self.previews[other].set_settings(self.keyboard.oled_sides[other])
        picture = self._converted or self._stored_picture(self._side)
        self.previews[other].set_picture(picture)
        self._parked[other] = dict(self._park(), sent=None, note="")
        self._set_side_note("Copied to the {} screen.".format(_SIDE_NAMES[other]))
        if settings['ship'] or OLED_B_PICTURE not in self._seq:
            return
        mine, its = self.keyboard.oled_pictures[self._side], self.keyboard.oled_pictures[other]
        if its is None:
            return
        copying = "Copying the picture to the {} screen...".format(_SIDE_NAMES[other])
        if self._converted is not None:
            self._set_side_note(copying)
            self._start_upload(self._converted.raw(), self._pic_rows, len(self._converted), other)
        elif mine['stored'] and self._stored_key(self._side) != self._stored_key(other):
            if picture is not None:
                self._set_side_note(copying)
                self._start_upload(picture.raw, picture.rows, len(picture), other)
            elif self._download.active():
                self._set_side_note("Copied, but the picture is still being read from the keyboard. Click Copy to "
                                    "the other screen again in a moment.")
            else:
                self._set_side_note("Copied, but not the picture: it can't be read back from the keyboard. Choose "
                                    "it again here, then click Copy to the other screen.")

    def _build_picture_group(self):
        """ The user's own picture or GIF (VIALRGB 0x56) """
        self._source = None       # SourcePicture chosen in this session
        self._crop_pos = 0.5      # which part a cropped picture shows, 0 (top) to 1 (bottom)
        self._before_full = None  # the order list before Full screen
        self._sent = None         # _picture_key() of what was sent last
        self._drag_from = 0.5     # the crop when the mouse went down on the preview
        self._converted = None    # ConvertedPicture of it, what the preview shows and Send sends
        self._picture_note = ""   # outcome of the last send
        self._upload = PictureUpload()
        self._upload.progress.connect(self._on_upload_progress)
        self._upload.finished.connect(self._on_upload_finished)
        self._download = PictureDownload()
        self._download.finished.connect(self._on_download_finished)
        self._stored_pictures = {}   # _stored_key() -> StoredPicture, or None if it could not be read

        self.picture_group = QGroupBox("My picture or GIF")
        grid = QGridLayout()
        grid.setContentsMargins(8, 8, 8, 8)
        self.btn_choose = QPushButton("Choose picture or GIF...")
        self.btn_choose.clicked.connect(self._on_choose_picture)
        grid.addWidget(self.btn_choose, 0, 0, 1, 3)
        sizes = QHBoxLayout()
        self.btn_full = QPushButton("Full screen")
        self.btn_full.setToolTip("Shows only the picture, as tall as the whole screen.")
        self.btn_full.clicked.connect(self._on_full_screen)
        sizes.addWidget(self.btn_full)
        self.btn_with_info = QPushButton("Crop + other items")
        self.btn_with_info.setToolTip("Shows part of the picture at the top and the other items below it.")
        self.btn_with_info.clicked.connect(self._on_with_info)
        sizes.addWidget(self.btn_with_info)
        grid.addLayout(sizes, 3, 0, 1, 3)
        self.picture_label = QLabel("")
        self.picture_label.setWordWrap(True)
        grid.addWidget(self.picture_label, 2, 0, 1, 3)

        grid.addWidget(QLabel("Ready-made:"), 1, 0)
        self.gallery_combo = _ComboBox()
        self.gallery_combo.addItem("Choose...", None)
        for item in GALLERY:
            self.gallery_combo.addItem(item.title, item)
        self.gallery_combo.activated.connect(self._on_gallery)
        grid.addWidget(self.gallery_combo, 1, 1, 1, 2)

        grid.addWidget(QLabel("Height:"), 4, 0)
        self.pic_rows_spin = _SpinBox()
        self.pic_rows_spin.setRange(1, OLED_SCREEN_ROWS)
        self.pic_rows_spin.valueChanged.connect(self._on_pic_rows)
        self.pic_rows_spin.setSuffix(" of {} rows".format(OLED_SCREEN_ROWS))
        grid.addWidget(self.pic_rows_spin, 4, 1, 1, 2)

        grid.addWidget(QLabel("Speed:"), 5, 0)
        self.pic_speed = _Slider(Qt.Horizontal)
        self.pic_speed.setRange(-OLED_ANIM_MAX, -OLED_ANIM_MIN)
        self.pic_speed_value = QLabel("")
        self.pic_speed_value.setMinimumWidth(110)
        self.pic_speed.valueChanged.connect(
            lambda v: self.pic_speed_value.setText("{} ms per frame".format(-v * 10)))
        self.pic_speed.valueChanged.connect(self._on_display_changed)
        grid.addWidget(self.pic_speed, 5, 1)
        grid.addWidget(self.pic_speed_value, 5, 2)

        # How to convert it: only for a picture chosen in this session
        self.convert_box = QWidget()
        conv = QGridLayout(self.convert_box)
        conv.setContentsMargins(0, 0, 0, 0)
        conv.addWidget(QLabel("Size:"), 0, 0)
        self.fit_combo = _ComboBox()
        self.fit_combo.addItem("Whole picture", FIT)
        self.fit_combo.addItem("Crop to fit", FILL)
        self.fit_combo.addItem("Stretch", STRETCH)
        self.fit_combo.currentIndexChanged.connect(self._convert_picture)
        conv.addWidget(self.fit_combo, 0, 1)
        self.rotate_combo = _ComboBox()
        for degrees, text in ((0, "Not turned"), (90, "Turned right"), (180, "Upside-down"), (270, "Turned left")):
            self.rotate_combo.addItem(text, degrees)
        self.rotate_combo.currentIndexChanged.connect(self._convert_picture)
        conv.addWidget(self.rotate_combo, 0, 2)
        self.crop_label = QLabel("Part shown:")
        conv.addWidget(self.crop_label, 1, 0)
        self.crop_slider = _Slider(Qt.Horizontal)
        self.crop_slider.setRange(0, 100)
        self.crop_slider.valueChanged.connect(self._on_crop_slider)
        conv.addWidget(self.crop_slider, 1, 1, 1, 2)
        self.crop_hint = QLabel("Move the slider, or drag the picture on the preview.")
        self.crop_hint.setWordWrap(True)
        conv.addWidget(self.crop_hint, 2, 0, 1, 3)
        conv.addWidget(QLabel("Darker / lighter:"), 3, 0)
        self.light_slider = _Slider(Qt.Horizontal)
        self.light_slider.setRange(-100, 100)
        self.light_slider.valueChanged.connect(self._convert_picture)
        conv.addWidget(self.light_slider, 3, 1, 1, 2)
        self.dither_check = QCheckBox("Dots for shades of grey")
        self.dither_check.setToolTip("The OLED only has black and white. Good for photos; leave it off for drawings.")
        self.dither_check.toggled.connect(self._convert_picture)
        conv.addWidget(self.dither_check, 4, 0, 1, 2)
        self.invert_check = QCheckBox("Swap black and white")
        self.invert_check.toggled.connect(self._convert_picture)
        conv.addWidget(self.invert_check, 4, 2)
        conv.setColumnStretch(1, 1)
        conv.setColumnStretch(2, 1)
        grid.addWidget(self.convert_box, 6, 0, 1, 3)

        send = QHBoxLayout()
        self.btn_send = QPushButton("Send to keyboard")
        self.btn_send.clicked.connect(self._on_send_picture)
        send.addWidget(self.btn_send)
        self.upload_bar = QProgressBar()
        send.addWidget(self.upload_bar)
        send.addStretch()
        self.btn_erase = QPushButton("Delete from keyboard")
        self.btn_erase.clicked.connect(self._on_erase_picture)
        send.addWidget(self.btn_erase)
        grid.addLayout(send, 7, 0, 1, 3)
        grid.setColumnStretch(1, 1)
        self.picture_group.setLayout(grid)

    # ── Picture ───────────────────────────────────────────────────────────────

    def _on_choose_picture(self):
        if sys.platform == "emscripten":
            import vialglue
            vialglue.load_picture()   # the page answers with on_picture_loaded()
            return
        path, _ = QFileDialog.getOpenFileName(None, "Choose picture or GIF", "",
                                              "Pictures (*.gif *.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:
            return
        try:
            with open(path, "rb") as inf:
                self._take_picture(read_picture(os.path.basename(path), inf.read()))
        except (OSError, PictureError) as e:
            self._picture_error(str(e))

    def on_picture_loaded(self, name, width, height, duration_ms, data):
        """ Web: the page read a file. data: base64 of the greyscale frames, one after the other """
        import base64
        try:
            raw = base64.b64decode(data)
            size = width * height
            if size < 1 or len(raw) % size:
                raise PictureError("This file could not be read as a picture.")
            self._take_picture(SourcePicture(name, width, height, [raw[i:i + size] for i in range(0, len(raw), size)],
                                             duration_ms))
        except PictureError as e:
            self._picture_error(str(e))

    def on_picture_error(self, message):
        self._picture_error(message)

    def _picture_error(self, message):
        self._picture_note = message
        self._update_picture()

    def _on_gallery(self, index):
        item = self.gallery_combo.itemData(index)
        if item is None or not self.keyboard:
            return
        # made for this screen: undo adjustments meant for another picture
        for w in (self.fit_combo, self.rotate_combo, self.light_slider, self.dither_check, self.invert_check):
            w.blockSignals(True)
        self.fit_combo.setCurrentIndex(self.fit_combo.findData(FILL))
        self.rotate_combo.setCurrentIndex(0)
        self.light_slider.setValue(0)
        self.dither_check.setChecked(False)
        self.invert_check.setChecked(False)
        for w in (self.fit_combo, self.rotate_combo, self.light_slider, self.dither_check, self.invert_check):
            w.blockSignals(False)
        self._set_crop(item.focus)

        self._source = item.picture()
        shown = OLED_B_PICTURE in self._seq
        others = [i for i in self._seq if i not in (oled_layout.EMPTY, OLED_B_PICTURE)]
        left = OLED_SCREEN_ROWS - self._rows_used(others)
        if not shown and left >= _MIN_SCENE_ROWS:
            self.pic_rows_spin.setValue(min(8, left))
        self._convert_picture()
        self.pic_speed.setValue(-self._converted.frame_10ms())
        if shown:
            return
        if left >= _MIN_SCENE_ROWS:
            self.block_checks[OLED_B_PICTURE].setChecked(True)
        else:
            self._picture_error("There is no room for it next to the other items. Click Full screen or "
                                "Crop + other items.")

    def _set_crop(self, position):
        self._crop_pos = max(0.0, min(1.0, position))
        self.crop_slider.blockSignals(True)
        self.crop_slider.setValue(round(self._crop_pos * 100))
        self.crop_slider.blockSignals(False)

    def _on_crop_slider(self, value):
        self._crop_pos = value / 100
        self._convert_picture()

    def _on_preview_dragged(self, side, row, dx, dy):
        """ Dragging a cropped picture on the preview moves the part that shows """
        if side != self._side or self.ship_check.isChecked() or self._converted is None or self._upload.active() \
                or self.off_check.isChecked() or OLED_B_PICTURE not in self._seq:
            return
        top = self._layout[OLED_B_PICTURE]
        across, down = self._converted.cropped()
        if not top <= row < top + self._pic_rows or not across + down:
            return
        self._set_crop(self._drag_from - (dx / across if across else dy / down))
        self._convert_picture()

    def _take_picture(self, source):
        if not self.keyboard:
            return
        self._source = source
        self.gallery_combo.setCurrentIndex(0)
        self._set_crop(0.5)
        self._picture_note = ""
        self._convert_picture()
        self.pic_speed.setValue(-self._converted.frame_10ms())
        if OLED_B_PICTURE not in self._seq:
            self.block_checks[OLED_B_PICTURE].setChecked(True)   # if it fits; says so if not

    def _max_bytes(self):
        status = self._picture_status()
        return status['max_bytes'] if status else 0xFF00

    def _convert_picture(self, *args):
        self._picture_note = ""
        if self._source is None:
            self._converted = None
        else:
            self._converted = ConvertedPicture(
                self._source, self._pic_rows, self._max_bytes(), self.fit_combo.currentData(),
                self.rotate_combo.currentData(), self.light_slider.value(), self.dither_check.isChecked(),
                self.invert_check.isChecked(), self._crop_pos)
        self._show_picture()
        self._update_picture()

    def _show_picture(self):
        """ Picture in the preview: the chosen one, else the one on the keyboard """
        self.preview.set_picture(self._converted or self._stored_picture(self._side))

    # what the keyboard has stored, read back from it

    def _stored_key(self, side):
        """ Identifies the picture stored for a screen, None without one """
        status = self.keyboard.oled_pictures[side]
        return (status['crc'], status['rows'], status['frames']) if status and status['stored'] else None

    def _stored_picture(self, side):
        return self._stored_pictures.get(self._stored_key(side)) if self.keyboard else None

    def _load_stored(self):
        """ Read the stored pictures not known yet, one after the other, while the page is open """
        if not self.keyboard or not self.keyboard.oled_settings_supported or not self.display_page.isVisible() \
                or self._upload.active() or self._download.active():
            return
        for side in (self._side, 1 - self._side):
            if side < len(self.keyboard.oled_sides):
                key = self._stored_key(side)
                if key and key not in self._stored_pictures:
                    self._download_key = key
                    self._download.start(self.keyboard, side, self.keyboard.oled_pictures[side])
                    break
        self._update_picture()

    def _on_download_finished(self, picture):
        self._keep_stored(self._download_key, picture)
        self._load_stored()   # the next one
        self._update_picture()

    def _keep_stored(self, key, picture):
        while len(self._stored_pictures) >= 6:
            del self._stored_pictures[next(iter(self._stored_pictures))]
        self._stored_pictures[key] = picture
        for side in range(len(self.keyboard.oled_sides)):
            if self._stored_key(side) != key:
                continue
            if side == self._side:
                self._show_picture()
            elif self._parked.get(side, self._NOT_CHOSEN)['source'] is None:
                self.previews[side].set_picture(picture)

    def _picture_key(self):
        """ Equal for the same picture converted the same way """
        c = self._converted
        return c and (c.source, c.rows, c.fit, c.rotate, c.position if any(c.cropped()) else None,
                      self.light_slider.value(), c.dither, self.invert_check.isChecked())

    def _update_picture(self):
        """ Texts and buttons of the picture group """
        status = self._picture_status()
        busy = self._upload.active()
        stored = bool(status and status['stored'])
        lines = []
        if self._picture_note:
            lines.append(self._picture_note)
        if self._converted is not None:
            n, total = len(self._converted), len(self._source.frames)
            text = "{}: {}".format(self._source.name, "1 frame" if n == 1 else "{} frames".format(n))
            if n < total:
                text += " (shortened from {} to fit)".format(total)
            lines.append(text)
        if status is None:
            lines.append("This keyboard cannot store pictures.")
        elif stored:
            lines.append("On the keyboard: {}, {} tall.".format(
                "a picture" if status['frames'] == 1 else "{} frames".format(status['frames']), _rows(status['rows'])))
            if status['rows'] != self._pic_rows and self._converted is None:
                lines.append("To change its height, choose it again and send it.")
            if self._download.active() and self._download.side == self._side and self._converted is None:
                lines.append("Reading it from the keyboard...")
        elif not busy:
            lines.append("No picture on the keyboard yet.")
        if self._converted is not None and status is not None and not busy and self._picture_key() != self._sent:
            lines.append("Click Send to keyboard when it looks right.")
        self.picture_label.setText("\n".join(lines))
        cropped = self._converted is not None and any(self._converted.cropped())
        for w in (self.crop_label, self.crop_slider, self.crop_hint):
            w.setVisible(cropped)
        for w in (self.btn_choose, self.gallery_combo, self.btn_full, self.btn_with_info, self.pic_rows_spin, self.convert_box):
            w.setEnabled(not busy)
        self.convert_box.setVisible(self._source is not None)
        self.btn_send.setEnabled(not busy and status is not None and self._converted is not None)
        self.btn_erase.setEnabled(not busy and stored)
        self.btn_erase.setVisible(not busy)
        self.upload_bar.setVisible(busy)
        for w in (*self.side_buttons.buttons(), self.btn_copy_side):
            w.setEnabled(not busy)

    def _on_pic_rows(self, rows):
        if self._loading or rows == self._pic_rows:
            return
        seq = list(self._seq)
        if OLED_B_PICTURE in seq:
            index = seq.index(OLED_B_PICTURE)
            seq.remove(OLED_B_PICTURE)
            seq = oled_layout.show_block(seq, OLED_B_PICTURE, index, rows)
            if seq is None:
                self._refuse(OLED_B_PICTURE, rows)
                return
        self._pic_rows = rows
        self._set_seq(seq, seq.index(OLED_B_PICTURE) if OLED_B_PICTURE in seq else -1)
        self._convert_picture()
        self._on_display_changed()

    def _on_with_info(self):
        """ The picture on top, as tall as the other items allow """
        others = [i for i in self._seq if i not in (oled_layout.EMPTY, OLED_B_PICTURE)] \
            or [i for i in self._before_full or [] if i not in (oled_layout.EMPTY, OLED_B_PICTURE)]
        if not others or self._rows_used(others) > OLED_SCREEN_ROWS - _MIN_SCENE_ROWS - 1:
            others = [OLED_B_NAME, OLED_B_LAYER, OLED_B_DIGIT]
        self._hidden_from = {}
        self._pic_rows = min(10, OLED_SCREEN_ROWS - 1 - self._rows_used(others))
        self._set_seq([OLED_B_PICTURE, oled_layout.EMPTY] + others, 0)
        if self._source is not None:
            self.fit_combo.setCurrentIndex(self.fit_combo.findData(FILL))
        self._convert_picture()
        self._on_display_changed()

    def _on_full_screen(self):
        if self._seq != [OLED_B_PICTURE]:
            self._before_full = self._seq
        self._hidden_from = {}
        self._pic_rows = OLED_SCREEN_ROWS
        self._set_seq([OLED_B_PICTURE], 0)
        self._convert_picture()
        self._on_display_changed()

    def _on_send_picture(self):
        if not self.keyboard or self._converted is None or self._upload.active():
            return
        if OLED_B_PICTURE not in self._seq:
            self.block_checks[OLED_B_PICTURE].setChecked(True)
            if OLED_B_PICTURE not in self._seq:
                return   # no room; the page says so
        raw = self._converted.raw()
        self._start_upload(raw, self._pic_rows, len(self._converted))

    def _on_erase_picture(self):
        if self.keyboard and not self._upload.active():
            self._start_upload(b"", 1, 0)

    def _start_upload(self, raw, rows, frames, side=None):
        self._picture_note = ""
        self.upload_bar.setRange(0, len(raw))
        self.upload_bar.setValue(0)
        self._sending = self._picture_key()
        self._sending_raw = raw
        self._sending_rows = rows
        self._download.cancel()
        self._upload.start(self.keyboard, raw, rows, frames, self._side if side is None else side)
        self._erasing = not raw
        self._update_picture()

    def _on_upload_progress(self, done, total):
        self.upload_bar.setValue(done)

    def _on_upload_finished(self, error):
        side = self._upload.side
        sent = None if error or self._erasing else self._sending
        if side == self._side:
            self._picture_note = error or ("Deleted." if self._erasing else "Sent.")
            self._sent = sent
        else:
            self._set_side_note("Copied, but not the picture. {}".format(error) if error else
                                "Copied to the {} screen.".format(_SIDE_NAMES[side]))
            if side in self._parked:
                self._parked[side]['sent'] = sent
        if error and self.keyboard:
            try:
                self.keyboard.reload_oled_picture(side)
            except RuntimeError:
                pass
        key = self._stored_key(side) if self.keyboard else None
        if key and not error:
            self._keep_stored(key, StoredPicture(self._sending_raw, self._sending_rows))
        elif self.keyboard and side == self._side:
            self._show_picture()
        self._load_stored()
        self._update_picture()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _block_title(self, block):
        return "{} - {}".format(_BLOCK_NAMES[block], _rows(self._item_rows(block)))

    def _item_rows(self, item):
        return oled_layout.item_rows(item, self._pic_rows)

    def _rows_used(self, seq):
        return oled_layout.rows_used(seq, self._pic_rows)

    def _populate(self):
        row1 = self.keyboard.oled_config.get('row1', 'SOFLE')
        self.row1_field._edit.setText(row1)
        self.name_field._edit.setText(row1)

    def _update_preview_labels(self):
        if not self.keyboard:
            return
        names = self.keyboard.oled_config.get('layer_names', [])
        for preview in self.previews:
            preview.set_labels(self.name_field._edit.text(), names[0] if names else '')

    def _show_display_tab(self, show):
        """ The Display page has everything the Labels page has, so only one of them is there """
        page, title, other = (self.display_page, "Display", self.labels_page) if show else \
            (self.labels_page, "Labels", self.display_page)
        if self.tabs_widget.indexOf(page) < 0:
            self.tabs_widget.insertTab(0, page, title)
        idx = self.tabs_widget.indexOf(other)
        if idx >= 0:
            self.tabs_widget.removeTab(idx)

    def _populate_display(self):
        kb = self.keyboard
        caps = kb.oled_settings_caps
        count = len(kb.oled_sides)
        self._show_sides(count)
        self.side_buttons.button(self._side).setChecked(True)
        for side, label in enumerate(self.side_labels):
            font = label.font()
            font.setBold(side == self._side)
            label.setFont(font)
        for side in range(count):
            self.previews[side].set_settings(kb.oled_sides[side])
        self._loading = True
        try:
            self.ship_check.setVisible(bool(caps & OLED_CAP_SHIP))
            self.off_check.setVisible(bool(caps & OLED_CAP_OFF))
            self.brightness_row.setVisible(bool(caps & OLED_CAP_BRIGHTNESS))
            self.blocks_group.setVisible(bool(caps & OLED_CAP_BLOCKS))
            self.order_group.setVisible(bool(caps & OLED_CAP_BLOCKS))
            self.picture_group.setVisible(bool(caps & OLED_CAP_BLOCKS))
            for w in (self.overlay_label, self.overlay_spin, self.overlay_hint):
                w.setVisible(bool(caps & OLED_CAP_OVERLAY))
            for w in (self.flip_label, self.flip_combo):
                w.setVisible(bool(caps & OLED_CAP_FLIP))
            self.other_group.setVisible(bool(caps & (OLED_CAP_OVERLAY | OLED_CAP_FLIP)))
            self._set_display_widgets(self._side_settings())
        finally:
            self._loading = False
        self._update_enabled()
        self._update_preview_labels()

    def _set_display_widgets(self, s):
        """ Put a settings dict into the controls (the caller blocks _on_display_changed) """
        self.brightness_slider.setValue(s['brightness'])
        self.brightness_value.setText(_percent(s['brightness']))
        self.off_check.setChecked(bool(s['off']))
        self.ship_check.setChecked(bool(s['ship']))
        self.overlay_spin.setValue(s['overlay_s'])
        self.flip_combo.setCurrentIndex(1 if s['flip'] else 0)
        self._hidden_from = {}
        self._pic_rows = s['pic_rows']
        self.pic_speed.setValue(-s['pic_frame_10ms'])
        self.pic_speed_value.setText("{} ms per frame".format(s['pic_frame_10ms'] * 10))
        self._set_layout(s['layout'])
        self._convert_picture()

    def _display_settings(self):
        """ Settings dict from the controls; fields the firmware does not offer keep their value """
        s = dict(self._side_settings())
        caps = self.keyboard.oled_settings_caps
        if caps & OLED_CAP_BRIGHTNESS:
            s['brightness'] = self.brightness_slider.value()
        if caps & OLED_CAP_OFF:
            s['off'] = 1 if self.off_check.isChecked() else 0
        if caps & OLED_CAP_SHIP:
            s['ship'] = 1 if self.ship_check.isChecked() else 0
        if caps & OLED_CAP_BLOCKS:
            s['layout'] = self._layout
            s['pic_rows'] = self._pic_rows
            s['pic_frame_10ms'] = -self.pic_speed.value()
        if caps & OLED_CAP_OVERLAY:
            s['overlay_s'] = self.overlay_spin.value()
        if caps & OLED_CAP_FLIP:
            s['flip'] = self.flip_combo.currentData()
        return s

    def _set_layout(self, layout):
        """ Take over a layout (see _set_seq) """
        self._set_seq(oled_layout.to_sequence(layout, self._pic_rows))

    def _set_seq(self, seq, selected=-1):
        """ Take over what is on the screen, top to bottom: tick boxes, row count and order list.
        Sends nothing. """
        self._seq = list(seq)
        self._layout = oled_layout.from_sequence(seq, self._pic_rows)
        loading, self._loading = self._loading, True
        try:
            for block, chk in self.block_checks.items():
                chk.setChecked(block in self._seq)
            self.block_checks[OLED_B_PICTURE].setText(self._block_title(OLED_B_PICTURE))
            self.pic_rows_spin.setValue(self._pic_rows)
        finally:
            self._loading = loading
        empty = self._seq.count(oled_layout.EMPTY)
        used = self._rows_used(self._seq)
        self._set_rows_text("{} of {} rows used{}, {} free.".format(
            used, OLED_SCREEN_ROWS, " ({} empty)".format(_rows(empty)) if empty else "", OLED_SCREEN_ROWS - used))

        self.order_list.clear()
        for item in self._seq:
            self.order_list.addItem("(empty row)" if item == oled_layout.EMPTY else _BLOCK_NAMES[item])
        # tall enough for a full screen of entries, so the page scrolls rather than a list inside it and
        # nothing jumps when blocks come and go
        self.order_list.setFixedHeight(max(self.order_list.sizeHintForRow(0), 16) * OLED_SCREEN_ROWS
                                       + 2 * self.order_list.frameWidth() + 4)
        self.order_list.setCurrentRow(selected)
        self._on_order_selected()

    def _set_rows_text(self, text, warning=False):
        self.rows_label.setText(text)
        self.rows_label.setStyleSheet("color: #e07000; font-weight: bold;" if warning else "")

    def _on_block_toggled(self, block, on):
        if self._loading:
            return
        if not on:
            self._remove_item(self._seq.index(block))
            return
        seq = oled_layout.show_block(self._seq, block, self._hidden_from.get(block, len(self._seq)), self._pic_rows)
        if seq is None:
            self._refuse(block, self._item_rows(block))
            return
        self._set_seq(seq, seq.index(block))
        self._on_display_changed()

    def _refuse(self, block, rows):
        """ No room for a block: put the controls back and say why """
        others = [i for i in self._seq if i not in (oled_layout.EMPTY, block)]
        left = OLED_SCREEN_ROWS - self._rows_used(others)
        self._set_seq(self._seq, self.order_list.currentRow())
        self._set_rows_text("{} needs {}, but the other items leave {}. Remove something first.".format(
            _BLOCK_NAMES[block], _rows(rows), "only " + _rows(left) if left else "none"), warning=True)

    def _remove_item(self, index, keep_selected=False):
        if not 0 <= index < len(self._seq):
            return
        seq = list(self._seq)
        item = seq.pop(index)
        if item != oled_layout.EMPTY:
            self._hidden_from[item] = index
        self._set_seq(seq, min(index, len(seq) - 1) if keep_selected else -1)
        self._on_display_changed()

    def _on_add_empty(self):
        if self._rows_used(self._seq) >= OLED_SCREEN_ROWS:
            return
        index = max(self.order_list.currentRow(), 0)
        seq = list(self._seq)
        seq.insert(index, oled_layout.EMPTY)
        self._set_seq(seq, index)
        self._on_display_changed()

    def _on_move_block(self, step):
        src = self.order_list.currentRow()
        dst = src + step
        seq = list(self._seq)
        if src < 0 or not 0 <= dst < len(seq):
            return
        seq.insert(dst, seq.pop(src))
        self._set_seq(seq, dst)
        self._on_display_changed()

    def _on_preview_clicked(self, side, row):
        """ A click on a preview selects that screen, and what is there """
        if not self.keyboard:
            return
        self._select_side(side)
        if side != self._side:
            return
        self._drag_from = self._crop_pos
        for index, item in enumerate(self._seq):
            row -= self._item_rows(item)
            if row < 0:
                self.order_list.setCurrentRow(index)
                return
        self.order_list.setCurrentRow(-1)

    def _on_order_selected(self):
        row = self.order_list.currentRow()
        count = len(self._seq)
        free = OLED_SCREEN_ROWS - self._rows_used(self._seq)
        self.btn_up.setEnabled(row > 0)
        self.btn_down.setEnabled(0 <= row < count - 1)
        self.btn_remove.setEnabled(row >= 0)
        self.btn_empty.setEnabled(free > 0 and count > 0)
        self._update_highlight()

    def _update_highlight(self):
        row = self.order_list.currentRow()
        if not self.highlight_check.isChecked() or self.off_check.isChecked() or self.ship_check.isChecked() \
                or not 0 <= row < len(self._seq):
            self.preview.set_highlight(None)
        else:
            self.preview.set_highlight((self._rows_used(self._seq[:row]), self._item_rows(self._seq[row])))

    def _update_enabled(self):
        on = not self.off_check.isChecked()
        for w in (self.brightness_row, self.other_group, self.ship_check):
            w.setEnabled(on)
        for w in (self.blocks_group, self.picture_group, self.order_group):
            w.setEnabled(on and not self.ship_check.isChecked())
        self._update_highlight()

    # ── Button handler ────────────────────────────────────────────────────────

    def _on_apply(self):
        if not self.keyboard:
            return
        self.keyboard.set_oled_row1(self.row1_field._edit.text())
        self._update_preview_labels()

    def _on_set_name(self):
        if not self.keyboard:
            return
        self.keyboard.set_oled_row1(self.name_field._edit.text())
        self._update_preview_labels()

    def _on_display_changed(self, *args):
        if self._loading or not self.keyboard or not self.keyboard.oled_settings_supported:
            return
        self._update_enabled()
        self.preview.set_settings(self._display_settings())
        # coalesce a slider drag into one packet per _APPLY_DELAY_MS (not restarted on every step,
        # so the OLED follows the drag)
        if not self._apply_timer.isActive():
            self._apply_timer.start(_APPLY_DELAY_MS)

    def _send_display_settings(self):
        if not self.keyboard or not self.keyboard.oled_settings_supported:
            return
        self.keyboard.set_oled_settings(self._display_settings(), self._side)

    def _on_display_reset(self):
        if not self.keyboard:
            return
        self._loading = True
        try:
            ship = 1 if self._side == 1 and self.keyboard.oled_settings_caps & OLED_CAP_SHIP else 0
            self._set_display_widgets(dict(OLED_SETTINGS_DEFAULTS, ship=ship))
        finally:
            self._loading = False
        self._on_display_changed()

    def _on_tab_changed(self, idx):
        if self.tabs_widget.widget(idx) is self.display_page:
            self._update_preview_labels()

    # ── BasicEditor interface ─────────────────────────────────────────────────

    def valid(self):
        return (isinstance(self.device, VialKeyboard)
                and self.device.keyboard.oled_supported)

    def rebuild(self, device):
        super().rebuild(device)
        # a pending Display change belongs to the previous keyboard
        self._apply_timer.stop()
        self._upload.cancel()
        self._download.cancel()
        # try again what could not be read: the firmware may be newer now
        self._stored_pictures = {k: p for k, p in self._stored_pictures.items() if p is not None}
        if self._side:
            self._unpark(self._parked.pop(0, self._NOT_CHOSEN))   # the page opens on the left screen
        self._picture_note = ""
        self._sent = self._before_full = None
        self._side = 0
        self._parked = {}
        self._set_side_note("")
        for preview in self.previews:
            preview.set_highlight(None)
        self.previews[1].set_picture(None)
        if not self.valid():
            self.keyboard = None
            self._show_display_tab(False)
            return
        self.keyboard = device.keyboard
        self._populate()
        supported = self.keyboard.oled_settings_supported
        self._show_display_tab(supported)
        if supported:
            self._populate_display()
            for side in range(1, len(self.keyboard.oled_sides)):
                self.previews[side].set_picture(self._stored_picture(side))
            self._load_stored()
