"""Build the HEV suit voice: HL2 scripts/sentences.txt sentences rendered to one wav each + a sound shader file.

Usage: build_hev.py <hl2 game dir> <mod dir>

A sentence is a word list, e.g. HEV_DMG4 "hl1/fvox/(p160) boop, boop, boop, (p100) minor_fracture": the first
word carries the directory, a comma plays the "_comma" pause word, a modifier in parentheses on its own
applies to every following word ((p160) pitch 160 %), attached to a word only to that word
(power_restored(e30): end at 30 % of the wav). Modifiers: pNNN pitch (resampled, so also faster), sNN / eNN
start / end in percent of the word, vNN volume percent. Output: <mod>/sound/hl2/hev/<name>.wav (16-bit mono
22050) and <mod>/sound/hl2_hev.sndshd with hl2_hev_<name> per sentence and hl2_hev_<group> for groups with
several numbered sentences (HEV_DEAD -> DEAD0, DEAD1), which Doom picks from at random.
"""
import io
import os
import re
import sys
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import port_viewmodels  # noqa: E402

RATE = 22050
WANTED = re.compile(r'^HEV_(AAx|DMG[0-7]|HLTH[1-3]|MED1|HEAL7|AMO0|DEAD[01]|DET[0-2]|E[0-4]|[0-9]+P)$')


def read_wav(path):
    w = wave.open(path)
    n, width, rate, ch = w.getnframes(), w.getsampwidth(), w.getframerate(), w.getnchannels()
    raw = w.readframes(n)
    if width == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    else:
        a = np.frombuffer(raw, '<i2').astype(np.float32) / 32768
    if ch > 1:
        a = a.reshape(-1, ch).mean(1)
    return a, rate


def resample(a, factor):
    """play `a` factor times as fast (pitch * factor), linear interpolation"""
    n = max(1, int(len(a) / factor))
    x = np.linspace(0, len(a) - 1, n)
    return np.interp(x, np.arange(len(a)), a)


def parse_mods(text):
    return {k: float(v) for k, v in re.findall(r'([psevt])(\d+)', text)}


def render(words_text, vpks):
    tokens = words_text.split()
    first = tokens[0]
    directory = first[:first.rfind('/') + 1]
    tokens[0] = first[len(directory):]
    persistent = {'p': 100.0, 'v': 100.0}
    pieces = []
    for tok in tokens:
        if not tok:
            continue
        if re.fullmatch(r'\([^)]*\)', tok):
            persistent.update(parse_mods(tok))
            continue
        comma = tok.endswith(',')
        tok = tok.rstrip(',')
        mods = dict(persistent)
        m = re.match(r'([^(]+)(\(([^)]*)\))?$', tok)
        word = m.group(1)
        if m.group(3):
            mods.update(parse_mods(m.group(3)))
        for w in [word] + (['_comma'] if comma else []):
            path = vpks.get('sound/%s%s.wav' % (directory, w))
            if path is None:
                print('  missing word', directory + w)
                continue
            a, rate = read_wav(path)
            if w != '_comma':
                s, e = mods.get('s', 0) / 100.0, mods.get('e', 100) / 100.0
                a = a[int(len(a) * s):max(int(len(a) * e), int(len(a) * s) + 1)]
                a = a * mods.get('v', 100) / 100.0
            factor = rate / RATE * (mods.get('p', 100) / 100.0 if w != '_comma' else 1.0)
            pieces.append(resample(a, factor))
    return np.concatenate(pieces) if pieces else np.zeros(1)


def write_wav(path, a):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    o = wave.open(path, 'wb')
    o.setnchannels(1)
    o.setsampwidth(2)
    o.setframerate(RATE)
    o.writeframes((np.clip(a, -1, 1) * 32767).astype('<i2').tobytes())
    o.close()


def main(game_dir, mod):
    vpks = port_viewmodels.Vpks(game_dir)
    text = open(os.path.join(game_dir, 'scripts', 'sentences.txt'), encoding='latin1').read()
    shaders = ['// D3HL2: HEV suit voice from HL2 scripts/sentences.txt, built by tools/build_hev.py\n']
    groups = {}
    for line in text.splitlines():
        m = re.match(r'^(HEV_\w+)\s+([^{]+)', line)
        if not m or not WANTED.match(m.group(1)):
            continue
        name, words = m.group(1), m.group(2).strip()
        a = render(words, vpks)
        rel = 'sound/hl2/hev/%s.wav' % name.lower()
        write_wav(os.path.join(mod, rel), a)
        shaders.append('hl2_%s {\n\tglobal\n\tvolume\t\t0\n\t%s\n}\n' % (name.lower(), rel))
        g = re.match(r'^(HEV_[A-Z]+)\d+$', name)
        if g:
            groups.setdefault(g.group(1), []).append(rel)
        print('%-10s %.2f s  %s' % (name, len(a) / RATE, words))
    for g, rels in groups.items():
        if len(rels) > 1 and g in ('HEV_DEAD',):
            shaders.append('hl2_%s {\n\tglobal\n\tvolume\t\t0\n%s}\n' % (g.lower(), ''.join('\t%s\n' % r for r in rels)))
    with open(os.path.join(mod, 'sound', 'hl2_hev.sndshd'), 'w', newline='\n') as f:
        f.write('\n'.join(shaders))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
