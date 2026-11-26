"""Build the whole d3hl2 mod folder from the player's own games.

Usage: build_all.py <doom3 dir> <hl2 dir> <out mod dir> <hl2dm dir>
  <doom3 dir> holds base/pak000.pk4, <hl2 dir> holds hl2/hl2_pak_dir.vpk

data/ of this repository (our own scripts, sound shaders, materials) is copied first; everything else comes
from the three games: nothing of theirs is in the repository.
"""
import glob
import os
import re
import shutil
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_crosshair  # noqa: E402
import build_damage  # noqa: E402
import build_freeman  # noqa: E402
import build_freeman_body  # noqa: E402
import build_hl2dm_player  # noqa: E402
import build_hev  # noqa: E402
import build_hl2_arms  # noqa: E402
import build_pda  # noqa: E402
import build_hud  # noqa: E402
import build_intro  # noqa: E402
import build_menu  # noqa: E402
import build_sprites  # noqa: E402
import build_weapon_defs  # noqa: E402
import make_d3font  # noqa: E402
import md5_to_ase  # noqa: E402
import hl2_flex  # noqa: E402
import hl2_scene  # noqa: E402
import port_sounds  # noqa: E402
import port_viewmodels  # noqa: E402

DATA = os.environ.get('D3HL2_DATA') or os.path.join(os.path.dirname(HERE), 'data')
# files of others' work the mod is built with, each folder with its CREDITS.txt (thirdparty/freeman: Gordon's body)
THIRDPARTY = os.environ.get('D3HL2_THIRDPARTY') or os.path.join(os.path.dirname(HERE), 'thirdparty')


# projectiles fly along their model z (md5_to_ase.py --zforward)
PROP_ASE = {'ar2_grenade': True, 'combineball': False, 'crossbow_bolt': True, 'missile': True, 'w_grenade': False}
PROP_FILE = {'missile': 'w_missile'}
FUSE = 'weapons/grenade/tick_fuse3'


def step(name):
    print('==', name, flush=True)


def sounds(vpks, mod):
    """the wavs our sound shaders name: sound/hl2/<x>.wav from the game's sound/<x>.wav or .mp3"""
    names = set()
    for p in glob.glob(os.path.join(mod, 'sound', '*.sndshd')):
        text = open(p, encoding='latin1').read()
        names |= set(re.findall(r'sound/hl2/(\S+?)\.wav', text))
        for n in re.findall(r'sound/weapons/hl2/shotgun/(\S+?)\.wav', text):
            src = vpks.get('sound/weapons/shotgun/%s.wav' % n)
            port_sounds.convert(src, os.path.join(mod, 'sound', 'weapons', 'hl2', 'shotgun', n + '.wav'))
    names.discard(FUSE)
    missing = 0
    for n in sorted(names):
        # <wave>_p<percent>: a copy at HL2's pitch (port_sounds.py --pitch), made from the plain wave
        pitched = port_sounds.PITCH_SUFFIX.match(n)
        orig, pitch = (pitched.group(1), int(pitched.group(2)) / 100.0) if pitched else (n, 1.0)
        src = vpks.get('sound/%s.wav' % orig) or vpks.get('sound/%s.mp3' % orig)
        if not src and pitched:
            orig, pitch = n, 1.0		# a wave whose own name ends so
            src = vpks.get('sound/%s.wav' % n) or vpks.get('sound/%s.mp3' % n)
        if src:
            port_sounds.convert(src, os.path.join(mod, 'sound', 'hl2', n + '.wav'), pitch)
        else:
            missing += 1
            print('  not in the VPKs:', n)
    print('  sounds', len(names), 'missing', missing)
    fuse_sound(mod)


def fuse_sound(mod):
    """the frag's blips baked into one sound: at launch, every 1 s, every 0.3 s for the last 1.5 s of the 3 s fuse"""
    w = wave.open(os.path.join(mod, 'sound', 'hl2', 'weapons', 'grenade', 'tick1.wav'))
    rate = w.getframerate()
    tick = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.int32)
    out = np.zeros(int(rate * 3.0) + len(tick), np.int32)
    for t in (0.0, 1.0, 1.5, 1.8, 2.1, 2.4, 2.7):
        i = int(t * rate)
        out[i:i + len(tick)] += tick
    o = wave.open(os.path.join(mod, 'sound', 'hl2', FUSE + '.wav'), 'wb')
    o.setnchannels(1)
    o.setsampwidth(2)
    o.setframerate(rate)
    o.writeframes(np.clip(out, -32768, 32767).astype('<i2').tobytes())
    o.close()


def fonts(resource, mod):
    """HUD numbers and the quickinfo glyphs from HL2's own fonts"""
    for ttf, name in (('halflife2.ttf', 'hl2'), ('hl2crosshairs.ttf', 'hl2cross')):
        out = os.path.join(mod, 'fonts', 'english', name)
        os.makedirs(out, exist_ok=True)
        for size in make_d3font.SIZES:
            make_d3font.build(os.path.join(resource, ttf), out, size)


def intro(vpks, game, mod):
    """G-Man's face and lines (hl2_flex: morphs, rules, phonemes from the original wavs' VDAT chunks), his scene with
    its gestures (hl2_scene), the intro's sounds and blend modes (build_intro); expressions/phonemes.txt the visemes"""
    out = os.path.join(mod, 'models', 'md5', 'hl2', 'gman')
    wavs = []
    for n in build_intro.LINES:
        src = vpks.get('sound/vo/gman_misc/gman_%s.wav' % n)
        port_sounds.convert(src, os.path.join(mod, 'sound', 'hl2', 'vo', 'gman_misc', 'gman_%s.wav' % n))
        wavs.append(src)
    hl2_flex.main(os.path.join(port_viewmodels.WORK, 'models', 'gman_high.mdl'), out, 'gman_high', *wavs, mod=mod)
    vpks.get('models/gman_gestures.mdl')
    vpks.get('models/gman_gestures.ani')
    vpks.get('scenes/scenes.image')
    hl2_scene.main(port_viewmodels.WORK, mod)
    os.makedirs(os.path.join(mod, 'expressions'), exist_ok=True)
    # in the VPK (hl2_pak), not loose in the game folder: a Steam install has no expressions/phonemes.txt on disk
    phonemes = vpks.get('expressions/phonemes.txt') or os.path.join(game, 'expressions', 'phonemes.txt')
    shutil.copy2(phonemes, os.path.join(mod, 'expressions', 'phonemes.txt'))
    build_intro.main(game, mod)


def main(doom, hl2, mod, hl2dm):
    if not os.path.isfile(os.path.join(hl2dm, 'hl2mp', 'hl2mp_pak_dir.vpk')):
        raise ValueError('Half-Life 2 Deathmatch folder is required (current Steam version)')
    base = os.path.join(doom, 'base')
    game = os.path.join(hl2, 'hl2')
    resource = os.path.join(game, 'resource')
    if os.path.exists(mod):
        shutil.rmtree(mod)
    step('our data')
    shutil.copytree(DATA, mod)
    vpks = port_viewmodels.Vpks(game)
    step('weapons')
    for w in list(port_viewmodels.WEAPONS) + list(port_viewmodels.PROPS):
        port_viewmodels.port(vpks, mod, w)
    step('sounds')
    sounds(vpks, mod)
    step('suit voice')
    build_hev.main(game, mod)
    step('static models')
    for name, forward in PROP_ASE.items():
        src = os.path.join(mod, 'models', 'md5', 'hl2', name, PROP_FILE.get(name, name) + '.md5mesh')
        dst = os.path.join(mod, 'models', 'hl2', name, PROP_FILE.get(name, name) + '.ase')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        md5_to_ase.main(src, dst, *(['--zforward'] if forward else []))
    step('sprites')
    build_sprites.extract = vpks.get
    build_sprites.main(port_viewmodels.WORK, mod)
    step('weapon defs')
    build_weapon_defs.main(base, mod)
    step('fonts')
    fonts(resource, mod)
    step('hud')
    build_hud.HL2_RESOURCE = resource
    build_hud.main(base, mod)
    build_crosshair.main(resource, mod)
    build_damage.main(mod)
    build_hl2_arms.main(base, mod)
    build_pda.main(base, mod)
    step('menu')
    build_menu.main(base, game, mod)
    step('intro')
    intro(vpks, game, mod)
    step('freeman')
    build_freeman.main(os.path.join(THIRDPARTY, 'freeman'), game, mod)
    build_freeman_body.main(base, mod)
    step('deathmatch player animations')
    build_hl2dm_player.main(hl2dm, base, mod)
    print('done', mod)


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
