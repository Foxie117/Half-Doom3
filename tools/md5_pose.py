"""Pose an md5mesh with a frame of an md5anim and draw it flat shaded, orthographic: a quick look at a body on another
body's animation (build_freeman_body.py) without the game.

Usage: md5_pose.py <out.png> <frame> <anim.md5anim> <mesh.md5mesh> [<mesh.md5mesh> ...]
  each mesh is drawn front (from +X) and side (from +Y) at that frame; files are paths, or paths in Doom's paks with
  D3HL2_DOOM_BASE set to the base folder.
"""
import os
import re
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_hl2_arms as arms  # noqa: E402


def read(path):
    if os.path.exists(path):
        return open(path, encoding='latin1').read().replace('\r\n', '\n')
    return arms.newest(os.environ['D3HL2_DOOM_BASE'], path)


def anim_frame(text, index):
    """[(name, parent, pos, rot)] in the model, joint world transforms at that frame"""
    nums = r'-?[\d.]+(?:e-?\d+)?'
    hier = [l.split() for l in re.search(r'hierarchy \{\n(.*?)\n\}', text, re.S).group(1).strip().split('\n')]
    base = [[float(x) for x in re.findall(nums, l)] for l in
            re.search(r'baseframe \{\n(.*?)\n\}', text, re.S).group(1).strip().split('\n')]
    frames = re.findall(r'frame \d+ \{\n(.*?)\n\}', text, re.S)
    data = [float(x) for x in frames[min(index, len(frames) - 1)].split()]
    out = []
    for i, h in enumerate(hier):
        name, parent, flags, start = h[0].strip('"'), int(h[1]), int(h[2]), int(h[3])
        v = list(base[i])
        k = start
        for c in range(6):
            if flags & (1 << c):
                v[c] = data[k]
                k += 1
        pos, rot = np.array(v[:3]), arms.quat_matrix(np.array(v[3:6]))
        if parent >= 0:
            _, _, ppos, prot = out[parent]
            pos, rot = ppos + prot @ pos, prot @ rot
        out.append((name, parent, pos, rot))
    return out


def skin(mesh_text, joints):
    by_name = {n: (p, r) for n, _, p, r in joints}
    mesh_joints, order = arms.parse(mesh_text)
    tri_all, pos_all, main = [], [], []
    for block in arms.mesh_blocks(mesh_text):
        verts, tris, weights = arms.parse_mesh(block.group(0))
        base = len(pos_all)
        for s, t, start, count in verts:
            p = np.zeros(3)
            for j, bias, off in weights[start:start + count]:
                jp, jr = by_name[order[j]]
                p += bias * (jp + jr @ off)
            pos_all.append(p)
            main.append(order[max(weights[start:start + count], key=lambda w: w[1])[0]])
        tri_all += [(a + base, b + base, c + base) for a, b, c in tris]
    skin.main = main
    return np.array(pos_all), tri_all


def draw(img, pos, tris, axes, box, scale):
    """axes: (screen x, screen depth) as world axis vectors; up is +Z"""
    d = ImageDraw.Draw(img)
    sx, depth = axes
    x0, y0, w, h = box
    cx = (pos @ sx)
    cz = pos[:, 2]
    mid = 0.0 if os.environ.get("POSE_FOCUS") else (cx.min() + cx.max()) / 2
    light = np.array([0.5, 0.3, 0.8]) / np.linalg.norm([0.5, 0.3, 0.8])
    faces = []
    for a, b, c in tris:
        n = np.cross(pos[b] - pos[a], pos[c] - pos[a])
        ln = np.linalg.norm(n)
        if ln < 1e-9:
            continue
        n /= ln
        if n @ depth > 0:        # facing away from the eye at -depth... draw both, shade by abs
            pass
        dep = (pos[a] + pos[b] + pos[c]) @ depth / 3
        faces.append((dep, abs(n @ light), (a, b, c)))
    faces.sort(key=lambda f: -f[0])
    for dep, sh, (a, b, c) in faces:
        pts = [(x0 + w / 2 + (pos[v] @ sx - mid) * scale, y0 + h - 10 - pos[v][2] * scale) for v in (a, b, c)]
        g = int(60 + 180 * sh)
        d.polygon(pts, fill=(g, g, g))


def main(out, frame, anim, *meshes):
    if anim == 'bind':
        # the first mesh's own rest pose
        j, order = arms.parse(read(meshes[0]))
        joints = [(n, j[n]['parent'], j[n]['pos'], j[n]['rot']) for n in order]
    else:
        joints = anim_frame(read(anim), int(frame))
    size = int(os.environ.get("POSE_SIZE", "360"))
    img = Image.new('RGB', (size * 2 * len(meshes), size + 20), (30, 30, 40))
    for i, m in enumerate(meshes):
        pos, tris = skin(read(m), joints)
        focus = os.environ.get('POSE_FOCUS')      # a joint to look at close up, POSE_RADIUS around it
        if focus:
            r = float(os.environ.get('POSE_RADIUS', '8'))
            c = next(p for n, _, p, _ in joints if n == focus)
            # POSE_JOINTS: a regex of the joints whose vertices are drawn (their heaviest weight)
            keep = re.compile(os.environ.get('POSE_JOINTS', '.'))
            near = [bool(keep.search(j)) for j in skin.main]
            tris = [t for t in tris if near[t[0]] and near[t[1]] and near[t[2]]]
            pos = pos - np.array([c[0], c[1], c[2] - r])
            scale = (size - 20) / (2 * r)
        else:
            pos = pos - np.array([pos[:, 0].mean(), pos[:, 1].mean(), pos[:, 2].min()])
            scale = (size - 20) / max(80.0, pos[:, 2].max())
        # front: from +X looking at -X, screen right = -Y; side: from -Y looking at +Y, screen right = +X
        draw(img, pos, tris, (np.array([0, -1.0, 0]), np.array([-1.0, 0, 0])), (i * 2 * size, 0, size, size), scale)
        draw(img, pos, tris, (np.array([1.0, 0, 0]), np.array([0, 1.0, 0])), (i * 2 * size + size, 0, size, size), scale)
        ImageDraw.Draw(img).text((i * 2 * size + 6, size + 4), os.path.basename(m), fill=(200, 200, 200))
    img.save(out)


if __name__ == '__main__':
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
