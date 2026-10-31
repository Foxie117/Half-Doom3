"""Build d3hl2/guis/cursor.gui: Half-Life 2's crosshair and quickinfo arcs in place of Doom 3's crosshair.

Usage: build_crosshair.py <hl2 resource dir> <mod dir>

HL2 draws (hud_crosshair.cpp, hl2/hud_quickinfo.cpp):
- the weapon crosshair, font Crosshairs (halflife2.ttf, tall 40, no antialias) character "Q" for every HL2 weapon,
  centred on the screen, white;
- health arc left and clip arc right, font QuickInfo (hl2crosshairs.ttf): "[" / "]" full, "{" / "}" empty.
  CHud::DrawIconProgressBar draws the top `percentage` of the cell with the empty glyph and the rest with the full
  one: health uses 1 - health/100, the clip 1 - clip/maxclip (0 without a clip). Colour Normal 255 208 64 at
  alpha 138, Caution 255 48 0 while warning (health <= 25, clip <= 25%), the whole panel dims to 64/255 one
  second after the last health/clip change and comes back over 0.5 s.

Placement was measured on HL2 at 1280x720 (screenshot of d2_coast_01): Q dots span x 629-649, y 352-368; the
health arc ink spans x 612-623, y 341-380 (re-measured 2026-10-24 against our frame: the arcs were 5 px short). Everything is converted to 640x480 units (x 2/3) around the centre and
anchored with cstAnchor 4 (centre), so it scales with screen height like the HL2 HUD panels.

The mod feeds the gui states (modsrc idPlayer::UpdateHL2Crosshair): hl2_qi_health / hl2_qi_ammo (empty
fraction of each arc), hl2_qi_health_warn / hl2_qi_ammo_warn, hl2_qi_pulse (warning alpha), hl2_qi_alpha (dimming).
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port_viewmodels  # noqa: E402
import vtf  # noqa: E402

SS = 4                     # supersampling of the arc images
QI_TALL = 57               # QuickInfo cell height the arc images are rendered at (x SS)
K = 39.0 / 35.0            # screen px per QuickInfo cell px at 720p (ink 35 cell px -> 39 px measured)
U = 480.0 / 720.0          # 640x480 units per screen px at 720p
NORMAL = (1.0, 208 / 255.0, 64 / 255.0)
CAUTION = (1.0, 48 / 255.0, 0.0)
QI_ALPHA = 138 / 255.0


ZOOM_W, ZOOM_H = 1024, 480     # the reticle image in 640x480 units, wide enough for any screen


def font_for_tall(ttf, tall):
    """PIL font whose cell (ascent + descent) is `tall` px, as vgui sizes Source fonts."""
    probe = ImageFont.truetype(ttf, 100)
    asc, desc = probe.getmetrics()
    return ImageFont.truetype(ttf, max(1, round(tall * 100 / (asc + desc))))


def glyph_cell(ttf, tall, ch, antialias=True):
    """White RGBA image of one vgui glyph cell: advance wide, `tall` high, glyph on the font's baseline."""
    font = font_for_tall(ttf, tall)
    asc, _ = font.getmetrics()
    w = int(round(font.getlength(ch)))
    mask = Image.new('L', (w, tall), 0)
    draw = ImageDraw.Draw(mask)
    if not antialias:
        draw.fontmode = '1'
    draw.text((0, asc), ch, font=font, fill=255, anchor='ls')
    rgba = np.zeros((tall, w, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = np.asarray(mask)
    return Image.fromarray(rgba, 'RGBA')


def ink_box(img):
    ys, xs = np.nonzero(np.asarray(img)[..., 3] > 0)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def f(v):
    return ('%.3f' % v).rstrip('0').rstrip('.')


def color(warn_state):
    """matcolor expressions: Normal at alpha 138 x dimming, or Caution with the warning pulse."""
    w = f'"gui::{warn_state}"'
    r = '1'
    g = f'{f(NORMAL[1])} - {w} * {f(NORMAL[1] - CAUTION[1])}'
    b = f'{f(NORMAL[2])} - {w} * {f(NORMAL[2])}'
    a = f'( 1 - {w} ) * {f(QI_ALPHA)} * "gui::hl2_qi_alpha" + {w} * "gui::hl2_qi_pulse"'
    return f'{r}, {g}, {b}, {a}'


def arc(name, x, y, w, h, full, empty, fraction, warn):
    """Two clipped windows, as DrawIconProgressBar: empty glyph over the top `fraction`, full glyph below."""
    cut = f'{f(h)} * "gui::{fraction}"'
    col = color(warn)
    return f'''
	windowDef {name} {{
		rect		{f(x)}, {f(y)}, {f(w)}, {f(h)}
		visible	("gui::hl2_qi_off" == 0)
		cstAnchor	4
		windowDef {name}EmptyClip {{
			rect		0, 0, {f(w)}, {cut}
			windowDef {name}Empty {{
				rect		0, 0, {f(w)}, {f(h)}
				background	"guis/assets/hl2hud/{empty}"
				matcolor	{col}
			}}
		}}
		windowDef {name}FullClip {{
			rect		0, {cut}, {f(w)}, {f(h)} - {cut}
			windowDef {name}Full {{
				rect		0, 0 - {cut}, {f(w)}, {f(h)}
				background	"guis/assets/hl2hud/{full}"
				matcolor	{col}
			}}
		}}
	}}
'''


def zoom_images(resource, assets):
    """the suit zoom (hl2/hud_zoom.cpp, hudlayout.res HudZoom): reticle at scale 1 on one image, 2 px per 640x480 unit, and
    the darkened edges: vgui/zoom in four mirrored corners"""
    w, h = ZOOM_W * 2, ZOOM_H * 2
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.hypot(xx + 0.5 - w / 2, yy + 0.5 - h / 2) / 2
    alpha = np.maximum(np.clip(1 - abs(d - 66), 0, 1), np.clip(1 - abs(d - 74), 0, 1))
    img = (alpha * 255).astype(np.uint8)
    for n in range(2, ZOOM_W // 32 + 1):
        for x in (w // 2 - n * 32, w // 2 + n * 32):
            img[h // 2 - 8:h // 2 + 8, x:x + 2] = 255
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = img
    Image.fromarray(rgba, 'RGBA').save(os.path.join(assets, 'zoom_reticle.tga'))

    vpks = port_viewmodels.Vpks(os.path.dirname(resource.rstrip('/\\')))
    tex = vtf.decode(vpks.get('materials/vgui/zoom.vtf'))[0]
    tex = np.asarray(tex)
    a = tex[..., 3] if tex.shape[2] == 4 and tex[..., 3].min() < 250 else tex[..., :3].mean(axis=2).astype(np.uint8)
    top = np.concatenate([a[:, ::-1], a], axis=1)
    full = np.concatenate([top, top[::-1]], axis=0)
    rgba = np.zeros(full.shape + (4,), dtype=np.uint8)
    rgba[..., 3] = full
    Image.fromarray(rgba, 'RGBA').save(os.path.join(assets, 'zoom_edges.tga'))


def zoom_windows():
    a = '"gui::hl2_zoom_alpha"'
    z = '"gui::hl2_zoom_scale"'
    return f'''
		windowDef HL2ZoomEdges {{
			rect		0, 0, 640, 480
			visible		({a} > 0)
			background	"guis/assets/hl2hud/zoom_edges"
			matcolor	0, 0, 0, {a}
		}}
		windowDef HL2ZoomReticle {{
			rect		320 - {ZOOM_W / 2} * {z}, 240 - {ZOOM_H / 2} * {z}, {ZOOM_W} * {z}, {ZOOM_H} * {z}
			visible		({a} > 0)
			cstAnchor	4
			background	"guis/assets/hl2hud/zoom_reticle"
			matcolor	1, 0.863, 0, {a} * 0.251
		}}'''


def main(resource, mod):
    assets = os.path.join(mod, 'guis', 'assets', 'hl2hud')
    os.makedirs(assets, exist_ok=True)

    # weapon crosshair: the Q glyph is five 1 px dots, measured at 720p 10 px left and right of the centre dot
    # and 8 px above and below. Doom resamples a texture to powers of two and filters it, which smeared a
    # 21 x 17 crop of the glyph into uneven, squashed dots; instead the dots are drawn round and antialiased
    # on a square power-of-two canvas (XS px at 720p, supersampled to 256), centred on the screen.
    XS, RES, DOT = 32, 256, 0.6          # canvas px at 720p, texture size, dot radius in 720p px
    sup = RES / XS
    yy, xx = np.mgrid[0:RES, 0:RES]
    alpha = np.zeros((RES, RES))
    for dx, dy in ((0, 0), (-10, 0), (10, 0), (0, -8), (0, 8)):
        cx, cy = (XS / 2 + dx) * sup, (XS / 2 + dy) * sup
        d = np.hypot(xx + 0.5 - cx, yy + 0.5 - cy) / sup
        alpha = np.maximum(alpha, np.clip(DOT + 0.5 - d, 0, 1))
    rgba = np.zeros((RES, RES, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = (alpha * 255).round().astype(np.uint8)
    Image.fromarray(rgba, 'RGBA').save(os.path.join(assets, 'xhair_q.tga'))
    qw = qh = XS * U
    qx, qy = 320 - qw / 2, 240 - qh / 2

    zoom_images(resource, assets)

    # quickinfo arcs: whole cells (the fractions are of the cell height), supersampled
    cross = os.path.join(resource, 'hl2crosshairs.ttf')
    cells = {}
    for ch, name in (('[', 'qi_left_full'), ('{', 'qi_left_empty'), (']', 'qi_right_full'), ('}', 'qi_right_empty')):
        img = glyph_cell(cross, QI_TALL * SS, ch)
        img.save(os.path.join(assets, name + '.tga'))
        cells[name] = img
    lx0, ly0, _, _ = ink_box(cells['qi_left_full'])
    rx0, _, _, _ = ink_box(cells['qi_right_full'])
    cw, ch_ = cells['qi_left_full'].size
    w, h = cw / SS * K * U, ch_ / SS * K * U
    top = 240 + (341 - 360) * U - ly0 / SS * K * U     # ink 341-380: centred on the dots, as HL2 centres the cell
    left = 320 + (612 - 640) * U - lx0 / SS * K * U
    right = 320 + (656 - 640) * U - rx0 / SS * K * U   # mirror of the left ink about the dots (639.5)

    gui = f'''// D3HL2: built by tools/build_crosshair.py, Half-Life 2 crosshair + quickinfo (replaces Doom's cursor.gui)
windowDef Desktop {{
	rect	0, 0, 640, 480
	nocursor	1

	windowDef HL2QuickInfo {{
		rect	0, 0, 640, 480
		visible	"gui::combatcursor"

		windowDef HL2Crosshair {{
			rect		{f(qx)}, {f(qy)}, {f(qw)}, {f(qh)}
			cstAnchor	4
			background	"guis/assets/hl2hud/xhair_q"
			matcolor	1, 1, 1, 1
		}}
{zoom_windows()}
{arc('HL2QIHealth', left, top, w, h, 'qi_left_full', 'qi_left_empty', 'hl2_qi_health', 'hl2_qi_health_warn')}
{arc('HL2QIAmmo', right, top, w, h, 'qi_right_full', 'qi_right_empty', 'hl2_qi_ammo', 'hl2_qi_ammo_warn')}
	}}
}}
'''
    with open(os.path.join(mod, 'guis', 'cursor.gui'), 'w', encoding='latin1', newline='\n') as out:
        out.write(gui)
    print('cursor.gui: Q %s x %s at %s,%s; arcs %s x %s at x %s / %s, y %s' % tuple(
        f(v) for v in (qw, qh, qx, qy, w, h, left, right, top)))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
