import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
import zlib


SOURCE = Path(__file__).resolve().parents[1] / 'ArchTool/ArnoldAO/bencgn_max_ao_output.py'
spec = importlib.util.spec_from_file_location('ao_output_under_test', SOURCE)
output = importlib.util.module_from_spec(spec)
spec.loader.exec_module(output)


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)


def png(size=32, color=2, depth=8, raw=None, compressed=None, interlace=0):
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    if raw is None:
        if interlace:
            rows = output._Scanlines(size, size, channels * depth, True).passes
            raw = b''.join((b'\0' * stride) * count for count, stride in rows)
        else:
            raw = (b'\0' + b'\x7f' * ((size * channels * depth + 7) // 8)) * size
    data = output.SIGNATURE + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, depth, color, 0, 0, interlace))
    if color == 3:
        data += chunk(b'PLTE', b'\xff\xff\xff' * (2 ** depth))
    return data + chunk(b'IDAT', zlib.compress(raw) if compressed is None else compressed) + chunk(b'IEND', b'')


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'texture.png'

    def check_image(self, data, valid, size=32):
        self.path.write_bytes(data)
        ok, reason = output.validate_png(self.path, size)
        self.assertEqual(ok, valid, reason)
        if not valid:
            self.assertTrue(reason)

    def test_valid_formats_and_adam7(self):
        for color, depth in ((0, 1), (0, 8), (0, 16), (2, 8), (2, 16), (3, 1), (4, 8), (6, 8)):
            for interlace in (0, 1):
                with self.subTest(color=color, depth=depth, interlace=interlace):
                    self.check_image(png(color=color, depth=depth, interlace=interlace), True)

    def test_empty_truncated_and_missing_file(self):
        self.assertFalse(output.validate_png(self.path, 32)[0])
        for data in (b'', b'not png', png()[:20], png()[:-1], png()[:-12]):
            self.check_image(data, False)

    def test_wrong_dimensions(self):
        self.check_image(png(size=16), False)

    def test_checksum_and_compressed_data_corruption(self):
        corrupt = bytearray(png()); corrupt[50] ^= 1
        self.check_image(corrupt, False)
        self.check_image(png(compressed=b'invalid zlib'), False)
        self.check_image(png(compressed=zlib.compress(b'\0' * 3104)[:-2]), False)

    def test_decoded_size_filter_and_bomb(self):
        self.check_image(png(raw=b'\0' * 3103), False)
        self.check_image(png(raw=b'\0' * 3105), False)
        self.check_image(png(raw=(b'\x05' + b'\0' * 96) * 32), False)
        self.check_image(png(raw=b'\0' * 2_000_000), False)

    def test_trailing_bytes_and_second_zlib_stream(self):
        self.check_image(png() + b'junk', False)
        self.check_image(png(compressed=zlib.compress(b'\0' * 3104) + zlib.compress(b'bad')), False)

    def test_idat_chunks_must_be_consecutive(self):
        raw = zlib.compress(b'\0' * 3104)
        header = png()[:33]
        self.check_image(header + chunk(b'IDAT', raw[:3]) + chunk(b'tEXt', b'key\0value') + chunk(b'IDAT', raw[3:]) + chunk(b'IEND', b''), False)
        self.check_image(header + chunk(b'IDAT', raw[:3]) + chunk(b'IDAT', raw[3:]) + chunk(b'IEND', b''), True)

    def test_snapshot_tracks_change(self):
        self.assertIsNone(output.snapshot(self.path))
        self.path.write_bytes(png())
        before = output.snapshot(self.path)
        self.path.write_bytes(b'')
        self.assertNotEqual(before, output.snapshot(self.path))


if __name__ == '__main__':
    unittest.main()
