"""Convert Doom 3 material textures to Source VTF + VMT.

Usage: d3_textures.py <d3_base_dir> <game_materials_dir> <dest_subdir> <d3_texture_stem> [...]
  e.g. d3_textures.py work/d3 game/hl2/materials models/weapons/d3/shotgun models/weapons/shotgun/shotgun2

For each stem it reads <stem>.tga (diffuse; falls back to <stem>_df.tga), <stem>_s/_sp.tga (specular)
and <stem>_local.tga (normal map), and writes:
  <name>.vtf    diffuse RGB, specular as alpha (phong mask)
  <name>_n.vtf  normal map, green flipped from Doom 3 to Source convention
  <name>.vmt    VertexLitGeneric with phong
"""
import os
import struct
import sys

import numpy as np
from PIL import Image

VTF_BGRA8888 = 12
VTF_BGR888 = 3
TEXTUREFLAGS_EIGHTBITALPHA = 0x2000
TEXTUREFLAGS_NORMAL = 0x80


def write_vtf(path, img, flags=0):
    """VTF 7.2, uncompressed, full mip chain, no low-res thumbnail."""
    rgba = img.mode == 'RGBA'
    fmt = VTF_BGRA8888 if rgba else VTF_BGR888
    if rgba:
        flags |= TEXTUREFLAGS_EIGHTBITALPHA
    w, h = img.size
    mips = [img]
    while mips[-1].size != (1, 1):
        mw, mh = mips[-1].size
        mips.append(mips[-1].resize((max(1, mw // 2), max(1, mh // 2)), Image.LANCZOS))

    avg = np.asarray(img.convert('RGB'), dtype=np.float32).mean(axis=(0, 1)) / 255.0
    header = struct.pack('<4sII', b'VTF\0', 7, 2)
    header += struct.pack('<IHHIH', 80, w, h, flags, 1)        # header size, size, flags, frames
    header += struct.pack('<H4x', 0)                           # first frame + padding
    header += struct.pack('<3f4x', *avg)                       # reflectivity + padding
    header += struct.pack('<fiBiBBH', 1.0, fmt, len(mips), -1, 0, 0, 1)  # bumpscale, fmt, mips, lowres fmt/size, depth
    header += b'\0' * (80 - len(header))

    with open(path, 'wb') as f:
        f.write(header)
        for mip in reversed(mips):                             # smallest mip first
            a = np.asarray(mip)
            a = a[..., [2, 1, 0, 3]] if rgba else a[..., [2, 1, 0]]
            f.write(np.ascontiguousarray(a).tobytes())


def first_existing(*paths):
    return next((p for p in paths if os.path.exists(p)), None)


def convert(base, out_root, dest, stem):
    name = os.path.basename(stem)
    src = os.path.join(base, stem)
    out_dir = os.path.join(out_root, dest)
    os.makedirs(out_dir, exist_ok=True)

    diffuse = Image.open(first_existing(src + '.tga', src + '_df.tga')).convert('RGB')
    spec_path = first_existing(src + '_s.tga', src + '_sp.tga')
    if spec_path:
        spec = Image.open(spec_path).convert('L').resize(diffuse.size, Image.LANCZOS)
        diffuse = Image.merge('RGBA', (*diffuse.split(), spec))
    write_vtf(os.path.join(out_dir, name + '.vtf'), diffuse)

    vmt = ['"VertexLitGeneric"', '{', '\t"$basetexture" "%s/%s"' % (dest, name)]
    normal_path = first_existing(src + '_local.tga')
    if normal_path:
        n = np.asarray(Image.open(normal_path).convert('RGB')).copy()
        n[..., 1] = 255 - n[..., 1]
        write_vtf(os.path.join(out_dir, name + '_n.vtf'), Image.fromarray(n), TEXTUREFLAGS_NORMAL)
        vmt.append('\t"$bumpmap" "%s/%s_n"' % (dest, name))
    if spec_path:
        vmt += ['\t"$phong" "1"', '\t"$basemapalphaphongmask" "1"', '\t"$phongexponent" "16"',
                # Doom 3 diffuse maps are dark and lean on strong specular
                '\t"$phongboost" "6"', '\t"$phongfresnelranges" "[0.5 0.8 1]"']
    vmt.append('}')
    with open(os.path.join(out_dir, name + '.vmt'), 'w') as f:
        f.write('\n'.join(vmt) + '\n')
    print(dest + '/' + name, diffuse.size, 'spec' if spec_path else '', 'normal' if normal_path else '')


if __name__ == '__main__':
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    for s in sys.argv[4:]:
        convert(sys.argv[1], sys.argv[2], sys.argv[3], s)
