"""Render a TrueType font into Doom 3's pre-rendered font format.

Usage: make_d3font.py <font.ttf> <out_dir>
  e.g. make_d3font.py game/hl2/resource/halflife2.ttf d3/d3hl2/fonts/english/hl2

Writes <out_dir>/fontImage_{12,24,48}.dat and atlas pages fontimage_<page>_<size>.tga, read by
idRenderSystemLocal::RegisterFont (dhewm3 renderer/tr_font.cpp). A GUI selects it with font "fonts/<name>".

Layout per size (20548 bytes): 256 glyphs of { int height, top, bottom, pitch, xSkip, imageWidth, imageHeight;
float s, t, s2, t2; int glyph; char shaderName[32] }, then float glyphScale (48 / size) and char name[64].
Metrics follow id's FreeType code: top = bearing above the baseline + 1, xSkip = advance + 1, bitmaps start at
the glyph's left edge. The shader name keeps id's "fonts/" prefix, which the loader skips.

Sizing: Source fonts are sized by cell height ("tall" = ascent + descent in pixels); this renders each size so
its cell height equals the size, so a GUI shows a Source font of tall T with textscale T / 48.
"""
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageFont

SIZES = (12, 24, 48)
PAGE = {12: 256, 24: 512, 48: 1024}


def build(ttf, out_dir, size, pad=1):
    probe = ImageFont.truetype(ttf, 100)
    asc, desc = probe.getmetrics()
    font = ImageFont.truetype(ttf, max(1, round(size * 100 / (asc + desc))))
    page_size = PAGE[size]
    pages = [np.zeros((page_size, page_size), dtype=np.uint8)]
    x = y = row_h = 0
    glyphs = []
    for c in range(256):
        ch = bytes([c]).decode('latin1')
        g = dict(height=0, top=0, bottom=0, pitch=0, xSkip=0, imageWidth=0, imageHeight=0,
                 s=0.0, t=0.0, s2=0.0, t2=0.0, page=0)
        if c >= 32 and font.getmask(ch).getbbox() is not None or ch == ' ':
            advance = font.getlength(ch)
            g["xSkip"] = int(round(advance)) + pad          # id adds 1; UI text wants the true advance (pad 0)
            bbox = font.getbbox(ch, anchor='ls')          # left, top, right, bottom relative to baseline
            if ch != ' ' and bbox[2] > bbox[0] and bbox[3] > bbox[1]:
                w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
                img = Image.new('L', (w, h), 0)
                from PIL import ImageDraw
                ImageDraw.Draw(img).text((-bbox[0], -bbox[1]), ch, font=font, fill=255, anchor='ls')
                pitch = (w + 3) & ~3
                if x + pitch + 1 >= page_size:
                    x, y, row_h = 0, y + row_h + 1, 0
                if y + h + 1 >= page_size:
                    pages.append(np.zeros((page_size, page_size), dtype=np.uint8))
                    x = y = row_h = 0
                pages[-1][y:y + h, x:x + w] = np.asarray(img)
                g.update(height=h, top=-bbox[1] + 1, bottom=bbox[3], pitch=pitch, imageWidth=pitch, imageHeight=h,
                         s=x / page_size, t=y / page_size, s2=(x + pitch) / page_size, t2=(y + h) / page_size,
                         page=len(pages) - 1)
                x += pitch + 1
                row_h = max(row_h, h)
        glyphs.append(g)

    name = 'fontImage_%d.dat' % size
    data = b''
    for g in glyphs:
        shader = ('fonts/fontimage_%d_%d.tga' % (g['page'], size)).encode('latin1')
        data += struct.pack('<7i4fi', g['height'], g['top'], g['bottom'], g['pitch'], g['xSkip'],
                            g['imageWidth'], g['imageHeight'], g['s'], g['t'], g['s2'], g['t2'], 0)
        data += shader.ljust(32, b'\0')[:32]
    data += struct.pack('<f', 48.0 / size)
    data += ('fonts/%s' % name).encode('latin1').ljust(64, b'\0')[:64]
    assert len(data) == 20548, len(data)
    open(os.path.join(out_dir, name), 'wb').write(data)

    for i, p in enumerate(pages):
        rgba = np.zeros((page_size, page_size, 4), dtype=np.uint8)
        rgba[..., :3] = 255
        rgba[..., 3] = p
        Image.fromarray(rgba, 'RGBA').save(os.path.join(out_dir, 'fontimage_%d_%d.tga' % (i, size)))
    return len(pages)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    os.makedirs(sys.argv[2], exist_ok=True)
    for s in SIZES:
        print(s, 'pages', build(sys.argv[1], sys.argv[2], s))
