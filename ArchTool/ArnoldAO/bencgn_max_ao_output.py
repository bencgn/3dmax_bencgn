"""Bounded, dependency-free validation of static PNG bake outputs."""
from pathlib import Path
import struct
import zlib


SIGNATURE = b'\x89PNG\r\n\x1a\n'
BLOCK_SIZE = 65536
MAX_DIMENSION = 8192


def snapshot(path):
    """Return file metadata for freshness checks, or None for a missing file."""
    try:
        info = Path(path).stat()
        return info.st_size, info.st_mtime_ns, info.st_ctime_ns
    except OSError:
        return None


class _InvalidPNG(ValueError):
    pass


class _Scanlines:
    """Check decoded size and filter bytes without retaining image pixels."""
    def __init__(self, width, height, bits_per_pixel, interlaced):
        passes = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8),
                  (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2),
                  (0, 1, 1, 2)) if interlaced else ((0, 0, 1, 1),)
        self.passes = []
        for x, y, dx, dy in passes:
            columns = max(0, (width - x + dx - 1) // dx)
            rows = max(0, (height - y + dy - 1) // dy)
            if columns and rows:
                self.passes.append((rows, 1 + (columns * bits_per_pixel + 7) // 8))
        self.expected = sum(rows * stride for rows, stride in self.passes)
        self.count = 0
        self.pass_index = 0
        self.row = 0
        self.offset = 0

    def feed(self, data):
        if self.count + len(data) > self.expected:
            raise _InvalidPNG('PNG pixel stream exceeds its declared dimensions')
        self.count += len(data)
        pos = 0
        while pos < len(data):
            rows, stride = self.passes[self.pass_index]
            if self.offset == 0 and data[pos] > 4:
                raise _InvalidPNG('Invalid PNG scanline filter')
            take = min(stride - self.offset, len(data) - pos)
            pos += take
            self.offset += take
            if self.offset == stride:
                self.offset = 0
                self.row += 1
                if self.row == rows:
                    self.pass_index += 1
                    self.row = 0


def _read(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise _InvalidPNG('Truncated PNG file')
    return data


def validate_png(path, expected_size):
    """Return (valid, reason); require a complete PNG of the requested size.

    Checks chunk CRC/order, dimensions, complete bounded zlib data, scanline
    sizes/filters and end marker. Supports grayscale, RGB, indexed and alpha
    PNGs, including Adam7. Memory use stays bounded regardless of file size.
    """
    try:
        if type(expected_size) is not int or not 1 <= expected_size <= MAX_DIMENSION:
            raise _InvalidPNG('Invalid expected image size')
        with Path(path).open('rb') as stream:
            if _read(stream, 8) != SIGNATURE:
                raise _InvalidPNG('Not a PNG image')
            header = False
            palette = False
            idat = False
            idat_ended = False
            decoder = zlib.decompressobj()
            scanlines = None
            color_type = None
            bit_depth = None
            while True:
                length, kind = struct.unpack('>I4s', _read(stream, 8))
                if length > 0x7fffffff or not all(65 <= c <= 90 or 97 <= c <= 122 for c in kind):
                    raise _InvalidPNG('Invalid PNG chunk header')
                if kind[2] & 32:
                    raise _InvalidPNG('Invalid PNG reserved chunk bit')
                if not header and kind != b'IHDR':
                    raise _InvalidPNG('PNG header must be first')
                if kind == b'IHDR' and (header or length != 13):
                    raise _InvalidPNG('Invalid or duplicate PNG header')
                if kind == b'PLTE' and (palette or idat or color_type in (0, 4) or
                                        not length or length % 3 or length > 768):
                    raise _InvalidPNG('Invalid PNG palette')
                if kind == b'IDAT':
                    if idat_ended or (color_type == 3 and not palette):
                        raise _InvalidPNG('Invalid PNG image chunk order')
                    idat = True
                elif idat:
                    idat_ended = True
                if kind == b'IEND' and (length or not idat):
                    raise _InvalidPNG('Invalid PNG end marker')
                if kind not in (b'IHDR', b'PLTE', b'IDAT', b'IEND') and not (kind[0] & 32):
                    raise _InvalidPNG('Unsupported critical PNG chunk')
                if kind in (b'acTL', b'fcTL', b'fdAT'):
                    raise _InvalidPNG('Animated PNG is not a bake output')
                crc = zlib.crc32(kind)
                remaining = length
                payload = b''
                while remaining:
                    block = _read(stream, min(BLOCK_SIZE, remaining))
                    remaining -= len(block)
                    crc = zlib.crc32(block, crc)
                    if kind == b'IHDR':
                        payload += block
                    elif kind == b'IDAT':
                        compressed = block
                        while compressed:
                            if decoder.eof:
                                raise _InvalidPNG('Extra compressed data after PNG pixels')
                            decoded = decoder.decompress(
                                compressed, min(BLOCK_SIZE, scanlines.expected - scanlines.count + 1))
                            scanlines.feed(decoded)
                            if decoder.unused_data:
                                raise _InvalidPNG('Extra compressed data after PNG pixels')
                            compressed = decoder.unconsumed_tail
                stored_crc, = struct.unpack('>I', _read(stream, 4))
                if stored_crc != crc & 0xffffffff:
                    raise _InvalidPNG('PNG chunk checksum failed')
                if kind == b'IHDR':
                    width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack('>IIBBBBB', payload)
                    if width != expected_size or height != expected_size:
                        raise _InvalidPNG('PNG dimensions do not match {} x {}'.format(expected_size, expected_size))
                    allowed = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
                    if color_type not in allowed or bit_depth not in allowed[color_type]:
                        raise _InvalidPNG('Invalid PNG color format')
                    if compression or filtering or interlace not in (0, 1):
                        raise _InvalidPNG('Unsupported PNG encoding')
                    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
                    scanlines = _Scanlines(width, height, channels * bit_depth, interlace)
                    header = True
                elif kind == b'PLTE':
                    if color_type == 3 and length // 3 > 2 ** bit_depth:
                        raise _InvalidPNG('PNG palette is larger than its bit depth')
                    palette = True
                elif kind == b'IEND':
                    if not decoder.eof or scanlines.count != scanlines.expected:
                        raise _InvalidPNG('Incomplete PNG pixel stream')
                    if stream.read(1):
                        raise _InvalidPNG('Unexpected data after PNG end marker')
                    return True, ''
    except (OSError, ValueError, TypeError, struct.error, zlib.error) as exc:
        return False, str(exc)
