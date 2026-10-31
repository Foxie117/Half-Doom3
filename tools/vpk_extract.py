"""Extract files from a Valve VPK (v1/v2) by path. Usage: vpk_extract.py <x_dir.vpk> <out_dir> <path> [path...]"""
import os, struct, sys

def read_cstr(f):
    b = bytearray()
    while (c := f.read(1)) != b'\0':
        b += c
    return b.decode('latin1')

def index(dir_path):
    entries = {}
    with open(dir_path, 'rb') as f:
        sig, ver, tree_size = struct.unpack('<III', f.read(12))
        assert sig == 0x55AA1234, 'not a vpk'
        if ver == 2:
            f.read(16)
        header = f.tell()
        while ext := read_cstr(f):
            while path := read_cstr(f):
                while name := read_cstr(f):
                    crc, pre, arc, off, ln, term = struct.unpack('<IHHIIH', f.read(18))
                    preload = f.read(pre)
                    full = (f'{path}/' if path != ' ' else '') + f'{name}.{ext}'
                    entries[full.lower()] = (arc, off, ln, preload)
        data_start = header + tree_size
    return entries, data_start

def extract(dir_path, out_dir, paths):
    entries, data_start = index(dir_path)
    base = dir_path[:-len('_dir.vpk')]
    for p in paths:
        arc, off, ln, preload = entries[p.lower()]
        data = preload
        if ln:
            if arc == 0x7FFF:
                with open(dir_path, 'rb') as f:
                    f.seek(data_start + off); data += f.read(ln)
            else:
                with open(f'{base}_{arc:03d}.vpk', 'rb') as f:
                    f.seek(off); data += f.read(ln)
        dst = os.path.join(out_dir, p)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, 'wb').write(data)
        print(dst, len(data))

if __name__ == '__main__':
    extract(sys.argv[1], sys.argv[2], sys.argv[3:])
