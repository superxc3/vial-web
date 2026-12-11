import unittest
import lzma
import struct

from keycodes.keycodes import Keycode
from protocol.keyboard_comm import Keyboard
from util import chunks, MSG_LEN

LAYOUT_2x2 = """
{"name":"test","vendorId":"0x0000","productId":"0x1111","lighting":"none","matrix":{"rows":2,"cols":2},"layouts":{"keymap":[["0,0","0,1"],["1,0","1,1"]]}}
"""

LAYOUT_ENCODER = r"""
{"name":"test","vendorId":"0x0000","productId":"0x1111","lighting":"none","matrix":{"rows":1,"cols":1},"layouts":{"keymap":[["0,0\n\n\n\n\n\n\n\n\ne","0,1\n\n\n\n\n\n\n\n\ne"],["0,0"]]}}
"""


def s(kc):
    return Keycode.serialize(kc)


class SimulatedDevice:

    def __init__(self):
        # sequence of keyboard communications, pairs of (request, response)
        self.expect_data = []
        # current index in communications
        self.expect_idx = 0

    def expect(self, inp, out):
        if isinstance(inp, str):
            inp = bytes.fromhex(inp)
        if isinstance(out, str):
            out = bytes.fromhex(out)
        out += b"\x00" * (MSG_LEN - len(out))
        self.expect_data.append((inp, out))

    def expect_via_protocol(self, via_protocol):
        self.expect("01", struct.pack(">BH", 1, via_protocol))

    def expect_keyboard_id(self, kbid):
        self.expect("FE00", struct.pack("<IQ", 0, kbid))

    def expect_layout(self, layout):
        compressed = lzma.compress(layout.encode("utf-8"))
        self.expect("FE01", struct.pack("<I", len(compressed)))
        for idx, chunk in enumerate(chunks(compressed, 32)):
            self.expect(
                struct.pack("<BBI", 0xFE, 0x02, idx),
                chunk
            )

    def expect_layers(self, layers):
        self.expect("11", struct.pack("BB", 0x11, layers))

    def expect_keymap(self, keymap):
        buffer = b""
        for layer in keymap:
            for row in layer:
                for col in row:
                    buffer += struct.pack(">H", col)
        # client will retrieve our keymap buffer in chunks of 28 bytes
        for x, chunk in enumerate(chunks(buffer, 28)):
            query = struct.pack(">BHB", 0x12, x, len(chunk))
            self.expect(query, query + chunk)

    def expect_encoders(self, encoders):
        for l, layer in enumerate(encoders):
            for e, enc in enumerate(layer):
                self.expect(struct.pack("BBBB", 0xFE, 3, l, e), struct.pack(">HH", enc[0], enc[1]))

    @staticmethod
    def sim_send(dev, data, retries=1):
        if dev.expect_idx >= len(dev.expect_data):
            raise Exception("Trying to communicate more times ({}) than expected ({}); got data={}".format(
                dev.expect_idx + 1,
                len(dev.expect_data),
                data.hex()
            ))
        inp, out = dev.expect_data[dev.expect_idx]
        if data != inp:
            raise Exception("Got unexpected data at index {}: expected={} with result={} got={}".format(
                dev.expect_idx,
                inp.hex(),
                out.hex(),
                data.hex()
            ))
        dev.expect_idx += 1
        return out

    def finish(self):
        if self.expect_idx != len(self.expect_data):
            raise Exception("Didn't communicate all the way, remaining data = {}".format(
                self.expect_data[self.expect_idx:]
            ))


class TestKeyboard(unittest.TestCase):

    @staticmethod
    def prepare_keyboard(layout, keymap, encoders=None):
        dev = SimulatedDevice()
        dev.expect_via_protocol(9)
        dev.expect_keyboard_id(0)
        dev.expect_layout(layout)
        dev.expect_layers(len(keymap))

        # macro count
        dev.expect("0C", "0C00")
        # macro buffer size
        dev.expect("0D", "0D0000")

        dev.expect_keymap(keymap)
        if encoders is not None:
            dev.expect_encoders(encoders)

        kb = Keyboard(dev, dev.sim_send)
        kb.reload()

        return kb, dev

    def test_keyboard_layout(self):
        """ Tests that loading a layout from a keyboard works """

        kb, dev = self.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]], [[5, 6], [7, 8]]])
        self.assertEqual(kb.layers, 2)
        self.assertEqual(kb.layout[(0, 0, 0)], s(1))
        self.assertEqual(kb.layout[(0, 0, 1)], s(2))
        self.assertEqual(kb.layout[(0, 1, 0)], s(3))
        self.assertEqual(kb.layout[(0, 1, 1)], s(4))
        self.assertEqual(kb.layout[(1, 0, 0)], s(5))
        self.assertEqual(kb.layout[(1, 0, 1)], s(6))
        self.assertEqual(kb.layout[(1, 1, 0)], s(7))
        self.assertEqual(kb.layout[(1, 1, 1)], s(8))
        dev.finish()

    def test_set_key(self):
        """ Tests that setting a key works """

        kb, dev = self.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]], [[5, 6], [7, 8]]])
        dev.expect("050101000009", "")
        kb.set_key(1, 1, 0, 9)
        self.assertEqual(kb.layout[(1, 1, 0)], 9)

        dev.finish()

    def test_set_key_twice(self):
        """ Tests that setting a key twice is optimized (doesn't send 2 cmds) """

        kb, dev = self.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]], [[5, 6], [7, 8]]])
        dev.expect("050101000009", "")
        kb.set_key(1, 1, 0, 9)
        kb.set_key(1, 1, 0, 9)
        self.assertEqual(kb.layout[(1, 1, 0)], 9)

        dev.finish()

    def test_layout_save_restore(self):
        """ Tests that layout saving and restore works """

        kb, dev = self.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]], [[5, 6], [7, 8]]])
        dev.expect("05010100000A", "")
        kb.set_key(1, 1, 0, Keycode.serialize(10))
        self.assertEqual(kb.layout[(1, 1, 0)], Keycode.serialize(10))
        data = kb.save_layout()
        dev.finish()

        kb, dev = self.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]], [[5, 6], [7, 8]]])
        dev.expect("05010100000A", "")
        kb.restore_layout(data)
        self.assertEqual(kb.layout[(1, 1, 0)], Keycode.serialize(10))
        dev.finish()

    def test_encoder_simple(self):
        """ Tests that we try to retrieve encoder layout """

        kb, dev = self.prepare_keyboard(LAYOUT_ENCODER, [[[1]], [[2]], [[3]], [[4]]], [[(10, 11)], [(12, 13)], [(14, 15)], [(16, 17)]])
        self.assertEqual(kb.encoder_layout[(0, 0, 0)], Keycode.serialize(10))
        self.assertEqual(kb.encoder_layout[(0, 0, 1)], Keycode.serialize(11))
        self.assertEqual(kb.encoder_layout[(1, 0, 0)], Keycode.serialize(12))
        self.assertEqual(kb.encoder_layout[(1, 0, 1)], Keycode.serialize(13))
        self.assertEqual(kb.encoder_layout[(2, 0, 0)], Keycode.serialize(14))
        self.assertEqual(kb.encoder_layout[(2, 0, 1)], Keycode.serialize(15))
        self.assertEqual(kb.encoder_layout[(3, 0, 0)], Keycode.serialize(16))
        self.assertEqual(kb.encoder_layout[(3, 0, 1)], Keycode.serialize(17))
        dev.finish()

    def test_encoder_change(self):
        """ Test that changing encoder works """

        kb, dev = self.prepare_keyboard(LAYOUT_ENCODER, [[[1]], [[2]], [[3]], [[4]]], [[(10, 11)], [(12, 13)], [(14, 15)], [(16, 17)]])
        self.assertEqual(kb.encoder_layout[(1, 0, 0)], Keycode.serialize(12))
        self.assertEqual(kb.encoder_layout[(1, 0, 1)], Keycode.serialize(13))
        dev.expect("FE040100010020", "")
        kb.set_encoder(1, 0, 1, Keycode.serialize(0x20))
        self.assertEqual(kb.encoder_layout[(1, 0, 1)], Keycode.serialize(0x20))


OLED_GET = "0855"
OLED_LAYOUT = (1, 2, 3, 4, 6, 8, 9, 10, 12, 255, 255, 255)   # the default
OLED_LAYOUT_HEX = bytes(OLED_LAYOUT).hex() + "050a00"   # and the picture's rows and frame time, and the side


def oled_settings_reply(caps=0x73, head=bytes([100, 0, 5]), layout=OLED_LAYOUT):
    return bytes([0x08, 0x55, 0x4F, 0x04, caps, 12]) + head + bytes(layout) + b"\x05\x0a"


class TestXcmkbLighting(unittest.TestCase):
    """ Launch effect and colour shift (VIALRGB 0x57) """

    @staticmethod
    def prepare(reply):
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        dev.expect("0857", reply)
        kb.reload_xcmkb_lighting()
        kb.lighting_vialrgb = True
        kb.rgb_mode = kb.rgb_speed = 0
        return kb, dev

    def test_old_firmware(self):
        for reply in ("0857", "08570000", "08575802010f"):   # echo, no hook, another version
            kb, dev = self.prepare(reply)
            self.assertFalse(kb.xcmkb_lighting_supported)
            self.assertNotIn(b"xcmkb_lighting", kb.save_layout())
            dev.finish()

    def test_set(self):
        kb, dev = self.prepare("08575801010f05")
        self.assertEqual((kb.xcmkb_lighting_supported, kb.launch_effect, kb.xcmkb_hue), (True, 1, 5))
        dev.expect("075701020500", "")
        kb.set_xcmkb_lighting(launch=2)
        dev.expect("07570102ff00", "")
        kb.set_xcmkb_lighting(launch=7, hue=999)     # the firmware has no 7
        dev.expect("07570102ff01", "")
        kb.set_xcmkb_lighting(play=True)
        dev.finish()

    def test_vil(self):
        kb, dev = self.prepare("08575801020f40")
        kb.rgb_mode = 0x1003
        data = kb.save_layout()
        dev.finish()
        # firmware with the effects
        kb, dev = self.prepare("08575801010f00")
        kb.rgb_supported_effects = {0, 0x1003}
        dev.expect("0741031000000000", "")
        dev.expect("075701024000", "")
        dev.expect("09", "")
        kb.restore_layout(data)
        self.assertEqual((kb.rgb_mode, kb.launch_effect, kb.xcmkb_hue), (0x1003, 2, 0x40))
        dev.finish()
        # firmware without: the effect it runs stays
        kb, dev = self.prepare("0857")
        kb.rgb_mode = 6
        dev.expect("0741060000000000", "")
        dev.expect("09", "")
        kb.restore_layout(data)
        self.assertEqual(kb.rgb_mode, 6)
        dev.finish()


class TestOledSettings(unittest.TestCase):
    """ Runtime OLED settings (VIALRGB 0x55) and the sleep timeout (0x53) in .vil files """

    @staticmethod
    def prepare(caps=0x73, vialrgb=False):
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        dev.expect(OLED_GET, oled_settings_reply(caps))
        kb.reload_oled_settings()
        if vialrgb:
            kb.lighting_vialrgb = True
            kb.power_supported = True
            kb.rgb_mode = kb.rgb_speed = 0
            kb.rgb_hsv = (0, 0, 0)
        return kb, dev

    def test_pack_unpack_round_trip(self):
        from protocol.keyboard_comm import pack_oled_settings, unpack_oled_settings
        layout = (255, 15, 14, 12, 11, 10, 9, 255, 255, 5, 255, 8)
        s = {'brightness': 200, 'off': 1, 'flip': 1, 'ship': 0, 'overlay_s': 0, 'layout': layout,
             'pic_rows': 1, 'pic_frame_10ms': 20}
        raw = pack_oled_settings(s)
        self.assertEqual(raw, bytes([200, 3, 0]) + bytes(layout) + bytes([1, 20]))
        self.assertEqual(unpack_oled_settings(raw), s)
        # clamped like the firmware; missing keys take the defaults
        raw = pack_oled_settings({'brightness': 999, 'overlay_s': 99, 'flip': 5})
        self.assertEqual(raw, bytes([255, 2, 30]) + bytes(OLED_LAYOUT) + bytes([5, 10]))

    def test_reload(self):
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        dev.expect(OLED_GET, oled_settings_reply(0x13, bytes([50, 1, 9])))
        kb.reload_oled_settings()
        self.assertTrue(kb.oled_settings_supported)
        self.assertEqual(kb.oled_settings_caps, 0x13)
        self.assertEqual(kb.oled_sides[0], {'brightness': 50, 'off': 1, 'flip': 0, 'ship': 0,
                                            'overlay_s': 9, 'layout': OLED_LAYOUT, 'pic_rows': 5,
                                            'pic_frame_10ms': 10})
        dev.finish()

    def test_reload_old_firmware(self):
        """ Old firmware echoes the request: no magic, so the settings stay hidden """
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        dev.expect(OLED_GET, OLED_GET)
        kb.reload_oled_settings()
        self.assertFalse(kb.oled_settings_supported)
        # wrong version
        dev.expect(OLED_GET, bytes([0x08, 0x55, 0x4F, 0x03, 0x7B, 13]) + b"\x00" * 19)
        kb.reload_oled_settings()
        self.assertFalse(kb.oled_settings_supported)
        dev.finish()

    def test_set(self):
        kb, dev = self.prepare()
        dev.expect("075504" + "80" + "01" + "05" + OLED_LAYOUT_HEX, "")
        kb.set_oled_settings({'brightness': 0x80, 'off': 1})
        self.assertEqual(kb.oled_sides[0]['brightness'], 0x80)
        self.assertEqual(kb.oled_sides[0]['off'], 1)
        dev.finish()

    def test_vil_save_restore(self):
        kb, dev = self.prepare(vialrgb=True)
        kb.oled_sides[0] = {'brightness': 200, 'off': 0, 'flip': 1, 'overlay_s': 0,
                            'layout': (0, 1) + (255,) * 10, 'pic_rows': 5, 'pic_frame_10ms': 10}
        kb.sleep_timeout_min = 12
        data = kb.save_layout()
        dev.finish()
        import json
        saved = json.loads(data.decode("utf-8"))
        self.assertEqual(saved["oled_settings"]["overlay_s"], 0)
        self.assertEqual(saved["power_settings"], {"sleep_timeout_min": 12})

        kb, dev = self.prepare(vialrgb=True)
        dev.expect("075504" + "c80200" + "0001" + "ff" * 10 + "050a00", "")   # 0x55 SET
        dev.expect("07530c", "")                                     # 0x53 SET, 12 minutes
        dev.expect(struct.pack("BBHBBBB", 0x07, 0x41, 0, 0, 0, 0, 0), "")
        dev.expect("09", "")                                         # save_rgb
        kb.restore_layout(data)
        self.assertEqual(kb.oled_sides[0]['flip'], 1)
        self.assertEqual(kb.sleep_timeout_min, 12)
        dev.finish()

    def test_two_screens(self):
        """ The right screen has its own settings, also in a .vil """
        def prepare():
            kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
            dev.expect(OLED_GET, oled_settings_reply(0xF7))
            dev.expect(OLED_GET + "01", oled_settings_reply(0xF7, bytes([7, 4, 5])))
            kb.reload_oled_settings()
            return kb, dev
        kb, dev = prepare()
        self.assertEqual([(s['brightness'], s['ship']) for s in kb.oled_sides], [(100, 0), (7, 1)])
        dev.expect("075504" + "090405" + OLED_LAYOUT_HEX[:-2] + "01", "")
        kb.set_oled_settings({'brightness': 9}, 1)
        self.assertEqual([s['brightness'] for s in kb.oled_sides], [100, 9])
        data = kb.save_layout()
        dev.finish()

        kb, dev = prepare()
        dev.expect("075504" + "640005" + OLED_LAYOUT_HEX, "")
        dev.expect("075504" + "090405" + OLED_LAYOUT_HEX[:-2] + "01", "")
        kb.restore_layout(data)
        self.assertEqual([s['brightness'] for s in kb.oled_sides], [100, 9])
        dev.finish()

    def test_vil_without_new_keys(self):
        """ A .vil from before 0x55/0x53 were saved loads unchanged: nothing extra is sent """
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        data = kb.save_layout()
        self.assertNotIn(b"oled_settings", data)
        self.assertNotIn(b"power_settings", data)
        dev.finish()

        kb, dev = self.prepare()
        before = dict(kb.oled_sides[0])
        kb.restore_layout(data)
        self.assertEqual(kb.oled_sides[0], before)
        dev.finish()

    def test_vil_partial_and_unsupported(self):
        """ Missing keys keep the current value; so do bad values and fields the firmware does not offer """
        kb, dev = self.prepare(caps=0x13)
        import json
        data = json.dumps({"layout": [], "encoder_layout": [], "layout_options": -1,
                           "oled_settings": {"brightness": 50, "flip": 1, "overlay_s": "x", "layout": [0] * 12,
                                             "unknown": 3}}).encode("utf-8")
        dev.expect("075504" + "32" + "00" + "05" + OLED_LAYOUT_HEX, "")
        kb.restore_layout(data)
        self.assertEqual(kb.oled_sides[0], {'brightness': 50, 'off': 0, 'flip': 0, 'ship': 0,
                                            'overlay_s': 5, 'layout': OLED_LAYOUT, 'pic_rows': 5,
                                            'pic_frame_10ms': 10})
        dev.finish()

    def test_demo_device(self):
        """ Demo mode synthesises a 0x55 answer and keeps what the app sets """
        from protocol.demo_device import DemoDevice
        demo = DemoDevice({"responses": {}, "matrix": {"rows": 1, "cols": 1}})
        kb = Keyboard(demo)
        kb.reload_oled_settings()
        self.assertTrue(kb.oled_settings_supported)
        self.assertEqual(kb.oled_settings_caps, 0x73)
        self.assertEqual(kb.oled_sides[0]['brightness'], 100)
        kb.set_oled_settings({'brightness': 7, 'flip': 1})
        kb.oled_sides = [{}]
        kb.reload_oled_settings()
        self.assertEqual(kb.oled_sides[0]['brightness'], 7)
        self.assertEqual(kb.oled_sides[0]['flip'], 1)

    @staticmethod
    def preview_rows(settings, **kwargs):
        """ The rows of the preview that have something on them """
        from editor.oled_preview import render_status, OLED_BUFFER_SIZE
        buf = render_status(settings, "SOFLE", "BASE", **kwargs)
        assert len(buf) == OLED_BUFFER_SIZE
        return {r for r in range(16) if any(buf[r * 32:(r + 1) * 32])}

    def test_preview(self):
        """ Hidden blocks are blank; Windows (PTP) and macOS fill different rows; off is black """
        hidden = [255] * 12
        self.assertEqual(self.preview_rows({'layout': hidden}), set())
        self.assertEqual(self.preview_rows({'layout': OLED_LAYOUT, 'off': 1}), set())
        self.assertEqual(self.preview_rows({'layout': OLED_LAYOUT}, ptp=True), {1, 2, 3, 6, 10, 12, 13, 14, 15})
        self.assertEqual(self.preview_rows({'layout': OLED_LAYOUT}), {1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14, 15})
        for block, row, rows in ((9, 0, {0, 1, 2}), (10, 15, {15})):
            layout = list(hidden)
            layout[block] = row
            self.assertEqual(self.preview_rows({'layout': layout}), rows)
        hidden[11] = 11
        self.assertIn(15, self.preview_rows({'layout': hidden}))

    def test_layout_valid(self):
        from protocol.keyboard_comm import oled_layout_valid, pack_oled_settings
        hidden = (255,) * 12
        for good in (OLED_LAYOUT, hidden, hidden[:11] + (11,), hidden[:10] + (15, 255)):
            self.assertTrue(oled_layout_valid(good, 5))
        for bad in (None, (0,) * 12, hidden[:11] + (12,), (1, 1) + hidden[2:],
                    (-1,) + hidden[1:], (1, 2), ("1",) * 12):
            self.assertFalse(oled_layout_valid(bad, 5))
            self.assertEqual(pack_oled_settings({'layout': bad})[3:15], bytes(OLED_LAYOUT))

    def test_layout_fit(self):
        """ Showing blocks counts rows: empty rows make way, or it does not fit """
        from editor.oled_layout import to_sequence, from_sequence, show_block, rows_used, EMPTY
        from protocol.keyboard_comm import oled_layout_valid
        default = to_sequence(OLED_LAYOUT, 5)
        self.assertEqual(default, [EMPTY, 0, 1, 2, 3, 4, EMPTY, 5, 6, 7, EMPTY, 8])
        self.assertEqual(rows_used(default, 5), 16)
        self.assertEqual(from_sequence(default, 5), OLED_LAYOUT)
        self.assertEqual(to_sequence((255,) * 12, 5), [])
        # a picture: 4 rows do not fit, 3 do; alone it can have the whole screen
        self.assertIsNone(show_block(default, 11, 0, 4))
        self.assertEqual(show_block(default, 11, 0, 3), [11, 0, 1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(show_block([], 11, 0, 16), [11])
        # WPM needs 3
        wpm = show_block(default, 9, len(default), 5)
        self.assertEqual(from_sequence(wpm, 5), (0, 1, 2, 3, 5, 6, 7, 8, 9, 13, 255, 255))
        self.assertIsNone(show_block(wpm, 10, 0, 5))
        # the lowest empty row goes first
        self.assertEqual(show_block(default, 10, 1, 5), [EMPTY, 10, 0, 1, 2, 3, 4, EMPTY, 5, 6, 7, 8])
        # any two blocks fit together
        for block in range(12):
            for other in range(12):
                if other != block:
                    both = from_sequence(show_block(show_block([], block, 0, 5), other, 0, 5), 5)
                    self.assertTrue(oled_layout_valid(both, 5))
                    self.assertNotIn(255, (both[block], both[other]))


class FakePictureKeyboard:
    """ The firmware's side of VIALRGB 0x56 (quantum/oled_picture.c): the same checks, in a few lines """

    def __init__(self, slave=1, sides=1):
        self.state, self.received, self.slave = 0, 0, slave
        self.rows = self.frames = self.crc = self.size = 0
        self.busy = 0
        self.side = 0
        self.flashes = [b""] * sides
        self.storeds = [False] * sides
        self.oled_pictures = [None] * sides

    @property
    def flash(self):
        return self.flashes[self.side]

    def status(self, side):
        return {'state': self.state, 'stored': self.storeds[side], 'received': self.received, 'max_bytes': 0xFF00,
                'rows': self.rows, 'frames': self.frames, 'crc': self.crc, 'slave': self.slave}

    def oled_picture_command(self, msg):
        import zlib
        if self.state in (1, 3):
            return self.reload_oled_picture(self.side)
        if msg[0] == 1:
            self.rows, self.frames = msg[1], int.from_bytes(msg[2:4], "little")
            self.crc = int.from_bytes(msg[4:8], "little")
            self.size = self.rows * 32 * self.frames
            self.side = msg[8]
            self.flashes[self.side], self.storeds[self.side] = b"", False
            self.received, self.state, self.busy = 0, 1, 3
        elif msg[0] == 2 and self.state == 2 and int.from_bytes(msg[1:3], "little") == self.received:
            chunk = msg[4:4 + msg[3]][:256 - self.received % 256]   # never over the end of a page
            self.flashes[self.side] += chunk
            self.received += len(chunk)
            if self.received % 256 == 0 or self.received == self.size:
                self.state, self.busy = 3, 2
                if self.received == self.size:
                    self.storeds[self.side] = zlib.crc32(self.flash) == self.crc
        return self.status(self.side)

    def read_oled_picture(self, side, offset):
        self.reads = getattr(self, 'reads', 0) + 1
        if not self.storeds[side] or offset >= len(self.flashes[side]):
            return None
        return self.flashes[side][offset:offset + 26].ljust(26, b"\0")

    def reload_oled_picture(self, side=0):
        if self.state in (1, 3):
            self.busy -= 1
            if self.busy <= 0:
                if self.state == 1:
                    self.state = 2 if self.size else 0
                else:
                    self.state = 2 if self.received < self.size else 4 if self.storeds[self.side] else 5
        self.oled_pictures[side] = self.status(side)
        return self.oled_pictures[side]


class TestOledPicture(unittest.TestCase):

    def upload(self, kb, raw, rows, frames, side=0):
        from editor.oled_picture import PictureUpload
        up = PictureUpload()
        done = []
        up.finished.connect(done.append)
        up.start(kb, raw, rows, frames, side)
        for _ in range(1000):
            if done:
                break
            up._tick()
        up.cancel()
        return done

    def test_upload(self):
        kb = FakePictureKeyboard()
        raw = bytes(i * 7 % 256 for i in range(32 * 5 * 9))   # 1440 bytes: not a whole number of pages
        self.assertEqual(self.upload(kb, raw, 5, 9), [""])
        self.assertEqual(kb.flash, raw)
        self.assertTrue(kb.oled_pictures[0]['stored'])
        # removing it
        self.assertEqual(self.upload(kb, b"", 1, 0), [""])
        self.assertFalse(kb.oled_pictures[0]['stored'])

    def test_upload_sides(self):
        """ Each screen keeps its own picture, also when both get the same one """
        kb = FakePictureKeyboard(sides=2)
        left, right = b"\x01" * 320, b"\x02" * 512
        for side, raw in ((1, right), (0, left)):
            self.assertEqual(self.upload(kb, raw, 1, len(raw) // 32, side), [""])
        self.assertEqual(kb.flashes, [left, right])
        self.assertEqual(self.upload(kb, left, 1, 10, 1), [""])
        self.assertEqual(kb.flashes, [left, left])
        self.assertEqual(self.upload(kb, b"", 1, 0, 0), [""])
        self.assertEqual(kb.storeds, [False, True])

    def test_download(self):
        from editor.oled_picture import PictureDownload
        import zlib

        def download(status):
            down, done = PictureDownload(), []
            down.finished.connect(done.append)
            down.start(kb, 1, status)
            for _ in range(1000):
                if done:
                    break
                down._tick()
            self.assertFalse(down.active())
            return done[0]
        kb = FakePictureKeyboard(sides=2)
        raw = bytes(i * 7 & 0xFF for i in range(5 * 32 * 9))
        self.assertEqual(self.upload(kb, raw, 5, 9, 1), [""])
        status = kb.reload_oled_picture(1)
        picture = download(status)
        self.assertEqual((picture.raw, picture.rows, len(picture)), (raw, 5, 9))
        self.assertEqual(b"".join(picture), raw)
        self.assertIsNone(download(dict(status, crc=zlib.crc32(b""))))
        kb.storeds[1] = False
        self.assertIsNone(download(status))

    def test_read_picture(self):
        """ The packets; older firmware answers the status instead """
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        dev.expect("085601012c01", bytes([8, 0x56, 0x51, 1, 0x2c, 1]) + bytes(range(26)))
        self.assertEqual(kb.read_oled_picture(1, 300), bytes(range(26)))
        dev.expect("085600010000", bytes([8, 0x56, 0x50, 1]))
        self.assertIsNone(kb.read_oled_picture(0, 0))
        dev.expect("085600010000", "085600")
        self.assertIsNone(kb.read_oled_picture(0, 0))
        dev.finish()

    def test_upload_errors(self):
        kb = FakePictureKeyboard(slave=2)
        self.assertIn("other half", self.upload(kb, b"\x01" * 64, 2, 1)[0])

        class Corrupting(FakePictureKeyboard):
            def oled_picture_command(self, msg):
                return super().oled_picture_command(msg[:4] + b"\x00" * (len(msg) - 4) if msg[0] == 2 else msg)
        self.assertIn("intact", self.upload(Corrupting(), b"\x01" * 64, 2, 1)[0])

        class Old(FakePictureKeyboard):
            def oled_picture_command(self, msg):
                return None
        self.assertIn("firmware", self.upload(Old(), b"\x01" * 64, 2, 1)[0])

    def test_status(self):
        kb, dev = TestKeyboard.prepare_keyboard(LAYOUT_2x2, [[[1, 2], [3, 4]]])
        dev.expect("085600", bytes([0x08, 0x56, 0x50, 1, 4, 1, 0x40, 0x01, 0x00, 0xFF, 5, 9, 0, 1, 2, 3, 4, 1]))
        self.assertEqual(kb.reload_oled_picture(), {
            'state': 4, 'stored': True, 'received': 0x140, 'max_bytes': 0xFF00, 'rows': 5, 'frames': 9,
            'crc': 0x04030201, 'slave': 1})
        dev.expect("0756" + "01", bytes([0x07, 0x56, 0]))   # no magic: not supported
        self.assertIsNone(kb.oled_picture_command(b"\x01"))
        dev.finish()

    def test_convert(self):
        """ A white square in the top left quarter comes out in the OLED's layout """
        from editor.oled_picture import SourcePicture, ConvertedPicture, FIT, FILL, STRETCH
        grey = b"".join((b"\xff" * 16 + b"\x00" * 16) if y < 8 else b"\x00" * 32 for y in range(16))
        src = SourcePicture("x", 32, 16, [grey], 0)
        expected = b"\xff" * 16 + b"\x00" * 48
        for fit in (FIT, FILL, STRETCH):
            pic = ConvertedPicture(src, 2, 0xFF00, fit)
            self.assertEqual(len(pic), 1)
            self.assertEqual(pic.raw(), expected)
        inverted = ConvertedPicture(src, 2, 0xFF00, invert=True).raw()
        self.assertEqual(inverted, bytes(b ^ 0xFF for b in expected))
        turned = ConvertedPicture(src, 2, 0xFF00, STRETCH, rotate=180).raw()
        self.assertEqual(turned, b"\x00" * 48 + b"\xff" * 16)
        # an animation too long for the keyboard is thinned out, and slowed down to match
        long = SourcePicture("x", 32, 16, [grey] * 100, 100 * 50)
        pic = ConvertedPicture(long, 16, 512 * 25)
        self.assertEqual((len(pic), pic.frame_10ms(), len(pic.raw())), (25, 20, 512 * 25))

    def test_gallery(self):
        """ Every ready-made animation fits the keyboard and comes out as drawn """
        from editor.oled_gallery import GALLERY
        from editor.oled_picture import ConvertedPicture, FILL
        for item in GALLERY:
            src = item.picture()
            self.assertEqual((src.width, src.height), (32, 128))
            self.assertGreater(len(set(src.frames)), 10, item.title)
            pic = ConvertedPicture(src, 16, 0xFF00, FILL)
            self.assertEqual((len(pic), pic.cropped()), (len(src.frames), (0, 0)))
            self.assertEqual(sum(bin(b).count("1") for b in pic[3]), src.frames[3].count(255), item.title)
            # cropped: exact rows of the full one
            for position, first in ((0, 0), (1, 11), (3 / 11, 3)):
                part = ConvertedPicture(src, 5, 0xFF00, FILL, position=position)
                self.assertEqual(part.cropped(), (0, 88))
                self.assertEqual(part[3], pic[3][first * 32:(first + 5) * 32])

    def test_crop_across(self):
        """ A wide picture is cropped across, and turned, down """
        from editor.oled_picture import SourcePicture, ConvertedPicture, FILL, FIT
        row = b"\xff" * 32 + b"\x00" * 32
        src = SourcePicture("x", 64, 8, [row * 8], 0)
        self.assertEqual(ConvertedPicture(src, 1, 0xFF00, FILL, position=0).raw(), b"\xff" * 32)
        self.assertEqual(ConvertedPicture(src, 1, 0xFF00, FILL, position=1).raw(), b"\x00" * 32)
        self.assertEqual(ConvertedPicture(src, 1, 0xFF00, FILL).cropped(), (32, 0))
        self.assertEqual(ConvertedPicture(src, 1, 0xFF00, FILL, rotate=90).cropped(), (0, 248))
        self.assertEqual(ConvertedPicture(src, 1, 0xFF00, FIT).cropped(), (0, 0))

    def test_read_gif(self):
        """ An animated GIF, read by Qt """
        from editor.oled_picture import read_picture, PictureError
        import io
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("no Pillow to make a GIF with")
        frames = [Image.new("L", (40, 20), v) for v in (0, 255, 128)]
        out = io.BytesIO()
        frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
        src = read_picture("a.gif", out.getvalue())
        self.assertEqual((src.width, src.height, len(src.frames), src.duration_ms), (40, 20, 3, 240))
        self.assertEqual([f[0] for f in src.frames], [0, 255, 128])
        with self.assertRaises(PictureError):
            read_picture("a.gif", b"not a picture")
