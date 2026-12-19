# SPDX-License-Identifier: GPL-2.0-or-later

CMD_VIA_GET_PROTOCOL_VERSION = 0x01
CMD_VIA_GET_KEYBOARD_VALUE = 0x02
CMD_VIA_SET_KEYBOARD_VALUE = 0x03
CMD_VIA_GET_KEYCODE = 0x04
CMD_VIA_SET_KEYCODE = 0x05
CMD_VIA_LIGHTING_SET_VALUE = 0x07
CMD_VIA_LIGHTING_GET_VALUE = 0x08
CMD_VIA_LIGHTING_SAVE = 0x09
CMD_VIA_MACRO_GET_COUNT = 0x0C
CMD_VIA_MACRO_GET_BUFFER_SIZE = 0x0D
CMD_VIA_MACRO_GET_BUFFER = 0x0E
CMD_VIA_MACRO_SET_BUFFER = 0x0F
CMD_VIA_GET_LAYER_COUNT = 0x11
# VIA raw command id_dynamic_keymap_reset (quantum/via.h): restore the firmware default keymap
# (layers + encoders). Macros, combos, tap dance, key overrides and lighting are not touched.
CMD_VIA_DYNAMIC_KEYMAP_RESET = 0x06
CMD_VIA_KEYMAP_GET_BUFFER = 0x12
CMD_VIA_VIAL_PREFIX = 0xFE
VIA_LAYOUT_OPTIONS = 0x02
VIA_SWITCH_MATRIX_STATE = 0x03
QMK_BACKLIGHT_BRIGHTNESS = 0x09
QMK_BACKLIGHT_EFFECT = 0x0A
QMK_RGBLIGHT_BRIGHTNESS = 0x80
QMK_RGBLIGHT_EFFECT = 0x81
QMK_RGBLIGHT_EFFECT_SPEED = 0x82
QMK_RGBLIGHT_COLOR = 0x83
VIALRGB_GET_INFO = 0x40
VIALRGB_GET_MODE = 0x41
VIALRGB_GET_SUPPORTED = 0x42
VIALRGB_SET_MODE = 0x41
VIALRGB_GET_NUMBER_LEDS = 0x43
VIALRGB_GET_LED_INFO = 0x44
VIALRGB_DIRECT_FASTSET = 0x42
VIALRGB_GET_INDICATOR_LEDS = 0x45
VIALRGB_GET_INDICATOR_COLORS = 0x46
VIALRGB_GET_DIRECT_COLORS = 0x47
VIALRGB_SET_INDICATOR_LEDS = 0x45
VIALRGB_SET_INDICATOR_COLORS = 0x46
# Per-LED indicator colours (firmware with per-LED support; older firmware echoes the
# GET request, so args[0] comes back as the role index instead of the magic)
VIALRGB_GET_INDICATOR_LED_COLORS = 0x48
VIALRGB_SET_INDICATOR_LED_COLORS = 0x48
VIALRGB_INDICATOR_LED_COLORS_MAGIC = 0x49
VIALRGB_INDICATOR_LED_COLORS_MAX = 9
# 0x45 with role | this flag = mask for LEDs 64.. (72-LED boards); only sent once 0x48 is confirmed
VIALRGB_INDICATOR_MASK_HI = 0x80
# Encoder activity for the matrix tester: GET -> magic, n, [ccw, cw] wrapping counters per encoder
VIALRGB_GET_ENCODER_EVENTS = 0x54
VIALRGB_ENCODER_EVENTS_MAGIC = 0x45
VIALRGB_GET_TRACKPAD_SETTINGS = 0x50
VIALRGB_SET_TRACKPAD_SETTINGS = 0x50
VIALRGB_GET_TRACKPAD_LAYERS   = 0x51
VIALRGB_SET_TRACKPAD_LAYERS   = 0x51
VIALRGB_GET_OLED_CONFIG       = 0x52
VIALRGB_SET_OLED_CONFIG       = 0x52
VIALRGB_GET_POWER_SETTINGS    = 0x53
VIALRGB_SET_POWER_SETTINGS    = 0x53
# Runtime OLED settings (v5.12 firmware, quantum/vialrgb.h):
# A keyboard with two screens (OLED_CAP_TWO) has settings for side 0, the left, and side 1, the right.
#   GET [0] side -> [0] magic, [1] version, [2] capability bits, [3] number of blocks, [4..20] settings
#   SET -> [0] version, [1..17] settings, [18] side
# Settings (17 bytes): brightness, options, overlay seconds, then the first row of each of the 12 blocks, then
# the rows of the picture and its frame time (10 ms units). Older firmware echoes the GET request (no magic).
VIALRGB_GET_OLED_SETTINGS     = 0x55
VIALRGB_SET_OLED_SETTINGS     = 0x55
VIALRGB_OLED_SETTINGS_MAGIC   = 0x4F
VIALRGB_OLED_SETTINGS_VERSION = 4
VIALRGB_OLED_SETTINGS_SIZE    = 17
# options
OLED_OPT_OFF    = 0x01   # whole screen off
OLED_OPT_FLIP   = 0x02   # upside-down
OLED_OPT_SHIP   = 0x04   # the spaceship animation instead of the blocks
# blocks on the screen, in wire order, and the rows each takes of the screen's 16
OLED_B_NAME, OLED_B_OS, OLED_B_NUMLK, OLED_B_GESTURE, OLED_B_MODE, OLED_B_DPI, OLED_B_SCR, OLED_B_LAYER, \
    OLED_B_DIGIT, OLED_B_WPM, OLED_B_CAPS, OLED_B_PICTURE = range(12)
OLED_BLOCK_ROWS = (1, 1, 1, 2, 1, 1, 1, 1, 4, 3, 1, 0)   # the picture's rows are a setting
OLED_ROW_HIDDEN = 0xFF
OLED_DEFAULT_LAYOUT = (1, 2, 3, 4, 6, 8, 9, 10, 12, 0xFF, 0xFF, 0xFF)   # first row of each block
OLED_SCREEN_ROWS = 16
# capability bits in the GET reply
OLED_CAP_BRIGHTNESS = 0x01
OLED_CAP_BLOCKS     = 0x02
OLED_CAP_SHIP       = 0x04
OLED_CAP_OVERLAY    = 0x10
OLED_CAP_FLIP       = 0x20
OLED_CAP_OFF        = 0x40
OLED_CAP_TWO        = 0x80
OLED_ANIM_MIN, OLED_ANIM_MAX = 3, 50   # frame time in 10 ms units (30-500 ms)
OLED_OVERLAY_MAX_S = 30
OLED_SETTINGS_DEFAULTS = {
    'brightness': 100, 'off': 0, 'flip': 0, 'ship': 0, 'overlay_s': 5, 'layout': OLED_DEFAULT_LAYOUT,
    'pic_rows': 5, 'pic_frame_10ms': 10,
}
# Launch effect and colour shift of the OddlyRight/XCMKB effects (v5.13 firmware, quantum/vialrgb.h):
#   GET -> [0] magic, [1] version, [2] launch effect, [3] bitmask of launch effects, [4] colour shift
#   SET -> [0] version, [1] launch effect, [2] colour shift, [3] bit 0 = play it now
# The firmware saves it itself. Older firmware echoes the GET request (no magic).
VIALRGB_XCMKB_LIGHTING         = 0x57
VIALRGB_XCMKB_LIGHTING_MAGIC   = 0x58
VIALRGB_XCMKB_LIGHTING_VERSION = 1
# Which way round the trackpad is mounted (CornePLUS2 v5.14a firmware, quantum/vialrgb.h):
#   GET -> [0] magic, [1] version, [2] mounting, [3] the firmware's default mounting
#   SET -> [0] version, [1] mounting
# The firmware saves it itself. Older firmware echoes the GET request (no magic).
VIALRGB_TRACKPAD_MOUNT         = 0x58
VIALRGB_TRACKPAD_MOUNT_MAGIC   = 0x4D
VIALRGB_TRACKPAD_MOUNT_VERSION = 1
TRACKPAD_SOUTH, TRACKPAD_NORTH = range(2)
# VialRGB effect ids from here up are the OddlyRight/XCMKB effects
VIALRGB_XCMKB_EFFECTS = 0x1000
VIALRGB_XCMKB_TOUCH   = 0x1008
VIALRGB_XCMKB_LAUNCH_DEFAULT = 1    # Aurora Tide
# Picture upload for the OLED (v5.12 firmware, quantum/vialrgb.h): GET and SET both answer the status
VIALRGB_OLED_PICTURE          = 0x56
VIALRGB_OLED_PICTURE_MAGIC    = 0x50
VIALRGB_OLED_PICTURE_VERSION  = 1
OLED_PICTURE_OP_BEGIN, OLED_PICTURE_OP_DATA = 1, 2
OLED_PICTURE_DATA_MAX = 26   # bytes in one OP_DATA
OLED_PICTURE_READ, OLED_PICTURE_READ_MAGIC, OLED_PICTURE_READ_BYTES = 1, 0x51, 26
OLED_PICTURE_IDLE, OLED_PICTURE_ERASING, OLED_PICTURE_RECEIVING, OLED_PICTURE_SAVING, OLED_PICTURE_DONE, \
    OLED_PICTURE_FAILED = range(6)
OLED_PICTURE_SLAVE_FAILED = 2
CMD_VIAL_GET_KEYBOARD_ID = 0x00
CMD_VIAL_GET_SIZE = 0x01
CMD_VIAL_GET_DEFINITION = 0x02
CMD_VIAL_GET_ENCODER = 0x03
CMD_VIAL_SET_ENCODER = 0x04
CMD_VIAL_GET_UNLOCK_STATUS = 0x05
CMD_VIAL_UNLOCK_START = 0x06
CMD_VIAL_UNLOCK_POLL = 0x07
CMD_VIAL_LOCK = 0x08
CMD_VIAL_QMK_SETTINGS_QUERY = 0x09
CMD_VIAL_QMK_SETTINGS_GET = 0x0A
CMD_VIAL_QMK_SETTINGS_SET = 0x0B
CMD_VIAL_QMK_SETTINGS_RESET = 0x0C
CMD_VIAL_DYNAMIC_ENTRY_OP = 0x0D
DYNAMIC_VIAL_GET_NUMBER_OF_ENTRIES = 0x00
DYNAMIC_VIAL_TAP_DANCE_GET = 0x01
DYNAMIC_VIAL_TAP_DANCE_SET = 0x02
DYNAMIC_VIAL_COMBO_GET = 0x03
DYNAMIC_VIAL_COMBO_SET = 0x04
DYNAMIC_VIAL_KEY_OVERRIDE_GET = 0x05
DYNAMIC_VIAL_KEY_OVERRIDE_SET = 0x06
DYNAMIC_VIAL_ALT_REPEAT_KEY_GET = 0x07
DYNAMIC_VIAL_ALT_REPEAT_KEY_SET = 0x08

# how much of a macro/keymap buffer we can read/write per packet
BUFFER_FETCH_CHUNK = 28

# When did we get support for advanced macros (including delays in macros)
VIAL_PROTOCOL_ADVANCED_MACROS = 2
# Support for safe matrix tester (with unlock)
VIAL_PROTOCOL_MATRIX_TESTER = 3
# When did we get support for dynamic entries (tap dance, combos)
VIAL_PROTOCOL_DYNAMIC = 4
# When did we get support for qmk settings
VIAL_PROTOCOL_QMK_SETTINGS = 4
# When did we get support for 2-byte macros
VIAL_PROTOCOL_EXT_MACROS = 5
VIAL_PROTOCOL_KEY_OVERRIDE = 5
