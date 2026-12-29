"""Exercise the native packed texture decoder with ordinary image fixtures."""
import os
from pathlib import Path
import shlex
import struct
import subprocess
import tempfile
import unittest
import zlib

HERE = Path(__file__).resolve().parent


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def png(w, h, depth, color, interlace, rows, *, split=False):
    compressed = zlib.compress(rows, level=0 if split else -1)
    blocks = (b'', compressed[:3], compressed[3:]) if split else (compressed,)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, depth, color, 0, 0, interlace))
            + b''.join(chunk(b'IDAT', block) for block in blocks) + chunk(b'IEND', b''))


class TextureDecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.base = Path(directory.name)
        cls.binary = cls.base / 'texture_decode'
        subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c11', '-pthread',
                        *shlex.split(os.environ.get('CFLAGS', '')), '-UNDEBUG',
                        HERE / 'texture_decode.c', '-lm', '-o', cls.binary], check=True)

    def run_case(self, case, image):
        path = self.base / 'texture'
        path.write_bytes(image)
        result = subprocess.run([self.binary, case, path], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_valid_png_respects_small_decode_budget(self):
        self.run_case('budget', png(1, 1, 8, 2, 0, b'\x00\x12\x34\x56'))

    def test_valid_jpeg_respects_small_decode_budget(self):
        self.run_case('budget', (HERE / 'fixtures' / 'author-tile.jpg').read_bytes())

    def test_failed_decodes_spend_job_attempts(self):
        # A one-byte heap cap fails JPEG header inspection itself.
        self.run_case('job-attempts', (HERE / 'fixtures' / 'author-tile.jpg').read_bytes())

    def test_failed_decodes_spend_job_input_bytes(self):
        self.run_case('job-input', png(1, 1, 8, 2, 0, b'\x00\x12\x34\x56'))

    def test_failed_loads_spend_job_pixel_work(self):
        self.run_case('job-pixels', png(1, 1, 8, 2, 0, b'\x00\x12\x34\x56'))

    def test_jpeg_entropy_scan_spends_job_pixel_work(self):
        self.run_case('job-jpeg-scan', (HERE / 'fixtures' / 'author-tile.jpg').read_bytes())

    def test_incomplete_png_chunk_is_rejected(self):
        self.run_case('truncated', png(1, 1, 8, 2, 0, b'\x00\x12\x34\x56'))

    def test_subbyte_png_with_several_idat_chunks_decodes(self):
        self.run_case('subbyte', png(9, 1, 1, 0, 0, b'\x00\xaa\x80', split=True))

    def test_adam7_rgba16_fits_exact_scanline_buffer(self):
        # Adam7 order for a 3x5 image; pixels identify their coordinates.
        passes = (((0,), (0,)), ((), ()), ((0,), (4,)), ((2,), (0, 4)),
                  ((0, 2), (2,)), ((1,), (0, 2, 4)), ((0, 1, 2), (1, 3)))
        rows = b''.join(b'\x00' + b''.join(bytes((20 + x, 0, 40 + y, 0, 60, 0, 255, 255)) for x in xs)
                        for xs, ys in passes for y in ys)
        self.assertEqual(len(rows), 130)
        self.run_case('adam7', png(3, 5, 16, 6, 1, rows))
