"""Build d3hl2/guis/mainmenu.gui: Doom 3's main / pause menu redone in Half-Life 2's look.

Usage: build_menu.py <doom3 base dir> <hl2 game dir (game/hl2)> <mod dir>

Look (reference shots of HL2 at 1280x720, platform/resource/sourceschemebase.res, hl2/resource/*.res):
- main menu: the title over a list of white Verdana Bold 16 items at the left, 30 px apart, the last one at
  y 520; the hovered item dims to 201 grey; in game the frozen game shows behind (engine: "drawGame")
- dialogs: Frame.BgColor 160 160 160 128, title Verdana Bold 15 white, text Verdana 18 OffWhite 221,
  buttons with Border.Bright 200 / Border.Dark 40 edges, lists and entries on TransparentBlack, selection
  Orange 255 155 0
- New Game: three chapter thumbnails a page (chapters reached so far, g_hl2Chapters), Options: Difficulty,
  Keyboard, Mouse, Audio, Video tabs with OK / Cancel / Apply, Load Game / Save Game lists, Quit confirm
Everything underneath is Doom 3's: its cvars, key bindings, savegames and the engine's menu commands
(framework/Session_menu.cpp). Widgets that wait for OK / Apply use liveUpdate 0 and the group "hl2opt" (updateGroup on choiceDef, cvarGroup on sliderDef and editDef);
the engine's "cvarGroup write|read hl2opt" (D3HL2 patch) applies or reverts them.

Coordinates below are HL2's pixels at 720p; the GUI's 640x480 units are 2/3 of them (cstAnchor keeps the
aspect: the main menu sits at the left edge, dialogs at the centre).
Writes: guis/mainmenu.gui, def/hl2_chapters.def, fonts/english/hl2tahoma(b), hl2verdanab, hl2lucida, hl2sym,
guis/assets/hl2menu/*.tga (title, chapter thumbnails, widgets), sound/hl2_ui.sndshd.
"""
import io
import os
import struct
import subprocess
import sys
import re
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import make_d3font  # noqa: E402
import port_viewmodels  # noqa: E402

U = 2.0 / 3.0
# sourceschemebase.res on Windows: Default / DefaultBold / UiBold are Tahoma, MenuLarge (the main menu
# items) is Verdana Bold 16, ConsoleText Lucida Console 10 (the engine console, Console.cpp)
FONT = 'fonts/hl2tahoma'
FONTB = 'fonts/hl2tahomab'
FONT_MENU = 'fonts/hl2verdanab'
FONTS = 'fonts/hl2sym'
WHITE = '1, 1, 1, 1'
OFF = '0.871, 0.871, 0.871, 1'           # OffWhite 221
DULL = '0.745, 0.745, 0.745, 1'          # DullWhite 190
ARMED = '0.788, 0.788, 0.788, 1'         # a hovered main menu item, 201
ORANGE = '1, 0.608, 0, 1'
# Frame.BgColor is 160 160 160 128, but measured in HL2 (work/hl2_ref) a focused dialog lays ~60% of grey
# ~150 over the bright background map; over Doom's black space that reads dark and see-through, so the
# alpha is raised to give HL2's grey (~120-150 on screen)
FRAME_BG = '0.588, 0.588, 0.588, 0.8'
BRIGHT = '0.784, 0.784, 0.784, 0.769'    # Border.Bright 200 200 200 196
DARK = '0.157, 0.157, 0.157, 0.769'      # Border.Dark 40 40 40 196
ENTRY_BG = '0, 0, 0, 0.502'              # TransparentBlack
ASSETS = 'guis/assets/hl2menu'

# the campaign in order: chapter number -> map, name (Doom's map names)
CHAPTERS = [
    ('mars_city1', 'Mars City'), ('mc_underground', 'Mars City Underground'), ('mars_city2', 'Mars City'),
    ('admin', 'Administration'), ('alphalabs1', 'Alpha Labs - Sector 1'), ('alphalabs2', 'Alpha Labs - Sector 2'),
    ('alphalabs3', 'Alpha Labs - Sector 3'), ('alphalabs4', 'Alpha Labs - Sector 4'), ('enpro', 'EnPro Plant'),
    ('commoutside', 'Communications Transfer'), ('comm1', 'Communications'), ('recycling1', 'Monorail Skybridge'),
    ('recycling2', 'Recycling Sector 2'), ('monorail', 'Monorail'), ('delta1', 'Delta Labs - Level 1'),
    ('delta2a', 'Delta Labs - Level 2A'), ('delta2b', 'Delta Labs - Level 2B'), ('delta3', 'Delta Labs - Level 3'),
    ('delta4', 'Delta Labs - Level 4'), ('hell1', 'Hell'), ('delta5', 'Delta Complex'),
    ('cpu', 'Central Processing'), ('cpuboss', 'Central Server Banks'), ('site3', 'Site 3'),
    ('caverns1', 'Caverns Area 1'), ('caverns2', 'Caverns Area 2'), ('hellhole', 'Primary Excavation'),
]

# New Game from a chapter: HL2 loads a prepared save, here the player is given what Doom has handed out by then.
# The first map each weapon lies in (the maps' weapon_* entities; Mars City's armoury props don't count)
CHAPTER_WEAPONS = [('mc_underground', ['weapon_shotgun', 'weapon_machinegun']), ('admin', ['weapon_chaingun', 'weapon_handgrenade']),
                   ('alphalabs3', ['weapon_plasmagun']), ('commoutside', ['weapon_chainsaw']),
                   ('recycling1', ['weapon_rocketlauncher']), ('delta2a', ['weapon_bfg']), ('hell1', ['weapon_soulcube'])]
# a modest start for a weapon owned; the reserve, the first magazine reloads from it
CHAPTER_AMMO = {'weapon_shotgun': {'ammo_shells': 18}, 'weapon_machinegun': {'ammo_clip': 90, 'ammo_smg1_grenade': 1},
                'weapon_chaingun': {'ammo_belt': 60, 'ammo_ar2_altfire': 1}, 'weapon_handgrenade': {'ammo_grenades': 3},
                'weapon_plasmagun': {'ammo_cells': 6}, 'weapon_rocketlauncher': {'ammo_rockets': 3}, 'weapon_bfg': {'ammo_bfg': 12}}


def map_inventory(base, name):
    """what picking things up on a map puts in the inventory, as Doom gives it: item_pda's pda_name (GivePDA), item_videocd's
    video (GiveVideo), target_giveemail's email (GiveEmail); the map from the newest pak holding it"""
    text = None
    for pak in sorted(os.listdir(base), reverse=True):
        if pak.lower().endswith('.pk4'):
            z = zipfile.ZipFile(os.path.join(base, pak))
            if 'maps/game/%s.map' % name in z.namelist():
                text = z.read('maps/game/%s.map' % name).decode('latin1')
                break
    pdas, videos, emails = [], [], []
    if text is None:
        return pdas, videos, emails
    for block in re.split(r'\n// entity \d+\n', text):
        kv = dict(re.findall(r'^"([^"]*)" "([^"]*)"$', block, re.M))
        cls = kv.get('classname', '')
        if cls == 'item_pda' and kv.get('pda_name'):
            pdas.append(kv['pda_name'])
        elif cls == 'item_videocd' and kv.get('video'):
            videos.append(kv['video'])
        elif cls == 'target_giveemail' and kv.get('email'):
            emails.append(kv['email'])
    return pdas, videos, emails


def chapter_loadouts(base):
    """def keys "loadout_<map>_<key>": set on the player's spawnArgs for a game started on that map (Player.cpp); with the
    weapons, what the maps before it hand out: their PDAs (audio logs and emails come with them), video discs and emails
    (user 2026-11-15: a chapter start had the weapons but none of the discs and PDAs), as idInventory::RestoreInventory
    reads them (pdas / pda_N, videos / video_N, emails / email_N). The personal PDA comes with its video (marine_sop)."""
    lines = []
    pdas, videos, emails = ['personal'], ['marine_sop'], []
    weapons = ['weapon_fists', 'weapon_pistol', 'weapon_flashlight', 'weapon_pda']
    first = dict(CHAPTER_WEAPONS)
    prev = CHAPTERS[0][0]
    for m, _ in CHAPTERS[1:]:
        got = map_inventory(base, prev)
        for have, new in zip((pdas, videos, emails), got):
            have += [x for x in new if x not in have]
        prev = m
        weapons += first.get(m, [])
        keys = {'weapon': ','.join(weapons), 'armor': 25 if len(weapons) < 7 else 50, 'ammo_bullets': 72,
                'current_weapon': 3 if 'weapon_machinegun' in weapons else 1}
        for w in weapons:
            keys.update(CHAPTER_AMMO.get(w, {}))
        for key, have in (('pda', pdas), ('video', videos), ('email', emails)):
            keys[key + 's'] = len(have)
            keys.update(('%s_%d' % (key, i), v) for i, v in enumerate(have))
        lines += ['\t"loadout_game/%s_%s"\t"%s"\n' % (m, k, v) for k, v in keys.items()]
    return ''.join(lines)


# Keyboard tab: section, (label, Doom bind)
BINDS = [
    ('MOVEMENT', [('Move forward', '_forward'), ('Move back', '_back'), ('Move left (strafe)', '_moveLeft'),
                  ('Move right (strafe)', '_moveRight'), ('Sprint (Move Quickly)', '_speed'), ('Walk (Move Slowly)', '_button6'), ('Jump', '_moveUp'),
                  ('Duck', '_moveDown'), ('Turn left', '_left'), ('Turn right', '_right'),
                  ('Look up', '_lookUp'), ('Look down', '_lookDown')]),
    ('COMBAT', [('Primary attack', '_attack'), ('Secondary attack', '_button5'), ('Reload weapon', '_impulse13'),
                ('Flashlight', '_impulse11'), ('Next weapon', '_impulse14'), ('Previous weapon', '_impulse15'),
                ('Weapon category 1', '_impulse0'), ('Weapon category 2', '_impulse1'),
                ('Weapon category 3', '_impulse2'), ('Weapon category 4', '_impulse3'),
                ('Weapon category 5', '_impulse4'), ('Weapon category 6', '_impulse5')]),
    ('MISCELLANEOUS', [('PDA', '_impulse19'), ('Quick save', 'savegame quick'), ('Quick load', 'loadgame quick'),
                       ('Take screen shot', 'screenshot')]),
]


def u(px):
    v = round(px * U, 2)
    return ('%g' % v)


def ts(px):
    """textscale for a font whose cell is px tall at 720p (make_d3font: tall T units -> T / 48)"""
    return '%g' % round(px * U / 48.0, 4)


def rect(x, y, w, h):
    return 'rect\t\t%s, %s, %s, %s' % (u(x), u(y), u(w), u(h))


def W(name, *props, kids=(), kind='windowDef'):
    out = ['%s %s {' % (kind, name)]
    for p in props:
        if p:
            out += ['\t' + line for line in p.split('\n')]
    for k in kids:
        if k:
            out += ['\t' + line for line in k.split('\n')]
    out.append('}')
    return '\n'.join(out)


def ev(name, *stmts):
    return name + ' {\n' + '\n'.join('\t' + s for s in stmts if s) + '\n}'


def click():
    # "play" through the session: localSound plays into the game's sound world, which the menu does not hear
    return 'set "cmd" "play hl2_ui_click" ;\nset "gui::ui_pressed" "1" ;'


DIRTY = 'set "gui::opt_dirty" "1" ;'


def rollover():
    return 'set "cmd" "play hl2_ui_rollover" ;'


# --------------------------------------------------------------------------------------------- widgets

def text(name, x, y, w, h, s, px=18, bold=False, color=OFF, align=0, props=()):
    return W(name, rect(x, y, w, h), 'text\t\t"%s"' % s, 'font\t\t"%s"' % (FONTB if bold else FONT),
             'textscale\t%s' % ts(px), 'textalign\t%d' % align, 'forecolor\t%s' % color, 'noevents\t1',
             'noclip\t1', *props)      # the box is the line height: tails of p, g, y hang below it


PX = '"gui::hl2_px"'


def bevel(name, w, h, raised=True, top=True, bottom=True):
    """1 px edges inside a w x h window: Border.Bright top / left, Border.Dark bottom / right (sunken: swapped)"""
    a, b = (BRIGHT, DARK) if raised else (DARK, BRIGHT)
    # one screen pixel at any resolution (gui::hl2_px, the engine sets it): a fixed 720p size fell between the
    # pixels at low resolutions and the lines broke up
    return '\n'.join(
        ([W(name + 'T', 'rect\t\t0, 0, %s, %s' % (u(w), PX), 'backcolor\t' + a, 'noevents\t1')] if top else []) +
        [W(name + 'L', 'rect\t\t0, 0, %s, %s' % (PX, u(h)), 'backcolor\t' + a, 'noevents\t1')] +
        ([W(name + 'B', 'rect\t\t0, %s - %s, %s, %s' % (u(h), PX, u(w), PX), 'backcolor\t' + b, 'noevents\t1')] if bottom else []) +
        [W(name + 'R', 'rect\t\t%s - %s, 0, %s, %s' % (u(w), PX, PX, u(h)), 'backcolor\t' + b, 'noevents\t1')])


def button(name, x, y, w, h, label, actions, visible=None, px=17):
    return W(name, rect(x, y, w, h), 'text\t\t"%s"' % label, 'font\t\t"%s"' % FONT, 'textscale\t%s' % ts(px),
             'textalignx\t%s' % u(6), 'textaligny\t%s' % u(2), 'forecolor\t' + OFF,
             'visible\t' + visible if visible else '',
             ev('onMouseEnter', 'set "%s::forecolor" "1 1 1 1" ;' % name, rollover()),
             ev('onMouseExit', 'set "%s::forecolor" "%s" ;' % (name, OFF.replace(',', ''))),
             ev('onAction', click(), *actions),
             kids=[bevel(name + 'Bev', w, h)])


def frame(name, w, h, title, visible, kids, close_actions, closable=True):
    """an HL2 Frame centred on the screen: translucent grey, bold title, close box. The 640 units span the 4:3
    middle of the screen (960 px at 720p): centred on the virtual centre 320, 240. A title "gui::..." is the
    gui state, shown as it is"""
    close = W(name + 'Close', rect(w - 20, 8, 12, 12), 'background\t"%s/close"' % ASSETS,
              'matcolor\t' + DULL,
              ev('onMouseEnter', 'set "%sClose::matcolor" "1 1 1 1" ;' % name),
              ev('onMouseExit', 'set "%sClose::matcolor" "%s" ;' % (name, DULL.replace(',', ''))),
              ev('onAction', click(), *close_actions)) if closable else None
    return W(name, 'rect\t\t%g, %g, %s, %s' % (320 - w * U / 2, 240 - h * U / 2, u(w), u(h)),
             'backcolor\t' + FRAME_BG, 'visible\t' + visible, 'cstAnchor\t4',
             kids=[text(name + 'Title', 15, 9, w - 60, 16, title if title.startswith('gui::') else title.upper(),
                        px=13, bold=True, color=WHITE), close] + list(kids))


def icon(name, x, y, w, h, image, color=WHITE, visible=None):
    """a symbol image (guis/assets/hl2menu/sym_<image>, widget_images): Doom placed the hl2sym font glyphs
    unreliably (the tick fell below and right of its box)"""
    return W(name, rect(x, y, w, h), 'background\t"%s/sym_%s"' % (ASSETS, image), 'matcolor\t' + color,
             'visible\t' + visible if visible else '', 'noevents\t1')


def sunken_box(name, x, y, w, h, kids=(), props=()):
    return W(name, rect(x, y, w, h), 'backcolor\t' + ENTRY_BG, *props, kids=[bevel(name + 'Bev', w, h, False)] + list(kids))


def checkbox(name, x, y, label, cvar, values='0;1', w=200):
    """CheckButton: a sunken box with a tick, the label right of it; a choiceDef on the cvar ("a" = the tick)"""
    return W(name, rect(x, y, w, 16), 'noevents\t0', kids=[
        sunken_box(name + 'Box', 0, 2, 13, 13),
        # "z" has no glyph in hl2sym: the unticked box (a blank choice would be dropped by the parser). The tick
        # glyph is placed by measurement: drawn at the text origin it sat 4 px right and 2.5 px low of the box
        # (an image can't follow the choice: Doom resolves "window::var" only for windows already attached)
        W(name + 'Choice', rect(0, 0, w, 16), 'choices\t"z;a"', 'values\t"%s"' % values, 'cvar\t\t"%s"' % cvar,
          'choiceType\t1', 'liveUpdate\t0', 'updateGroup\thl2opt', 'font\t\t"%s"' % FONTS, 'textscale\t%s' % ts(13),
          'textalignx\t%s' % u(-3), 'textaligny\t%s' % u(-2.5), 'forecolor\t' + WHITE,
          ev('onAction', click(), DIRTY), kind='choiceDef'),
        text(name + 'Label', 20, 0, w - 20, 16, label, px=17)])


DROPDOWNS = []          # combos waiting for their list (dropdown_lists), in the coordinates of their parent
DD_ROW = 17


def combo(name, x, y, w, cvar, choices, values=None, group='hl2opt', extra=()):
    """ComboBox: a sunken entry and an arrow; a click opens the list (dropdown_lists). Doom has no such widget:
    the choiceDef only shows the choice and holds the cvar until Apply, a list row sets its gui state"""
    dd = len(DROPDOWNS) + 1 + DD_DONE[0]
    props = ['choices\t"%s"' % choices, 'cvar\t\t"%s"' % cvar, 'liveUpdate\t0', 'updateGroup\t%s' % group,
             'font\t\t"%s"' % FONT, 'textscale\t%s' % ts(17), 'textalignx\t%s' % u(4), 'textaligny\t%s' % u(1),
             'forecolor\t' + OFF, 'noevents\t1']
    props.insert(1, 'choiceType\t%d' % (1 if values else 0))
    if values:
        props.insert(1, 'values\t"%s"' % values)
    labels = choices.split(';')
    DROPDOWNS.append((name, x, y, w, dd, cvar, labels, values.split(';') if values else [str(k) for k in range(len(labels))],
                      list(extra)))
    return W(name, rect(x, y, w, 21), kids=[
        sunken_box(name + 'Box', 0, 0, w, 21),
        icon(name + 'Arrow', w - 17, 4, 13, 13, 'down', color=DULL),
        W(name + 'Choice', rect(0, 0, w, 21), *props, kind='choiceDef'),
        W(name + 'Open', rect(0, 0, w, 21),
          ev('onAction', click(), 'if ("gui::dd_open" == %d) {' % dd, '\tset "gui::dd_open" "0" ;', '} else {',
             '\tset "gui::dd_open" "%d" ;' % dd, '}'))])


DD_DONE = [0]


def dropdown_lists(ox, oy, fw, fh):
    """the open lists, last in the frame so they lie over everything; ox, oy: the combos' parent in the frame.
    A click beside a list closes it."""
    out = []
    for name, x, y, w, dd, cvar, labels, values, extra in DROPDOWNS:
        on = '("gui::dd_open" == %d)' % dd
        rows = []
        for k, (label, value) in enumerate(zip(labels, values)):
            row = '%sRow%d' % (name, k)
            rows.append(W(row, rect(2, 2 + k * DD_ROW, w - 4, DD_ROW), 'text\t\t"%s"' % label, 'font\t\t"%s"' % FONT,
                          'textscale\t%s' % ts(15), 'textalignx\t%s' % u(4), 'textaligny\t0',
                          'forecolor\t' + OFF, 'backcolor\t0, 0, 0, 0',
                          ev('onMouseEnter', 'set "%s::backcolor" "1 0.608 0 1" ;' % row,
                             'set "%s::forecolor" "0 0 0 1" ;' % row, rollover()),
                          ev('onMouseExit', 'set "%s::backcolor" "0 0 0 0" ;' % row,
                             'set "%s::forecolor" "%s" ;' % (row, OFF.replace(',', ''))),
                          ev('onAction', click(), DIRTY, 'set "gui::%s" "%s" ;' % (cvar, value),
                             'set "gui::dd_open" "0" ;', *extra)))
        out.append(W(name + 'Catch', rect(0, 0, fw, fh), 'visible\t' + on, ev('onAction', 'set "gui::dd_open" "0" ;')))
        out.append(W(name + 'List', rect(ox + x, oy + y + 21, w, 4 + DD_ROW * len(labels)), 'backcolor\t0.22, 0.22, 0.22, 1',
                     'visible\t' + on, kids=[bevel(name + 'ListBev', w, 4 + DD_ROW * len(labels))] + rows))
    DD_DONE[0] += len(DROPDOWNS)
    DROPDOWNS.clear()
    return out


def slider(name, x, y, w, cvar, low, high, step, labels=('Low', 'High'), group='hl2opt'):
    """Slider: a dark track with ticks, the grey nob; "Low" / "High" under the ends"""
    return W(name, rect(x, y, w, 30), kids=[
        W(name + 'Track', rect(0, 0, w, 18), 'background\t"%s/slider_track"' % ASSETS, 'matcolor\t1, 1, 1, 1',
          'noevents\t1'),
        W(name + 'Slider', rect(0, 0, w, 18), 'low\t\t%g' % low, 'high\t\t%g' % high, 'step\t\t%g' % step,
          'cvar\t\t"%s"' % cvar, 'liveUpdate\t0', 'cvarGroup\t%s' % group,
          'thumbShader\t"%s/slider_thumb"' % ASSETS, 'matcolor\t1, 1, 1, 1', 'forecolor\t' + WHITE,
          kind='sliderDef'),
        text(name + 'Low', 0, 17, 60, 16, labels[0], px=13, color=DULL),
        text(name + 'High', w - 60, 17, 60, 16, labels[1], px=13, color=DULL, align=2)])


def value_box(name, x, y, w, cvar):
    return W(name, rect(x, y, w, 21), kids=[
        sunken_box(name + 'Box', 0, 0, w, 21),
        # shows the slider's gui state: an editDef on the same cvar wrote its old text over the slider on Apply
        W(name + 'Text', rect(0, 0, w, 21), 'text\t\t"gui::%s"' % cvar, 'font\t\t"%s"' % FONT, 'textscale\t%s' % ts(13),
          'textalignx\t%s' % u(4), 'textaligny\t%s' % u(1), 'forecolor\t' + OFF, 'noevents\t1')])


def radio(name, x, y, label, desc, state, value):
    on = '("gui::%s" == %d)' % (state, value)
    return W(name, rect(x, y, 470, 40), ev('onAction', click(), DIRTY, 'set "gui::%s" "%d" ;' % (state, value)), kids=[
        icon(name + 'Ring', 0, 2, 13, 13, 'ring', color=DULL),
        icon(name + 'Dot', 0, 2, 13, 13, 'dot', visible=on),
        text(name + 'Label', 18, 0, 380, 16, label, px=17,
             props=['forecolor\t%s' % ', '.join(['0.871 + 0.129 * ' + on] * 3 + ['1'])]),
        text(name + 'Desc', 24, 18, 440, 16, desc, px=17)])


def line(name, x, y, w, color=BRIGHT):
    return W(name, 'rect\t\t%s, %s, %s, %s' % (u(x), u(y), u(w), PX), 'backcolor\t' + color, 'noevents\t1')


# --------------------------------------------------------------------------------------------- dialogs

DIALOGS = ('newgame', 'load', 'save', 'options', 'quit', 'advanced', 'overwrite', 'credits')

# Credits (user 2026-11-13; HL2's menu has none, its credits roll at the end): who did what, then thanks and the legal
# lines. Full notices stay in the README. Rows: (name, role) or (section heading, None) or ('', None) for a gap
CREDITS = [
    ('HALF-DOOM 3', None),
    ('Foxie117', 'Lead development, token burner'),
    ('Rikeros', 'Idea, testing'),
    ('AkaiHan', 'Testing'),
    ('', None),
    ('MADE WITH', None),
    ('dhewm3', 'Daniel Gibson and contributors (GPL)'),
    ('Claude Code', 'Anthropic: code written with it'),
    ('', None),
    # Gordon's body (tools/build_freeman.py): the addon's own credits, as thirdparty/freeman/CREDITS.txt
    ('GORDON FREEMAN MODEL', None),
    ('Sirgibsalot', 'Enhanced Survivor Gordon Freeman'),
    ('Gordon Freakman', 'Rebuilt head and glasses'),
    ('Marphy Black', 'Original release'),
    ('Romka', 'HEV suit'),
    ('Valve, Taito', 'Base model and textures'),
    ('Dark Interval', 'HEV MK5 helmet'),
    ('Crowbar Collective', 'Black Mesa HEV, scientist'),
    ('', None),
    ('LEGAL', None),
    ('DOOM 3 (c) id Software LLC, a ZeniMax Media company.', ''),
    ('Half-Life 2 (c) Valve Corporation.', ''),
    ('A free fan project, not made or endorsed by them.', ''),
    ('Built from your own copies of DOOM 3 and Half-Life 2.', ''),
]


def open_dialog(which, *extra):
    return [('set "gui::dlg_%s" "%d" ;' % (d, int(d == which))) for d in DIALOGS] + list(extra)


def close_dialogs():
    return ['set "gui::dlg_%s" "0" ;' % d for d in DIALOGS] + ['set "gui::dd_open" "0" ;']


def main_menu():
    """the game menu: title + items, bottom item at y 520 px; in game RESUME GAME and SAVE GAME too"""
    items = [('Resume', 'RESUME GAME', ['set "cmd" "close" ;'], 'ingame'),
             ('NewGame', 'NEW GAME', open_dialog('newgame', 'set "gui::ng_page" "0" ;', 'set "gui::ng_sel" "1" ;'), 'all'),
             ('LoadGame', 'LOAD GAME', open_dialog('load'), 'all'),
             ('SaveGame', 'SAVE GAME', open_dialog('save'), 'ingame'),
             ('Options', 'OPTIONS', open_dialog('options', 'set "gui::opt_tab" "0" ;', 'set "gui::opt_dirty" "0" ;',
                                                'set "gui::opt_skill" "gui::skill" ;',
                                                'set "cmd" "cvarGroup read hl2opt" ;'), 'all'),
             ('Credits', 'CREDITS', open_dialog('credits', 'set "gui::cr_scroll" "0" ;'), 'all'),
             ('Quit', 'QUIT', open_dialog('quit'), 'all')]
    n_in = len(items)
    n_main = sum(1 for i in items if i[3] == 'all')
    out = []
    k_in = k_main = 0
    for key, label, actions, when in items:
        y_in = 520 - (n_in - 1 - k_in) * 30
        y_main = 520 - (n_main - 1 - k_main) * 30
        k_in += 1
        if when == 'all':
            k_main += 1
        # y in units: main-menu position, moved when in game
        y = '%s + ("gui::inGame" != 0) * %s' % (u(y_main - 3), u(y_in - y_main))
        vis = '("gui::inGame" != 0)' if when == 'ingame' else '1'
        name = 'MM' + key
        out.append(W(name, 'rect\t\t%s, %s, %s, %s' % (u(79), y, u(220), u(18)), 'text\t\t"%s"' % label,
                     'font\t\t"%s"' % FONT_MENU, 'textscale\t%s' % ts(14), 'forecolor\t' + WHITE, 'visible\t' + vis,
                     'cstAnchor\t3',
                     ev('onMouseEnter', 'set "%s::forecolor" "%s" ;' % (name, ARMED.replace(',', '')),
                        rollover()),
                     ev('onMouseExit', 'set "%s::forecolor" "1 1 1 1" ;' % name),
                     ev('onAction', click(), *actions)))
    # the title, 73 px above the first item (HL2: title 302, first item 375)
    first_main = 520 - (n_main - 1) * 30
    first_in = 520 - (n_in - 1) * 30
    ty = '%s + ("gui::inGame" != 0) * %s' % (u(first_main - 73), u(first_in - first_main))
    out.insert(0, W('MMTitle', 'rect\t\t%s, %s, %s, %s' % (u(78), ty, u(LOGO_W), u(LOGO_H)),
                    'background\t"%s/title"' % ASSETS,
                    # HL2 dims its title while a dialog is open
                    'matcolor\t1, 1, 1, 1 - 0.45 * (%s)' % ' || '.join('"gui::dlg_%s"' % d for d in DIALOGS),
                    'noevents\t1', 'cstAnchor\t3'))
    return out


def new_game_dialog():
    """CNewGameDialog: three chapters a page, the selected one framed in orange; More > / < Back. Chapters not reached
    yet stay in the list as HL2's disabled panels: grey number and frame, no name, the picture at half alpha"""
    w, h = 600, 294
    kids = [line('NGTop', 23, 33, 550, BRIGHT), line('NGBottom', 23, 236, 550, BRIGHT)]
    pages = (len(CHAPTERS) + 2) // 3
    for i, (m, title) in enumerate(CHAPTERS, start=1):
        slot = (i - 1) % 3
        page = (i - 1) // 3
        x = 31 + slot * 184
        vis = '("gui::ng_page" == %d)' % page
        sel = '("gui::ng_sel" == %d)' % i
        open_ = '("gui::hl2_chapters" >= %d)' % i
        col = '1, 1 - 0.392 * %s, 1 - %s, 1' % (sel, sel)
        grey = '0.25 + 0.75 * %s' % open_         # NewGame.DisabledColor 128 128 128 196
        num_col = '%s, %s, %s, 0.77 + 0.23 * %s' % (
            '( %s ) * ( %s )' % (grey, '1'), '( %s ) * ( 1 - 0.392 * %s )' % (grey, sel),
            '( %s ) * ( 1 - %s )' % (grey, sel), open_)
        name = 'NGCh%d' % i
        kids.append(W(name, rect(x, 49, 168, 152), 'visible\t' + vis,
                      ev('onAction', 'if ("gui::hl2_chapters" >= %d) {' % i, '\t' + click(),
                         '\tset "gui::ng_sel" "%d" ;' % i, '}'), kids=[
                          text(name + 'Num', 0, 0, 168, 14, 'CHAPTER %d' % i, px=13, bold=True,
                               props=['forecolor\t' + num_col]),
                          text(name + 'Name', 0, 16, 168, 14, title.upper(), px=13 if len(title) <= 18 else 11, bold=True,
                               props=['forecolor\t' + col.rsplit(',', 1)[0] + ', ' + open_]),
                          W(name + 'Frame', rect(0, 33, 168, 105), 'backcolor\t%s, %s, %s, %s' % (
                              '%s + 0.5 * ( 1 - %s )' % (sel, open_), '0.608 * %s + 0.5 * ( 1 - %s )' % (sel, open_),
                              '0.5 * ( 1 - %s )' % open_, '1 - 0.23 * ( 1 - %s )' % open_), 'noevents\t1'),
                          W(name + 'Shot', rect(8, 41, 152, 89), 'background\t"%s/chapter_%s"' % (ASSETS, m),
                            'matcolor\t1, 1, 1, 0.5 + 0.5 * %s' % open_, 'noevents\t1')]))
    page_sets = ['if ("gui::ng_page" == %d) { set "gui::ng_page" "%d" ; }' % (p, p + 1) for p in range(pages - 1)]
    back_sets = ['if ("gui::ng_page" == %d) { set "gui::ng_page" "%d" ; }' % (p, p - 1) for p in range(1, pages)]
    # Doom's "if" runs every matching branch in order: page changes from the last page down so one step is taken
    kids.append(button('NGMore', 500, 199, 72, 24, 'More >', list(reversed(page_sets)),
                       visible='("gui::ng_page" < %d)' % (pages - 1)))
    kids.append(button('NGBack', 23, 199, 72, 24, '< Back', back_sets, visible='("gui::ng_page" > 0)'))
    start = ['if ("gui::ng_sel" == %d) { set "cmd" "startGame game/%s" ; }' % (i, m)
             for i, (m, _) in enumerate(CHAPTERS, start=1)]
    kids.append(button('NGStart', 351, 252, 136, 24, 'Start new game', close_dialogs() + start))
    kids.append(button('NGCancel', 500, 252, 72, 24, 'Cancel', close_dialogs()))
    return frame('DlgNewGame', w, h, 'New Game', '"gui::dlg_newgame"', kids, close_dialogs())


def save_list(prefix, w, h, list_h):
    """the savegame list (engine: loadgame_item_N "name<tab>date<tab>time", loadgame_sel_0) and the shot"""
    return [
        sunken_box(prefix + 'ListBox', 14, 52, 300, list_h),
        W(prefix + 'List', rect(16, 54, 296, list_h - 4), 'listName\t"loadGame"',
          'tabstops\t"2, %s, %s"' % (u(152), u(236)),
          'font\t\t"%s"' % FONT, 'textscale\t%s' % ts(15), 'forecolor\t' + OFF, 'hovercolor\t' + WHITE,
          'rowHeight\t%s' % u(20), 'selectedBlack\t1', 'bordercolor\t1, 0.608, 0, 1',  # ListPanel.Selected*
          ev('onAction', click(), 'set "cmd" "updateSaveGameInfo" ;'),
          ev('onEnter', 'set "cmd" "%s" ;' % ('loadGame' if prefix == 'LG' else 'saveGame')), kind='listDef'),
        sunken_box(prefix + 'ShotBox', 324, 52, 162, 124),
        W(prefix + 'Shot', rect(325, 53, 160, 122), 'background\t"gui::loadgame_shot"', 'matcolor\t1, 1, 1, 1',
          'visible\t("gui::loadgame_sel_0" >= 0)', 'noevents\t1'),
        text(prefix + 'Name', 324, 182, 170, 14, 'gui::saveGameName', px=15, bold=True, color=WHITE,
             props=['visible\t("gui::loadgame_sel_0" >= 0)']),
        text(prefix + 'Date', 324, 198, 170, 14, 'gui::saveGameDate', px=15,
             props=['visible\t("gui::loadgame_sel_0" >= 0)']),
        text(prefix + 'Time', 324, 214, 170, 14, 'gui::saveGameTime', px=15,
             props=['visible\t("gui::loadgame_sel_0" >= 0)']),
    ]


def load_dialog():
    w, h = 500, 400
    kids = [text('LGHint', 14, 28, 470, 14, "Select a saved game in the list below, then click 'Load game'.", px=16)]
    kids += save_list('LG', w, h, h - 102)
    kids.append(button('LGDelete', 14, h - 40, 82, 24, 'Delete', ['set "cmd" "deleteGame" ;'],
                       visible='("gui::loadgame_sel_0" >= 0)'))
    kids.append(button('LGLoad', w - 186, h - 40, 90, 24, 'Load game', close_dialogs() + ['set "cmd" "loadGame" ;'],
                       visible='("gui::loadgame_sel_0" >= 0)'))
    kids.append(button('LGCancel', w - 86, h - 40, 72, 24, 'Cancel', close_dialogs()))
    return frame('DlgLoad', w, h, 'Load Game', '"gui::dlg_load"', kids, close_dialogs())


def save_dialog():
    w, h = 500, 400
    kids = [text('SGHint', 14, 28, 470, 14, 'Type a name for the saved game, or pick one to overwrite.', px=16)]
    kids += save_list('SG', w, h, h - 132)
    kids.append(text('SGNameLabel', 14, h - 64, 80, 16, 'Name:', px=17))
    kids.append(W('SGNameField', rect(64, h - 67, 250, 21), kids=[
        sunken_box('SGNameBox', 0, 0, 250, 21),
        W('SGNameEdit', rect(0, 0, 250, 21), 'text\t\t"gui::saveGameName"', 'maxchars\t32', 'font\t\t"%s"' % FONT,
          'textscale\t%s' % ts(17), 'textalignx\t%s' % u(4), 'textaligny\t%s' % u(1), 'forecolor\t' + OFF,
          ev('onEnter', click(), 'set "cmd" "saveGame" ;'), kind='editDef')]))
    kids.append(button('SGDelete', 14, h - 40, 82, 24, 'Delete', ['set "cmd" "deleteGame" ;'],
                       visible='("gui::loadgame_sel_0" >= 0)'))
    kids.append(button('SGSave', w - 172, h - 40, 76, 24, 'Save', ['set "cmd" "saveGame" ;']))
    kids.append(button('SGCancel', w - 86, h - 40, 72, 24, 'Cancel', close_dialogs()))
    return frame('DlgSave', w, h, 'Save Game', '"gui::dlg_save"', kids, close_dialogs())


def overwrite_dialog():
    w, h = 360, 120
    kids = [text('OWText', 20, 36, 320, 16, 'A saved game with this name already exists.', px=17),
            text('OWText2', 20, 54, 320, 16, 'Do you want to overwrite it?', px=17),
            button('OWYes', w - 172, h - 36, 76, 24, 'Overwrite', ['set "gui::dlg_overwrite" "0" ;',
                                                                   'set "cmd" "saveGame 1" ;']),
            button('OWNo', w - 86, h - 36, 72, 24, 'Cancel', ['set "gui::dlg_overwrite" "0" ;'])]
    return frame('DlgOverwrite', w, h, 'Save Game', '"gui::dlg_overwrite"', kids, ['set "gui::dlg_overwrite" "0" ;'])


def credits_dialog():
    """a Frame with the credits in a sunken box: names bold at the left, their part at the right; a section heading
    bold white across; legal lines (role '') in the dull grey across"""
    # the list scrolls (user 2026-11-16) as the key list does: a row at a time, arrows, the slider, the wheel
    w, h, row = 480, 380, 19
    box_w, box_h = w - 28, h - 80
    shown = (box_h - 12) // row
    global CR_MAX_SCROLL
    CR_MAX_SCROLL = max(0, len(CREDITS) - shown)
    rows = []
    for k, (name, role) in enumerate(CREDITS):
        if role is None and name:
            cells = [text('CRHead%d' % k, 0, 0, 410, 16, name, px=15, bold=True, color=WHITE)]
        elif role == '':
            cells = [text('CRLegal%d' % k, 0, 0, 410, 16, name, px=15, color=DULL)]
        elif role:
            cells = [text('CRName%d' % k, 8, 0, 150, 16, name, px=16, bold=True),
                     text('CRRole%d' % k, 162, 0, 250, 16, role, px=16)]
        else:
            continue
        vis = '(%d >= "gui::cr_scroll" && %d < "gui::cr_scroll" + %d)' % (k, k, shown)
        rows.append(W('CRRow%d' % k, 'rect\t\t%s, %s - "gui::cr_scroll" * %s, %s, %s' % (
                          u(10), u(8 + k * row), u(row), u(412), u(row)), 'visible\t' + vis, 'noevents\t1', kids=cells))
    if CR_MAX_SCROLL:
        down = ['if ("gui::cr_scroll" == %d) { set "gui::cr_scroll" "%d" ; }' % (s, s + 1)
                for s in reversed(range(CR_MAX_SCROLL))]
        up = ['if ("gui::cr_scroll" == %d) { set "gui::cr_scroll" "%d" ; }' % (s, s - 1)
              for s in range(1, CR_MAX_SCROLL + 1)]
        bar_x, bar_top, bar_bottom = box_w - 19, 2, box_h - 2
        track_h = bar_bottom - bar_top - 36
        thumb_h = max(16, round(track_h * shown / len(CREDITS)))
        rows += [W('CRTrack', rect(bar_x, bar_top + 18, 17, track_h), 'backcolor\t0, 0, 0, 0.35', 'noevents\t1'),
                 W('CRThumb', 'rect\t\t%s, %s + "gui::cr_scroll" * %s, %s, %s' % (
                     u(bar_x), u(bar_top + 18), u((track_h - thumb_h) / CR_MAX_SCROLL), u(17), u(thumb_h)),
                   'backcolor\t1, 1, 1, 0.25', 'noevents\t1', kids=[bevel('CRThumbBev', 17, thumb_h)]),
                 W('CRUp', rect(bar_x, bar_top, 17, 18), ev('onAction', click(), *up),
                   kids=[icon('CRUpArrow', 3, 4, 11, 11, 'up'), bevel('CRUpBev', 17, 18)]),
                 W('CRDown', rect(bar_x, bar_bottom - 18, 17, 18), ev('onAction', click(), *down),
                   kids=[icon('CRDownArrow', 3, 4, 11, 11, 'down'), bevel('CRDownBev', 17, 18)])]
    kids = [sunken_box('CRBox', 14, 32, box_w, box_h, kids=rows),
            button('CRClose', w - 86, h - 38, 72, 24, 'Close', close_dialogs())]
    return frame('DlgCredits', w, h, 'Credits', '"gui::dlg_credits"', kids, close_dialogs())


def quit_dialog():
    """QueryBox "Quit game" / "Are you sure you want to quit?" (GameUI_QuitConfirmationTitle / Text)"""
    # in a game Doom also leaves to its main menu ("disconnect"): the box asks which, the main menu first
    w, h = 400, 110
    out, inside = '("gui::inGame" == 0)', '("gui::inGame" != 0)'
    kids = [text('QTText', 20, 38, 360, 16, 'Are you sure you want to quit?', px=17, props=['visible\t' + out]),
            text('QTTextIn', 20, 38, 360, 16, 'Quit to the main menu, or quit the game?', px=17,
                 props=['visible\t' + inside]),
            button('QTMenu', w - 288, h - 36, 100, 24, 'Main menu', close_dialogs() + ['set "cmd" "exec disconnect" ;'],
                   visible=inside),
            button('QTYes', w - 182, h - 36, 86, 24, 'Quit game', ['set "cmd" "quit" ;']),
            button('QTNo', w - 86, h - 36, 72, 24, 'Cancel', close_dialogs())]
    return frame('DlgQuit', w, h, 'Quit game', '"gui::dlg_quit"', kids, close_dialogs())


# Options --------------------------------------------------------------------------------------------

TABS = [('Difficulty', 74), ('Keyboard', 80), ('Mouse', 60), ('Audio', 56), ('Video', 58), ('Game', 56)]
SKILLS = [('Easy', 'Enemies are easy to defeat, and the computer helps you aim.', 0),
          ('Normal', 'Challenging enemies; your weapons do normal damage.', 1),
          ('Hard', 'Enemies are very tough; your weapons are less effective.', 2)]
ROW = 20            # keyboard list row height, px
ROWS_SHOWN = 11


def options_dialog():
    w, h = 512, 403
    kids = []
    x = 8
    for i, (name, tw) in enumerate(TABS):
        sel = '("gui::opt_tab" == %d)' % i
        kids.append(W('OptTab%s' % name, rect(x, 27, tw, 24), 'text\t\t"%s"' % name, 'font\t\t"%s"' % FONT,
                      'textscale\t%s' % ts(17), 'textalignx\t%s' % u(5), 'textaligny\t%s' % u(3),
                      'forecolor\t%s' % ', '.join(['0.871 + 0.129 * ' + sel] * 3 + ['1']),
                      'backcolor\t0, 0, 0, 0.15 * (1 - %s)' % sel,
                      ev('onAction', click(), 'set "gui::opt_tab" "%d" ;' % i),
                      kids=[bevel('OptTab%sBev' % name, tw, 24, bottom=False)]))
        x += tw
    # the page's top edge runs under every tab but the open one, so the open tab joins the page (PropertySheet)
    edge, ex = [], 0
    for i, (name, tw) in enumerate(TABS):
        edge.append(W('OptEdge%s' % name, 'rect\t\t%s, 0, %s, %s' % (u(ex), u(tw), PX), 'backcolor\t' + BRIGHT,
                      'visible\t("gui::opt_tab" != %d)' % i, 'noevents\t1'))
        ex += tw
    edge.append(W('OptEdgeRest', 'rect\t\t%s, 0, %s, %s' % (u(ex), u(495 - ex), PX), 'backcolor\t' + BRIGHT, 'noevents\t1'))
    kids.append(W('OptPage', rect(8, 51, 495, 313), ev('onAction', DIRTY),
                  kids=[bevel('OptPageBev', 495, 313, top=False)] + edge + options_pages()))
    apply_ = ['set "cmd" "cvarGroup write hl2opt" ;'] + [
        'if ("gui::opt_skill" == %d) { set "gui::skill" "%d" ; set "cmd" "exec \\"g_skill %d\\"" ; }' % (v, v, v)
        for v in range(4)] + [
        # resolution / mode / antialiasing and the speaker setup take effect after a restart
        'if ("gui::vid_restart" == 1) { set "gui::vid_restart" "0" ; set "cmd" "exec vid_restart" ; }',
        'if ("gui::au_restart" == 1) { set "gui::au_restart" "0" ; set "cmd" "exec s_restart" ; }']
    clean ='set "gui::opt_dirty" "0" ;'
    kids.append(button('OptOK', 264, 369, 72, 24, 'OK', apply_ + [clean] + close_dialogs()))
    kids.append(button('OptCancel', 344, 369, 72, 24, 'Cancel',
                       ['set "cmd" "cvarGroup read hl2opt" ;', clean] + close_dialogs()))
    # HL2's Apply is greyed until something changes, applies without closing, then greys again
    dirty = '("gui::opt_dirty" == 1)'
    kids.append(W('OptApply', rect(424, 369, 72, 24), 'text\t\t"Apply"', 'font\t\t"%s"' % FONT,
                  'textscale\t%s' % ts(17), 'textalignx\t%s' % u(6), 'textaligny\t%s' % u(2),
                  'forecolor\t%s' % ', '.join(['0.3 + 0.57 * ' + dirty] * 3 + ['1']),
                  ev('onAction', 'if ("gui::opt_dirty" == 1) {', '\t' + click(),
                     *['\t' + a for a in apply_], '\t' + clean, '}'),
                  kids=[bevel('OptApplyBev', 72, 24)]))
    kids += dropdown_lists(8, 51, w, h)
    return frame('DlgOptions', w, h, 'Options', '"gui::dlg_options"', kids,
                 ['set "cmd" "cvarGroup read hl2opt" ;'] + close_dialogs())


def options_pages():
    pages = []
    # Difficulty (OptionsSubDifficulty): Doom's g_skill 0..2; Nightmare once Doom unlocks it (g_nightmare)
    kids = [text('DifLabel', 35, 30, 300, 16, 'Combat difficulty:', px=17)]
    for i, (name, desc, v) in enumerate(SKILLS):
        kids.append(radio('DifRadio%d' % v, 35, 62 + i * 58, name, desc, 'opt_skill', v))
    kids.append(W('DifNightmare', rect(0, 0, 495, 313), 'visible\t("gui::nightmare" == 1)', kids=[
        radio('DifRadio3', 35, 62 + 3 * 58, 'Nightmare', 'Doom 3\'s hardest: health drains, the soul cube helps.',
              'opt_skill', 3)]))
    pages.append(W('PageDifficulty', rect(0, 0, 495, 313), 'visible\t("gui::opt_tab" == 0)', kids=kids))

    # Keyboard (OptionsSubKeyboard, VControlsListPanel): a click selects a row; a double click, Enter or Set Key
    # takes the next key (Esc cancels), Clear Key or Backspace clears; each action has one key (engine BindWindow)
    rows = []
    for section, binds in BINDS:
        rows.append(('header', section))
        rows += [('bind', b) for b in binds]
    kids = [sunken_box('KBListBox', 9, 9, 477, ROWS_SHOWN * ROW + 6)]
    clip = []
    for i, row in enumerate(rows):
        y = '%s - "gui::kb_scroll" * %s' % (u(i * ROW), u(ROW))
        vis = '(%d >= "gui::kb_scroll" && %d < "gui::kb_scroll" + %d)' % (i, i, ROWS_SHOWN)
        if row[0] == 'header':
            clip.append(W('KBHead%d' % i, 'rect\t\t%s, %s, %s, %s' % (u(4), y, u(440), u(ROW)), 'visible\t' + vis,
                          'noevents\t1', kids=[
                              text('KBHead%dA' % i, 0, 3, 280, 14, row[1], px=14, bold=True, color=WHITE),
                              text('KBHead%dB' % i, 290, 3, 150, 14, 'KEY/BUTTON', px=14, bold=True, color=WHITE),
                              line('KBHead%dLine' % i, 0, ROW - 2, 440, OFF)]))
        else:
            label, bind = row[1]
            clip.append(W('KBRow%d' % i, 'rect\t\t%s, %s, %s, %s' % (u(4), y, u(440), u(ROW)), 'visible\t' + vis,
                          'backcolor\t1, 0.608, 0, 0.3 * ("gui::kb_sel" == %d)' % i,
                          kids=[text('KBRow%dName' % i, 6, 3, 280, 14, label, px=17),
                                W('KBRow%dKey' % i, rect(0, 0, 440, ROW), 'bind\t\t"%s"' % bind, 'hl2Row\t\t%d' % i,
                                  'font\t\t"%s"' % FONT, 'textscale\t%s' % ts(17), 'textalignx\t%s' % u(290),
                                  'textaligny\t%s' % u(3), 'forecolor\t' + OFF, 'hovercolor\t' + OFF, kind='bindDef')]))
    kids.append(W('KBClip', rect(11, 12, 450, ROWS_SHOWN * ROW), kids=clip))
    max_scroll = len(rows) - ROWS_SHOWN
    global KB_MAX_SCROLL
    KB_MAX_SCROLL = max_scroll
    down = ['if ("gui::kb_scroll" == %d) { set "gui::kb_scroll" "%d" ; }' % (s, s + 1)
            for s in reversed(range(max_scroll))]
    up = ['if ("gui::kb_scroll" == %d) { set "gui::kb_scroll" "%d" ; }' % (s, s - 1) for s in range(1, max_scroll + 1)]
    # ScrollBar: arrow buttons at both ends of the list's right edge, the slider between them
    bar_x, bar_top, bar_bottom = 467, 11, 11 + ROWS_SHOWN * ROW + 2
    track_h = bar_bottom - bar_top - 36
    thumb_h = max(16, round(track_h * ROWS_SHOWN / len(rows)))
    kids.append(W('KBTrack', rect(bar_x, bar_top + 18, 17, track_h), 'backcolor\t0, 0, 0, 0.35', 'noevents\t1'))
    kids.append(W('KBThumb', 'rect\t\t%s, %s + "gui::kb_scroll" * %s, %s, %s' % (
                      u(bar_x), u(bar_top + 18), u((track_h - thumb_h) / max_scroll), u(17), u(thumb_h)),
                  'backcolor\t1, 1, 1, 0.25', 'noevents\t1', kids=[bevel('KBThumbBev', 17, thumb_h)]))
    kids.append(W('KBUp', rect(bar_x, bar_top, 17, 18), ev('onAction', click(), *up),
                  kids=[icon('KBUpArrow', 3, 4, 11, 11, 'up'), bevel('KBUpBev', 17, 18)]))
    kids.append(W('KBDown', rect(bar_x, bar_bottom - 18, 17, 18), ev('onAction', click(), *down),
                  kids=[icon('KBDownArrow', 3, 4, 11, 11, 'down'), bevel('KBDownBev', 17, 18)]))
    kids.append(button('KBDefaults', 9, 260, 130, 24, 'Use Defaults', ['set "cmd" "resetdefaults" ;']))
    kids.append(button('KBSet', 314, 260, 84, 24, 'Set Key', ['set "gui::kb_cmd" "1" ;']))
    kids.append(button('KBClear', 402, 260, 84, 24, 'Clear Key', ['set "gui::kb_cmd" "2" ;']))
    pages.append(W('PageKeyboard', rect(0, 0, 495, 313), 'visible\t("gui::opt_tab" == 1)', kids=kids))

    # Mouse (OptionsSubMouse)
    kids = [checkbox('MSReverse', 35, 20, 'Reverse mouse', 'm_pitch', values='0.022;-0.022'),
            checkbox('MSFilter', 210, 20, 'Mouse filter', 'm_smooth', values='1;2'),
            text('MSSensLabel', 35, 52, 160, 16, 'Mouse sensitivity', px=17, color=DULL),
            slider('MSSens', 200, 52, 190, 'sensitivity', 1, 20, 0.5),
            value_box('MSSensValue', 398, 50, 52, 'sensitivity'),
            line('MSSep', 35, 98, 425),
            checkbox('MSFreeLook', 35, 112, 'Mouse look', 'in_freeLook'),
            checkbox('MSAlwaysRun', 210, 112, 'Always run', 'in_alwaysRun')]
    pages.append(W('PageMouse', rect(0, 0, 495, 313), 'visible\t("gui::opt_tab" == 2)', kids=kids))

    # Audio (OptionsSubAudio)
    kids = [text('AUVolLabel', 40, 26, 170, 16, 'Game volume', px=17, color=DULL),
            slider('AUVol', 40, 44, 165, 's_volume_dB', -40, 0, 1),
            text('AUSpkLabel', 40, 100, 175, 16, 'Speaker configuration', px=17, color=DULL),
            combo('AUSpk', 40, 118, 175, 's_numberOfSpeakers', '2 Speakers;5.1 Surround', values='2;6',
                  extra=['set "gui::au_restart" "1" ;']),
            text('AUEaxLabel', 258, 100, 175, 16, 'Environmental audio', px=17, color=DULL),
            combo('AUEax', 258, 118, 175, 's_useEAXReverb', 'Off;On', values='0;1',
                  extra=['set "gui::au_restart" "1" ;']),
            text('AUNote', 40, 160, 400, 16, 'Sound changes take effect after OK or Apply.', px=15, color=DULL,
                 props=['visible\t"gui::au_restart"'])]
    pages.append(W('PageAudio', rect(0, 0, 495, 313), 'visible\t("gui::opt_tab" == 3)', kids=kids))

    # Video (OptionsSubVideo); the resolution and display mode need a video restart (Apply)
    # dhewm3's r_vidModes (renderer/RenderSystem_init.cpp)
    modes = [('640 x 480', 3), ('800 x 600', 4), ('1024 x 768', 5), ('1280 x 1024', 7), ('1600 x 1200', 8),
             ('1280 x 720', 9), ('1366 x 768', 10), ('1440 x 900', 11), ('1600 x 900', 13), ('1680 x 1050', 14),
             ('1920 x 1080', 15), ('1920 x 1200', 16), ('2560 x 1440', 23), ('3840 x 2160', 20),
             ('2560 x 1080', 26), ('3440 x 1440', 27)]     # same list: R_HL2DefaultMode
    kids = [text('VIResLabel', 35, 26, 160, 16, 'Resolution', px=17, color=DULL),
            combo('VIRes', 35, 44, 175, 'r_mode', ';'.join(m for m, _ in modes), values=';'.join(str(v) for _, v in modes),
                  extra=['set "gui::vid_restart" "1" ;']),
            text('VIModeLabel', 258, 26, 160, 16, 'Display mode', px=17, color=DULL),
            combo('VIMode', 258, 44, 180, 'r_fullscreen', 'Run in a window;Fullscreen;Run in a window (no border)', values='0;1;2',
                  extra=['set "gui::vid_restart" "1" ;']),
            text('VIBrightLabel', 35, 98, 160, 16, 'Brightness', px=17, color=DULL),
            slider('VIBright', 35, 116, 175, 'r_brightness', 0.5, 2.0, 0.1, labels=('Dark', 'Bright')),
            text('VIGammaLabel', 258, 98, 160, 16, 'Gamma', px=17, color=DULL),
            slider('VIGamma', 258, 116, 180, 'r_gamma', 0.5, 3.0, 0.1, labels=('Dark', 'Bright')),
            text('VIFovLabel', 35, 166, 160, 16, 'Field of view', px=17, color=DULL),
            slider('VIFov', 35, 184, 175, 'g_fov', 75, 110, 1, labels=('75', '110')),
            value_box('VIFovValue', 218, 182, 40, 'g_fov'),
            button('VIAdvanced', 268, 182, 170, 24, 'Advanced...', open_dialog('advanced')),
            text('VINote', 35, 240, 420, 16, 'The resolution and display mode change after Apply.', px=15,
                 color=DULL, props=['visible\t"gui::vid_restart"'])]
    pages.append(W('PageVideo', rect(0, 0, 495, 313), 'visible\t("gui::opt_tab" == 4)', kids=kids))

    # Game: Doom 3's game options, which HL2 has no tab for (the hybrid keeps them)
    kids = [checkbox('GMAutoSwitch', 35, 24, 'Switch to a new weapon on pickup', 'ui_autoSwitch', w=260),
            checkbox('GMAutoReload', 35, 50, 'Reload automatically when empty', 'ui_autoReload', w=260),
            checkbox('GMShowGun', 35, 76, 'Show the weapon', 'ui_showGun', w=260),
            checkbox('GMShowHud', 35, 102, 'Show the HUD', 'g_showHud', w=260),
            line('GMSep', 35, 132, 425),
            checkbox('GMBlood', 35, 146, 'Blood', 'g_bloodEffects', w=200),
            checkbox('GMDecals', 250, 146, 'Bullet holes and scorch marks', 'g_decals', w=230),
            checkbox('GMBrass', 35, 172, 'Ejected shells', 'g_showBrass', w=200),
            checkbox('GMDoubleVision', 250, 172, 'Double vision when hurt', 'g_doubleVision', w=230),
            checkbox('GMViewLag', 35, 198, 'Weapon sway (HL2 view model lag)', 'g_hl2ViewModelLag', w=300),
            checkbox('GMMovement', 35, 224, 'Half-Life 2 movement (off: Doom 3 movement)', 'g_hl2Movement', w=400),
            checkbox('GMFastSwitch', 35, 250, 'Fast weapon switch (no click to confirm)', 'hud_fastswitch', w=400),
            checkbox('GMDiscord', 35, 276, 'Discord Rich Presence', 'g_hl2DiscordRPC', w=400)]
    pages.append(W('PageGame', rect(0, 0, 495, 313), 'visible\t("gui::opt_tab" == 5)', kids=kids))
    return pages


def advanced_dialog():
    """OptionsSubVideoAdvancedDlg: Doom's quality settings"""
    w, h = 420, 300
    rows = [('Quality preset', 'com_machineSpec', 'Low;Medium;High;Ultra', '0;1;2;3'),
            ('Shadows', 'r_shadows', 'Off;On', '0;1'),
            ('Specular lighting', 'r_skipSpecular', 'On;Off', '0;1'),
            ('Bump mapping', 'r_skipBump', 'On;Off', '0;1'),
            ('Antialiasing mode', 'r_multisamples', 'None;2x MSAA;4x MSAA;8x MSAA', '0;2;4;8'),
            ('Wait for vertical sync', 'r_swapInterval', 'Disabled;Enabled', '0;1'),
            ('Show the weapon', 'ui_showGun', 'No;Yes', '0;1'),
            ('Blood and wall marks', 'g_decals', 'Off;On', '0;1')]
    kids = []
    for i, (label, cvar, choices, values) in enumerate(rows):
        y = 40 + i * 28
        kids.append(text('AVLabel%d' % i, 20, y + 2, 180, 16, label, px=17, color=DULL))
        kids.append(combo('AVCombo%d' % i, 210, y, 190, cvar, choices, values=values,
                          extra=['set "gui::vid_restart" "1" ;'] if cvar in ('r_multisamples', 'com_machineSpec') else []))
    kids.append(button('AVOK', w - 172, h - 36, 76, 24, 'OK', ['set "cmd" "cvarGroup write hl2opt" ;',
                                                             'set "cmd" "exec execMachineSpec" ;',
                                                             'set "gui::dlg_advanced" "0" ;', 'set "gui::dlg_options" "1" ;']))
    kids.append(button('AVCancel', w - 86, h - 36, 72, 24, 'Cancel', ['set "gui::dlg_advanced" "0" ;',
                                                                     'set "gui::dlg_options" "1" ;']))
    kids += dropdown_lists(0, 0, w, h)
    return frame('DlgAdvanced', w, h, 'Advanced Video Options', '"gui::dlg_advanced"', kids,
                 ['set "gui::dlg_advanced" "0" ;', 'set "gui::dlg_options" "1" ;'])


def backgrounds():
    """not in game: Doom 3's own main menu backdrop (base guis/mainmenu.gui, BACKGROUND part): the star layers,
    the spinning Mars (renderDef, models/wipes/planet2.lwo) flying in with its light sweep, the halo and the
    scanlines, with the menu music. Doom's centred logo is left out: the HL2 title names the game. The stars
    keep their aspect and are widened to the wide-screen sides (cstAnchor 4, noclip); Mars is drawn in the 4:3 middle as in Doom.
    HL2BgRun restarts it on noIntro / playIntro (Doom's SoundrunMenu)."""
    stars = [W('Stars', 'rect\t\t-505, -70, 1624, 1024', 'background\t"gui/mainmenu/star"',
               'matcolor\t0.7, 0.7, 0.7, 0.7', 'matscalex\t6.34', 'matscaley\t4', 'cstAnchor\t4', 'noclip\t\t1', 'noevents\t1'),
             W('Stars1', 'rect\t\t-505, -90, 1624, 1024', 'background\t"gui/mainmenu/star1"',
               'matcolor\t1, 1, 1, 1', 'matscalex\t15.86', 'matscaley\t10', 'cstAnchor\t4', 'noclip\t\t1', 'noevents\t1'),
             W('Stars2', 'rect\t\t-513, -110, 1640, 1024', 'background\t"gui/mainmenu/star3"',
               'matcolor\t1, 1, 1, 1', 'matscalex\t6.4', 'matscaley\t4', 'cstAnchor\t4', 'noclip\t\t1', 'noevents\t1')]
    mars = W('MarsRender', 'rect\t\t0, 20, 640, 430', 'backcolor\t0, 0, 0, 0', 'model\t\t"models/wipes/planet2.lwo"',
             'needsRender\t1', 'modelRotate\t0, 0, 0, 0', 'modelOrigin\t-80, 0, -25, 0', 'viewOffset\t-300, -28, 0, 0',
             'lightOrigin\t0, 0, 0, 0', 'lightColor\t1, 1, 1, 1', 'notime\t\t1', 'noevents\t1', 'cstAnchor\t4',
             ev('onTime 100',
                'transition "MarsHighlight::matcolor" "0 0 0 0" "0 0 0 0" "9700" ;',
                'transition "modelRotate" "-60 60 0 0" "0 0 0 0" "12000" "0" "0.9" ;',
                'transition "Stars::rect" "-480 0 1992 1256" "-505 -70 1624 1024" "12000" "0" "0.9" ;',
                'transition "Stars1::rect" "-430 0 1992 1256" "-505 -90 1624 1024" "12000" "0" "0.9" ;',
                'transition "Stars2::rect" "-480 0 1800 1256" "-513 -110 1640 1024" "12000" "0" "0.9" ;',
                'transition "lightOrigin" "-60 -150 -100 0" "-120 -140 -150 0" "1000" ;'),
             ev('onTime 500', 'transition "HL2BgFade::backcolor" "0 0 0 1" "0 0 0 0" "1000" ;'),
             ev('onTime 1100',
                'transition "viewOffset" "-300 -28 0 0" "-128 0 0 0" "9500" "0" "0.9" ;',
                'transition "lightOrigin" "-120 -140 -150 0" "-180 -80 0 0" "3000" "0.6" "0.2" ;'),
             ev('onTime 4100', 'transition "lightOrigin" "-180 -80 0 0" "-128 10 150 0" "9000" "0.1" "0.9" ;'),
             ev('onTime 10700', 'transition "MarsHighlight::matcolor" "0 0 0 0" "0.7 0.7 0.7 0.7" "2500" ;'),
             ev('onTime 12650', 'resetTime "MarsSpin" "0" ;'),
             kind='renderDef')
    spin = W('MarsSpin', 'rect\t\t0, 0, 0, 0', 'noevents\t1', 'notime\t\t1',
             ev('onTime 0', 'transition "MarsRender::modelRotate" "0 0 0 0" "0 -360 0 0" "500000" ;'),
             ev('onTime 500000', 'resetTime "0" ;'))
    halo = W('MarsHighlight', 'rect\t\t133, 57, 373, 373', 'matcolor\t0, 0, 0, 0',
             'background\t"gui/mainmenu/marshighlight"', 'cstAnchor\t4', 'noevents\t1')
    scan = W('Scanlines2', 'rect\t\t0, 0, 640, 480', 'matcolor\t0, 0, 0, pdrasterfade [ time * .002 ] * 3',
             'background\t"gui/test/gui_scanlines4a"', 'matscaley\t3.75', 'cstAnchor\t4', 'noclip\t\t1', 'noevents\t1')
    fade = W('HL2BgFade', 'rect\t\t-400, 0, 1440, 480', 'backcolor\t0, 0, 0, 0', 'cstAnchor\t4', 'noclip\t\t1', 'noevents\t1')
    run = W('HL2BgRun', 'rect\t\t0, 0, 0, 0', 'visible\t0', 'notime\t\t1',
            ev('onTime 0', 'set "HL2BgFade::backcolor" "0 0 0 1" ;', 'resetTime "MarsRender" "0" ;'),
            # HL2's pause menu has no music: Doom's menu music only on the main menu
            ev('onTime 10', 'if ("gui::inGame" == 0) {', '	set "cmd" "music guisounds_menu" ;', '}'),
            ev('onTime 169000', 'if ("gui::inGame" == 0) {', '\tresetTime "10" ;', '}'))
    return [W('HL2Doom3Bg', 'rect\t\t0, 0, 640, 480', 'visible\t("gui::inGame" == 0)', 'noevents\t1', 'noclip\t\t1',
              kids=stars + [mars, spin, halo, scan, fade]), run]


KB_MAX_SCROLL = 0
CR_MAX_SCROLL = 0


def wheel_scroll(step):
    """3 rows a notch: the key list on the Keyboard tab, the credits in their dialog"""
    out = []
    for on, var, top in (('"gui::dlg_options" == 1 && "gui::opt_tab" == 1', 'kb_scroll', KB_MAX_SCROLL),
                         ('"gui::dlg_credits" == 1', 'cr_scroll', CR_MAX_SCROLL)):
        order = reversed(range(top)) if step > 0 else range(1, top + 1)
        # Doom's "if" runs every matching branch in order: walked away from the target so each pass is one row
        one = ['if (%s && "gui::%s" == %d) { set "gui::%s" "%d" ; }' % (on, var, i, var, i + step) for i in order]
        out += one * 3
    return out


def gui_text():
    any_dialog = ' || '.join('"gui::dlg_%s"' % d for d in DIALOGS)
    on_esc = ['if (%s) {' % any_dialog] + ['\t' + s for s in close_dialogs()] + \
             ['} else {', '\tif ("gui::inGame" != 0) {', '\t\tset "cmd" "close" ;', '\t}', '}']
    # scaleto43 0: Doom's 4:3 menu mode clamps the cursor to the 4:3 middle (the items on the left were out of
    # reach) and the anchored windows switch it off while drawing, so the cursor was drawn away from where it
    # clicked; everything here is placed with cstAnchor instead (the Mars renderDef too: engine patch)
    dialogs = [new_game_dialog(), load_dialog(), save_dialog(), overwrite_dialog(), quit_dialog(), credits_dialog(), options_dialog(),
               advanced_dialog()]                  # first: options_dialog sets KB_MAX_SCROLL for wheel_scroll
    # two layers for the HL2 console (engine: idSessionLocal::Draw, Con_HL2DrawUnderDialogs): HL2's windows stack
    # by focus, so with the console behind a dialog the menu is drawn without its dialogs, then the console, then
    # the dialogs alone; the named events switch the layers for those passes (a second Redraw in one frame doesn't
    # evaluate the windows' expressions again). The black behind the main menu is the base's, not the desktop's.
    # The engine passes the mouse hover through windows named HL2MenuLayer* to the layer under them (Window.cpp).
    full = 'rect\t\t0, 0, 640, 480'
    base = W('HL2MenuLayerBase', full, kids=[W('HL2MenuBlack', full, 'backcolor\t0, 0, 0, ("gui::inGame" == 0)')]
             + backgrounds() + main_menu())
    dialog_layer = W('HL2MenuLayerDialogs', full, kids=dialogs)
    desktop = W('Desktop', 'rect\t\t0, 0, 640, 480', 'backcolor\t0, 0, 0, 0', 'menugui\t\t1',
                'scaleto43\t0',
                ev('onActivate', 'set "gui::drawGame" "1" ;', *close_dialogs()),
                # the button released: on the desktop, the pressed button may be gone by then
                ev('onActionRelease', 'if ("gui::ui_pressed" == 1) {', '\tset "gui::ui_pressed" "0" ;',
                   '\tset "cmd" "play hl2_ui_release" ;', '}'),
                ev('onESC', *on_esc),
                ev('onNamedEvent noIntro', 'set "gui::drawGame" "1" ;', 'resetTime "HL2BgRun" "0" ;'),
                ev('onNamedEvent playIntro', 'set "gui::drawGame" "1" ;', 'resetTime "HL2BgRun" "0" ;'),
                ev('onNamedEvent saveGameOverwrite', 'set "gui::dlg_overwrite" "1" ;'),
                # the wheel (engine named events, D3HL2 patch) scrolls the key list and the credits 3 rows a notch
                ev('onNamedEvent MouseWheelDown', *wheel_scroll(1)),
                ev('onNamedEvent MouseWheelUp', *wheel_scroll(-1)),
                ev('onNamedEvent saveGameOk', 'set "cmd" "close" ;'),
                ev('onNamedEvent autosaveOverwriteError', 'set "gui::dlg_overwrite" "0" ;'),
                ev('onNamedEvent conLayerBase', 'set "HL2MenuLayerDialogs::visible" "0" ;'),
                ev('onNamedEvent conLayerDialogs', 'set "HL2MenuLayerBase::visible" "0" ;', 'set "HL2MenuLayerDialogs::visible" "1" ;'),
                ev('onNamedEvent conLayerAll', 'set "HL2MenuLayerBase::visible" "1" ;', 'set "HL2MenuLayerDialogs::visible" "1" ;'),
                kids=[base, dialog_layer])
    return ('// D3HL2: built by tools/build_menu.py, Doom 3\'s main / pause menu in Half-Life 2\'s look\n'
            + desktop + '\n')


def msg_gui_text():
    """guis/msg.gui: the engine's message boxes (idSessionLocal::MessageBox: an old save, errors, wait notes) as an
    HL2 QueryBox instead of Doom's blue box (user 2026-11-13). The engine sets title, message, mid / left / right
    and their visible_ keys, visible_msgbox / visible_waitbox / visible_entry; the buttons answer "mid", "left",
    "right" (HandleMsgCommands, D3HL2 patch: "play <sound> ;" before them). The CD key box is gone in dhewm3."""
    w, h = 420, 150
    yes_no = '("gui::visible_right" == 1)'
    # the close box answers as Cancel / No where there is one, else as OK
    close = ['if %s {' % yes_no, '\tset "cmd" "right" ;', '} else {', '\tset "cmd" "mid" ;', '}']
    box = frame('MsgBox', w, h, 'gui::title', '("gui::visible_msgbox" == 1)', [
        text('MsgText', 20, 36, w - 40, 58, 'gui::message', px=17, props=['noclip\t0']),
        W('MsgEntry', rect(20, 76, w - 40, 21), 'visible\t("gui::visible_entry" == 1)', kids=[
            sunken_box('MsgEntryBox', 0, 0, w - 40, 21),
            W('MsgEntryEdit', rect(0, 0, w - 40, 21), 'text\t\t"gui::str_entry"', 'maxchars\t32',
              'font\t\t"%s"' % FONT, 'textscale\t%s' % ts(17), 'textalignx\t%s' % u(4), 'textaligny\t%s' % u(1),
              'forecolor\t' + OFF, ev('onEnter', 'set "cmd" "left" ;'), kind='editDef')]),
        button('MsgMid', w - 86, h - 36, 72, 24, 'gui::mid', ['set "cmd" "mid" ;'], visible='("gui::visible_mid" == 1)'),
        button('MsgLeft', w - 172, h - 36, 76, 24, 'gui::left', ['set "cmd" "left" ;'],
               visible='("gui::visible_left" == 1)'),
        button('MsgRight', w - 86, h - 36, 72, 24, 'gui::right', ['set "cmd" "right" ;'], visible=yes_no),
    ], close)
    wait = frame('WaitBox', w, 100, 'gui::title', '("gui::visible_waitbox" == 1)', [
        text('WaitText', 20, 36, w - 40, 50, 'gui::message', px=17, props=['noclip\t0'])], [], closable=False)
    desktop = W('Desktop', 'rect\t\t0, 0, 640, 480', 'backcolor\t0, 0, 0, 0', 'menugui\t\t1', 'scaleto43\t0',
                ev('onActionRelease', 'if ("gui::ui_pressed" == 1) {', '\tset "gui::ui_pressed" "0" ;', '}'),
                ev('onNamedEvent Prompt', 'setFocus "MsgEntryEdit" ;'),
                ev('onESC', *close),
                kids=[box, wait])
    return ('// D3HL2: built by tools/build_menu.py, the engine\'s message box in Half-Life 2\'s look\n' + desktop + '\n')


# --------------------------------------------------------------------------------------------- assets

LOGO_W, LOGO_H = 280, 30      # px at 720p


def make_title(path):
    """the HL2 title look (ClientTitleFont, "H λ L F - L I F E ²": wide spaced capitals, a raised ²) for "DOOM³";
    halflife2.ttf has only its own letters, Bahnschrift SemiBold (DIN) matches their cut"""
    scale = 4
    f = ImageFont.truetype(r'C:\Windows\Fonts\bahnschrift.ttf', 40 * scale)
    f.set_variation_by_name('SemiBold')
    sup = ImageFont.truetype(r'C:\Windows\Fonts\bahnschrift.ttf', 20 * scale)
    sup.set_variation_by_name('SemiBold')
    img = Image.new('L', (LOGO_W * scale, LOGO_H * scale + 8 * scale), 0)
    d = ImageDraw.Draw(img)
    x = 0
    asc = f.getmetrics()[0]
    top = 2 * scale
    for ch in 'DOOM':
        bb = f.getbbox(ch)
        d.text((x - bb[0], top - bb[1]), ch, font=f, fill=255)
        x += (bb[2] - bb[0]) + 33 * scale          # HL2's letter spacing, about a letter wide
    d.text((x - 8 * scale, top - 2 * scale - sup.getbbox('3')[1]), '3', font=sup, fill=255)
    bbox = img.getbbox()
    img = img.crop((0, 0, bbox[2] + scale, bbox[3] + scale))
    out = Image.new('RGBA', img.size, (255, 255, 255, 0))
    out.putalpha(img)
    # stretched to a power-of-two image (Doom would resample it anyway); the window's rect restores the shape
    out.resize((512, 64), Image.LANCZOS).save(path)
    return out.width / scale, out.height / scale


def pot_save(img, path):
    img.save(path)


def symbol(ch, s):
    """the hl2sym glyphs: a tick, b ring, c down arrow, d dot, e cross, g up arrow"""
    img = Image.new('L', (s, s), 0)
    d = ImageDraw.Draw(img)
    k = s / 16.0
    if ch == 'a':
        d.line([(3 * k, 8 * k), (6.5 * k, 11.5 * k), (13 * k, 4 * k)], fill=255, width=max(1, round(2 * k)))
    elif ch == 'b':
        d.ellipse([1 * k, 1 * k, 14 * k, 14 * k], outline=255, width=max(1, round(1.2 * k)))
    elif ch == 'c':
        d.polygon([(4 * k, 6 * k), (12 * k, 6 * k), (8 * k, 10.5 * k)], fill=255)
    elif ch == 'g':
        d.polygon([(4 * k, 10 * k), (12 * k, 10 * k), (8 * k, 5.5 * k)], fill=255)
    elif ch == 'd':
        d.ellipse([4.5 * k, 4.5 * k, 10.5 * k, 10.5 * k], fill=255)
    elif ch == 'e':
        wd = max(1, round(1.6 * k))
        d.line([(4 * k, 4 * k), (12 * k, 12 * k)], fill=255, width=wd)
        d.line([(12 * k, 4 * k), (4 * k, 12 * k)], fill=255, width=wd)
    return img


def symbols_font(out_dir):
    """fonts/hl2sym: the Marlett marks HL2's controls use, drawn: a tick, b radio ring, c down arrow,
    d radio dot, e close cross, g up arrow (same .dat layout as make_d3font)"""

    os.makedirs(out_dir, exist_ok=True)
    for size in make_d3font.SIZES:
        page = make_d3font.PAGE[size]
        atlas = np.zeros((page, page), dtype=np.uint8)
        x = 0
        data = b''
        for c in range(256):
            ch = chr(c)
            if ch in 'abcdeg':
                img = symbol(ch, size)
                w = h = size
                atlas[0:h, x:x + w] = np.asarray(img)
                g = (h, round(h * 0.85), round(h * 0.15), w, w + 1, w, h, x / page, 0.0, (x + w) / page, h / page)
                x += w + 1
            elif ch == ' ':
                g = (0, 0, 0, 0, size + 1, 0, 0, 0.0, 0.0, 0.0, 0.0)
            else:
                g = (0,) * 7 + (0.0,) * 4
            data += struct.pack('<7i4fi', *g, 0)
            data += ('fonts/fontimage_0_%d.tga' % size).encode('latin1').ljust(32, b'\0')
        data += struct.pack('<f', 48.0 / size)
        data += ('fonts/fontImage_%d.dat' % size).encode('latin1').ljust(64, b'\0')
        open(os.path.join(out_dir, 'fontImage_%d.dat' % size), 'wb').write(data)
        rgba = np.zeros((page, page, 4), dtype=np.uint8)
        rgba[..., :3] = 255
        rgba[..., 3] = atlas
        Image.fromarray(rgba, 'RGBA').save(os.path.join(out_dir, 'fontimage_0_%d.tga' % size))


def widget_images(assets):
    # the CheckButton / RadioButton / ComboBox / ScrollBar symbols (Marlett in HL2) as images
    for ch, name in (('a', 'tick'), ('b', 'ring'), ('c', 'down'), ('d', 'dot'), ('g', 'up')):
        big = symbol(ch, 256)
        rgba = Image.new('RGBA', big.size, (255, 255, 255, 0))
        rgba.putalpha(big)
        rgba.resize((64, 64), Image.LANCZOS).save(os.path.join(assets, 'sym_%s.tga' % name))
    # the frame's close box (Marlett "r"): a thin cross
    s = 64
    img = Image.new('RGBA', (s, s), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    d.line([(10, 10), (54, 54)], fill=(255, 255, 255, 255), width=7)
    d.line([(54, 10), (10, 54)], fill=(255, 255, 255, 255), width=7)
    img.save(os.path.join(assets, 'close.tga'))
    # slider: a 2 px dark track (Slider.TrackColor 31) in the middle, 11 ticks under it; the nob is
    # Slider.NobColor 108 with light edges
    w, h = 512, 64
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([4, 26, w - 5, 33], fill=(31, 31, 31, 255))
    for i in range(11):
        x = 6 + i * (w - 12) / 10
        d.rectangle([x - 1, 44, x + 1, 56], fill=(180, 180, 180, 200))
    img.save(os.path.join(assets, 'slider_track.tga'))
    nob = Image.new('RGBA', (8, 16), (108, 108, 108, 255))
    nd = ImageDraw.Draw(nob)
    nd.line([(0, 0), (7, 0)], fill=(200, 200, 200, 255))
    nd.line([(0, 0), (0, 15)], fill=(200, 200, 200, 255))
    nd.line([(0, 15), (7, 15)], fill=(40, 40, 40, 255))
    nd.line([(7, 0), (7, 15)], fill=(40, 40, 40, 255))
    nob.save(os.path.join(assets, 'slider_thumb.tga'))


def cursor_and_scrollbars(mod):
    """the Windows arrow HL2 shows, and HL2's scroll bar (ScrollBarSlider.BgColor 255 255 255 64)"""
    a = os.path.join(mod, 'guis', 'assets')
    s = 4
    pts = [(0, 0), (0, 17), (4, 13), (7, 20), (9, 19), (6, 12), (12, 12)]
    big = Image.new('RGBA', (32 * s, 32 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    poly = [(x * s + s, y * s + s) for x, y in pts]
    d.polygon(poly, fill=(255, 255, 255, 255), outline=(0, 0, 0, 255))
    d.line(poly + [poly[0]], fill=(0, 0, 0, 255), width=s)
    big.resize((32, 32), Image.LANCZOS).save(os.path.join(a, 'guicursor_arrow.tga'))
    bar = Image.new('RGBA', (16, 64), (0, 0, 0, 90))
    bar.save(os.path.join(a, 'scrollbarv.tga'))
    thumb = Image.new('RGBA', (16, 16), (255, 255, 255, 64))
    ImageDraw.Draw(thumb).rectangle([0, 0, 15, 15], outline=(200, 200, 200, 196))
    thumb.save(os.path.join(a, 'scrollbar_thumb.tga'))


def pak_image(base, name):
    for pak in sorted(os.listdir(base), reverse=True):
        if pak.endswith('.pk4'):
            with zipfile.ZipFile(os.path.join(base, pak)) as z:
                if name in z.namelist():
                    return Image.open(io.BytesIO(z.read(name))).convert('RGB')
    return None


def chapter_images(base, assets):
    """New Game thumbnails: Doom's 256x256 autosave shots cut to HL2's 152 x 89"""
    for m, _ in CHAPTERS:
        img = pak_image(base, 'guis/assets/autosave/%s.tga' % m)
        if img is None:
            print('  no autosave shot for', m)
            img = Image.new('RGB', (256, 256), (40, 40, 40))
        cut = 256 * 89 / 152
        img = img.crop((0, (256 - cut) / 2, 256, (256 + cut) / 2)).resize((256, 128), Image.LANCZOS)
        img.save(os.path.join(assets, 'chapter_%s.tga' % m))


def ui_sounds(game_dir, mod):
    """GameUI's button sounds (vgui Button: ui/buttonclick.wav, ui/buttonrollover.wav)"""
    vpks = port_viewmodels.Vpks(game_dir)
    import port_sounds
    out = ['// D3HL2: HL2 menu sounds, built by tools/build_menu.py\n']
    # BasePanel.cpp SetArmedSound / SetDepressedSound / SetReleasedSound; the wavs are quiet, at full volume
    for name, wav in (('hl2_ui_click', 'ui/buttonclick.wav'), ('hl2_ui_release', 'ui/buttonclickrelease.wav'),
                      ('hl2_ui_rollover', 'ui/buttonrollover.wav')):
        src = vpks.get('sound/' + wav)
        rel = 'sound/hl2/' + wav
        if src:
            port_sounds.convert(src, os.path.join(mod, rel))
        out.append('%s {\n\tminDistance\t1\n\tmaxDistance\t10\n\tvolume\t\t0\n\tglobal\n\tno_dups\n\t%s\n}\n' % (name, rel))
    # item pickups (game_sounds_items.txt): ItemBattery.Touch, HealthKit.Touch
    for name, wav in (('hl2_item_battery', 'items/battery_pickup.wav'), ('hl2_item_healthkit', 'items/smallmedkit1.wav')):
        src = vpks.get('sound/' + wav)
        rel = 'sound/hl2/' + wav
        if src:
            port_sounds.convert(src, os.path.join(mod, rel))
        out.append('%s {\n\tminDistance\t10\n\tmaxDistance\t60\n\tvolume\t\t-3\n\t%s\n}\n' % (name, rel))
    # Player.Death (game_sounds_player.txt), player/pl_pain5..7: snd_death in def/player.def
    rels = []
    for n in (5, 6, 7):
        src = vpks.get('sound/player/pl_pain%d.wav' % n)
        rel = 'sound/hl2/player/pl_pain%d.wav' % n
        if src:
            port_sounds.convert(src, os.path.join(mod, rel))
        rels.append(rel)
    out.append('hl2_player_death {\n\tminDistance\t10\n\tmaxDistance\t60\n\tvolume\t\t-2\n\t%s\n}\n' % '\n\t'.join(rels))
    open(os.path.join(mod, 'sound', 'hl2_ui.sndshd'), 'w', newline='\n').write('\n'.join(out))


def loading_guis(base, mod):
    """guis/hl2load/<map>.gui: HL2's loading dialog (LoadingDialogNoBannerSingle.res: a 380 x 74 Frame, a
    340 x 24 segmented ProgressBar on gui::map_loading) over the map's own Doom loading picture, for New Game,
    Load and console maps; guis/hl2load/transition.gui: the plain LOADING HL2 shows on a level change. The mod
    picks them in idGameLocal::GetMapLoadingGUI."""
    maps = set()
    for pak in sorted(os.listdir(base)):
        if pak.endswith('.pk4'):
            with zipfile.ZipFile(os.path.join(base, pak)) as z:
                for n in z.namelist():
                    if n.startswith('guis/map/') and n.endswith('.gui'):
                        maps.add(n[9:-4])
    maps -= {'generic', 'loading'}
    maps = sorted(m for m in maps if not m.startswith('d3dm'))
    out_dir = os.path.join(mod, 'guis', 'hl2load')
    os.makedirs(out_dir, exist_ok=True)

    # measured from HL2 (user screenshot, 1280x720): the dialog is centred (vgui re-centres it; the .res ypos
    # is not used), segments 9 px with 3 px gaps, a dim close box; the engine's "Loading..." plaque sits in the
    # bottom-right corner at the same time
    w, h = 380, 74
    seg_n = (340 - 8) // 12
    segs = [W('LDSeg%d' % i, rect(5 + i * 12, 4, 9, 16), 'backcolor\t' + WHITE,
              'visible\t("gui::map_loading" > %g)' % round((i + 0.5) / seg_n, 4), 'noevents\t1')
            for i in range(seg_n)]
    dialog = W('LDFrame', 'rect\t\t%g, %g, %s, %s' % (320 - w * U / 2, 240 - h * U / 2, u(w), u(h)),
               'backcolor\t' + FRAME_BG, 'cstAnchor\t4',
               kids=[text('LDTitle', 15, 9, w - 30, 16, 'LOADING...', px=13, bold=True, color=WHITE),
                     W('LDClose', rect(w - 20, 10, 10, 10), 'background\t"%s/close"' % ASSETS,
                       'matcolor\t1, 1, 1, 0.45', 'noevents\t1'),
                     sunken_box('LDBar', 20, 34, 340, 24, kids=segs, props=['backcolor\t0, 0, 0, 0.5'])])
    # the loading plaque: 110 x 44, black with round corners, 16 px from the right and bottom edges
    pw, ph = 110, 44
    plaque = W('LDPlaque', 'rect\t\t%g, %g, %s, %s' % (640 - (16 + pw) * U, 480 - (16 + ph) * U, u(pw), u(ph)),
               'background\t"%s/plaque"' % ASSETS, 'matcolor\t1, 1, 1, 1', 'cstAnchor\t8', 'noevents\t1',
               kids=[text('LDPlaqueText', 0, 12, pw, 20, 'Loading...', px=19, align=1)])
    img = Image.new('RGBA', (220, 88), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, 219, 87], radius=8, fill=(0, 0, 0, 255))
    img.save(os.path.join(mod, ASSETS, 'plaque.tga'))

    def desktop(kids, back='0, 0, 0, 1'):
        return ('// D3HL2: built by tools/build_menu.py\n' +
                W('Desktop', 'rect\t\t0, 0, 640, 480', 'backcolor\t' + back, 'menugui\t\t1', 'nocursor\t1',
                  'scaleto43\t0', kids=kids) + '\n')

    for m in maps + ['generic']:
        kids = []
        if m != 'generic':
            # the 4:3 picture filling the wide screen (cut at the top and bottom); HL2 has its menu
            # background here, the hybrid keeps Doom's loading pictures
            kids.append(W('LDPicture', 'rect\t\t-106.67, -80, 853.33, 640', 'background\t"gui/loading/%s"' % m,
                          'matcolor\t1, 1, 1, 1', 'cstAnchor\t4', 'noclip\t\t1', 'noevents\t1'))
        kids += [dialog, plaque]
        open(os.path.join(out_dir, m + '.gui'), 'w', encoding='latin1', newline='\n').write(desktop(kids))
    # a level change and the reload after death: HL2 shows LOADING in the middle of the screen, over the frozen last frame
    # a dark rounded panel, the white bold word in its middle (user's HL2 screenshot: 190 x 70 at 1080p)
    tw, th = 126, 47
    scale = 4
    box = Image.new('L', (tw * scale, th * scale), 0)
    ImageDraw.Draw(box).rounded_rectangle((0, 0, tw * scale - 1, th * scale - 1), radius=5 * scale, fill=255)
    panel = Image.new('RGBA', box.size, (255, 255, 255, 0))
    panel.putalpha(box)
    panel.save(os.path.join(mod, ASSETS, 'loading_box.tga'))
    loading = [W('LDBox', 'rect\t\t%g, %g, %s, %s' % (320 - tw * U / 2, 240 - th * U / 2, u(tw), u(th)),
                 'background\t"%s/loading_box"' % ASSETS, 'matcolor\t0.16, 0.16, 0.16, 0.75', 'cstAnchor\t4', 'noevents\t1'),
               W('LDText', 'rect\t\t%g, %g, %s, %s' % (320 - tw * U / 2, 240 - 11 * U, u(tw), u(24)),
                 'text\t\t"LOADING"', 'font\t\t"%s"' % FONT_MENU, 'textscale\t%s' % ts(16), 'textalign\t1',
                 'forecolor\t' + WHITE, 'cstAnchor\t4', 'noevents\t1')]
    open(os.path.join(out_dir, 'transition.gui'), 'w', encoding='latin1', newline='\n').write(desktop(loading, back='0, 0, 0, 0'))     # the engine draws the level's last frame under it (Session.cpp)
    print('loading guis:', len(maps) + 2)


def default_cfg(base, mod):
    """default.cfg: Doom's defaults (first start, Use Defaults) with the secondary attack on the right button"""
    for pak in sorted(os.listdir(base), reverse=True):
        if pak.endswith('.pk4'):
            with zipfile.ZipFile(os.path.join(base, pak)) as z:
                if 'default.cfg' in z.namelist():
                    text = z.read('default.cfg').decode('latin1')
                    break
    text, n = re.subn(r'(?im)^(bind\s+MOUSE2\s+)\S+', r'\g<1>_button5', text)
    text = re.sub(r'(?im)^(bind\s+ALT\s+)\S+', r'\g<1>_button6', text)     # HL2's +walk; Doom had strafe there
    assert n == 1
    with open(os.path.join(mod, 'default.cfg'), 'w', encoding='latin1', newline='') as f:
        f.write(text)


MOD = None


def main(base, game_dir, mod):
    global MOD, LOGO_W, LOGO_H
    MOD = mod
    assets = os.path.join(mod, ASSETS)
    os.makedirs(assets, exist_ok=True)
    fonts = os.path.join(mod, 'fonts', 'english')
    for ttf, name in ((r'C:\Windows\Fonts\tahoma.ttf', 'hl2tahoma'), (r'C:\Windows\Fonts\tahomabd.ttf', 'hl2tahomab'),
                      (r'C:\Windows\Fonts\verdana.ttf', 'hl2verdana'), (r'C:\Windows\Fonts\verdanab.ttf', 'hl2verdanab'), (r'C:\Windows\Fonts\lucon.ttf', 'hl2lucida')):
        out = os.path.join(fonts, name)
        os.makedirs(out, exist_ok=True)
        # Doom draws textscale <= 0.3 with the 12 px set, upscaled and blurry, with whole-pixel advances that
        # space small text out: the 12 slot gets the 24 px glyphs (their own glyphScale), drawn downscaled
        for s in (24, 48):
            make_d3font.build(ttf, out, s, pad=0)
        with open(os.path.join(out, 'fontImage_24.dat'), 'rb') as f:
            data = f.read()
        with open(os.path.join(out, 'fontImage_12.dat'), 'wb') as f:
            f.write(data)
    symbols_font(os.path.join(fonts, 'hl2sym'))
    LOGO_W, LOGO_H = make_title(os.path.join(assets, 'title.tga'))      # drawn at its 720p size
    widget_images(assets)
    cursor_and_scrollbars(mod)
    chapter_images(base, assets)
    ui_sounds(game_dir, mod)
    loading_guis(base, mod)
    default_cfg(base, mod)
    with open(os.path.join(mod, 'def', 'hl2_chapters.def'), 'w', newline='\n') as f:
        f.write('// D3HL2: the campaign as HL2 chapters, built by tools/build_menu.py (g_hl2Chapters, New Game)\n'
                'entityDef hl2_chapters {\n' + ''.join('\t"chapter%d"\t"game/%s"\t\t// %s\n' % (i, m, t)
                                                        for i, (m, t) in enumerate(CHAPTERS, start=1)) +
                chapter_loadouts(base) + '}\n')
    gui = gui_text()
    with open(os.path.join(mod, 'guis', 'mainmenu.gui'), 'w', encoding='latin1', newline='\n') as f:
        f.write(gui)
    print('mainmenu.gui', len(gui), 'bytes; title %.0f x %.0f px' % (LOGO_W, LOGO_H))
    with open(os.path.join(mod, 'guis', 'msg.gui'), 'w', encoding='latin1', newline='\n') as f:
        f.write(msg_gui_text())


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
