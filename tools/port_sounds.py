"""Port Half-Life 2 sound script entries into a Doom 3 sound shader file.

Usage: port_sounds.py <hl2 game dir> <mod dir> <sndshd name> <HL2 sound name> [...]
  e.g. port_sounds.py game/hl2 d3/d3hl2 hl2_pistol Weapon_Pistol.Single Weapon_Pistol.Reload

Reads every scripts/*sounds*.txt (KeyValues), and for each named entry extracts its "wave" / "rndwave" files
from the VPKs, converts them with ffmpeg to mono 16-bit PCM (Doom 3 plays 11025/22050/44100 Hz) into
<mod>/sound/hl2/..., and writes a shader named hl2_<name lowercased, '.' -> '_'> into
<mod>/sound/<sndshd name>.sndshd. Several waves become one shader Doom picks from at random.
Volume: HL2's linear volume (the mean of a "low,high" range, VOL_NORM = 1) as dB. Distances: Doom's player
weapon sounds' 10 / 30, explosions 20 / 100 (SNDLVL_GUNFIRE and up). Pitch: with --pitch among the names, baked into
copies of the waves (the middle of a range; Doom 3 shaders have no pitch), named <wave>_p<percent>.wav.
"""
import glob
import math
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import port_viewmodels  # noqa: E402  (Vpks, WORK)

PREFIX_CHARS = '*#@><^)}$!?&~`+%'


def parse_keyvalues(text):
    """Minimal KeyValues parser: returns a list of (key, value) where value is str or a nested list."""
    tokens = re.findall(r'"([^"]*)"|([{}])|([^\s{}"]+)', re.sub(r'//[^\n]*', '', text))
    pos = 0

    def block():
        nonlocal pos
        out = []
        while pos < len(tokens):
            q, brace, bare = tokens[pos]
            pos += 1
            if brace == '}':
                return out
            key = q if q or not bare else bare
            if brace == '{':
                continue
            if pos >= len(tokens):
                break
            q2, brace2, bare2 = tokens[pos]
            pos += 1
            if brace2 == '{':
                out.append((key, block()))
            else:
                out.append((key, q2 if q2 or not bare2 else bare2))
                # skip conditional tags like [$WIN32]
                if pos < len(tokens) and tokens[pos][2].startswith('['):
                    pos += 1
        return out
    return block()


def load_entries(game_dir):
    entries = {}
    for path in sorted(glob.glob(os.path.join(game_dir, 'scripts', '*sounds*.txt'))):
        for key, value in parse_keyvalues(open(path, encoding='latin1').read()):
            if isinstance(value, list):
                entries.setdefault(key.lower(), value)
    return entries


def waves_of(entry):
    out = []
    for k, v in entry:
        if k.lower() == 'wave' and isinstance(v, str):
            out.append(v)
        elif k.lower() == 'rndwave' and isinstance(v, list):
            out += [w for kk, w in v if kk.lower() == 'wave']
    return [w.lstrip(PREFIX_CHARS).replace('\\', '/') for w in out]


def volume_db(entry):
    v = dict((k.lower(), val) for k, val in entry if isinstance(val, str)).get('volume', '1')
    if 'VOL_NORM' in v.upper():
        return 0.0
    parts = [float(p) for p in v.split(',') if p.strip()]
    lin = sum(parts) / len(parts)
    return 20 * math.log10(max(lin, 1e-3))


# the windowed installer has no console, so every ffmpeg would open its own
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def convert(src, dst, pitch=1.0):
    """pitch: Source's pitch as a factor (1.35 for "135"): the sound played that much faster, so higher and shorter"""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    ffmpeg = os.environ.get('D3HL2_FFMPEG', 'ffmpeg')
    # ffmpeg -i prints the stream's rate on stderr
    info = subprocess.run([ffmpeg, '-hide_banner', '-i', src], stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=NO_WINDOW).stderr.decode('latin1')
    found = re.search(r'(\d+) Hz', info)
    src_rate = int(found.group(1)) if found else 44100
    rate = src_rate if src_rate in (11025, 22050, 44100) else 44100
    pitched = ['-af', 'asetrate=%d,aresample=%d' % (round(src_rate * pitch), rate)] if abs(pitch - 1.0) > 1e-3 else []
    subprocess.run([ffmpeg, '-y', '-v', 'error', '-i', src] + pitched + ['-ac', '1', '-ar', str(rate), '-c:a', 'pcm_s16le', dst],
                   stdin=subprocess.DEVNULL, capture_output=True, creationflags=NO_WINDOW, check=True)


# a pitched copy is named <wave>_p<percent>.wav: build_all.sounds() remakes it from the plain wave
PITCH_SUFFIX = re.compile(r'^(.*)_p(\d+)$')


def pitch_of(entry):
    """Source's "pitch" ("130,140" or "70"), as a factor: the middle of a range (Doom 3 shaders have no random pitch)"""
    v = dict((k.lower(), val) for k, val in entry if isinstance(val, str)).get('pitch', '100')
    if 'PITCH_NORM' in v.upper():
        return 1.0
    parts = [float(p) for p in v.split(',') if p.strip()]
    return sum(parts) / len(parts) / 100.0


def main(game_dir, mod, shd_name, *names):
    """--pitch among the names: the entries' pitch is baked into copies of their waves (<wave>_p<percent>.wav)"""
    with_pitch = '--pitch' in names
    names = [n for n in names if n != '--pitch']
    vpks = port_viewmodels.Vpks(game_dir)
    entries = load_entries(game_dir)
    out = ['// Half-Life 2 sounds from scripts/*sounds*.txt, built by tools/port_sounds.py\n']
    for name in names:
        entry = entries.get(name.lower())
        assert entry is not None, name
        pitch = pitch_of(entry) if with_pitch else 1.0
        if abs(pitch - 1.0) < 0.02:
            pitch = 1.0
        waves = []
        for w in waves_of(entry):
            src = vpks.get('sound/' + w)
            if src is None:
                print('  missing', w)
                continue
            base = os.path.splitext(w)[0].lower()
            rel = 'sound/hl2/' + base + ('' if pitch == 1.0 else '_p%d' % round(pitch * 100)) + '.wav'
            convert(src, os.path.join(mod, rel), pitch)
            waves.append(rel)
        if not waves:
            print('  skipped', name, '(no wave in the VPKs)')
            continue
        level = dict((k.lower(), v) for k, v in entry if isinstance(v, str)).get('soundlevel', '')
        far = any(s in level.upper() for s in ('SNDLVL_GUNFIRE', 'SNDLVL_140', 'SNDLVL_150', 'SNDLVL_180'))
        explosion = 'explo' in name.lower() or 'explode' in name.lower()
        dist = (20, 100) if explosion else (10, 30)
        shader = 'hl2_' + name.lower().replace('.', '_')
        out.append('%s {\n\tminDistance\t%d\n\tmaxDistance\t%d\n\tvolume\t\t%.1f\n%s%s}\n' % (
            shader, dist[0], dist[1], min(volume_db(entry) + 9.0, 0.0) if 'physcannon' in shader else volume_db(entry),  # quiet in Doom's mix
            '' if far or explosion else '',
            ''.join('\t%s\n' % w for w in waves)))
        print(shader, len(waves), 'wave(s)')
    with open(os.path.join(mod, 'sound', shd_name + '.sndshd'), 'w', newline='\n') as f:
        f.write('\n'.join(out))


if __name__ == '__main__':
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
