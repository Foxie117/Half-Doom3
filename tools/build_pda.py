"""Build d3hl2/guis/pda.gui: Doom 3's PDA with HL2's weapons in its WEAPONS block.

Usage: build_pda.py <doom3 base dir> <mod dir>

The block in Doom's gui is hand made: per weapon slot N a WeapIconN strip icon, a WeapIconNBig picture, the WeapTitleN and
WeapTextN texts and the name shown on hover. Icons are the selector's (tools/build_selector.py, wicon_<slot>). The
Soul Cube stays: HL2 has nothing like it. Slot 11 was Doom's flashlight, here the crowbar: the HL2 flashlight is the suit's.
A 12th cell at the strip's end is the fists (add_fists).
"""
import glob
import os
import re
import sys
import zipfile

from PIL import Image, ImageDraw

ASSETS = 'guis/assets/hl2hud'
# slot in the gui: (name on hover, title, text, weapon slot of the icon)
WEAPONS = {
    1: ('9MM PISTOL', '9mm Pistol', 'Standard sidearm. Accurate in slow aimed shots, quick if you keep tapping the trigger.', 1),
    2: ('SHOTGUN', 'Shotgun', 'SPAS-12 pump shotgun with six shells in the tube. Secondary fire discharges two at once.', 2),
    3: ('SMG', 'Submachine Gun', 'MP7 with a 45 round magazine. Secondary fire launches a contact grenade.', 3),
    4: ('PULSE-RIFLE', 'Overwatch Pulse Rifle', 'Thirty pulse rounds to the clip. Secondary fire launches a dark energy ball.', 4),
    5: ('GRENADE', 'Grenade', 'MK3A2 fragmentation grenade with a three second fuse. Throw it overhand or roll it along the floor.', 5),
    6: ('CROSSBOW', 'Crossbow', 'Fires superheated rebar bolts, one at a time, and pins targets to walls. Secondary fire zooms.', 6),
    7: ('RPG', 'Rocket Propelled Grenade', 'Laser guided launcher: the rocket flies to wherever the dot is.', 7),
    8: ('.357 MAGNUM', '.357 Magnum', 'Six shot revolver. Hits hard and kicks hard.', 8),
    10: ('GRAVITY GUN', 'Zero-Point Energy Gun', 'Primary fire punts objects, secondary fire picks them up and holds them.', 10),
    11: ('CROWBAR', 'Crowbar', 'Rugged steel crowbar. It never runs out of ammo.', 0),
}


def window_span(text, name, kinds='windowDef'):
    m = re.search(r'(?:%s)\s+%s\s*\{' % (kinds, name), text)
    assert m, name
    depth, i = 0, m.end() - 1
    while True:
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return m.start(), i + 1
        i += 1


def edit_window(text, name, fn):
    a, b = window_span(text, name)
    return text[:a] + fn(text[a:b]) + text[b:]


def set_icon(block, image, size):
    """the image kept in proportion and centred in the window's own rect: Doom's strip boxes differ in width"""
    def rect(m):
        x, y, box_w, box_h = (float(m.group(i)) for i in range(1, 5))
        scale = min(box_w / size[0], box_h / size[1])
        w, h = size[0] * scale, size[1] * scale
        return 'rect\t%g,%g,%g,%g' % (x + (box_w - w) / 2, y + (box_h - h) / 2, w, h)
    block = re.sub(r'rect\s+(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)', rect, block, count=1)
    return re.sub(r'background\s+"[^"]*"', 'background\t"%s"' % image, block, count=1)


# The old green Steam client's colours, read off the user's screenshot of 2026-10-31
STEAM_BG = '0.298, 0.345, 0.267, 1'         # 4C5844
STEAM_PANEL = '0.243, 0.275, 0.216, 1'      # 3E4637
STEAM_LIGHT = '0.533, 0.569, 0.502, 1'      # 889180
STEAM_DARK = '0.161, 0.18, 0.137, 1'        # 292E23
STEAM_TEXT = '0.847, 0.871, 0.827'          # D8DED3
STEAM_ACCENT = '0.769, 0.71, 0.314'         # C4B550
STEAM_SELECT = '0.584, 0.533, 0.192, 1'     # 958831
# what stays a picture: the game's data, not the PDA's frames
KEEP_IMAGE = re.compile(r'"(gui::|guis/assets/hl2hud|guis/assets/hud/icons/scubew|guis/assets/pda/id1|gui/pda/biolight)')
FONTS = {'fonts/bank': 'fonts/hl2tahomab', 'fonts/an': 'fonts/hl2tahoma', 'fonts/micro': 'fonts/hl2tahoma'}
# the frames, in 640x480: left column, main area, bottom strip




def restyle(text, name, rect=None, **props):
    """change a window's own properties, not its children's"""
    found = re.search(r'(?:windowDef|listDef|editDef)\s+%s\s*\{' % name, text)
    assert found, name
    a, b = window_span(text, name, kinds='windowDef|listDef|editDef')
    block = text[found.end():b]
    child = re.search(r'\n\s*(windowDef|listDef|editDef|on\w+)\b', block)
    cut = child.start() if child else len(block) - 1
    own, rest = block[:cut], block[cut:]
    for key in list(props) + (['rect'] if rect else []):
        own = re.sub(r'(?im)^\s*%s\s+[^\n]*$' % key, '', own)
    lines = ['\t%s\t%s' % (k, v) for k, v in props.items()]
    if rect:
        lines.insert(0, '\trect\t' + rect)
    return text[:found.end()] + '\n' + '\n'.join(lines) + own + rest + text[b:]


def box(name, x, y, w, h, top, bottom, fill=None):
    """a 1 px bevel, filled or not"""
    back = '\t\tbackcolor\t%s\n' % fill if fill else ''
    edge = ''.join('\t\twindowDef %s%s {\n\t\t\trect\t%s\n\t\t\tbackcolor\t%s\n\t\t\tnoevents\t1\n\t\t}\n' % (name, n, r, c) for n, r, c in (
        ('T', '0, 0, %d, 1' % w, top), ('L', '0, 0, 1, %d' % h, top),
        ('B', '0, %d, %d, 1' % (h - 1, w), bottom), ('R', '%d, 0, 1, %d' % (w - 1, h), bottom)))
    return '\n\twindowDef %s {\n\t\trect\t%d, %d, %d, %d\n%s\t\tnoevents\t1\n%s\t}\n' % (name, x, y, w, h, back, edge)


def sunken(name, x, y, w, h):
    return box(name, x, y, w, h, STEAM_DARK, STEAM_LIGHT, STEAM_PANEL)


def button(name, x, y, w, h):
    return box(name, x, y, w, h, STEAM_LIGHT, STEAM_DARK)


def steam_frame():
    """what the 2003 client's windows are made of, under Doom's working windows"""
    out = [box('SteamWindow', 0, 0, 640, 480, STEAM_LIGHT, STEAM_DARK, STEAM_BG),
           '\n\twindowDef SteamCaptionMin {\n\t\trect\t600, 7, 12, 10\n\t\ttext\t"_"\n\t\tforecolor\t%s, 1\n\t\tfont\t"fonts/hl2tahomab"\n\t\ttextscale\t0.24\n\t\tnoevents\t1\n\t}\n' % STEAM_TEXT,
           '\n\twindowDef SteamCaptionClose {\n\t\trect\t618, 5, 12, 12\n\t\ttext\t"x"\n\t\tforecolor\t%s, 1\n\t\tfont\t"fonts/hl2tahomab"\n\t\ttextscale\t0.24\n\t\tnoevents\t1\n\t}\n' % STEAM_TEXT]
    out += [button('SteamBtn%d' % i, 10, y, 132, 19) for i, y in ((1, 40), (2, 62), (3, 84))]
    out.append(sunken('SteamFiles', 10, 148, 132, 258))
    out.append(sunken('SteamObjectives', 4, 428, 236, 46))
    out.append(sunken('SteamItem', 568, 430, 62, 42))
    return ''.join(out)


def steam_scrollbar(mod):
    """Steam's scrollbar images: the engine picks them for this gui (ListWindow, EditWindow)"""
    dark, panel, light = (0x29, 0x2E, 0x23), (0x3E, 0x46, 0x37), (0x88, 0x91, 0x80)
    face = (0x4C, 0x58, 0x44)
    assets = os.path.join(mod, ASSETS)
    track = Image.new('RGB', (16, 64), panel)
    draw = ImageDraw.Draw(track)
    draw.line([(0, 0), (0, 63)], fill=dark)
    draw.line([(15, 0), (15, 63)], fill=light)
    track.save(os.path.join(assets, 'steam_track.tga'))
    thumb = Image.new('RGB', (16, 32), face)
    draw = ImageDraw.Draw(thumb)
    draw.rectangle([0, 0, 15, 31], outline=dark)
    draw.line([(1, 1), (14, 1)], fill=light)
    draw.line([(1, 1), (1, 30)], fill=light)
    thumb.save(os.path.join(assets, 'steam_thumb.tga'))


def sub_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def steam(text, mod):
    """The Steam look over Doom's working gui: frames and glows go, lists, scripts and animations stay"""
    text = text.replace('\r\n', '\n')
    text = re.sub(r'[ \t]*background\s+"[^"]*"[^\n]*\n', lambda m: m.group(0) if KEEP_IMAGE.search(m.group(0)) else '', text)
    text = re.sub(r'font(\s+)"(fonts/\w+)"', lambda m: 'font%s"%s"' % (m.group(1), FONTS.get(m.group(2), m.group(2))), text)

    def fore(m):
        v = [x.strip() for x in m.group(2).strip().split(',')]
        if len(v) != 4:
            return m.group(0)
        rgb = STEAM_ACCENT if float(v[0]) < float(v[2]) else STEAM_TEXT
        return '%s%s, %s' % (m.group(1), rgb, v[3])
    text = re.sub(r'(?im)^(\s*forecolor\s+)([\d., \t]+)$', fore, text)
    # a list draws its selected row in its border colour and the selected text in its hover colour
    text = re.sub(r'(?im)^(\s*bordercolor\s+)[\d., \t]+$', lambda m: m.group(1) + STEAM_DARK, text)
    text = re.sub(r'(listDef\s+\w+\s*\{)(.*?)(\n\s*on\w+|\n\s*\})', lambda m: m.group(1) + '\n\t\trowheight\t15' + re.sub(r'(?i)bordercolor\s+[^\n]*', 'bordercolor\t' + STEAM_SELECT, m.group(2))
                  + m.group(3), text, flags=re.S)
    text = text.replace('#include "guis/pda/grid2a.pd"', '')
    a, b = window_span(text, 'BGBorder')
    text = text[:a] + re.sub(r'visible\s+1', 'visible\t0', text[a:b], count=1) + text[b:]
    text = text.replace('"0.1 0.45 0.8 ', '"0.584 0.533 0.192 ')       # weapon strip hover: Steam's selection
    text = text.replace('"0.6 1 1 ', '"%s ' % STEAM_ACCENT.replace(',', '')).replace('"0.8 1 1 ', '"%s ' % STEAM_ACCENT.replace(',', ''))
    text = text.replace('bordercolor\t0.4 ,0.55 ,0.6 ,0.5', 'bordercolor\t' + STEAM_DARK)
    head = text.index('windowDef PDABG')
    head = text.index('{', head) + 1
    text = text[:head] + '\n\t\tbackcolor\t' + STEAM_BG + text[head:]
    a, b = window_span(text, 'PDABG')
    text = text[:b] + steam_frame() + text[b:]

    # the left column: Doom's three text buttons in the frame buttons, the moving marker as the pressed look
    for n, y in ((1, 12), (2, 34), (3, 56)):
        place = '18 %d 118 15' % y
        text = re.sub(r'(?i)(transition "DDText%d::rect") "[^"]*" "[^"]*"' % n, lambda m: '%s "%s" "%s"' % (m.group(1), place, place), text)
        text = re.sub(r'(?i)(set "DDText%d::rect") "[^"]*"' % n, lambda m: '%s "%s"' % (m.group(1), place), text)
    text = re.sub(r'(?i)(windowDef\s+DDText([123])\s*\{[^{}]*?)rect\s+[-\d, ]+',
                  lambda m: m.group(1) + 'rect\t18, %d, 118, 15' % {'1': 12, '2': 34, '3': 56}[m.group(2)], text)
    def left(m):
        own = re.sub(r'(?i)\n\s*textaligny\s+-?\d+', '', re.sub(r'(?i)\n\s*textalign\s+\d', '', m.group(0)))
        return own + '\n\t\t\ttextalign\t0\n\t\t\ttextaligny\t1'
    text = re.sub(r'(?is)windowDef\s+DDText[123]\s*\{.*?(?=\n\s*(?:on\w+|windowDef|\}))', left, text)
    # their own hover and click animations move them too
    text = re.sub(r'(transition "rect") "(?:0|34) (12|34|56) \d+ \d+" "(?:0|34) \2 \d+ \d+"',
                  lambda m: '%s "18 %s 118 15" "18 %s 118 15"' % (m.group(1), m.group(2), m.group(2)), text)
    mark = {'3 14 6 11': '11 10 130 17', '4 36 6 11': '11 32 130 17', '3 36 6 11': '11 32 130 17', '3 58 6 11': '11 54 130 17'}
    text = re.sub(r'"DDWinHighlight::rect" "([^"]*)"( "([^"]*)")?', lambda m: '"DDWinHighlight::rect" "%s"%s' % (
        mark.get(m.group(1), m.group(1)), ' "%s"' % mark.get(m.group(3), m.group(3)) if m.group(3) else ''), text)
    text = re.sub(r'(transition "DDWinHighlight::rect" "[^"]*" ")([^"]*)"', lambda m: m.group(1) + mark.get(m.group(2), m.group(2)) + '"', text)
    text = restyle(text, 'DDWinHighlight', rect='11, 10, 130, 17', backcolor='0, 0, 0, 0.22', noevents='1')
    for n in ('DDText1BG', 'DDText1BG1', 'DDText1BG2', 'DDText1BG3', 'DDText2BG2', 'DDText3BG2'):
        text = restyle(text, n, visible='0')

    # a video stops when its page is left, its sound would play on (the PDA's close: idPlayer::TogglePDA)
    text = re.sub(r'(?is)(windowDef\s+DDText[12]\s*\{.*?onAction\s*\{)', lambda m: m.group(1) + '\n\t\t\t\tset "cmd" "stopPDAVideo" ;', text)

    # the file list, as the Games window
    text = re.sub(r'(transition "DDLList2::rect" "[^"]*") "1 155 125 223"', r'\1 "12 150 128 254"', text)
    text = restyle(text, 'TextTitlePDA', rect='11, 130, 130, 14', forecolor=STEAM_ACCENT + ', 1')

    # the caption
    text = restyle(text, 'TextTitleTop1', rect='12, 3, 300, 14', textalign='0', forecolor=STEAM_TEXT + ', 1')
    text = restyle(text, 'TextTitleTop2', rect='370, 3, 220, 14', textalign='2', forecolor='0.533, 0.569, 0.502, 1')
    text = restyle(text, 'TextTitleObjectives', rect='12, 408, 180, 14', forecolor=STEAM_ACCENT + ', 1')
    text = restyle(text, 'TextTitleWeapons', forecolor=STEAM_ACCENT + ', 1')
    text = restyle(text, 'TextTitleItems', forecolor=STEAM_ACCENT + ', 1')

    # an objective's title in the middle of its 14 high bar
    for n in ('Obj0Title', 'Obj0Title2', 'Obj1Title', 'Obj2Title', 'ObjTitleNone', 'ObjTitleNone2'):
        if re.search(r'windowDef\s+%s\s*\{' % n, text):
            text = restyle(text, n, textaligny='3')

    text = re.sub(r'forecolor\s+0\.2, 0\.8, 0\.8, 1[^\n]*', 'forecolor\t' + STEAM_ACCENT + ', 1', text)

    # the objectives box and the strips are sunken panels of the frame; the text with a margin inside it
    text = text.replace('"0 417 240 480"', '"8 421 240 480"')
    for n in ('ObjBGTop', 'ObjBGBottom', 'ObjBGCorner'):
        text = restyle(text, n, visible='0')
    text = restyle(text, 'weaponStripBG', backcolor=STEAM_PANEL)
    text = text.replace('"TextTitleObjectives::foreColor" "1 1 1 ', '"TextTitleObjectives::foreColor" "%s ' % STEAM_ACCENT.replace(',', ''))

    # mail: a table with a header bar, the letter in a sunken box
    header = dict(backcolor=STEAM_BG, bordersize='1', bordercolor=STEAM_LIGHT, textalignx='4', textaligny='-1', forecolor=STEAM_TEXT + ', 1')
    # Doom's bank font sat at textaligny -6; these fonts need -1 to stay in the middle of a 15 high bar
    text = re.sub(r'(?i)textaligny\s+-6\b', 'textaligny\t-1', text)
    text = restyle(text, 'EmailTitleText', textaligny='-1', forecolor=STEAM_ACCENT + ', 1')
    text = restyle(text, 'EmailTitleUser', rect='121, 3, 321, 15', textaligny='-1', forecolor=STEAM_ACCENT + ', 1')
    for n in (1, 2, 3):
        text = restyle(text, 'DDEBorder%d' % n, **header)
        text = restyle(text, 'DDEBorder%da' % n, backcolor=STEAM_PANEL, bordersize='0')
    text = restyle(text, 'DDUBTitle', forecolor=STEAM_ACCENT + ', 1', bordersize='0', backcolor='0, 0, 0, 0')
    text = restyle(text, 'DDUBLine', backcolor=STEAM_PANEL, bordersize='1', bordercolor=STEAM_DARK)

    # the opening: no splash title, and the frame stays covered until Doom's windows and texts have slid in
    text = restyle(text, 'OpenTitle', visible='0')
    text = sub_once(text, 'onActivate {', 'onActivate {\n\t\tset "SteamCover::backcolor" "%s" ;\n\t\tset "SteamCover::visible" "1" ;\n\t\tresetTime "SteamCover" "0" ;' % STEAM_BG.replace(',', ''))
    end = text.rstrip().rfind('}')
    text = text[:end] + '''
	windowDef SteamCover {
		rect	0, 0, 640, 480
		backcolor	%s
		noevents	1
		notime	1
		onTime 700 {
			transition "SteamCover::backcolor" "%s" "%s" "450" ;
		}
		onTime 1160 {
			set "SteamCover::visible" "0" ;
		}
	}
''' % (STEAM_BG, STEAM_BG.replace(',', ''), STEAM_BG.replace(',', '').rsplit(' ', 1)[0] + ' 0') + text[end:]

    # another person's PDA has no video tab: no empty button
    text = restyle(text, 'SteamBtn3', visible='("gui::pda_personal" == 1)')

    # frames for what Doom's images framed
    text = restyle(text, 'WeapBox', backcolor=STEAM_PANEL, bordersize='1', bordercolor=STEAM_LIGHT)
    text = restyle(text, 'DDUserID', backcolor=STEAM_PANEL, bordersize='1', bordercolor=STEAM_DARK)
    for name in ('PDAUB2Play', 'PDAUB2Stop', 'DDUB2Play', 'DDUB2Stop'):
        text = restyle(text, name, bordersize='1', bordercolor=STEAM_LIGHT, textalign='1', textaligny='0')

    # the weapon strip's cells, Doom's images are gone
    for n in range(1, 13):        # 12: the fists' cell (add_fists)
        text = restyle(text, 'WeapIconBG%d' % n, bordersize='1', bordercolor=STEAM_DARK)
    return text



FISTS = ('FISTS', 'Fists', 'Bare hands, until something better turns up. Primary fire punches.')
FISTS_SHOWN = '("gui::weapon14" >= 1 || "gui::weapon15" >= 1)'      # weapon_hl2_fists, weapon_hl2_fists_hev


def add_fists(text, mod):
    """Doom's strip has a cell per weapon slot, all taken: a 12th cell at its end for the fists (weapon_hl2_fists and,
    with the suit, weapon_hl2_fists_hev), cloned from the Soul Cube's (slot 9, 40 wide), a 12th info panel, every
    cell's click script told about the new one, and the strip one scroll step longer"""
    # every click script lists cells and panels 1..11: add 12 (off) after 11
    for prop, off in (('Weap%d::visible', '"0"'), ('WeapIcon%d::weaponon', '"0"'),
                      ('WeapIconBG%d::backcolor', '"0.584 0.533 0.192 0"')):
        text = re.sub(r'(\n([ \t]*)set "%s" "[^"]*" ;[ \t]*)' % re.escape(prop % 11),
                      lambda m: m.group(1) + '\n' + m.group(2) + 'set "%s" %s ;' % (prop % 12, off), text)

    a, b = window_span(text, 'WeapIconBG9')
    cell = text[a:b]
    # in the clone, cell 9's entries become 12's and 12's (just added, off) become 9's
    for name in ('Weap', 'WeapIcon', 'WeapIconBG'):
        cell = cell.replace('"%s9::' % name, '"@@%s::' % name).replace('"%s12::' % name, '"%s9::' % name)
        cell = cell.replace('"@@%s::' % name, '"%s12::' % name)
    cell = re.sub(r'windowDef (WeapIconBG|WeapIcon|NoWeap)9\b', r'windowDef \g<1>12', cell)
    cell = re.sub(r'rect\s+754,1,40,40', 'rect\t797,1,40,40', cell, count=1)
    cell = cell.replace('("gui::weapon9" >= 1)', FISTS_SHOWN)
    cell = cell.replace('("gui::weapon9" == 0)', '("gui::weapon14" == 0 && "gui::weapon15" == 0)')
    cell = re.sub(r'set "TextWeapName::text" "[^"]*"', 'set "TextWeapName::text" "%s"' % FISTS[0], cell)
    image = '%s/wicon_14' % ASSETS
    size = Image.open(os.path.join(mod, image + '.tga')).size
    i = cell.index('windowDef WeapIcon12')
    cell = cell[:i] + set_icon(cell[i:], image, size)
    text = text[:b] + '\n\t\t\t' + cell + text[b:]

    a, b = window_span(text, 'Weap9')
    panel = text[a:b]
    panel = re.sub(r'windowDef (Weap|WeapIcon|WeapTitle|WeapText)9\b', r'windowDef \g<1>12', panel)
    panel = panel.replace('windowDef WeapIcon129Big', 'windowDef WeapIcon12Big')
    panel = re.sub(r'windowDef WeapIcon9Big', 'windowDef WeapIcon12Big', panel)
    i = panel.index('windowDef WeapIcon12Big')
    panel = panel[:i] + set_icon(panel[i:], image, size)
    i = panel.index('windowDef WeapTitle12')
    panel = panel[:i] + re.sub(r'text\s+"[^"]*"', 'text\t"%s"' % FISTS[1], panel[i:], count=1)
    i = panel.index('windowDef WeapText12')
    panel = panel[:i] + re.sub(r'text\s+"[^"]*"', 'text\t"%s"' % FISTS[2], panel[i:], count=1)
    text = text[:b] + '\n\t\t' + panel + text[b:]

    # the strip: 43 wider, one more scroll stop at -545 (Doom's last was -502, location 11)
    text = re.sub(r'(windowDef WeapStrip\s*\{\s*rect\s+0,1,)800(,44)', r'\g<1>843\2', text)
    text = text.replace('1 800 44"', '1 843 44"').replace('"0 1 793 44"', '"0 1 836 44"')
    a, b = window_span(text, 'weaponBtnRight')
    right = text[a:b]
    # the last stop (location 11) now steps on to 12 at -545; 12 stays
    m = re.search(r'if \("weaponBtnLeft::weaploc" == 11\) \{[^}]*\}', right)
    assert m, 'right button script'
    right = (right[:m.start()] + 'if ("weaponBtnLeft::weaploc" == 11) { localSound "guisounds_ping2" ; '
             'set "weapstrip::rect" "-545 1 843 44" ; set "weaponBtnLeft::weaploc" "12" ; }\n\t\t\t'
             'if ("weaponBtnLeft::weaploc" == 12) { localSound "guisounds_clickstatic2" ; '
             'set "weapstrip::rect" "-545 1 843 44" ; set "weaponBtnLeft::weaploc" "12" ; }' + right[m.end():])
    assert '"12" ;' in right, 'right button script'
    text = text[:a] + right + text[b:]
    a, b = window_span(text, 'weaponBtnLeft')
    left = text[a:b]
    m = re.search(r'\n([ \t]*)if \("weaponBtnLeft::weaploc" == 11\) \{', left)
    assert m, 'left button script'
    ind = m.group(1)
    left = left[:m.start()] + ('\n%sif ("weaponBtnLeft::weaploc" == 12) { \n%s\tlocalSound\t"guisounds_ping2" ;\n'
                               '%s\tset "weapstrip::rect" "-502 1 843 44" ;\n%s\tset "weaponBtnLeft::weaploc" "11" ;\n%s}'
                               % (ind, ind, ind, ind, ind)) + left[m.start():]
    text = text[:a] + left + text[b:]
    return text


def main(base, mod):
    text = None
    for p in sorted(glob.glob(os.path.join(base, 'pak*.pk4'))):
        z = zipfile.ZipFile(p)
        if 'guis/pda.gui' in z.namelist():
            text = z.read('guis/pda.gui').decode('latin1')
    for slot, (name, title, body, icon) in WEAPONS.items():
        image = '%s/wicon_%d' % (ASSETS, icon)
        size = Image.open(os.path.join(mod, image + '.tga')).size
        text = edit_window(text, 'WeapIcon%d' % slot, lambda b: re.sub(
            r'set "TextWeapName::text" "#str_\d+"', 'set "TextWeapName::text" "%s"' % name,
            set_icon(b, image, size)))


        def big(block):
            # the picture is the block's first window; Doom named slot 6's WeapIcon1Big by mistake
            m = re.search(r'(windowDef\s+WeapIcon\d+Big\s*\{[^}]*\})', block)
            return block[:m.start()] + set_icon(m.group(1), image, size) + block[m.end():]
        text = edit_window(text, 'Weap%d' % slot, big)
        text = edit_window(text, 'WeapTitle%d' % slot, lambda b: re.sub(r'text\s+"[^"]*"', 'text\t"%s"' % title, b, count=1))
        text = edit_window(text, 'WeapText%d' % slot, lambda b: re.sub(r'text\s+"[^"]*"', 'text\t"%s"' % body, b, count=1))
    # the crowbar sits where the flashlight was, and is owned from the start: the inventory's slot 0
    text = text.replace('"gui::weapon11"', '"gui::weapon0"')
    text = add_fists(text, mod)
    text = steam(text, mod)
    steam_scrollbar(mod)
    os.makedirs(os.path.join(mod, 'guis'), exist_ok=True)
    with open(os.path.join(mod, 'guis', 'pda.gui'), 'w', encoding='latin1', newline='') as f:
        f.write('// D3HL2: built by tools/build_pda.py from Doom 3\'s guis/pda.gui\n' + text)
    print('pda.gui')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
