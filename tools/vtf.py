"""Read Source VTF textures (versions 7.1-7.5; BGR888, BGRA8888, DXT1, DXT5), the top mip of every frame.

decode(path) -> list of RGBA uint8 arrays, one per frame
to_tga(src, out) -> writes out.tga, or out000.tga, out001.tga... for an animated texture
"""
import struct

import numpy as np
from PIL import Image

BGR888, BGRA8888, DXT1, DXT5 = 3, 12, 13, 15
HIGH_RES_TAG = b'\x30\x00\x00'


def mip_bytes(fmt, w, h):
    if fmt == DXT1:
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 8
    if fmt == DXT5:
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16
    return w * h * {BGR888: 3, BGRA8888: 4}[fmt]


def expand565(c):
    r = (c >> 11) & 31
    g = (c >> 5) & 63
    b = c & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], axis=-1).astype(np.int32)


def color_blocks(data, opaque):
    """data: N x 8 uint8 -> N x 4 x 4 x 4 RGBA"""
    n = len(data)
    c0 = data[:, 0].astype(np.int32) | (data[:, 1].astype(np.int32) << 8)
    c1 = data[:, 2].astype(np.int32) | (data[:, 3].astype(np.int32) << 8)
    a, b = expand565(c0), expand565(c1)
    four = opaque | (c0 > c1)
    pal = np.zeros((n, 4, 4), dtype=np.int32)
    pal[:, 0, :3] = a
    pal[:, 1, :3] = b
    pal[:, :, 3] = 255
    pal[:, 2, :3] = np.where(four[:, None], (2 * a + b) // 3, (a + b) // 2)
    pal[:, 3, :3] = np.where(four[:, None], (a + 2 * b) // 3, 0)
    pal[:, 3, 3] = np.where(four, 255, 0)
    bits = data[:, 4:8].astype(np.uint32)
    idx = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = np.stack([(idx >> (2 * i)) & 3 for i in range(16)], axis=1).reshape(n, 4, 4)
    return pal[np.arange(n)[:, None, None], idx].astype(np.uint8)


def alpha_blocks(data):
    """data: N x 8 uint8 -> N x 4 x 4 alpha"""
    n = len(data)
    a0 = data[:, 0].astype(np.int32)
    a1 = data[:, 1].astype(np.int32)
    pal = np.zeros((n, 8), dtype=np.int32)
    pal[:, 0] = a0
    pal[:, 1] = a1
    eight = a0 > a1
    for i in range(1, 7):
        pal[:, i + 1] = np.where(eight, ((7 - i) * a0 + i * a1) // 7, 0)
    for i in range(1, 5):
        pal[:, i + 1] = np.where(eight, pal[:, i + 1], ((5 - i) * a0 + i * a1) // 5)
    pal[:, 6] = np.where(eight, pal[:, 6], 0)
    pal[:, 7] = np.where(eight, pal[:, 7], 255)
    bits = np.zeros(n, dtype=np.uint64)
    for i in range(6):
        bits |= data[:, 2 + i].astype(np.uint64) << np.uint64(8 * i)
    idx = np.stack([(bits >> np.uint64(3 * i)) & np.uint64(7) for i in range(16)], axis=1).astype(np.int64).reshape(n, 4, 4)
    return pal[np.arange(n)[:, None, None], idx].astype(np.uint8)


def dxt(raw, fmt, w, h):
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    data = np.frombuffer(raw, dtype=np.uint8)
    if fmt == DXT1:
        blocks = color_blocks(data.reshape(-1, 8), False)
    else:
        data = data.reshape(-1, 16)
        blocks = color_blocks(data[:, 8:], True)
        blocks[:, :, :, 3] = alpha_blocks(data[:, :8])
    img = blocks.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return img[:h, :w]


def plain(raw, fmt, w, h):
    data = np.frombuffer(raw, dtype=np.uint8)
    img = np.full((h, w, 4), 255, dtype=np.uint8)
    if fmt == BGR888:
        img[:, :, :3] = data.reshape(h, w, 3)[:, :, ::-1]
    else:
        src = data.reshape(h, w, 4)
        img[:, :, :3] = src[:, :, 2::-1]
        img[:, :, 3] = src[:, :, 3]
    return img


def decode(path):
    d = open(path, 'rb').read()
    if d[:4] != b'VTF\0':
        raise ValueError('not a VTF: %s' % path)
    minor = struct.unpack_from('<I', d, 8)[0]
    header = struct.unpack_from('<I', d, 12)[0]
    w, h = struct.unpack_from('<HH', d, 16)
    frames = struct.unpack_from('<H', d, 24)[0]
    fmt = struct.unpack_from('<I', d, 52)[0]
    mips = d[56]
    low_fmt = struct.unpack_from('<i', d, 57)[0]
    low_w, low_h = d[61], d[62]
    if fmt not in (BGR888, BGRA8888, DXT1, DXT5):
        raise ValueError('VTF format %d not handled: %s' % (fmt, path))
    if minor >= 3:
        count = struct.unpack_from('<I', d, 68)[0]
        offset = None
        for i in range(count):
            tag = d[80 + i * 8:83 + i * 8]
            if tag == HIGH_RES_TAG:
                offset = struct.unpack_from('<I', d, 84 + i * 8)[0]
        if offset is None:
            raise ValueError('no image data: %s' % path)
    else:
        offset = header + (mip_bytes(DXT1, low_w, low_h) if low_fmt == DXT1 else 0)
    # mips are stored smallest first
    for m in range(mips - 1, 0, -1):
        offset += mip_bytes(fmt, max(1, w >> m), max(1, h >> m)) * max(frames, 1)
    size = mip_bytes(fmt, w, h)
    out = []
    for f in range(max(frames, 1)):
        raw = d[offset + f * size:offset + (f + 1) * size]
        out.append(dxt(raw, fmt, w, h) if fmt in (DXT1, DXT5) else plain(raw, fmt, w, h))
    return out


def to_tga(src, out):
    frames = decode(src)
    if len(frames) == 1:
        Image.fromarray(frames[0], 'RGBA').save(out)
        return
    for i, img in enumerate(frames):
        Image.fromarray(img, 'RGBA').save('%s%03d.tga' % (out[:-4], i))
