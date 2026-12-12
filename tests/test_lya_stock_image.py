import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from lya_stock_image import APP_MAGIC, BLOCK_SIZE, SPARSE_MAGIC, StockImages


def super_record(payload):
    header = bytearray(92)
    header[:4] = APP_MAGIC
    struct.pack_into('<I', header, 4, len(header))
    struct.pack_into('<I', header, 24, len(payload))
    header[60:65] = b'super'
    return header + payload + bytes(-len(payload) % 4)


def sparse_overlay(block, *, first):
    header = struct.pack('<4s4H4I', SPARSE_MAGIC, 1, 0, 28, 12, BLOCK_SIZE, 2, 2, 0)
    raw = struct.pack('<2H2I', 0xCAC1, 0, 1, 12 + BLOCK_SIZE) + block
    skip = struct.pack('<2H2I', 0xCAC3, 0, 1, 12)
    return header + (raw + skip if first else skip + raw)


class HuaweiSuperTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('simg2img'), 'simg2img is required')
    def test_repeated_super_records_preserve_both_sparse_overlays(self):
        first = b'a' * BLOCK_SIZE
        second = b'b' * BLOCK_SIZE
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            app = path / 'UPDATE.APP'
            app.write_bytes(super_record(sparse_overlay(first, first=True))
                            + super_record(sparse_overlay(second, first=False)))
            image = StockImages(app, path / 'scratch')
            image.load({'super'})
            self.assertEqual(image.raw('super').read_bytes(), first + second)
