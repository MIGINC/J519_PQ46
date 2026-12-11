#!/usr/bin/env python3
"""J519_PQ46: apply tested patches to your own PQ46 BCM (J519, 3AA 937 087) flash file (SGO).

    python j519_patcher.py list
    python j519_patcher.py check 3AA937087R__0475.sgo
    python j519_patcher.py apply 3AA937087R__0475.sgo rain-close-fix [-o out.sgo]
    python j519_patcher.py diff  3AA937087R__0475.sgo 3AA937087R__0475_RCFIX.sgo

The tool accepts only the stock SGOs in bases.json. It checks the bytes that each patch
replaces, writes the new bytes, recalculates the application checksum at 0x601C (without it
the BCM stays in the bootloader), the SGO block checksum and the file checksum, and reads its
own output back to check that nothing else changed. Python 3.8+, no extra packages.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASES = HERE / 'bases.json'
RECIPES = HERE / 'recipes.json'

BASE, SIZE = 0x6010, 499696      # the one SGO block: 0x6010..0x7FFFF
APP_CRC = 0x601C                 # u16 LE, the application ROM checksum (the boot gate)
APP_SEED = 0x6013                # version byte = SW & 0xFF, also the CRC init
BLOCK_XOR = 0xCD0F


class Refused(Exception):
    """A user error or an unsafe request: the message says why, nothing is written."""


# ---------------------------------------------------------------- checksums

_T = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0xA001 if _c & 1 else _c >> 1
    _T.append(_c)


def crc16(data, c=0):
    """CRC-16, poly 0x8005 reflected (0xA001), from seed c."""
    for b in data:
        c = (c >> 8) ^ _T[(c ^ b) & 0xFF]
    return c


def file_sum(s):
    """u32 at 0x15: the sum of every other byte of the file, minus 1."""
    return (sum(s[:0x15]) + sum(s[0x19:]) - 1) & 0xFFFFFFFF


def block_sum(img):
    """The SGO block checksum of a 3AA 937 087 payload."""
    return crc16(img) ^ BLOCK_XOR


def _u16(img, a):
    return struct.unpack_from('<H', img, a - BASE)[0]


def _u32(img, a):
    return struct.unpack_from('<I', img, a - BASE)[0]


def app_crc(img):
    """(computed, stored): CRC-16/0xA001 seeded with the version byte at 0x6013, over the
    ranges listed after 0x601C (count at 0x601E, then start, end inclusive, u32 each)."""
    n = _u16(img, APP_CRC + 2)
    if not 1 <= n <= 8:
        raise Refused('application checksum has %d ranges: not a 3AA 937 087 image' % n)
    c = img[APP_SEED - BASE]
    for k in range(n):
        lo, hi = _u32(img, APP_CRC + 4 + 8 * k), _u32(img, APP_CRC + 8 + 8 * k)
        if not BASE <= lo <= hi < BASE + SIZE:
            raise Refused('application checksum range %X-%X is outside the image' % (lo, hi))
        c = crc16(img[lo - BASE:hi - BASE + 1], c)
    return c, _u16(img, APP_CRC)


# ---------------------------------------------------------------- SGO container

def _nots(b):
    return bytes(x ^ 0xFF for x in b)


def sgo_block(s):
    """(descriptor offset, start address, size, checksum) of the SGO's one data block."""
    if s[:16] != b'SGML Object File':
        raise Refused('not an SGO file (no "SGML Object File" header)')
    try:
        tro = struct.unpack_from('<I', s, 0x2D)[0]
        n = struct.unpack_from('<I', s, tro)[0]
        if n != 1:
            raise Refused('SGO has %d data blocks, a 3AA 937 087 SGO has 1' % n)
        o = struct.unpack_from('<I', s, tro + 4)[0]
        start = int.from_bytes(s[o:o + 3], 'big')
        cks = int.from_bytes(s[o + 19:o + 21], 'big')
        size = struct.unpack_from('<I', s, o + 21)[0]
    except struct.error:
        raise Refused('SGO file is truncated') from None
    if (start, size) != (BASE, SIZE) or o + 25 + size > len(s):
        raise Refused('SGO block %06X +%d is not a 3AA 937 087 application' % (start, size))
    return o, start, size, cks


def sgo_image(s):
    o, _, size, _ = sgo_block(s)
    return bytearray(_nots(s[o + 25:o + 25 + size]))


def sgo_check(s):
    """Raise unless the file, block and application checksums are right."""
    if struct.unpack_from('<I', s, 0x15)[0] != file_sum(s):
        raise Refused('SGO file checksum does not match: the file is damaged or edited')
    _, _, _, cks = sgo_block(s)
    img = sgo_image(s)
    if block_sum(img) != cks:
        raise Refused('SGO block checksum does not match: not a 3AA 937 087 SGO, or damaged')
    have, want = app_crc(img)
    if have != want:
        raise Refused('application checksum at 0x601C is %04X, should be %04X: '
                      'the BCM would stay in the bootloader' % (want, have))
    return img


def sgo_repack(s, img):
    o, _, size, _ = sgo_block(s)
    s = bytearray(s)
    s[o + 25:o + 25 + size] = _nots(img)
    s[o + 19:o + 21] = block_sum(img).to_bytes(2, 'big')
    struct.pack_into('<I', s, 0x15, file_sum(s))
    return bytes(s)


# ---------------------------------------------------------------- bases and recipes

def load_bases():
    return json.loads(BASES.read_text())['bases']


def load_recipes():
    return json.loads(RECIPES.read_text())


def known_base(raw, bases):
    h = hashlib.sha256(raw).hexdigest()
    if h not in bases:
        raise Refused('this SGO is not a supported stock SGO (sha256 %s).\n'
                      'Supported: %s. Use the stock SGO, not a file that was already patched.'
                      % (h, ', '.join(b['file'] for b in bases.values())))
    return bases[h]


def build(raw, rec):
    """The patched SGO bytes for the stock SGO raw and recipe rec."""
    img = sgo_check(raw)
    for hk in rec['hunks']:
        a, old, new = int(hk['addr'], 16) - BASE, bytes.fromhex(hk['old']), bytes.fromhex(hk['new'])
        if img[a:a + len(old)] != old:
            raise Refused('bytes at %s are not the stock bytes: wrong file' % hk['addr'])
        img[a:a + len(new)] = new
    struct.pack_into('<H', img, APP_CRC - BASE, app_crc(img)[0])
    out = sgo_repack(raw, img)

    # Read it back: every checksum right, and only the hunks and 0x601C changed.
    back = sgo_check(out)
    allowed = {APP_CRC - BASE, APP_CRC + 1 - BASE}
    for hk in rec['hunks']:
        a = int(hk['addr'], 16) - BASE
        allowed.update(range(a, a + len(hk['new']) // 2))
    stock = sgo_image(raw)
    bad = [i for i in range(SIZE) if back[i] != stock[i] and i not in allowed]
    if bad:
        raise Refused('read-back: %d unexpected bytes changed (first %06X)' % (len(bad), bad[0] + BASE))
    o = sgo_block(raw)[0]
    mask = lambda s: s[:0x15] + s[0x19:o + 19] + s[o + 21:o + 25] + s[o + 25 + SIZE:]
    if len(out) != len(raw) or mask(out) != mask(raw):
        raise Refused('read-back: the SGO container changed outside the data and checksums')
    return out


def runs(a, b):
    i, out = 0, []
    while i < len(a):
        if a[i] != b[i]:
            j = i
            while j < len(a) and a[j] != b[j]:
                j += 1
            out.append((BASE + i, j - i))
            i = j
        else:
            i += 1
    return out


# ---------------------------------------------------------------- commands

def cmd_list(_):
    for name, r in load_recipes().items():
        print('%-16s %s' % (name, r['title']))
        print('%-16s tested: %s' % ('', r['status']))
    print()
    for b in load_bases().values():
        print('%-24s SW %s  %s' % (b['file'], b['sw'], 'tested' if b.get('tested') else 'same code as R, not flashed'))


def cmd_check(a):
    raw = Path(a.sgo).read_bytes()
    bases, recipes = load_bases(), load_recipes()
    h = hashlib.sha256(raw).hexdigest()
    for name, r in recipes.items():
        for base_h, out_h in r['outputs'].items():
            if h == out_h:
                sgo_check(raw)
                print('%s: %s applied to %s. Checksums OK.' % (a.sgo, name, bases[base_h]['file']))
                return
    b = known_base(raw, bases)
    sgo_check(raw)
    print('%s: stock %s, SW %s. Checksums OK.' % (a.sgo, b['file'], b['sw']))


def cmd_apply(a):
    recipes, bases = load_recipes(), load_bases()
    if a.recipe not in recipes:
        raise Refused('unknown recipe %r (want one of %s)' % (a.recipe, ', '.join(recipes)))
    rec = recipes[a.recipe]
    src = Path(a.sgo)
    raw = src.read_bytes()
    b = known_base(raw, bases)
    out = build(raw, rec)
    h = hashlib.sha256(out).hexdigest()
    dst = Path(a.output) if a.output else src.with_name('%s_%s.sgo' % (src.stem, rec['suffix']))
    for addr, n in runs(sgo_image(raw), sgo_image(out)):
        print('  changed %06X +%d' % (addr, n))
    if rec['outputs'].get(hashlib.sha256(raw).hexdigest()) != h:
        raise Refused('the result does not match the recipe\'s pinned output: nothing written')
    if a.dry_run:
        print('OK, not written (-n).')
        return
    dst.write_bytes(out)
    print('wrote %s (sha256 %s)' % (dst, h))
    if b.get('tested'):
        print('This file is byte-identical to the tested file.')
    else:
        print('Same patch as the tested R file; this %s file itself was not flashed.' % b['file'])


def cmd_diff(a):
    x, y = Path(a.a).read_bytes(), Path(a.b).read_bytes()
    ix, iy = sgo_image(x), sgo_image(y)
    for addr, n in runs(ix, iy):
        print('%06X +%-4d %s -> %s' % (addr, n, ix[addr - BASE:addr - BASE + min(n, 16)].hex(),
                                       iy[addr - BASE:addr - BASE + min(n, 16)].hex() + ('...' if n > 16 else '')))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list', help='list the recipes and the supported stock SGOs')
    c = sub.add_parser('check', help='check an SGO')
    c.add_argument('sgo')
    c = sub.add_parser('apply', help='apply a recipe to a stock SGO')
    c.add_argument('sgo')
    c.add_argument('recipe')
    c.add_argument('-o', '--output')
    c.add_argument('-n', '--dry-run', action='store_true')
    c = sub.add_parser('diff', help='show the bytes that differ between two SGOs')
    c.add_argument('a')
    c.add_argument('b')
    a = p.parse_args(argv)
    try:
        {'list': cmd_list, 'check': cmd_check, 'apply': cmd_apply, 'diff': cmd_diff}[a.cmd](a)
    except Refused as e:
        print('REFUSED: %s' % e, file=sys.stderr)
        return 1
    except OSError as e:
        print('ERROR: %s' % e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
