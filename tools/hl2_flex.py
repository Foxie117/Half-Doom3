"""Export a Source model's face (flexes) for the D3HL2 engine and game code, and the lip sync of voice lines.

Usage: hl2_flex.py <mdl> <md5 out dir> <stem> [<voice wav> ...]

Writes, next to the md5mesh that hl2_to_md5.py made from the same mdl:
  <stem>.md5flex   the vertex morphs per md5 mesh (renderer, idRenderModelMD5): for every mstudioflex_t its flexdesc,
                   flexpair, targets (RampFlexWeight) and its vertices as md5 vertex index, side (0..1, the stereo blend
                   between the flex and its pair), the position delta in model space and the texture coordinates'
                   shift (eyeballs: the iris projection follows the moved vertex, else 0 0)
  <stem>.flexrules the flex controllers (name, min, max), the flexdesc names and the flex rules (Source's RPN ops),
                   which the game turns into flexdesc weights every frame
For every wav: <wav>.phonemes beside the converted one in the mod (sound/hl2/...): the VDAT chunk's phonemes as
"name start end volume" lines (the converted wav loses the chunk).
"""
import os
import re
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import hl2_mdl as h  # noqa: E402

FIXED_POINT_FLAG = 0x200000      # STUDIOHDR_FLAGS_VERT_ANIM_FIXED_POINT_SCALE


def half(r, o):
    return h.half_to_float(r.u16(o))


def md5_vertex_map(m):
    """global VVD vertex -> (md5 mesh index, vertex index), as hl2_to_md5.write_mesh lays the meshes out"""
    by_mat = {}
    for bp, mi, mat, tri in m.triangles:
        by_mat.setdefault(mat, set()).update(tri)
    out = {}
    for mesh_index, (mat, verts) in enumerate(sorted(by_mat.items())):
        for i, v in enumerate(sorted(verts)):
            out[v] = (mesh_index, i)
    return out


def flexes(m):
    """[(flexdesc, flexpair, (t0..t3), [(global vertex, speed, side, delta)])] of LOD 0"""
    r = m.r
    flags = r.i32(152)
    fixed = flags & FIXED_POINT_FLAG
    out = []
    nbp, bpi = r.i32(232), r.i32(236)
    for b in range(nbp):
        o = bpi + b * h.BODYPART_SIZE
        nm, mi = r.i32(o + 4), r.i32(o + 12)
        for k in range(nm):
            mo = o + mi + k * h.MODEL_SIZE
            model_base = r.i32(mo + 84) // 48
            nmesh, meshi = r.i32(mo + 72), r.i32(mo + 76)
            for e in range(nmesh):
                me = mo + meshi + e * h.MESH_SIZE
                vofs = r.i32(me + 12)
                nflex, flexi = r.i32(me + 16), r.i32(me + 20)
                for f in range(nflex):
                    fo = me + flexi + f * 60
                    desc = r.i32(fo)
                    targets = tuple(r.f32(fo + 4 + 4 * t) for t in range(4))
                    nverts, vi = r.i32(fo + 20), r.i32(fo + 24)
                    pair = r.i32(fo + 28)
                    vtype = r.u8(fo + 32)
                    size = 18 if vtype == 1 else 16
                    verts = []
                    for v in range(nverts):
                        va = fo + vi + v * size
                        idx, speed, side = r.u16(va), r.u8(va + 2), r.u8(va + 3)
                        if fixed:
                            raise NotImplementedError('fixed point vertex anims')
                        delta = tuple(half(r, va + 4 + 2 * c) for c in range(3))
                        verts.append((model_base + vofs + idx, speed / 255.0, side / 255.0, delta))
                    out.append((desc, pair, targets, verts))
    return out


def names(m):
    r = m.r
    nfd, fdi, nfc, fci, nfr, fri = [r.i32(260 + 4 * k) for k in range(6)]
    descs = [r.cstr(fdi + i * 4 + r.i32(fdi + i * 4)) for i in range(nfd)]
    ctrls = []
    for i in range(nfc):
        o = fci + i * 20
        ctrls.append((r.cstr(o + r.i32(o + 4)), r.f32(o + 12), r.f32(o + 16)))
    rules = []
    for i in range(nfr):
        o = fri + i * 12
        flex, nops, opi = r.i32(o), r.i32(o + 4), r.i32(o + 8)
        ops = []
        for k in range(nops):
            oo = o + opi + k * 8
            op = r.i32(oo)
            # the operand: a value (const), an index (fetch, 2way, nway, combo, dominate, eyelids), else unused garbage;
            # written in fixed notation: Doom's lexer reads no exponents
            if op == 1:
                ops.append((op, r.f32(oo + 4)))
            elif op in (2, 3, 15, 16, 17, 18, 19, 20, 21):
                ops.append((op, r.i32(oo + 4)))
            else:
                ops.append((op, 0))
        rules.append((flex, ops))
    return descs, ctrls, rules


def write_flex(m, path):
    import hl2_to_md5
    vmap = md5_vertex_map(m)
    eye = hl2_to_md5.eye_axes(m)
    by_mesh = {}
    skipped = 0
    for desc, pair, targets, verts in flexes(m):
        per = {}
        for g, speed, side, delta in verts:
            if g not in vmap:
                skipped += 1
                continue
            # the eyeballs move with the lids. Source projects the iris from the moved vertex (u = 0.5 - s (p - org)
            # . right); ours is baked into the texture coordinates (hl2_to_md5.eye_uvs), so the morph carries the
            # shift of them its move makes, -s (d . right, d . up), and the renderer adds it: the iris stays put
            duv = (0.0, 0.0)
            if g in eye:
                right, up, s = eye[g]
                duv = (-s * float(np.dot(delta, right)), -s * float(np.dot(delta, up)))
            mesh, v = vmap[g]
            per.setdefault(mesh, []).append((v, side, delta, duv))
        for mesh, vs in per.items():
            by_mesh.setdefault(mesh, []).append((desc, pair, targets, vs))
    total = 0
    with open(path, 'w', newline='\n') as f:
        f.write('D3HL2Flex 2\n')
        for mesh in sorted(by_mesh):
            f.write('mesh %d %d\n' % (mesh, len(by_mesh[mesh])))
            for desc, pair, targets, vs in by_mesh[mesh]:
                f.write('flex %d %d %.6f %.6f %.6f %.6f %d\n' % ((desc, pair) + targets + (len(vs),)))
                for v, side, d, duv in vs:
                    f.write('%d %.4f %.6f %.6f %.6f %.6f %.6f\n' % (v, side, d[0], d[1], d[2], duv[0], duv[1]))
                total += len(vs)
    return total, skipped


def eyelid_rules(m, descs):
    """$eyelid: the mesh flexes of "upper_right" etc. ramp over the lid's height (targets -11 -10 lowerer neutral, then
    neutral raiser 10 11), and the model carries no rule for it: the lid height is the lowerer / neutral / raiser
    weights times their heights. Without it the weight stays 0, between lowerer and neutral: half-closed lids"""
    heights = {}
    for desc, pair, t, verts in flexes(m):
        h = heights.setdefault(desc, {})
        if t[0] <= -10.5:
            h['lowerer'], h['neutral'] = t[2], t[3]
        elif t[3] >= 10.5:
            h['raiser'] = t[1]
    rules = []
    for desc, h in sorted(heights.items()):
        parts = [(descs.index(descs[desc] + '_' + k), h[k]) for k in ('lowerer', 'neutral', 'raiser')
                 if k in h and descs[desc] + '_' + k in descs]
        if len(parts) != 3:
            continue
        ops = []
        for i, (f, hk) in enumerate(parts):
            ops += [(3, f), (1, hk), (6, 0)] + ([(4, 0)] if i else [])
        rules.append((desc, ops))
    return rules


def write_rules(m, path):
    descs, ctrls, rules = names(m)
    rules = rules + eyelid_rules(m, descs)     # after the lowerer / neutral / raiser rules they read
    with open(path, 'w', newline='\n') as f:
        f.write('D3HL2FlexRules 1\ncontrollers %d\n' % len(ctrls))
        for n, lo, hi in ctrls:
            f.write('"%s" %.6f %.6f\n' % (n, lo, hi))
        f.write('flexes %d\n' % len(descs))
        for n in descs:
            f.write('"%s"\n' % n)
        f.write('rules %d\n' % len(rules))
        for flex, ops in rules:
            f.write('%d %d %s\n' % (flex, len(ops), ' '.join('%d %.6f' % op for op in ops)))
    return len(ctrls), len(descs), len(rules)


def phonemes(wav):
    d = open(wav, 'rb').read()
    i = 12
    while i < len(d) - 8:
        cid, ln = d[i:i + 4], struct.unpack_from('<I', d, i + 4)[0]
        if cid == b'VDAT':
            text = d[i + 8:i + 8 + ln].decode('latin1')
            return [(p, float(a), float(b), float(v)) for p, a, b, v in
                    re.findall(r'^\s*\d+\s+(\S+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$', text, re.M)]
        i += 8 + ln + (ln & 1)
    return []


def main(mdl, out_dir, stem, *wavs, mod=None):
    m = h.Model(mdl)
    n, skipped = write_flex(m, os.path.join(out_dir, stem + '.md5flex'))
    c, d, ru = write_rules(m, os.path.join(out_dir, stem + '.flexrules'))
    print('%s: %d flexed vertices (%d not in the md5), %d controllers, %d flexes, %d rules' % (stem, n, skipped, c, d, ru))
    for wav in wavs:
        ph = phonemes(wav)
        rel = wav.replace('\\', '/').split('/sound/', 1)[1]
        dst = os.path.join(mod or out_dir, 'sound', 'hl2', os.path.splitext(rel)[0] + '.phonemes')
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, 'w', newline='\n') as f:
            f.write(''.join('%s %.3f %.3f %.3f\n' % p for p in ph))
        print('  %s: %d phonemes' % (rel, len(ph)))


if __name__ == '__main__':
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(1)
    main(*sys.argv[1:])
