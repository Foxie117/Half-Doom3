"""Build d3hl2/guis/hud.gui: Doom 3's HUD with its status panels hidden and Half-Life 2's added.

Usage: build_hud.py <doom3 base dir> <mod dir>

Doom's hud.gui (newest pk4) is kept for its notifications (PDA, objectives, pickups, radio, air). Its health,
armor and ammo panels and its weapon-change popup are wrapped in invisible parent windows: the named-event
handlers still find those windows by name, they just never draw.

HL2 panels follow HL2's scripts/hudlayout.res and resource/clientscheme.res (640x480 coordinates, the same
virtual screen as Doom 3 GUIs). Fonts come from tools/make_d3font.py, which renders a Source font of tall T
for textscale T / 48: HudNumbers (HalfLife2, 32), HudNumbersSmall (HalfLife2, 16), Default (Verdana Bold, 9).
"""
import glob
import os
import re
import sys
import zipfile

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import build_selector  # noqa: E402

HL2_RESOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'game', 'hl2', 'resource')

FG = '1, 0.863, 0, 0.392'          # FgColor 255 220 0 100
BG = '0, 0, 0, 0.298'              # BgColor 0 0 0 76
DAMAGED_FG = '0.706, 0, 0, 0.902'  # DamagedFg 180 0 0 230
TALL_NUMBERS, TALL_SMALL, TALL_TEXT = 32, 16, 9
# dhewm3's CstDoom3 anchors (ui/DeviceContext.h CST_ANCHOR_*, on with cst_hudAdjustAspect 1): the window is scaled
# by screen height only and pinned to that corner, like HL2's proportional HUD with xpos / "r<n>" positions
ANCHOR_BL, ANCHOR_BR = 6, 8

# (first line, last line) of the Doom window groups to hide, in guis/hud.gui of pak006 (1.3.1)
HIDE = [((1060, 1390), 'D3HL2_DoomStatus'), ((1412, 1689), 'D3HL2_DoomWeaponIcons')]
EXPECT = {1060: '\twindowDef ScanLineL {', 1390: '\t}', 1412: '\twindowDef Weapon11 {', 1689: '\t}'}

MOVE = [
    ('windowDef AirWin {\n\t\trect\t\t135, 435, 0, 64', 'windowDef AirWin {\n\t\tcstAnchor\t6\n\t\trect\t\t260, 435, 0, 64'),
    ('windowDef RadioWin {\n\t\trect\t\t135, 435, 0, 64', 'windowDef RadioWin {\n\t\tcstAnchor\t6\n\t\trect\t\t260, 435, 0, 64'),
    ('\t\trect\t142 ,460 ,220 ,20 ', '\t\tcstAnchor\t6\n\t\trect\t260 ,460 ,220 ,20 '),
]
# the radioChatterUp / noAir / Air handlers animate those windows back to Doom's spots: (old, new, count)
MOVE_ALL = [('"135 435 ', '"260 435 ', 6), ('"146 400 ', '"271 400 ', 4)]


def rounded_box(path, w, h, radius, scale=4):
    """White rounded rectangle with alpha, like vgui PaintBackgroundType 2 (corner radius in 640x480 units)."""
    W, H, R = w * scale, h * scale, radius * scale
    y, x = np.mgrid[0:H, 0:W] + 0.5
    cx = np.clip(x, R, W - R)
    cy = np.clip(y, R, H - R)
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
    alpha = np.clip(R - d + 0.5, 0, 1)
    rgba = np.zeros((H, W, 4), dtype=np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = (alpha * 255).astype(np.uint8)
    Image.fromarray(rgba, 'RGBA').save(path)


def scale(tall):
    return '%.4f' % (tall / 48.0)


RADIO_BG = """windowDef RadioWinBG1 {
			rect		0, 0, 128, 30
			background	"guis/assets/hl2hud/box_128x30"
			matcolor	""" + BG + """
		}"""
# HL2 has no location line; in the style of its HUD labels, under the panels' row
LOCATION = """windowDef LocationText {
		text	"gui::location"
		cstAnchor	6
		rect	262, 467, 220, 12
		forecolor	""" + FG + """
		visible	1
		textscale	""" + scale(TALL_TEXT) + """
		font		"fonts/hl2verdana"
	}"""



def panel(name, x, y, w, h, label, digit_x, digit_y, value, extra='', visible='1', anchor=ANCHOR_BL):
    return f'''
	windowDef {name} {{
		rect		{x}, {y}, {w}, {h}
		background	"guis/assets/hl2hud/box_{w}x{h}"
		matcolor	{BG}
		visible		{visible}
		cstAnchor	{anchor}

		windowDef {name}Label {{
			rect		8, 20, {w - 8}, 12
			text		"{label}"
			font		"fonts/hl2verdana"
			textscale	{scale(TALL_TEXT)}
			forecolor	{FG}
		}}
		windowDef {name}Value {{
			rect		{digit_x}, {digit_y}, {w - digit_x}, 34
			text		"{value}"
			font		"fonts/hl2"
			textscale	{scale(TALL_NUMBERS)}
			forecolor	{FG}
		}}{extra}
	}}
'''


def hl2_windows():
    # HudHealth: xpos 16 ypos 432 wide 102 tall 36, text 8,20 digits 50,2
    out = '\n//////**********************************************************************\n'
    out += '//  D3HL2: Half-Life 2 HUD (hudlayout.res)\n'
    out += '//////**********************************************************************\n'
    out += panel('HL2Health', 16, 432, 102, 36, 'HEALTH', 50, 2, 'gui::player_health')
    # HudSuit: xpos 140, wide 108; only drawn while the player has armor
    out += panel('HL2Suit', 140, 432, 108, 36, 'SUIT', 50, 2, 'gui::player_armor')
    # HudAmmo: xpos r150, wide 136, digits 44,2, reserve (HudNumbersSmall) 98,16.
    # hl2_ammo_* states come from idPlayer::UpdateHudAmmo (modsrc): hidden for fists, total only without a clip
    # WeaponUsesSecondaryAmmo (hudanimations.txt) moves HudAmmo to r222 to make room for HudAmmoSecondary
    out += panel('HL2Ammo', '%d - 72 * "gui::hl2_ammo2_visible"' % (640 - 150), 432, 136, 36, 'AMMO', 44, 2,
                 'gui::hl2_ammo_main',
                 visible='"gui::hl2_ammo_visible"', anchor=ANCHOR_BR, extra=f'''
		windowDef HL2AmmoReserve {{
			rect		98, 16, 38, 18
			text		"gui::hl2_ammo_reserve"
			font		"fonts/hl2"
			textscale	{scale(TALL_SMALL)}
			forecolor	{FG}
		}}''')
    # HudSuitPower (hud_suitpower.cpp): x 16, 102 wide; 26 tall at y 400 growing 10 up per active device
    # (SuitAuxPower*ItemsActive), shown below full power; 10 chunks 6x4 every 9 from 8,15, AuxPowerColor 255 220 0
    # 220 (red at a quarter), unlit chunks alpha 70; "AUX POWER" at 8,4, device names from 8,22 every 10.
    # States from idPlayer::UpdateHL2Suit (modsrc D3HL2_Suit.cpp).
    dev = '"gui::hl2_aux_devices"'
    color = '1, 0.863 - 0.863 * "gui::hl2_aux_low", 0'
    out += f'''
	windowDef HL2Aux {{
		rect		16, 400 - 10 * {dev}, 102, 26 + 10 * {dev}
		background	"guis/assets/hl2hud/box_102x56"
		matcolor	{BG}
		visible		"gui::hl2_aux_visible"
		cstAnchor	{ANCHOR_BL}
		windowDef HL2AuxLabel {{
			rect		8, 3, 94, 12
			text		"AUX POWER"
			font		"fonts/hl2verdana"
			textscale	{scale(TALL_TEXT)}
			forecolor	{color}, 0.863
		}}
'''
    for i in range(10):
        out += f'''		windowDef HL2AuxChunk{i} {{
			rect		{8 + 9 * i}, 15, 6, 4
			backcolor	{color}, 0.275 + 0.588 * ( "gui::hl2_aux_chunks" > {i} )
		}}
'''
    for i in range(3):
        out += f'''		windowDef HL2AuxDevice{i} {{
			rect		8, {21 + 10 * i}, 94, 12
			text		"gui::hl2_aux_dev{i}"
			font		"fonts/hl2verdana"
			textscale	{scale(TALL_TEXT)}
			forecolor	{color}, 0.863
		}}
'''
    out += '\t}\n'
    # HudAmmoSecondary: xpos r76, wide 60, text 8,22 "ALT", digits 36,2; states from UpdateHudAmmo
    out += panel('HL2Ammo2', 640 - 76, 432, 60, 36, 'ALT', 36, 2, 'gui::hl2_ammo2',
                 visible='"gui::hl2_ammo2_visible"', anchor=ANCHOR_BR)
    return out


# HL2 colours on HUD updates: HudHealth goes DamagedFg below 20 (hud_health.cpp "HealthLow"),
# HudSuit fades out at 0 armor (hud_battery.cpp "SuitPowerZero").
EVENTS = f'''
	onNamedEvent updateArmorHealthAir {{
		if ("gui::player_health" < 20) {{
			set "HL2HealthValue::forecolor" "{DAMAGED_FG.replace(',', '')}" ;
			set "HL2HealthLabel::forecolor" "{DAMAGED_FG.replace(',', '')}" ;
		}} else {{
			set "HL2HealthValue::forecolor" "{FG.replace(',', '')}" ;
			set "HL2HealthLabel::forecolor" "{FG.replace(',', '')}" ;
		}}
		if ("gui::player_armor" > 0) {{
			set "HL2Suit::visible" "1" ;
		}} else {{
			set "HL2Suit::visible" "0" ;
		}}
	}}
'''


def main(base, mod):
    newest = None
    for p in sorted(glob.glob(os.path.join(base, 'pak*.pk4'))):
        if 'guis/hud.gui' in zipfile.ZipFile(p).namelist():
            newest = p
    raw = zipfile.ZipFile(newest).read('guis/hud.gui').decode('latin1')
    nl = '\r\n' if '\r\n' in raw else '\n'
    lines = raw.split(nl)
    for n, text in EXPECT.items():
        assert lines[n - 1].rstrip() == text.rstrip(), (n, lines[n - 1])

    # wrap from the bottom up so earlier line numbers stay valid
    for (first, last), name in sorted(HIDE, reverse=True):
        lines.insert(last, '\t}')
        lines.insert(first - 1, '\twindowDef %s {%s\t\trect\t0, 0, 640, 480%s\t\tvisible\t0%s' % (name, nl, nl, nl))

    text = nl.join(lines)

    # Doom's radio, air and location windows sit where HL2's SUIT panel is: move them right of it
    for old, new in MOVE:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    # Doom's "Game Saved...": as titles.txt GAMESAVED: centred at 0.65 of the height, Default font, 1 s + 0.25 s
    text = text.replace('"0 0 0 1" "0 0 0 0" "5000" "1" "0"', '"0 0 0 1" "0 0 0 0" "1250" "1" "0"')
    text = text.replace('"1 1 1 1" "1 1 1 0" "5000" "1" "0"', '"0.6 0.6 0.6 1" "0.6 0.6 0.6 0" "1250" "1" "0"')
    for win, x, y in (('message1a', 21, 261), ('message1', 20, 260)):
        i = text.index('windowDef %s {' % win)
        j = text.index('}', i)
        block = text[i:j].replace('rect %d, %d, 638, 10' % (x, y), 'cstAnchor 4' + nl + '\t\trect %d, %d, 640, 12' % (x - 20, y + 52)) \
            .replace('font "fonts/an"', 'textalign 1' + nl + '\t\tfont "fonts/hl2tahoma"').replace('textscale 0.25', 'textscale 0.2222')
        text = text[:i] + block + text[j:]
    # Doom's radio window and location text in HL2's look: a HUD panel, yellow text, no shear
    def window(name):
        a = text.index('windowDef %s {' % name)
        depth, k = 0, text.index('{', a)
        while True:
            if text[k] == '{':
                depth += 1
            elif text[k] == '}':
                depth -= 1
                if depth == 0:
                    return a, k + 1
            k += 1
    for name, new in (('RadioWinBG1', RADIO_BG), ('RadioWinBG2', ''), ('LocationText', LOCATION)):
        a, b = window(name)
        text = text[:a] + new.replace('\n', nl) + text[b:]
    # the suit's aux panel shows the oxygen: Doom's air window stays closed
    text, n = re.subn(r'set "AirWin::visible" "1"', 'set "AirWin::visible" "0"', text)
    assert n, 'AirWin'
    for name in ('RadioWin2Scroll1', 'RadioWin2Scroll2'):
        a, b = window(name)
        block = text[a:b]
        block = re.sub(r'textscale 0\.23', 'textscale ' + scale(TALL_TEXT), block)
        block = block.replace('font\t"fonts/bank"', 'font\t"fonts/hl2verdana"')
        block = block.replace('forecolor\t0.45, 0.6, 0.65, 1', 'forecolor\t' + FG)
        block = re.sub(r'[ \t]*shear 0, -0\.33\r?\n', '', block)
        text = text[:a] + block + text[b:]
    old = 'rect 25, 0, 86, 30'
    assert text.count(old) == 1
    text = text.replace(old, 'rect 8, 15, 112, 14')
    a = text.index('background "gui/wav"')
    b = text.index('}', a)
    a = text.rindex('rect', 0, a)
    block = re.sub(r'rect\s+22, 15, 88, 14', 'rect\t\t8, 3, 112, 12', text[a:b])
    block = block.replace('matcolor 1, 0.2, 0.1, 1', 'matcolor ' + FG)
    block = re.sub(r'[ \t]*shear 0, -0\.4\r?\n', '', block)
    text = text[:a] + block + text[b:]
    # the NPC name and "Talk" sat on the quickinfo arcs: 18 units right of them
    text = re.sub(r'"(326|327|335|336) (2[23]\d) (\d+) (\d+)"',
                  lambda m: '"%d %s %s %s"' % (int(m.group(1)) + 18, m.group(2), m.group(3), m.group(4)), text)
    text = re.sub(r'(rect\s+)(335|336)( ,2[23]\d ,)', lambda m: '%s%d%s' % (m.group(1), int(m.group(2)) + 18, m.group(3)), text)
    for old, new, count in MOVE_ALL:
        assert text.count(old) == count, (old, text.count(old))
        text = text.replace(old, new)
    # add the HL2 handlers right after the Desktop header, the HL2 windows before Desktop's closing brace
    head = 'windowDef Desktop {'
    assert text.startswith(head)
    text = head + EVENTS.replace('\n', nl) + text[len(head):]
    end = text.rstrip().rfind('}')
    # HL2's status panels need the suit (HIDEHUD_NEEDSUIT): the mod sets gui::hl2_suit (idPlayer::UpdateHL2Suit)
    suit = ('\n\twindowDef HL2NeedSuit {\n\t\trect\t0, 0, 640, 480\n\t\tvisible\t"gui::hl2_suit"\n'
            + hl2_windows().replace('\n', '\n\t') + '\n\t}\n')
    text = text[:end] + (suit + build_selector.windows(HL2_RESOURCE, mod) +
                         build_selector.history_windows(HL2_RESOURCE, mod)).replace('\n', nl) + text[end:]
    text = '// D3HL2: built by tools/build_hud.py from Doom 3 ' + os.path.basename(newest) + ' guis/hud.gui' + nl + text

    os.makedirs(os.path.join(mod, 'guis'), exist_ok=True)
    open(os.path.join(mod, 'guis', 'hud.gui'), 'w', encoding='latin1', newline='').write(text)

    assets = os.path.join(mod, 'guis', 'assets', 'hl2hud')
    os.makedirs(assets, exist_ok=True)
    for w, h in ((102, 36), (108, 36), (136, 36), (60, 36), (32, 32), (112, 80), (102, 56), (128, 30)):
        rounded_box(os.path.join(assets, 'box_%dx%d.tga' % (w, h)), w, h, radius=4)
    print('hud.gui from', newest)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
