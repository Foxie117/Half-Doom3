"""Export a Source choreo scene (VCD) for idHL2GMan, and bake the gestures it plays into additive md5anims.

Usage: hl2_scene.py <hl2 work root> <mod dir>      (G-Man's intro: scenes/npc/gman/gman_intro.vcd)

Writes
  <mod>/scenes/<scene>.hl2scene     text, read by idHL2GMan::LoadScene:
      speak   <start> <end> "<sound shader>" "<phonemes>"
      gesture <start> <end> "<anim>" <ramp>
      flex    <start> <end> <ramp> <ntracks> then per track "<controller>" <min> <max> <n> (t v)* <nbal> (t v)*
              (a combo track's controller is the name without right_ / left_, its balance samples follow)
      lookat  <start> <end> <ramp>
      blink   <time>
      ramps are <n> (t v)*, times from the event's start; values 0..1
  <mod>/models/md5/hl2/gman/g_<gesture>.md5anim
      additive (deltas in the joints' own space, identity elsewhere): the gesture's autolayers (apexDelta, loopDelta)
      run as studio's AccumulateSeqLayers would over its cycle, the loop in real time (STUDIO_REALTIME);
      idHL2GMan applies them after the animation (JOINTMOD_LOCAL_POST), Source's delta * base
"""
import math
import os
import sys

import hl2_mdl as h
import hl2_to_md5
import hl2_vcd

SCENE = 'scenes/npc/gman/gman_intro.vcd'
MODEL = 'models/gman_high.mdl'
GESTURES = 'models/gman_gestures.mdl'
OUT_MODEL = 'models/md5/hl2/gman'
# the VCD's sound names -> the mod's sound shaders (sound/hl2_intro.sndshd) and phoneme tracks (hl2_flex.py)
SOUNDS = {'Trainride.gman_%s' % n: ('hl2_gman_%s' % n, 'sound/hl2/vo/gman_misc/gman_%s.phonemes' % n)
          for n in ('riseshine', '02', '03', '04')}

STUDIO_AL_SPLINE, STUDIO_AL_XFADE, STUDIO_REALTIME = 0x40, 0x80, 0x100


def ramp(points):
    return '%d %s' % (len(points), ' '.join('%.4f %.4f' % p for p in points))


def write_scene(sc, path):
    lines = ['D3HL2Scene 1']
    gestures = set()
    for a in sc.actors:
        for c in a['channels']:
            for e in c['events']:
                t = e['type']
                if t == 'speak' and e['param1'] in SOUNDS:
                    lines.append('speak %.4f %.4f "%s" "%s"' % ((e['start'], e['end']) + SOUNDS[e['param1']]))
                elif t == 'gesture' and e['param1']:
                    gestures.add(e['param1'])
                    lines.append('gesture %.4f %.4f "g_%s" %s' % (e['start'], e['end'], e['param1'].lower(),
                                                                ramp(e['ramp'])))
                elif t == 'flexanimation':
                    tracks = [tr for tr in e['flex'] if tr['active'] and tr['samples']]
                    lines.append('flex %.4f %.4f %s %d' % (e['start'], e['end'], ramp(e['ramp']), len(tracks)))
                    for tr in tracks:
                        bal = tr.get('combo_samples', []) if tr['combo'] else []
                        lines.append('\t"%s" %.4f %.4f %s %s' % (
                            tr['name'], tr['min'], tr['max'], ramp([s[:2] for s in tr['samples']]),
                            ramp([s[:2] for s in bal])))
                elif t == 'lookat':
                    lines.append('lookat %.4f %.4f %s' % (e['start'], e['end'], ramp(e['ramp'])))
                elif t == 'generic' and e['param1'] == 'AI_BLINK':
                    lines.append('blink %.4f' % e['start'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return gestures, len(lines) - 1


# ---------------------------------------------------------------- gestures

def qscale(q, s):
    """QuaternionScale: the rotation's angle times s"""
    x, y, z, w = q
    if w < 0:
        x, y, z, w = -x, -y, -z, -w
    sin = math.sqrt(x * x + y * y + z * z)
    if sin < 1e-9:
        return (0.0, 0.0, 0.0, 1.0)
    ang = 2.0 * math.atan2(sin, w) * s
    k = math.sin(ang * 0.5) / sin
    return (x * k, y * k, z * k, math.cos(ang * 0.5))


def spline(s):
    return s * s * (3.0 - 2.0 * s)


def seq_offset(m, i):
    return m.r.i32(192) + i * h.SEQDESC_SIZE


def autolayers(m, si):
    r, o = m.r, seq_offset(m, si)
    out = []
    for k in range(r.i32(o + 148)):
        lo = o + r.i32(o + 152) + k * 24
        seq = r.i16(lo)
        wo = seq_offset(m, seq)
        wi = r.i32(wo + 156)
        weights = [r.f32(wo + wi + 4 * b) for b in range(len(m.bones))]
        out.append({'seq': seq, 'flags': r.i32(lo + 4), 'start': r.f32(lo + 8), 'peak': r.f32(lo + 12),
                    'tail': r.f32(lo + 16), 'end': r.f32(lo + 20), 'weights': weights})
    return out


def lerp_pose(frames, f, loop):
    n = len(frames)
    if loop:
        f %= (n - 1) if n > 1 else 1
    f = min(max(f, 0.0), n - 1)
    a = int(math.floor(f))
    b = min(a + 1, n - 1)
    t = f - a
    out = []
    for (pa, qa), (pb, qb) in zip(frames[a], frames[b]):
        if sum(x * y for x, y in zip(qa, qb)) < 0:
            qb = tuple(-c for c in qb)
        q = h.quat_normalize(tuple(x + (y - x) * t for x, y in zip(qa, qb)))
        out.append((tuple(x + (y - x) * t for x, y in zip(pa, pb)), q))
    return out


def bake_gesture(g, name):
    """the gesture's summed delta per frame of its own sequence: [frame][bone] (pos, quat), and its fps"""
    si = [s['label'] for s in g.sequences].index(name)
    top = g.anims[g.sequences[si]['anims'][0]]
    n, fps = top['numframes'], top['fps']
    layers = autolayers(g, si)
    decoded = {}
    for L in layers:
        decoded[L['seq']] = g.decode_anim(g.sequences[L['seq']]['anims'][0])
    out = []
    for f in range(n):
        cycle = f / float(max(n - 1, 1))
        pose = [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)) for _ in g.bones]
        for L in layers:
            if L['start'] == L['end'] or not (L['start'] <= cycle < L['end'] or (f == n - 1 and cycle <= L['end'])):
                continue
            s = 1.0
            if cycle < L['peak'] and L['start'] != L['peak']:
                s = (cycle - L['start']) / (L['peak'] - L['start'])
            elif cycle > L['tail'] and L['end'] != L['tail']:
                s = (L['end'] - cycle) / (L['end'] - L['tail'])
            if L['flags'] & STUDIO_AL_SPLINE:
                s = spline(s)
            seq = g.sequences[L['seq']]
            frames = decoded[L['seq']]
            if seq['flags'] & STUDIO_REALTIME:
                lp = lerp_pose(frames, f / fps * g.anims[seq['anims'][0]]['fps'], True)
            else:
                lc = (cycle - L['start']) / (L['end'] - L['start'])
                lp = lerp_pose(frames, lc * (len(frames) - 1), bool(seq['flags'] & 1))
            for b, ((p, q), w) in enumerate(zip(lp, L['weights'])):
                if w <= 0:
                    continue
                (bp, bq) = pose[b]
                dq = qscale(q, s * w)
                pose[b] = (tuple(x + y * s * w for x, y in zip(bp, p)), h.quat_normalize(h.quat_mul(dq, bq)))
        out.append(pose)
    return out, fps


def write_delta_anim(path, joints, by_joint, frames, fps, label):
    """frames: [frame][joint index into `joints`] -> (pos, quat) delta; joints without one stay identity"""
    nj = len(joints)
    ident = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))

    def full(fr):
        return [fr[by_joint[i]] if i in by_joint else ident for i in range(nj)]

    with open(path, 'w', newline='\n') as f:
        f.write('MD5Version 10\ncommandline "hl2_scene.py %s (additive)"\n\n' % label)
        f.write('numFrames %d\nnumJoints %d\nframeRate %d\nnumAnimatedComponents %d\n\n' % (
            len(frames), nj, round(fps), nj * 6))
        f.write('hierarchy {\n')
        for i, (name, parent) in enumerate(joints):
            f.write('\t"%s"\t%d 63 %d\n' % (name, parent, i * 6))
        f.write('}\n\nbounds {\n')
        for _ in frames:
            f.write('\t( -24 -24 0 ) ( 24 24 76 )\n')
        f.write('}\n\nbaseframe {\n')
        for p, q in full(frames[0]):
            f.write('\t( %s ) ( %s )\n' % (hl2_to_md5.fmt(p), hl2_to_md5.fmt(hl2_to_md5.md5q(q)[:3])))
        f.write('}\n')
        for fi, fr in enumerate(frames):
            f.write('\nframe %d {\n' % fi)
            for p, q in full(fr):
                f.write('\t%s %s\n' % (hl2_to_md5.fmt(p), hl2_to_md5.fmt(hl2_to_md5.md5q(q)[:3])))
            f.write('}\n')


def main(work, mod):
    sc = hl2_vcd.Image(os.path.join(work, 'scenes', 'scenes.image')).scene(SCENE)
    out = os.path.join(mod, os.path.splitext(SCENE)[0].replace('scenes/npc/gman', 'scenes') + '.hl2scene')
    gestures, n = write_scene(sc, out)
    print('%s: %d events' % (out, n))

    m = h.Model(os.path.join(work, MODEL))
    joints, _ = hl2_to_md5.build_skeleton(m)
    g = h.Model(os.path.join(work, GESTURES))
    gnames = [b['name'] for b in g.bones]
    by_joint = {i: gnames.index(name) for i, (name, _) in enumerate(joints) if name in gnames}
    for name in sorted(gestures):
        frames, fps = bake_gesture(g, name)
        path = os.path.join(mod, OUT_MODEL, 'g_%s.md5anim' % name.lower())
        write_delta_anim(path, joints, by_joint, frames, fps, name)
        print('  %s: %d frames at %g fps' % (path, len(frames), fps))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
