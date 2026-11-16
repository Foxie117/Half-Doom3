"""Build the HL2 damage indicator images and materials for idPlayerView::DrawHL2DamageIndicator (modsrc).

Usage: build_damage.py <mod dir>

CHudDamageIndicator (hl2/hud_damageindicator.cpp) draws additive quads (vgui/white_additive) whose vertex alphas
make the gradients; Doom's DrawStretchPic has one colour per quad, so the alpha shapes are baked into images:
- dmg_side: the side streak, dmg_wide 36 x dmg_tall1 240, inner edge inset (240 - dmg_tall2 200) / 2 = 20 at the
  top and bottom. Quad v0 (0,0) a0, v1 (36,20) a1, v2 (36,220) a1, v3 (0,240) a0, drawn as triangles 012 and 023.
- dmg_high: half the screen, alpha 1 at the screen edge to 0 at the centre.
Materials blend GL_SRC_ALPHA, GL_ONE (additive with alpha) and take the colour from SetColor4 through "colored" (parm0..3):
the GUI's DrawStretchPic leaves vertex colours unset, with vertexColor the streaks came out yellowish and dim, as
whatever the memory held (user 2026-11-16).
"""
import os
import sys

import numpy as np
from PIL import Image

MATERIALS = '''// D3HL2: built by tools/build_damage.py, HL2 damage indicator (idPlayerView::DrawHL2DamageIndicator)
hl2/damage_side
{
	{
		blend		GL_SRC_ALPHA, GL_ONE
		map			guis/assets/hl2hud/dmg_side.tga
		clamp
		colored
	}
}

hl2/damage_high
{
	{
		blend		GL_SRC_ALPHA, GL_ONE
		map			guis/assets/hl2hud/dmg_high.tga
		clamp
		colored
	}
}

hl2/damage_full
{
	{
		blend		GL_SRC_ALPHA, GL_ONE
		map			_white
		colored
	}
}
'''


def triangle_alpha(px, py, tri):
    """Barycentric interpolation of vertex alphas over one triangle; NaN outside it."""
    (x0, y0, a0), (x1, y1, a1), (x2, y2, a2) = tri
    d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    l0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / d
    l1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / d
    l2 = 1 - l0 - l1
    inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
    return np.where(inside, l0 * a0 + l1 * a1 + l2 * a2, np.nan)


def side_image(w=64, h=256):
    py, px = np.mgrid[0:h, 0:w] + 0.5
    px = px * 36.0 / w
    py = py * 240.0 / h
    v = [(0, 0, 0.0), (36, 20, 1.0), (36, 220, 1.0), (0, 240, 0.0)]
    a = triangle_alpha(px, py, (v[0], v[1], v[2]))
    b = triangle_alpha(px, py, (v[0], v[2], v[3]))
    alpha = np.nan_to_num(np.where(np.isnan(a), b, a), nan=0.0)
    return alpha


def white(alpha):
    rgba = np.zeros(alpha.shape + (4,), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(rgba, 'RGBA')


def main(mod):
    assets = os.path.join(mod, 'guis', 'assets', 'hl2hud')
    os.makedirs(assets, exist_ok=True)
    white(side_image()).save(os.path.join(assets, 'dmg_side.tga'))
    x = (np.arange(256) + 0.5) / 256
    white(np.tile(1.0 - x, (4, 1))).save(os.path.join(assets, 'dmg_high.tga'))
    os.makedirs(os.path.join(mod, 'materials'), exist_ok=True)
    with open(os.path.join(mod, 'materials', 'hl2_damage.mtr'), 'w', newline='\n') as f:
        f.write(MATERIALS)
    print('damage indicator images + materials/hl2_damage.mtr')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
