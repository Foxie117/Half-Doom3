"""Read a scene from Source's scenes/scenes.image (VSIF: CRC-indexed, LZMA-packed binary VCDs, shared string pool).

Usage: hl2_vcd.py <scenes.image> <scene path, e.g. scenes/npc/gman/gman_intro.vcd>   prints the scene

Binary VCD ('bvcd', CChoreoScene::SaveToBinaryBuffer, Source 2013 choreoscene.cpp / choreoevent.cpp /
choreoactor.cpp / choreochannel.cpp): scene events, actors -> channels -> events, the scene ramp, ignore-phonemes.
"""
import lzma
import struct
import sys
import zlib

EVENT_TYPES = ['unspecified', 'section', 'expression', 'lookat', 'moveto', 'speak', 'gesture', 'sequence', 'face',
               'firetrigger', 'flexanimation', 'subscene', 'loop', 'interrupt', 'stoppoint', 'permitresponses',
               'generic']


def unlzma(b):
    """Valve's LZMA block: 'LZMA', actual size, packed size, 5 property bytes, the stream"""
    assert b[:4] == b'LZMA'
    size, packed = struct.unpack_from('<II', b, 4)
    alone = b[12:17] + struct.pack('<Q', size) + b[17:17 + packed]
    return lzma.decompress(alone, format=lzma.FORMAT_ALONE)[:size]


class Image:
    def __init__(self, path):
        d = self.d = open(path, 'rb').read()
        ident, ver, n, ns, eo = struct.unpack_from('<4s4i', d, 0)
        assert ident == b'VSIF', ident
        self.strings = []
        for i in range(ns):
            o = struct.unpack_from('<i', d, 20 + 4 * i)[0]
            self.strings.append(d[o:d.index(b'\0', o)].decode('latin1'))
        self.entries = {}
        for i in range(n):
            crc, off, ln, so = struct.unpack_from('<I3i', d, eo + i * 16)
            self.entries[crc] = (off, ln)

    def scene(self, name):
        key = name.replace('/', '\\').lower()
        off, ln = self.entries[zlib.crc32(key.encode()) & 0xffffffff]
        b = self.d[off:off + ln]
        return Scene(unlzma(b) if b[:4] == b'LZMA' else b, self.strings)


class Reader:
    def __init__(self, b, strings):
        self.b, self.o, self.s = b, 0, strings

    def take(self, fmt):
        v = struct.unpack_from('<' + fmt, self.b, self.o)
        self.o += struct.calcsize(fmt)
        return v if len(v) > 1 else v[0]

    def u8(self):
        return self.take('B')

    def i16(self):
        return self.take('h')

    def f32(self):
        return self.take('f')

    def string(self):
        i = self.i16()
        return self.s[i] if 0 <= i < len(self.s) else ''


def curve(r):
    return [(r.f32(), r.u8() / 255.0) for _ in range(r.u8())]


def event(r):
    e = {'type': EVENT_TYPES[r.u8()], 'name': r.string(), 'start': r.f32(), 'end': r.f32(),
         'param1': r.string(), 'param2': r.string(), 'param3': r.string(), 'ramp': curve(r), 'flags': r.u8(),
         'distance': r.f32()}
    e['relative_tags'] = [(r.string(), r.u8() / 255.0) for _ in range(r.u8())]
    e['timing_tags'] = [(r.string(), r.u8() / 255.0) for _ in range(r.u8())]     # no "locked" byte here
    e['abs_tags'] = [[(r.string(), r.i16() / 4096.0) for _ in range(r.u8())] for _ in range(2)]
    if e['type'] == 'gesture':
        e['gesture_duration'] = r.f32()
    if r.u8():
        e['uses_tag'] = (r.string(), r.string())
    tracks = []
    for _ in range(r.u8()):
        t = {'name': r.string()}
        flags = r.u8()
        t['active'], t['combo'] = bool(flags & 1), bool(flags & 2)
        t['min'], t['max'] = r.f32(), r.f32()
        t['samples'] = [(r.f32(), r.u8() / 255.0, r.i16()) for _ in range(r.i16())]
        if t['combo']:
            t['combo_samples'] = [(r.f32(), r.u8() / 255.0, r.i16()) for _ in range(r.i16())]
        tracks.append(t)
    e['flex'] = tracks
    if e['type'] == 'loop':
        e['loopcount'] = r.take('b')
    if e['type'] == 'speak':
        e['cctype'], e['cctoken'], e['ccflags'] = r.u8(), r.string(), r.u8()
    return e


class Scene:
    def __init__(self, b, strings):
        r = Reader(b, strings)
        assert r.take('4s') == b'bvcd'
        self.version, self.crc = r.u8(), r.take('I')
        self.events = [event(r) for _ in range(r.u8())]
        self.actors = []
        for _ in range(r.u8()):
            a = {'name': r.string(), 'channels': []}
            for _ in range(r.u8()):
                c = {'name': r.string(), 'events': [event(r) for _ in range(r.u8())]}
                c['active'] = r.u8()
                a['channels'].append(c)
            a['active'] = r.u8()
            self.actors.append(a)
        self.ramp = curve(r)
        self.ignore_phonemes = r.u8()
        self.rest = len(b) - r.o


def dump(sc):
    print('bvcd v%d, %d bytes left over' % (sc.version, sc.rest))
    for e in sc.events:
        print('scene  %-14s %-24s %7.3f %7.3f  %s' % (e['type'], e['name'], e['start'], e['end'], e['param1']))
    for a in sc.actors:
        print('actor', a['name'])
        for c in a['channels']:
            print('  channel', c['name'])
            for e in c['events']:
                print('    %-14s %-24s %7.3f %7.3f  %s | %s | %s' % (e['type'], e['name'], e['start'], e['end'],
                                                                   e['param1'], e['param2'], e['param3']))
                if e['ramp']:
                    print('      ramp', ' '.join('%.2f:%.2f' % p for p in e['ramp']))
                for t in e['flex']:
                    print('      flex %s (%d samples%s)' % (t['name'], len(t['samples']), ', combo' if t['combo'] else ''))


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    dump(Image(sys.argv[1]).scene(sys.argv[2]))
