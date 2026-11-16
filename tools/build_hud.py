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


# Doom's pop-ups, drawn in one HL2 panel: (event, mode, label, body text state). HL2 has no such pop-ups, so the look is
# its HudHintDisplay: a dark rounded box with yellow text
NOTICES = (('newObjective', 1, 'NEW OBJECTIVE', 'objectivetitle'), ('newObjectiveComplete', 2, 'OBJECTIVE COMPLETE', 'objectivetitle'),
           ('pdaPickup', 3, 'PDA DOWNLOADED', 'pda_text'), ('videoPickup', 4, 'VIDEO DISK DOWNLOADED', ''),
           ('emailPickup', 5, 'NEW E-MAIL', ''), ('securityPickup', 6, 'SECURITY CLEARANCE UPDATED', ''),
           ('tipWindowUp', 7, '', 'tiptitle'))
NOTICE_CLOSE = ('closeObjective', 'tipWindowDown', 'pdaPickupHide', 'videoPickupHide')
NOTICE_HIDE = ('ObjPopBox', 'ObjPopBoxC', 'TipPopBox', 'NewPDAVis', 'NewVidVis', 'PDABox1', 'PDABox2', 'PDABox1alt', 'PDABox2alt',
               'PDABox3', 'PDABox4', 'PDABox5', 'PDANameDone', 'PDANewMail', 'PDAName1a', 'PDAName1', 'PDAName2a', 'PDAName2',
               'PDAName3a', 'PDAName3', 'VidBox1', 'VidBox2', 'VidBox3', 'VidBox4', 'VidNameDone', 'VidName1a', 'VidName1')
NOTICE_SECONDS = 6


def span(text, name):
    """(start, end) of a window, or None"""
    m = re.search(r'windowDef\s+%s\s*\{' % name, text)
    if not m:
        return None
    depth, i = 0, m.end() - 1
    while True:
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return m.start(), i + 1
        i += 1


NOTICE_CAP = 12        # the rounded top and bottom of the notice box; the middle stretches


def notice_windows():
    # the box's height is the game's: HL2SetNoticeText (D3HL2_Notice.cpp) wraps an objective's or tip's text as the
    # engine does and sets gui::hl2n_h, up to six lines (a long objective was cut at one line, user 2026-11-16); the
    # other notices set 52 themselves (notices())
    x, y, w = 160, 46, 320
    h = '"gui::hl2n_h"'
    state = '"gui::hl2n_mode"'
    fg = '1, 0.863, 0, 0.9'
    font = 'font\t\t"fonts/hl2verdana"\n\t\t\ttextscale\t' + scale(TALL_TEXT)
    out = ['\n\twindowDef HL2Notice {\n\t\trect\t%d, %d, %d, %s\n\t\tcstAnchor\t4\n\t\tvisible\t(%s > 0)\n' % (x, y, w, h, state)]
    for name, rect, image in (('Top', '0, 0, %d, %d' % (w, NOTICE_CAP), 'box_320_top'),
                              ('Mid', '0, %d, %d, (%s - %d)' % (NOTICE_CAP, w, h, 2 * NOTICE_CAP), ''),
                              ('Bottom', '0, (%s - %d), %d, %d' % (h, NOTICE_CAP, w, NOTICE_CAP), 'box_320_bottom')):
        bg = '\t\t\tbackground\t"guis/assets/hl2hud/%s"\n\t\t\tmatcolor\t0, 0, 0, 0.55\n' % image if image else \
            '\t\t\tbackcolor\t0, 0, 0, 0.55\n'
        out.append('\t\twindowDef HL2NoticeBox%s {\n\t\t\trect\t%s\n%s\t\t}\n' % (name, rect, bg))
    for event, mode, label, body in NOTICES:
        if label:
            out.append('\t\twindowDef HL2NoticeLabel%d {\n\t\t\trect\t10, 6, 300, 12\n\t\t\tvisible\t(%s == %d)\n'
                       '\t\t\ttext\t"%s"\n\t\t\tforecolor\t%s\n\t\t\t%s\n\t\t}\n' % (mode, state, mode, label, fg, font))
        if body:
            out.append('\t\twindowDef HL2NoticeBody%d {\n\t\t\trect\t10, %d, 300, 12\n\t\t\tvisible\t(%s == %d)\n'
                       '\t\t\ttext\t"gui::%s"\n\t\t\tforecolor\t1, 1, 1, 0.9\n\t\t\t%s\n\t\t}\n'
                       % (mode, 6 if not label else 22, state, mode, body, font))
    # the objective's and the tip's long text: down to the box's bottom (textTop 34 and 22 in HL2SetNoticeText)
    for name, mode_test, var in (('Obj', '%s <= 2' % state, 'objectivetext'), ('Tip', '%s == 7' % state, 'tip')):
        top = 34 if name == 'Obj' else 22
        out.append('\t\twindowDef HL2NoticeText%s {\n\t\t\trect\t10, %d, 300, (%s - %d)\n\t\t\tvisible\t(%s)\n\t\t\ttext\t"gui::%s"\n'
                   '\t\t\tforecolor\t1, 1, 1, 0.7\n\t\t\t%s\n\t\t}\n' % (name, top, h, top, mode_test, var, font))
    out.append('\t\twindowDef HL2NoticeTimer {\n\t\t\trect\t0, 0, 0, 0\n\t\t\tnotime\t1\n\t\t\tonTime %d {\n'
               '\t\t\t\tset "gui::hl2n_mode" "0" ;\n\t\t\t}\n\t\t}\n\t}\n' % (NOTICE_SECONDS * 1000))
    return ''.join(out)


def notices(text, nl):
    """Doom's pop-ups stay as they are, only hidden: the mod's and the gui's handlers still find them by name"""
    for name in NOTICE_HIDE:
        found = span(text, name)
        assert found, name
        a, b = found
        text = text[:a] + 'windowDef D3HL2Hide%s {%s\t\trect\t0, 0, 640, 480%s\t\tvisible\t0%s' % (name, nl, nl, nl) + text[a:b] + nl + '\t}' + text[b:]
    for event, mode, _, _ in NOTICES:
        # objectives (1, 2) and tips (7) come with the height for their text (gui::hl2n_h); the rest are one line
        fixed = '' if mode in (1, 2, 7) else nl + '\t\tset "gui::hl2n_h" "52" ;'
        new, n = re.subn(r'(onNamedEvent %s\s*\{)' % event, lambda m: m.group(1) + nl + '\t\tset "gui::hl2n_mode" "%d" ;' % mode
                         + fixed + nl + '\t\tresetTime "HL2NoticeTimer" "0" ;', text)
        assert n == 1, event
        text = new
    for event in NOTICE_CLOSE:
        new, n = re.subn(r'(onNamedEvent %s\s*\{)' % event, lambda m: m.group(1) + nl + '\t\tset "gui::hl2n_mode" "0" ;', text)
        assert n == 1, event
        text = new
    return text


def main(base, mod):
    build_selector.DOOM_BASE = base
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
    # Doom's audio log as its radio: the same panel beside the status row, yellow scrolling text, no shear
    for name, new in (('AudioWinBG1', RADIO_BG.replace('RadioWinBG1', 'AudioWinBG1').replace('rect\t\t0, 0, 128, 30', 'rect\t\t120, -7, 128, 30')), ('AudioWinBG2', '')):
        a, b = window(name)
        text = text[:a] + new.replace('\n', nl) + text[b:]
    for name in ('AudioWin2Scroll1', 'AudioWin2Scroll2'):
        a, b = window(name)
        block = text[a:b]
        block = re.sub(r'textscale 0\.2\d', 'textscale ' + scale(TALL_TEXT), block)
        block = re.sub(r'font\s+"fonts/bank"', 'font\t"fonts/hl2verdana"', block)
        block = re.sub(r'forecolor\s+[\d., ]+', 'forecolor\t' + FG, block, count=2)
        block = re.sub(r'[ \t]*shear 0, -0\.33\r?\n', '', block)
        text = text[:a] + block + text[b:]
    a, b = window('AudioWaveForm')
    block = re.sub(r'matcolor [\d., ]+', 'matcolor ' + FG, text[a:b])
    block = re.sub(r'[ \t]*shear 0, -0\.4\r?\n', '', block)
    text = text[:a] + block + text[b:]
    # the scrolling text and the wave fill the panel: Doom's window was 42 wide
    a, b = window('AudioWin2')
    text = text[:a] + re.sub(r'rect 132, -3, 42, 20', 'rect 128, -4, 112, 14', text[a:b], count=1) + text[b:]
    a, b = window('AudioWaveForm')
    text = text[:a] + re.sub(r'rect\s+132, 4, 43, 12', 'rect\t\t128, 8, 112, 12', text[a:b], count=1) + text[b:]
    text = text.replace('"-18 402 248 64"', '"140 402 248 64"').replace('"-18 402 100 64"', '"140 402 100 64"')
    # "Incoming transmission" / "Playing audio log" stand still in the middle of the panel (user 2026-11-15: Doom's
    # two marquee copies, 140..210 wide in a 112 wide window, ran off it); the second copy stays empty
    for first, second in (('RadioWin2Scroll1', 'RadioWin2Scroll2'), ('AudioWin2Scroll1', 'AudioWin2Scroll2')):
        a, b = window(first)
        label = re.search(r'text\s+"([^"]*)"', text[a:b]).group(1)
        # Doom's strings end in " -" for the marquee's gap (#str_02016 " Incoming Communication -"): without it
        label = {'#str_02016': 'Incoming Communication'}.get(label, label)
        still = ('windowDef %s {\n\trect 0, 0, 112, 14\n\ttext "%s"\n\ttextscale %s\n\tfont\t"fonts/hl2verdana"\n'
                 '\tforecolor\t%s\n\ttextalign 1\n\tvisible 0\n}' % (first, label, scale(TALL_TEXT), FG))
        text = text[:a] + still.replace('\n', nl + '\t\t\t') + text[b:]
        a, b = window(second)
        text = text[:a] + ('windowDef %s {\n\trect 0, 0, 0, 0\n\tvisible 0\n}' % second).replace('\n', nl + '\t\t\t') + text[b:]
    text = notices(text, nl)
    # the name of who you look at and "Talk": a HUD panel with HUD labels, as HEALTH and SUIT; the shadows go
    for name in ('NPCName2', 'NPCName1'):
        a, b = span(text, name)
        block = re.sub(r'font\s+"fonts/bank"', 'font\t"fonts/hl2verdana"', text[a:b])
        block = re.sub(r'textscale\s+[\d.]+', 'textscale\t' + scale(TALL_TEXT + 1), block)
        block = re.sub(r'[ \t]*shear [^\n]*\n', '', block)
        text = text[:a] + block + text[b:]

    def label(m):
        def colour(c):
            return '"0 0 0 0"' if c.group(1) == '0' else '"1 0.863 0 0.8"'
        if 'a::' in m.group(0):
            return re.sub(r'"[\d.]+ [\d.]+ [\d.]+ ([\d.]+)"', '"0 0 0 0"', m.group(0))
        return re.sub(r'"[\d.]+ [\d.]+ [\d.]+ ([\d.]+)"', colour, m.group(0))
    text = re.sub(r'(?m)^.*"NPCName[12]a?::forecolor".*$', label, text)
    a, b = span(text, 'NPCName1a')
    text = text[:a] + re.sub(r'visible\s+\S+', '', text[a:b]) + text[b:]
    panel = ('windowDef HL2TalkPanel {\n\t\trect\t346, 216, 150, 32\n\t\tvisible\t("Desktop::talk" == 1)\n\t\tbackground\t"guis/assets/hl2hud/box_150x32"\n'
             '\t\tmatcolor\t' + BG + '\n\t\tcstAnchor\t4\n\t}\n\t').replace('\n', nl)
    a, _ = span(text, 'NPCName2a')
    text = text[:a] + panel + text[a:]
    # add the HL2 handlers right after the Desktop header, the HL2 windows before Desktop's closing brace
    head = 'windowDef Desktop {'
    assert text.startswith(head)
    text = head + EVENTS.replace('\n', nl) + text[len(head):]
    end = text.rstrip().rfind('}')
    # HL2's status panels need the suit (HIDEHUD_NEEDSUIT): the mod sets gui::hl2_suit (idPlayer::UpdateHL2Suit)
    suit = ('\n\twindowDef HL2NeedSuit {\n\t\trect\t0, 0, 640, 480\n\t\tvisible\t"gui::hl2_suit"\n'
            + hl2_windows().replace('\n', '\n\t') + '\n\t}\n')
    text = text[:end] + (notice_windows() + suit + build_selector.windows(HL2_RESOURCE, mod) +
                         build_selector.history_windows(HL2_RESOURCE, mod)).replace('\n', nl) + text[end:]
    text = '// D3HL2: built by tools/build_hud.py from Doom 3 ' + os.path.basename(newest) + ' guis/hud.gui' + nl + text

    os.makedirs(os.path.join(mod, 'guis'), exist_ok=True)
    # the notice box in three: its rounded top and bottom (the halves of a 320 x 24 box), a plain middle that stretches
    hud_assets = os.path.join(mod, 'guis', 'assets', 'hl2hud')
    caps = os.path.join(hud_assets, 'box_320x24.tga')
    rounded_box(caps, 320, 2 * NOTICE_CAP, 6)
    with Image.open(caps) as full:
        half = full.height // 2
        full.crop((0, 0, full.width, half)).save(os.path.join(hud_assets, 'box_320_top.tga'))
        full.crop((0, half, full.width, full.height)).save(os.path.join(hud_assets, 'box_320_bottom.tga'))
    os.remove(caps)
    rounded_box(os.path.join(mod, 'guis', 'assets', 'hl2hud', 'box_150x32.tga'), 150, 32, 5)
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
