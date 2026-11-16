"""Unpack a Garry's Mod addon (.gma) into a folder.

Usage: gma_extract.py <addon.gma> <out dir> [--list]

GMA: "GMAD", version (u8), steamid (u64), timestamp (u64), [version > 1: required content, strings up to an empty one],
name, description, author (strings), addon version (i32); then the file table: (u32 number, 0 ends it; path string;
size i64; crc u32); then the files' data in table order.
"""
import os
import struct
import sys


def read_str(f):
    out = bytearray()
    while True:
        c = f.read(1)
        if not c or c == b'\0':
            return out.decode('utf-8', 'replace')
        out += c


def entries(path):
    """(name, description, author, [(path, offset, size)])"""
    with open(path, 'rb') as f:
        assert f.read(4) == b'GMAD', 'not a GMA'
        version = f.read(1)[0]
        f.read(16)
        if version > 1:
            while read_str(f):
                pass
        name, desc, author = read_str(f), read_str(f), read_str(f)
        f.read(4)
        table = []
        while struct.unpack('<I', f.read(4))[0]:
            p = read_str(f)
            size, _crc = struct.unpack('<qI', f.read(12))
            table.append((p, size))
        offset = f.tell()
    files = []
    for p, size in table:
        files.append((p, offset, size))
        offset += size
    return name, desc, author, files


def extract(path, out):
    _, _, _, files = entries(path)
    root = os.path.realpath(out)
    with open(path, 'rb') as f:
        for p, offset, size in files:
            dst = os.path.realpath(os.path.join(root, p))
            assert dst.startswith(root + os.sep), 'path outside the folder: ' + p
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            f.seek(offset)
            with open(dst, 'wb') as o:
                o.write(f.read(size))
    return files


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    name, desc, author, files = entries(sys.argv[1])
    print(name, '|', author, '|', len(files), 'files')
    if '--list' in sys.argv:
        for p, _, size in files:
            print('%10d %s' % (size, p))
    else:
        extract(sys.argv[1], sys.argv[2])
