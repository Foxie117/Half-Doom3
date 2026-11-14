"""Convert Source VertexLitGeneric materials (VMT + VTF) to Doom 3 textures and a .mtr file.

Usage: hl2_materials.py <hl2_root> <mod_dir> <d3_prefix> <mtr_name> <vmt path relative to hl2_root> [...]
  e.g. hl2_materials.py work/hl2 d3/d3hl2 models/weapons/hl2/shotgun hl2_shotgun \
       materials/models/weapons/v_shotgun/vshotgun_albedo.vmt ...

VTF decoding: vtf.py. Per material it writes into <mod_dir>/<d3_prefix>/:
  <name>_d.tga      $basetexture RGB
  <name>_local.tga  $bumpmap RGB, green flipped (Source normal maps are Y-down, Doom 3's Y-up)
  <name>_s.tga      specular: the phong mask (normal map alpha, or base alpha with $basemapalphaphongmask)
                    scaled by $phongboost
  <name>_glow.tga   $selfillum: base RGB masked by base alpha, added on top
plus an add stage of the diffuse map scaled by AMBIENT (shaderParm 10, set by the game).
and a material named <d3_prefix>/<name> into <mod_dir>/materials/<mtr_name>.mtr.
"""
import os
import re
import sys

import numpy as np
from PIL import Image

import vtf


# Source lights models with an ambient cube even in the dark; Doom 3 lights them only with level lights,
# which leaves view weapons black in shadow. This much of the diffuse map is added as a stand-in: shaderParm 10, which
# the game raises where the lights around the player are weak (idWeapon::HL2UpdateMinLight); 0 on other entities.
AMBIENT = 'parm10'
WORLD_AMBIENT = 0.15


def parse_vmt(path):
    text = open(path, encoding='latin1').read()
    text = re.sub(r'//[^\n]*', '', text)
    keys = {k.lower(): v for k, v in re.findall(r'"?(\$\w+)"?\s+"?([^"\n]*?)"?\s*\n', text)}
    return keys


def vtf_to_image(hl2_root, tex, tmp_dir):
    src = os.path.join(hl2_root, 'materials', tex.replace('\\', '/').lower() + '.vtf')
    if not os.path.exists(src):
        raise FileNotFoundError(src)
    out = os.path.join(tmp_dir, os.path.basename(src)[:-4] + '.tga')
    vtf.to_tga(src, out)
    return np.asarray(Image.open(out).convert('RGBA'))


def shader_of(path):
    """The VMT's shader name (first quoted or bare word outside comments), lower case."""
    text = re.sub(r'//[^\n]*', '', open(path, encoding='latin1').read())
    m = re.search(r'"?([A-Za-z_]\w*)"?\s*\{', text)
    return m.group(1).lower() if m else ''


def unlit(vmt, vmt_path, base, out_dir, prefix, name):
    """UnlitGeneric / $additive effects (combine ball, glows): one additive full-bright stage, no lighting.
    $color2 tints it; the TextureScroll proxy becomes a Doom scroll; $nocull -> twoSided."""
    Image.fromarray(base[..., :3]).save(os.path.join(out_dir, name + '_d.tga'))
    color = vmt.get('$color2', '').strip('[] ').split()
    rgb = '\t\trgb\t%s\n' % color[0] if len(color) == 3 and len(set(color)) == 1 else (
        '\t\tcolor\t%s, %s, %s, 1\n' % tuple(color) if len(color) == 3 else '')
    scroll = ''
    text = re.sub(r'//[^\n]*', '', open(vmt_path, encoding='latin1').read())
    m = re.search(r'"?TextureScroll"?\s*\{(.*?)\}', text, re.S | re.I)
    if m:
        rate = float((re.search(r'"?texturescrollrate"?\s+"?([-\d.]+)', m.group(1), re.I) or [0, '0'])[1])
        angle = float((re.search(r'"?texturescrollangle"?\s+"?([-\d.]+)', m.group(1), re.I) or [0, '0'])[1])
        dx, dy = rate * np.cos(np.radians(angle)), rate * np.sin(np.radians(angle))
        scroll = '\t\tscroll\ttime * %.4f, time * %.4f\n' % (dx, -dy)
    two_sided = '\ttwoSided\n' if vmt.get('$nocull') == '1' else ''
    return ('%s/%s\n{\n\tnoshadows\n\ttranslucent\n%s\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_d.tga\n%s%s\t}\n}\n'
            % (prefix, name, two_sided, prefix, name, rgb, scroll))


def convert(hl2_root, mod_dir, prefix, vmt_rel, tmp_dir):
    vmt = parse_vmt(os.path.join(hl2_root, vmt_rel))
    name = os.path.splitext(os.path.basename(vmt_rel))[0].lower().replace(' ', '_')   # Doom material names can't hold spaces
    out_dir = os.path.join(mod_dir, prefix)
    os.makedirs(out_dir, exist_ok=True)
    base = vtf_to_image(hl2_root, vmt['$basetexture'], tmp_dir)
    stages = []

    # the SMG's red dot: the scrolling additive stage swims on the view model, so it stays a plain material
    sight = prefix.endswith('/smg1') and name == 'texture5'
    if not sight and (vmt.get('$additive') == '1' or shader_of(os.path.join(hl2_root, vmt_rel)) == 'unlitgeneric'):
        return unlit(vmt, os.path.join(hl2_root, vmt_rel), base, out_dir, prefix, name)

    Image.fromarray(base[..., :3]).save(os.path.join(out_dir, name + '_d.tga'))
    stages.append('\tdiffusemap\t%s/%s_d.tga' % (prefix, name))

    phong = vmt.get('$phong') == '1'
    mask = None
    if '$bumpmap' in vmt:
        n = vtf_to_image(hl2_root, vmt['$bumpmap'], tmp_dir).copy()
        mask = n[..., 3]
        n[..., 1] = 255 - n[..., 1]
        Image.fromarray(n[..., :3]).save(os.path.join(out_dir, name + '_local.tga'))
        stages.append('\tbumpmap\t\t%s/%s_local.tga' % (prefix, name))
    if vmt.get('$basemapalphaphongmask') == '1':
        mask = base[..., 3]
    if phong and mask is not None:
        boost = float(vmt.get('$phongboost', '1'))
        spec = np.clip(mask.astype(np.float32) * boost, 0, 255).astype(np.uint8)
        if spec.shape != base.shape[:2]:
            spec = np.asarray(Image.fromarray(spec).resize(base.shape[1::-1], Image.LANCZOS))
        Image.fromarray(spec).save(os.path.join(out_dir, name + '_s.tga'))
        stages.append('\tspecularmap\t%s/%s_s.tga' % (prefix, name))

    # view models (models/weapons/...) take the game's parm; projectiles and world models keep a fixed add
    ambient = AMBIENT if prefix.startswith('models/weapons/') else '%g' % WORLD_AMBIENT
    stages.append('\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_d.tga\n\t\trgb\t%s\n\t}' % (prefix, name, ambient))

    # v_shotgun sets $selfillum with an all-zero alpha: skip an empty pass
    if vmt.get('$selfillum') == '1' and base[..., 3].max() > 8:
        a = base[..., 3:4].astype(np.float32) / 255.0
        glow = (base[..., :3].astype(np.float32) * a).astype(np.uint8)
        Image.fromarray(glow).save(os.path.join(out_dir, name + '_glow.tga'))
        stages.append('\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_glow.tga\n\t}' % (prefix, name))

    return '%s/%s\n{\n\tnoshadows\n%s\n}\n' % (prefix, name, '\n'.join(stages))


def main(hl2_root, mod_dir, prefix, mtr_name, *vmts):
    tmp = os.path.join(os.path.dirname(hl2_root.rstrip('/\\')) or '.', 'tga')
    os.makedirs(tmp, exist_ok=True)
    decls = [convert(hl2_root, mod_dir, prefix, v, tmp) for v in vmts]
    os.makedirs(os.path.join(mod_dir, 'materials'), exist_ok=True)
    with open(os.path.join(mod_dir, 'materials', mtr_name + '.mtr'), 'w') as f:
        f.write('// Converted from Half-Life 2 by tools/hl2_materials.py\n\n' + '\n'.join(decls))
    print('\n'.join(decls))


if __name__ == '__main__':
    if len(sys.argv) < 6:
        sys.exit(__doc__)
    main(*sys.argv[1:])
