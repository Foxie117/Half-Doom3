"""Convert Doom 3 md5mesh / md5anim files to Source SMD.

Usage:
  md5_to_smd.py mesh <in.md5mesh> <out.smd> [--skip-shader SUBSTR ...]
  md5_to_smd.py anim <in.md5mesh> <in.md5anim> <out.smd>

Doom 3 and Source share axes (X forward, Y left, Z up) and roughly the same unit, so positions are
copied as is. md5mesh joints are in model space, md5anim joints are parent-relative.
"""
import math
import re
import sys


def quat_w(x, y, z):
    t = 1.0 - x * x - y * y - z * z
    return 0.0 if t < 0.0 else -math.sqrt(t)


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def quat_conj(q):
    return (-q[0], -q[1], -q[2], q[3])


def quat_rotate(q, v):
    p = quat_mul(quat_mul(q, (v[0], v[1], v[2], 0.0)), quat_conj(q))
    return (p[0], p[1], p[2])


def quat_to_smd_euler(q):
    """SMD rotation is (rx, ry, rz) radians with matrix = Rz * Ry * Rx."""
    x, y, z, w = q
    m00 = 1 - 2 * (y * y + z * z)
    m10 = 2 * (x * y + w * z)
    m20 = 2 * (x * z - w * y)
    m21 = 2 * (y * z + w * x)
    m22 = 1 - 2 * (x * x + y * y)
    ry = math.asin(max(-1.0, min(1.0, -m20)))
    if abs(m20) < 0.999999:
        rx = math.atan2(m21, m22)
        rz = math.atan2(m10, m00)
    else:  # gimbal lock: put everything into rx
        m01 = 2 * (x * y - w * z)
        m11 = 1 - 2 * (x * x + z * z)
        rx = math.atan2(-m01 if m20 > 0 else m01, m11)
        rz = 0.0
    return rx, ry, rz


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def normalize(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (0.0, 0.0, 1.0) if n < 1e-12 else (v[0] / n, v[1] / n, v[2] / n)


NUM = r'(-?[\d.]+(?:e-?\d+)?)'


def parse_mesh(path):
    text = open(path, encoding='latin1').read()
    joints = []
    block = re.search(r'joints\s*\{(.*?)\}', text, re.S).group(1)
    for m in re.finditer(r'"([^"]+)"\s+(-?\d+)\s+\(\s*' + r'\s+'.join([NUM] * 3) + r'\s*\)\s+\(\s*'
                         + r'\s+'.join([NUM] * 3) + r'\s*\)', block):
        qx, qy, qz = float(m.group(6)), float(m.group(7)), float(m.group(8))
        joints.append({'name': m.group(1), 'parent': int(m.group(2)),
                       'pos': (float(m.group(3)), float(m.group(4)), float(m.group(5))),
                       'quat': (qx, qy, qz, quat_w(qx, qy, qz))})

    meshes = []
    for mb in re.finditer(r'mesh\s*\{(.*?)\n\}', text, re.S):
        body = mb.group(1)
        shader = re.search(r'shader\s+"([^"]+)"', body).group(1)
        verts = [(float(m.group(2)), float(m.group(3)), int(m.group(4)), int(m.group(5)))
                 for m in re.finditer(r'vert\s+(\d+)\s+\(\s*' + NUM + r'\s+' + NUM + r'\s*\)\s+(\d+)\s+(\d+)', body)]
        tris = [(int(m.group(2)), int(m.group(3)), int(m.group(4)))
                for m in re.finditer(r'tri\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)', body)]
        weights = [(int(m.group(2)), float(m.group(3)), (float(m.group(4)), float(m.group(5)), float(m.group(6))))
                   for m in re.finditer(r'weight\s+(\d+)\s+(\d+)\s+' + NUM + r'\s+\(\s*' + r'\s+'.join([NUM] * 3) + r'\s*\)', body)]
        meshes.append({'shader': shader, 'verts': verts, 'tris': tris, 'weights': weights})
    return joints, meshes


def bind_locals(joints):
    """Parent-relative (pos, quat) of every joint in the bind pose."""
    out = []
    for j in joints:
        if j['parent'] < 0:
            out.append((j['pos'], j['quat']))
        else:
            p = joints[j['parent']]
            inv = quat_conj(p['quat'])
            out.append((quat_rotate(inv, sub(j['pos'], p['pos'])), quat_mul(inv, j['quat'])))
    return out


def write_nodes(f, joints):
    f.write('version 1\nnodes\n')
    for i, j in enumerate(joints):
        f.write('%d "%s" %d\n' % (i, j['name'], j['parent']))
    f.write('end\n')


def write_frame(f, time, locals_):
    f.write('time %d\n' % time)
    for i, (pos, quat) in enumerate(locals_):
        rx, ry, rz = quat_to_smd_euler(quat)
        f.write('%d %.6f %.6f %.6f %.6f %.6f %.6f\n' % (i, pos[0], pos[1], pos[2], rx, ry, rz))


def material_name(shader):
    return shader.split('/')[-1]


def convert_mesh(mesh_path, out_path, skip):
    joints, meshes = parse_mesh(mesh_path)
    with open(out_path, 'w') as f:
        write_nodes(f, joints)
        f.write('skeleton\n')
        write_frame(f, 0, bind_locals(joints))
        f.write('end\ntriangles\n')
        for mesh in meshes:
            if any(s in mesh['shader'] for s in skip):
                continue
            positions, links = [], []
            for u, v, start, count in mesh['verts']:
                p = [0.0, 0.0, 0.0]
                ws = []
                for joint, bias, wpos in mesh['weights'][start:start + count]:
                    j = joints[joint]
                    r = quat_rotate(j['quat'], wpos)
                    for k in range(3):
                        p[k] += (j['pos'][k] + r[k]) * bias
                    ws.append((joint, bias))
                # Source skins with at most 3 bones per vertex
                ws = sorted(ws, key=lambda w: -w[1])[:3]
                total = sum(w[1] for w in ws)
                links.append([(jn, b / total) for jn, b in ws])
                positions.append(tuple(p))

            # md5 triangles are clockwise from the front, SMD wants counter-clockwise
            tris = [(a, c, b) for a, b, c in mesh['tris']]

            # Smooth normals across UV seams: md5 splits vertices there, so group by position
            key = lambda p: (round(p[0], 3), round(p[1], 3), round(p[2], 3))
            acc = {}
            for a, b, c in tris:
                n = cross(sub(positions[b], positions[a]), sub(positions[c], positions[a]))
                for vi in (a, b, c):
                    s = acc.setdefault(key(positions[vi]), [0.0, 0.0, 0.0])
                    for k in range(3):
                        s[k] += n[k]

            mat = material_name(mesh['shader'])
            for tri in tris:
                f.write(mat + '\n')
                for vi in tri:
                    p = positions[vi]
                    n = normalize(acc[key(p)])
                    u, v = mesh['verts'][vi][0], mesh['verts'][vi][1]
                    lk = links[vi]
                    f.write('%d %.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f %d %s\n' % (
                        lk[0][0], p[0], p[1], p[2], n[0], n[1], n[2], u, 1.0 - v, len(lk),
                        ' '.join('%d %.6f' % (jn, b) for jn, b in lk)))
        f.write('end\n')


def convert_anim(mesh_path, anim_path, out_path):
    joints, _ = parse_mesh(mesh_path)
    text = open(anim_path, encoding='latin1').read()
    hierarchy = [(m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)))
                 for m in re.finditer(r'"([^"]+)"\s+(-?\d+)\s+(\d+)\s+(\d+)',
                                      re.search(r'hierarchy\s*\{(.*?)\}', text, re.S).group(1))]
    assert [h[0] for h in hierarchy] == [j['name'] for j in joints], 'anim joints differ from mesh joints'

    base = []
    for m in re.finditer(r'\(\s*' + r'\s+'.join([NUM] * 3) + r'\s*\)\s*\(\s*' + r'\s+'.join([NUM] * 3) + r'\s*\)',
                         re.search(r'baseframe\s*\{(.*?)\}', text, re.S).group(1)):
        base.append([float(m.group(k)) for k in range(1, 7)])

    frames = {}
    for m in re.finditer(r'frame\s+(\d+)\s*\{(.*?)\}', text, re.S):
        frames[int(m.group(1))] = [float(x) for x in m.group(2).split()]

    with open(out_path, 'w') as f:
        write_nodes(f, joints)
        f.write('skeleton\n')
        for fi in sorted(frames):
            data = frames[fi]
            locals_ = []
            for ji, (_, _, flags, start) in enumerate(hierarchy):
                vals = list(base[ji])
                n = 0
                for bit in range(6):
                    if flags & (1 << bit):
                        vals[bit] = data[start + n]
                        n += 1
                qx, qy, qz = vals[3], vals[4], vals[5]
                locals_.append(((vals[0], vals[1], vals[2]), (qx, qy, qz, quat_w(qx, qy, qz))))
            write_frame(f, fi, locals_)
        f.write('end\n')


if __name__ == '__main__':
    args = sys.argv[1:]
    if args[0] == 'mesh':
        skip = []
        if '--skip-shader' in args:
            i = args.index('--skip-shader')
            skip, args = args[i + 1:], args[:i]
        convert_mesh(args[1], args[2], skip)
    elif args[0] == 'anim':
        convert_anim(args[1], args[2], args[3])
    else:
        sys.exit(__doc__)
