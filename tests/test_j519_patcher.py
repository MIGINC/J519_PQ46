"""Tests on a synthetic SGO (no VW data needed): python -m unittest discover tests

Set J519_SGO to a stock 3AA937087x__0475.sgo to also check the real file: the output must
match the recipe's pinned sha256 (for R, the file that runs in the car)."""
import contextlib
import hashlib
import io
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import j519_patcher as jp  # noqa: E402

B = jp.BASE
RECIPE = jp.load_recipes()['rain-close-fix']


def make_image():
    img = bytearray(b'\xff' * jp.SIZE)
    img[0x6013 - B] = 0x75                                    # version byte (SW 0475)
    struct.pack_into('<HHII', img, 0x601C - B, 0, 1, 0x6288, 0x7FFFF)
    for k in range(0x6288, 0x6400):
        img[k - B] = k & 0xFF
    for hk in RECIPE['hunks']:
        a = int(hk['addr'], 16) - B
        old = bytes.fromhex(hk['old'])
        img[a:a + len(old)] = old
    struct.pack_into('<H', img, 0x601C - B, jp.app_crc(img)[0])
    return img


def make_sgo(img):
    o, tro = 0x100, 0x60
    s = bytearray(o + 25 + jp.SIZE + 16)
    s[:16] = b'SGML Object File'
    struct.pack_into('<I', s, 0x2D, tro)
    struct.pack_into('<II', s, tro, 1, o)
    s[o:o + 3] = B.to_bytes(3, 'big')
    struct.pack_into('<I', s, o + 21, jp.SIZE)
    s[-16:] = b'trailer-12345678'
    return jp.sgo_repack(bytes(s), img)


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = jp.main(list(args))
    return rc, out.getvalue() + err.getvalue()


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.img = make_image()
        self.raw = make_sgo(self.img)

    def test_stock_checks(self):
        jp.sgo_check(self.raw)

    def test_build_changes_only_hunks_and_crc(self):
        out = jp.build(self.raw, RECIPE)
        jp.sgo_check(out)
        new = jp.sgo_image(out)
        for hk in RECIPE['hunks']:
            a = int(hk['addr'], 16) - B
            self.assertEqual(new[a:a + len(hk['new']) // 2], bytes.fromhex(hk['new']))
        changed = {r[0] for r in jp.runs(self.img, new)}
        self.assertIn(0x601C, changed)
        self.assertEqual(out[-16:], self.raw[-16:])

    def test_crc_rewritten(self):
        new = jp.sgo_image(jp.build(self.raw, RECIPE))
        have, stored = jp.app_crc(new)
        self.assertEqual(have, stored)
        self.assertNotEqual(stored, jp.app_crc(self.img)[1])

    def test_wrong_old_bytes_refused(self):
        img = bytearray(self.img)
        a = int(RECIPE['hunks'][0]['addr'], 16) - B
        img[a] ^= 1
        struct.pack_into('<H', img, 0x601C - B, jp.app_crc(img)[0])
        with self.assertRaisesRegex(jp.Refused, 'not the stock bytes'):
            jp.build(make_sgo(img), RECIPE)

    def test_damaged_file_refused(self):
        bad = bytearray(self.raw)
        bad[0x200] ^= 1
        with self.assertRaisesRegex(jp.Refused, 'file checksum'):
            jp.sgo_check(bytes(bad))

    def test_damaged_block_refused(self):
        bad = bytearray(self.raw)
        bad[0x100 + 25 + 0x5000] ^= 1
        struct.pack_into('<I', bad, 0x15, jp.file_sum(bad))
        with self.assertRaisesRegex(jp.Refused, 'block checksum'):
            jp.sgo_check(bytes(bad))

    def test_stale_app_crc_refused(self):
        img = bytearray(self.img)
        img[0x7000 - B] ^= 1
        with self.assertRaisesRegex(jp.Refused, 'bootloader'):
            jp.sgo_check(make_sgo(img))

    def test_unknown_base_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x.sgo'
            p.write_bytes(self.raw)
            rc, msg = run('apply', str(p), 'rain-close-fix')
        self.assertEqual(rc, 1)
        self.assertIn('not a supported stock SGO', msg)

    def test_not_sgo(self):
        with self.assertRaisesRegex(jp.Refused, 'not an SGO'):
            jp.sgo_block(b'hello' * 100)


class Data(unittest.TestCase):
    def test_recipe_outputs_cover_every_base(self):
        self.assertEqual(set(RECIPE['outputs']), set(jp.load_bases()))

    def test_hunks_avoid_crc_and_ident(self):
        for hk in RECIPE['hunks']:
            a = int(hk['addr'], 16)
            self.assertGreaterEqual(a, 0x6288)                   # outside header and ident
            self.assertEqual(len(hk['old']), len(hk['new']))

    def test_one_tested_base(self):
        self.assertEqual([b['file'] for b in jp.load_bases().values() if b['tested']],
                         ['3AA937087R__0475.sgo'])


@unittest.skipUnless(os.environ.get('J519_SGO'), 'set J519_SGO to a stock 0475 SGO')
class RealFile(unittest.TestCase):
    def test_real(self):
        raw = Path(os.environ['J519_SGO']).read_bytes()
        h = hashlib.sha256(raw).hexdigest()
        jp.known_base(raw, jp.load_bases())
        out = jp.build(raw, RECIPE)
        self.assertEqual(hashlib.sha256(out).hexdigest(), RECIPE['outputs'][h])


if __name__ == '__main__':
    unittest.main()
