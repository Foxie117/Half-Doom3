"""HL2 weapon selection menu for guis/hud.gui (used by build_hud.py): icon images and the GUI windows.

The mod sets the hl2sel_* gui states every frame (modsrc/game/D3HL2_WeaponSelect.cpp); the windows here only
place and colour things. Layout from hudlayout.res HudWeaponSelection (ypos 16, SmallBoxSize 32, LargeBoxWide
112, LargeBoxTall 80, BoxGap 8, SelectionNumberXPos/YPos 4, TextYPos 64) and clientscheme.res:
- WeaponIcons: HalfLife2 tall 64, additive; WeaponIconsSelected: the same with blur 5 and scanlines 2
- HudSelectionNumbers: Verdana Bold 11; HudSelectionText: Verdana Bold 8
- SelectionNumberFg / SelectionTextFg 255 220 0 255, FgColor 255 220 0 100, box backgrounds 0 0 0 80
Windows are anchored top centre (cstAnchor 1), so the menu keeps HL2's proportions on wide screens.
"""
import glob
import io
import os
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Doom weapon index (def_weaponN in player.def) -> HL2 WeaponIcons character (scripts/weapon_*.txt "weapon")
ICONS = {0: 'c', 10: 'm', 1: 'd', 8: 'e', 3: 'a', 4: 'l', 2: 'b', 6: 'g', 5: 'k', 7: 'i', 9: None, 14: None, 15: None}
DOOM_ICONS = {9: 'scubew', 14: 'fistw', 15: 'fistw'}     # no HL2 glyph: the Doom HUD's own icon
DOOM_BASE = None   # set by build_hud
MAX_WEAPONS = 16
POSITIONS = 3            # large boxes per slot (D3HL2_WeaponSelect.cpp HL2_SEL_POSITIONS)
ICON_TALL = 64
SS = 4


def font_for_tall(ttf, tall):
    probe = ImageFont.truetype(ttf, 100)
    asc, desc = probe.getmetrics()
    return ImageFont.truetype(ttf, max(1, round(tall * 100 / (asc + desc))))


def icon_images(ttf, ch, tall=ICON_TALL):
    """(normal, glow, cell width in 640x480 units): white glyph cells as vgui draws them."""
    font = font_for_tall(ttf, tall * SS)
    asc, _ = font.getmetrics()
    w = int(round(font.getlength(ch)))
    mask = Image.new('L', (w, tall * SS), 0)
    ImageDraw.Draw(mask).text((0, asc), ch, font=font, fill=255, anchor='ls')
    # vgui "blur 5": a gaussian of the glyph added to it; "scanlines 2": every other pair of rows dimmed
    blur = mask.filter(ImageFilter.GaussianBlur(5 * SS / 2))
    glow = np.clip(np.asarray(blur, dtype=np.float32) * 1.6 + np.asarray(mask, dtype=np.float32) * 0.5, 0, 255)
    rows = (np.arange(glow.shape[0]) // SS) % 4 >= 2
    glow[rows] *= 0.65

    def white(a):
        rgba = np.zeros(a.shape + (4,), dtype=np.uint8)
        rgba[..., :3] = 255
        rgba[..., 3] = np.asarray(a, dtype=np.uint8)
        return Image.fromarray(rgba, 'RGBA')
    return white(np.asarray(mask)), white(glow), w / SS


def doom_icon(name, tall=ICON_TALL):
    """a picture of Doom's HUD in the selector's white style"""
    path = 'guis/assets/hud/icons/%s.tga' % name
    data = None
    for p in sorted(glob.glob(os.path.join(DOOM_BASE, 'pak*.pk4'))):
        z = zipfile.ZipFile(p)
        if path in z.namelist():
            data = z.read(path)
    img = Image.open(io.BytesIO(data)).convert('RGBA')
    mask = img.getchannel('A')
    w = round(img.width * tall / img.height)
    mask = mask.resize((w, tall), Image.LANCZOS)
    blur = np.clip(np.asarray(mask.filter(ImageFilter.GaussianBlur(3)), dtype=np.float32) * 1.6, 0, 255)

    def white(a):
        rgba = np.zeros(a.shape + (4,), dtype=np.uint8)
        rgba[..., :3] = 255
        rgba[..., 3] = np.asarray(a, dtype=np.uint8)
        return Image.fromarray(rgba, 'RGBA')
    return white(np.asarray(mask)), white(blur), float(w)


def windows(resource_dir, mod):
    assets = os.path.join(mod, 'guis', 'assets', 'hl2hud')
    os.makedirs(assets, exist_ok=True)
    ttf = os.path.join(resource_dir, 'halflife2.ttf')
    widths = {}
    for idx, ch in ICONS.items():
        normal, glow, w = icon_images(ttf, ch) if ch else doom_icon(DOOM_ICONS[idx])
        normal.save(os.path.join(assets, 'wicon_%d.tga' % idx))
        glow.save(os.path.join(assets, 'wicon_%d_glow.tga' % idx))
        widths[idx] = w

    yellow = '1, 0.863, 0'
    # A fixed outline reveals black boxes on dark Doom backgrounds. Keep it literal:
    # another gui:: alpha binding adds saved WinVars and breaks older HUD save data.
    out = '''
//////**********************************************************************
//  D3HL2: Half-Life 2 weapon selection (tools/build_selector.py, states from D3HL2_WeaponSelect.cpp)
//////**********************************************************************
	windowDef HL2Sel {
		rect		0, 0, 640, 480
		cstAnchor	1
		visible		"gui::hl2sel_open"
'''
    for s in range(6):
        out += f'''
		windowDef HL2SelSmall{s} {{
			rect		"gui::hl2sel_sx{s}", 16, 32, 32
			visible		"gui::hl2sel_sv{s}"
			background	"guis/assets/hl2hud/box_32x32"
			matcolor	0, 0, 0, "gui::hl2sel_sa{s}"
			borderSize	0.75
			bordercolor	1, 0.863, 0, 0.28
			windowDef HL2SelSmall{s}Num {{
				rect		4, 2, 20, 14
				text		"{s + 1}"
				font		"fonts/hl2verdana"
				textscale	{11 / 48.0:.4f}
				forecolor	{yellow}, "gui::hl2sel_sn{s}"
			}}
		}}
'''
    for j in range(POSITIONS):
        out += f'''
		windowDef HL2SelLarge{j} {{
			rect		"gui::hl2sel_lx", {16 + j * 88}, 112, 80
			visible		"gui::hl2sel_lv{j}"
			background	"guis/assets/hl2hud/box_112x80"
			matcolor	0, 0, 0, "gui::hl2sel_la{j}"
			borderSize	0.75
			bordercolor	1, 0.863, 0, 0.28
			windowDef HL2SelLarge{j}Num {{
				rect		4, 2, 20, 14
				text		"gui::hl2sel_num"
				font		"fonts/hl2verdana"
				textscale	{11 / 48.0:.4f}
				forecolor	{yellow}, "gui::hl2sel_ln{j}"
			}}
'''
        for idx in ICONS:
            x = (112 - widths[idx]) / 2
            y = (80 - ICON_TALL) / 2
            out += f'''			windowDef HL2SelL{j}Glow{idx} {{
				rect		{x:.2f}, {y:.2f}, {widths[idx]:.2f}, {ICON_TALL}
				visible		"gui::hl2sel_l{j}_{idx}"
				background	"guis/assets/hl2hud/wicon_{idx}_glow"
				matcolor	1, 0.863 - 0.863 * "gui::hl2sel_lr{j}", 0, "gui::hl2sel_lg{j}"
			}}
			windowDef HL2SelL{j}Icon{idx} {{
				rect		{x:.2f}, {y:.2f}, {widths[idx]:.2f}, {ICON_TALL}
				visible		"gui::hl2sel_l{j}_{idx}"
				background	"guis/assets/hl2hud/wicon_{idx}"
				matcolor	1, 0.863 - 0.863 * "gui::hl2sel_lr{j}", 0, "gui::hl2sel_li{j}"
			}}
'''
        out += f'''			windowDef HL2SelLarge{j}Text {{
				rect		0, 58, 112, 22
				text		"gui::hl2sel_lt{j}"
				textalign	1
				font		"fonts/hl2verdana"
				textscale	{6.5 / 48.0:.4f}
				forecolor	{yellow}, "gui::hl2sel_lta{j}"
			}}
		}}
'''
    out += '\t}\n'
    return out


# Pickup history (modsrc/game/D3HL2_History.cpp). scripts/weapon_*.txt "ammo" / "ammo2" and "weapon_small" in
# WeaponIconsSmall (tall 32), hud_textures.txt item_battery / item_healthkit in WeaponIcons (tall 64). The RPG
# and the frag have no clip, so HL2 shows only their ammo icon.
HISTORY_AMMO = {'ammo_bullets': ('d', 'p'), 'ammo_clip': ('a', 'r'), 'ammo_shells': ('b', 's'), 'ammo_belt': ('l', 'u'),
                'ammo_bfg': ('e', 'q'), 'ammo_cells': ('g', 'w'), 'ammo_rockets': ('', 'x'), 'ammo_grenades': ('', 'v'),
                'ammo_smg1_grenade': ('a', 't'), 'ammo_ar2_altfire': ('l', 'z')}
HISTORY_ITEMS = {'item_battery': '*', 'item_healthkit': '+'}
HISTORY_SLOTS = 5


def history_windows(resource_dir, mod):
    """the icons, def/hl2_history.def and the windows; hudlayout.res HudHistoryResource: xpos r252, ypos 40, wide
    248, tall 320, history_gap 56, icon_inset 38, text_inset 26; HudNumbersSmall: HalfLife2 tall 16, Default text"""
    assets = os.path.join(mod, 'guis', 'assets', 'hl2hud')
    ttf = os.path.join(resource_dir, 'halflife2.ttf')
    lines = []

    def glyph(ch, big):
        kind = 'b' if big else 's'
        image, _, w = icon_images(ttf, ch, 64 if big else 32)
        image.save(os.path.join(assets, 'hicon_%s_%02x.tga' % (kind, ord(ch))))
        lines.append('\t"w_%s_%02x"\t"%g"\n' % (kind, ord(ch), w))

    small = sorted({c for pair in HISTORY_AMMO.values() for c in pair if c})
    for ch in small:
        glyph(ch, False)
    for name, (weapon, ammo) in HISTORY_AMMO.items():
        lines.append('\t"%s_weapon"\t"%s"\n\t"%s_ammo"\t"%s"\n' % (name, weapon, name, ammo))
    for idx, ch in ICONS.items():
        if not ch:
            continue
        if idx != 5:      # the frag is exhaustible: only its ammo row
            glyph(ch, True)
            lines.append('\t"weapon_%d"\t"%s"\n' % (idx, ch))
    for name, ch in HISTORY_ITEMS.items():
        glyph(ch, True)
        lines.append('\t"%s"\t"%s"\n' % (name, ch))
    with open(os.path.join(mod, 'def', 'hl2_history.def'), 'w', newline='\n') as f:
        f.write('// D3HL2: built by tools/build_selector.py, the pickup history\nentityDef hl2_history {\n' +
                ''.join(lines) + '}\n')

    out = """
//////**********************************************************************
//  D3HL2: Half-Life 2 pickup history (tools/build_selector.py, states from D3HL2_History.cpp)
//////**********************************************************************
	windowDef HL2History {
		rect		0, 0, 640, 480
		cstAnchor	5
		noclip		1
		noevents	1
"""
    for i in range(HISTORY_SLOTS):
        y = 40 + 320 - 56 * (i + 1)
        colour = '1, 0.863 - 0.675 * "gui::hl2hist_red%d", 0, "gui::hl2hist_a%d"' % (i, i)    # m_clrCaution 255 48 0
        out += """
		windowDef HL2Hist{i}Icon {{
			rect		"gui::hl2hist_x{i}", {y} + "gui::hl2hist_y{i}", "gui::hl2hist_w{i}", "gui::hl2hist_h{i}"
			background	"gui::hl2hist_img{i}"
			matcolor	{colour}
			visible		("gui::hl2hist_icon{i}" == 1)
			noevents	1
		}}
		windowDef HL2Hist{i}Icon2 {{
			rect		"gui::hl2hist_x2{i}", {y} + 16, "gui::hl2hist_w2{i}", 32
			background	"gui::hl2hist_img2{i}"
			matcolor	{colour}
			visible		("gui::hl2hist_icon2{i}" == 1)
			noevents	1
		}}
		windowDef HL2Hist{i}Number {{
			rect		610, {y} + 22, 40, 20
			text		"gui::hl2hist_n{i}"
			font		"fonts/hl2"
			textscale	0.3333
			forecolor	{colour}
			noevents	1
		}}
		windowDef HL2Hist{i}Full {{
			rect		610, {y} + 24, 40, 16
			text		"gui::hl2hist_t{i}"
			font		"fonts/hl2tahoma"
			textscale	0.3333
			forecolor	{colour}
			noevents	1
		}}
		windowDef HL2Hist{i}Line {{
			rect		300, {y} + 24, 298, 16
			text		"gui::hl2hist_line{i}"
			font		"fonts/hl2verdana"
			textscale	0.25
			textalign	2
			forecolor	{colour}
			noevents	1
		}}
""".format(i=i, y=y, colour=colour)
    return out + '\t}\n'
