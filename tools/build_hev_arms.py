"""Gordon's HEV gloves on Doom 3's first-person arm (the PDA, which still uses Doom's own view model).

Usage: build_hev_arms.py <doom3 base dir> <mod dir>

Doom's view arm (material models/characters/player/arm2) is a bare hand and forearm: fingers in texture rows
0-320, the palm to ~560, the wrist ~600, the forearm below. HL2's view model hands (models/weapons/v_hand/
v_hand_sheet) are the HEV suit: dark padded leather gloves, dark scratched gauntlet plates with a thin
orange line at the cuff. This repaints arm2 with that sheet (the glove back stretched over the hand, the
plate mirror-tiled over the forearm), keeping Doom's shading
(the bare arm's luminance against its local average) so the knuckles and creases still read, and writes:
- models/hl2/hev_arms/hev_arm_d.tga, _s.tga, _h.tga
- materials/hl2_hev_arms.mtr: hl2/hev_arm (Doom's arm2 normal map plus the swatches' detail)
- skins/hl2_hev_arms.skin: skins/hl2/hev_arms, arm2 -> hl2/hev_arm
- def/weapon_pda.def: Doom's with "skin" "skins/hl2/hev_arms" (script/weapon_base.script UpdateSkin applies it)
"""
import io
import os
import re
import sys
import zipfile

import numpy as np
from PIL import Image, ImageFilter

ARM = 'models/characters/player/arm2.tga'
HAND = 'models/weapons/hl2/357/v_hand_sheet_d.tga'      # ported with the HL2 view models
LEATHER = (95, 8, 262, 205)         # the glove back, stretched once over the hand
PLATE = (240, 296, 360, 376)        # forearm gauntlet plate
ORANGE = (380, 410, 430, 470)       # the orange of the cuff line
WRIST, CUFF = 585, 640              # arm2 rows: glove above WRIST, cuff band to CUFF, gauntlet below
STRIPE = (618, 626)                 # orange line in the cuff band


def pak_file(base, name):
    for pak in sorted(os.listdir(base), reverse=True):
        if pak.endswith('.pk4'):
            with zipfile.ZipFile(os.path.join(base, pak)) as z:
                if name in z.namelist():
                    return z.read(name)
    raise FileNotFoundError(name)


def from_paks(base, name):
    return Image.open(io.BytesIO(pak_file(base, name))).convert('RGB')


def tile(swatch, w, h):
    """mirror-tile a swatch over w x h (no hard seams)"""
    a = np.asarray(swatch, dtype=np.float32)
    a = np.concatenate([a, a[:, ::-1]], 1)
    a = np.concatenate([a, a[::-1]], 0)
    reps = (h // a.shape[0] + 1, w // a.shape[1] + 1, 1)
    return np.tile(a, reps)[:h, :w]


def main(base, mod):
    arm = from_paks(base, ARM)
    hand = Image.open(os.path.join(mod, HAND)).convert('RGB')
    w, h = arm.size
    a = np.asarray(arm, dtype=np.float32)
    lum = a.mean(2)
    covered = lum > 12                                   # the black outside the UV islands stays black
    local = np.asarray(Image.fromarray(lum.astype(np.uint8)).filter(ImageFilter.GaussianBlur(24)), dtype=np.float32)
    shade = np.clip(lum / np.maximum(local, 1.0), 0.55, 1.45)[..., None]

    leather = np.zeros((h, w, 3), dtype=np.float32)
    leather[:CUFF] = np.asarray(hand.crop(LEATHER).resize((w, CUFF), Image.BICUBIC), dtype=np.float32)
    plate = tile(hand.crop(PLATE), w, h)
    orange = np.asarray(hand.crop(ORANGE), dtype=np.float32).reshape(-1, 3).mean(0)
    rows = np.arange(h)[:, None, None]
    out = np.where(rows < WRIST, leather, plate)
    band = (rows >= WRIST) & (rows < CUFF)
    out = np.where(band, leather * 0.7, out)                     # the cuff: darker leather
    out = np.where((rows >= STRIPE[0]) & (rows < STRIPE[1]), orange, out)
    out = np.clip(out * shade, 0, 255)
    out[~covered] = 0
    d = Image.fromarray(out.astype(np.uint8))

    spec_level = np.where(rows < WRIST, 40.0, 90.0) * np.ones((1, w, 1))
    spec = np.clip(spec_level * shade, 0, 255)
    spec[~covered] = 0
    height = np.asarray(d.convert('L'), dtype=np.float32)

    out_dir = os.path.join(mod, 'models', 'hl2', 'hev_arms')
    os.makedirs(out_dir, exist_ok=True)
    d.save(os.path.join(out_dir, 'hev_arm_d.tga'))
    Image.fromarray(np.repeat(spec, 3, 2).astype(np.uint8)).save(os.path.join(out_dir, 'hev_arm_s.tga'))
    Image.fromarray(height.astype(np.uint8)).save(os.path.join(out_dir, 'hev_arm_h.tga'))

    with open(os.path.join(mod, 'materials', 'hl2_hev_arms.mtr'), 'w', newline='\n') as f:
        f.write('''// D3HL2: built by tools/build_hev_arms.py, HEV gloves on Doom's view arm (skins/hl2/hev_arms)
hl2/hev_arm
{
	noselfShadow
	noShadows
	clamp
	diffusemap	models/hl2/hev_arms/hev_arm_d.tga
	{
		blend	bumpmap
		map		addnormals( models/characters/player/arm2_local.tga, heightmap( models/hl2/hev_arms/hev_arm_h.tga, 2 ) )
	}
	specularmap	models/hl2/hev_arms/hev_arm_s.tga
}
''')
    os.makedirs(os.path.join(mod, 'skins'), exist_ok=True)
    with open(os.path.join(mod, 'skins', 'hl2_hev_arms.skin'), 'w', newline='\n') as f:
        f.write('''// D3HL2: built by tools/build_hev_arms.py
skin skins/hl2/hev_arms {
	models/characters/player/arm2	hl2/hev_arm
}
''')
    pda = pak_file(base, 'def/weapon_pda.def').decode('latin1')
    pda, n = re.subn(r'(\n(\s*)"model_view"[^\n]*\n)',
                     r'\1\2"skin"\t\t\t\t\t\t"skins/hl2/hev_arms"\t\t// D3HL2: HEV gloves\n', pda, 1)
    assert n == 1
    with open(os.path.join(mod, 'def', 'weapon_pda.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write("// D3HL2: Doom 3 weapon_pda.def with Gordon's HEV gloves (tools/build_hev_arms.py)\n" + pda)

    d.resize((w // 2, h // 2)).save(os.path.join(out_dir, 'preview.png'))
    print('hev arm %dx%d, covered %.0f%%' % (w, h, 100 * covered.mean()))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
