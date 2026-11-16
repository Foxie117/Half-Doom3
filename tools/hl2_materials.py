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
TEETH_DIFFUSE = 0.35      # teeth and tongue (HL2 Teeth shader): dim, as the inside of the mouth
FRESNEL_SCALE = 0.8     # tuned on G-Man against Doom 3's people: face specular mean ~15 / 255
EYE_SPECULAR = 70       # eyes: wet, a highlight from the lights (HL2's glint); more glared under the intro's spots
IRIS_GLOW = 0.08        # eyes: the iris added on its own, lit or not, a trace of HL2's green in the dark
EYE_DIFFUSE = 0.72      # eyes: the sclera and iris darker than their texture: Doom lights them fully (no lid's
                        # shadow, no half-Lambert falloff), so they glared white under the intro's spots
EYE_AMBIENT = 0.0       # eyes: an ambient stage as the skin's (0: none, G-Man)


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

    if '$iris' in vmt:
        # eyes: the iris (its alpha) over the sclera's mean colour, in the iris projection the eyeball vertices carry
        # (hl2_to_md5.eye_uvs). HL2's eyes shader lights them half-Lambert and adds a glint (the lights' reflection);
        # here a wet specular for the glint and the iris added on its own (IRIS_GLOW), so the green shows in the dark
        iris = vtf_to_image(hl2_root, vmt['$iris'], tmp_dir).astype(np.float32)
        sclera = base[..., :3].reshape(-1, 3).astype(np.float32).mean(0)
        a = iris[..., 3:4] / 255.0 if iris.shape[-1] == 4 else np.ones(iris.shape[:2] + (1,), np.float32)
        eye = ( iris[..., :3] * a + sclera * (1.0 - a) ) * EYE_DIFFUSE
        Image.fromarray(np.clip(eye, 0, 255).astype(np.uint8)).save(os.path.join(out_dir, name + '_d.tga'))
        Image.fromarray(np.clip(iris[..., :3] * a, 0, 255).astype(np.uint8)).save(os.path.join(out_dir, name + '_glow.tga'))
        Image.fromarray(np.full(iris.shape[:2], EYE_SPECULAR, np.uint8)).save(os.path.join(out_dir, name + '_s.tga'))
        # no ambient stage as the skin's (G-Man): the eyes stay dark where no light reaches. EYE_AMBIENT: a model whose
        # skin gets more of it (build_freeman's FREEMAN_AMBIENT) gives its eyes the same, or they were black slits in a
        # lit face (user 2026-11-16: "Gordon has no pupils")
        ambient = '' if not EYE_AMBIENT else '\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_d.tga\n\t\trgb\t%g\n\t}\n' % (
            prefix, name, EYE_AMBIENT)
        return ('%s/%s\n{\n\tnoshadows\n\tclamp\n\tdiffusemap\t%s/%s_d.tga\n\tspecularmap\t%s/%s_s.tga\n%s'
                '\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_glow.tga\n\t\trgb\t%g\n\t}\n}\n') % (
            prefix, name, prefix, name, prefix, name, ambient, prefix, name, IRIS_GLOW)

    if shader_of(os.path.join(hl2_root, vmt_rel)) == 'teeth':
        # HL2's Teeth shader (teeth, tongue: MouthShader) lights them by how far forward they are in the mouth: dim,
        # the back dark. Doom lights them as skin, with no shadow from the lips: the mouth glowed red (user
        # 2026-11-15). Darker, and no ambient stage
        Image.fromarray((base[..., :3].astype(np.float32) * TEETH_DIFFUSE).astype(np.uint8)).save(
            os.path.join(out_dir, name + '_d.tga'))
        return '%s/%s\n{\n\tnoshadows\n\tdiffusemap\t%s/%s_d.tga\n}\n' % (prefix, name, prefix, name)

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
        spec = mask.astype(np.float32) * boost
        if spec.shape != base.shape[:2]:
            spec = np.asarray(Image.fromarray(np.clip(spec, 0, 255).astype(np.uint8)).resize(base.shape[1::-1], Image.LANCZOS)).astype(np.float32)
        ranges = re.findall(r'[-\d.]+', vmt.get('$phongfresnelranges', ''))
        character = not prefix.startswith('models/weapons/')      # view models keep their shine (nobody asked)
        if len(ranges) == 3 and character:
            # skin (characters): HL2 scales the phong by a fresnel term, [.01 .4 1] = almost nothing face on, full at
            # grazing angles; Doom's specular has no fresnel, so the boosted mask made the whole face shine
            # ("vaseline"). The mean of the face-on and 45 degree terms, as Doom's own heads are dull (hsarge_s 6..12)
            spec *= (float(ranges[0]) + float(ranges[1])) * 0.5 * FRESNEL_SCALE
        if vmt.get('$phongalbedotint') == '1' and character:
            # the highlight takes the base colour: a skin's highlight is skin coloured
            spec = spec[..., None] * (base[..., :3].astype(np.float32) / 255.0)
        spec = np.clip(spec, 0, 255).astype(np.uint8)
        Image.fromarray(spec).save(os.path.join(out_dir, name + '_s.tga'))
        stages.append('\tspecularmap\t%s/%s_s.tga' % (prefix, name))

    # view models (models/weapons/...) take the game's parm; projectiles and world models keep a fixed add
    ambient = AMBIENT if prefix.startswith('models/weapons/') else '%g' % WORLD_AMBIENT
    stages.append('\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_d.tga\n\t\trgb\t%s\n\t}' % (prefix, name, ambient))

    # v_shotgun sets $selfillum with an all-zero alpha: skip an empty pass. $selfillummask: the glow's own mask
    # (its red), in place of the base's alpha
    illum = base[..., 3]
    if '$selfillummask' in vmt:
        illum = vtf_to_image(hl2_root, vmt['$selfillummask'], tmp_dir)[..., 0]
        if illum.shape != base.shape[:2]:
            illum = np.asarray(Image.fromarray(illum).resize(base.shape[1::-1], Image.LANCZOS))
    if vmt.get('$selfillum') == '1' and illum.max() > 8:
        a = illum[..., None].astype(np.float32) / 255.0
        glow = (base[..., :3].astype(np.float32) * a).astype(np.uint8)
        Image.fromarray(glow).save(os.path.join(out_dir, name + '_glow.tga'))
        stages.append('\t{\n\t\tblend\tadd\n\t\tmap\t%s/%s_glow.tga\n\t}' % (prefix, name))

    return '%s/%s\n{\n\tnoshadows\n%s\n}\n' % (prefix, name, '\n'.join(stages))


def cast_shadows(mtr_path, keep=('eyeball', 'mouth', 'glass', 'crosshair')):
    """a characters' or world models' .mtr: their materials cast shadows on the world but take none of their own
    (noSelfShadow, as Doom's marine's shadow mesh, textures/common/shadow2): every material gets noshadows here,
    and a character without a shadow stood unlit-looking in Doom's lit rooms (user 2026-11-16). Translucent ones and
    those named with keep (eyes, mouth, lenses, the SMG's sight) keep noshadows"""
    text = open(mtr_path, encoding='latin1').read()

    def one(m):
        if 'translucent' in m.group(0) or any(k in m.group(1).lower() for k in keep):
            return m.group(0)
        return m.group(0).replace('\tnoshadows\n', '\tnoSelfShadow\n', 1)
    text = re.sub(r'^(\S+)\n\{.*?\n\}', one, text, flags=re.S | re.M)
    with open(mtr_path, 'w', encoding='latin1', newline='\n') as f:
        f.write(text)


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
