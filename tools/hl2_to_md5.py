"""Convert a Source view model (MDL v44-v49) to Doom 3 md5mesh + one md5anim per sequence.

Usage: hl2_to_md5.py <model.mdl> <out_dir> <material_prefix>
  e.g. hl2_to_md5.py work/hl2/models/weapons/v_shotgun.mdl d3/d3hl2/models/md5/weapons/hl2_shotgun_view \
       models/weapons/hl2/shotgun

Writes <out_dir>/<mdl stem>.md5mesh, <out_dir>/<sequence>.md5anim and <out_dir>/sequences.txt
(sequence, activity, frames, fps, events) for writing the model decl and weapon script.

Joints: a root "origin" (identity), the model's bones, then one joint per attachment, named for Doom 3's
idWeapon: muzzle -> "barrel" and "flash", "1" (shell eject) -> "eject".
Doom 3 shares Source's axes (X forward, Y left, Z up) and units, so nothing is rotated or scaled.
md5 stores unit quaternions as x, y, z with w <= 0; Doom triangles are clockwise seen from the front.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import hl2_mdl as h  # noqa: E402

ATTACHMENT_JOINTS = {'muzzle': ['barrel', 'flash'], '1': ['eject']}


def mat_to_quat(m):
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        q = ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, 0.25 * s)
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = (0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s)
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = ((m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s)
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = ((m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s, (m[1, 0] - m[0, 1]) / s)
    return h.quat_normalize(tuple(float(c) for c in q))


def md5q(q):
    q = h.quat_normalize(q)
    return q if q[3] <= 0 else (-q[0], -q[1], -q[2], -q[3])


def build_skeleton(m):
    """Joint list: (name, parent) and a function local_pose(bone_locals) -> joint locals."""
    joints = [('origin', -1)] + [(b['name'], b['parent'] + 1) for b in m.bones]
    extra = []
    for a in m.attachments:
        loc = a['local']
        pos = tuple(float(c) for c in loc[:, 3])
        quat = mat_to_quat(loc[:, :3])
        # Doom's names for the ones idWeapon uses, else the attachment's own name ("att_fork1t") for effects
        names = ATTACHMENT_JOINTS.get(a['name']) or ['att_' + a['name'].lower()]
        for name in names:
            joints.append((name, a['bone'] + 1))
            extra.append((pos, quat))

    def locals_for(bone_locals):
        return [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))] + list(bone_locals) + extra
    return joints, locals_for


def fmt(v):
    return ' '.join('%.10g' % c for c in v)


def eye_uvs(m):
    """the eyes shader's iris projection (studiorender ComputeEyeballState) as the eyeball vertices' own texture
    coordinates: u = 0.5 - iris_scale * dot( p - org, right ), v the same along up, right = forward x up, org / up /
    forward from the eyeball's bone space into the model's; hl2_materials.py draws the iris over the sclera's colour
    into a texture for them. Doom's stages have one set of coordinates, so the sclera's veins are lost"""
    out = {}
    for verts, org, right, up, s in eye_meshes(m):
        for v in verts:
            d = np.array(m.vertices[v]['pos']) - org
            out[v] = (0.5 - s * float(d @ right), 0.5 - s * float(d @ up))
    return out


def eye_axes(m):
    """per eyeball vertex (right, up, iris_scale) of its iris projection: hl2_flex.py turns the eyeballs' morphs
    into the texture coordinate shifts that keep the baked iris where Source's shader would project it"""
    out = {}
    for verts, org, right, up, s in eye_meshes(m):
        for v in verts:
            out[v] = (right, up, s)
    return out


def eye_meshes(m):
    """(model vertex indices, org, right, up, iris_scale) per eyeball mesh, all in model space"""
    for bp in m.bodyparts:
        for model in bp['models']:
            eyes = []
            for eye in model['eyeballs']:
                ptb = m.bones[eye['bone']]['pose_to_bone']
                rot, t = ptb[:, :3], ptb[:, 3]
                org = rot.T @ (np.array(eye['org']) - t)
                up = rot.T @ np.array(eye['up'])
                fwd = rot.T @ np.array(eye['forward'])
                right = np.cross(fwd, up)
                right /= np.linalg.norm(right)
                up = np.cross(right, fwd)
                up /= np.linalg.norm(up)
                eyes.append((org, right, up, eye['iris_scale']))
            if not eyes:
                continue
            # the eyeball's own "texture" field is 0 here: the eye meshes are the ones on an eyeball* texture, each
            # with the eyeball nearest its centre
            for mesh in model['meshes']:
                if not m.textures[m.skins[0][mesh['material']]].lower().startswith('eyeball'):
                    continue
                base = model['vertexindex'] + mesh['vertexoffset']
                verts = range(base, base + mesh['numvertices'])
                centre = np.mean([m.vertices[v]['pos'] for v in verts], axis=0)
                org, right, up, s = min(eyes, key=lambda e: float(np.linalg.norm(e[0] - centre)))
                yield verts, org, right, up, s


def write_mesh(m, path, mat_prefix, joints, locals_for, bind_local=None):
    if bind_local is None:
        bind_local = [(b['pos'], b['quat']) for b in m.bones]
    world = h.world_pose([p for _, p in joints], locals_for(bind_local))
    material_names = [m.textures[i] for i in m.skins[0]]

    # winding: vote face normals against stored vertex normals
    pos = np.array([v['pos'] for v in m.vertices])
    nrm = np.array([v['normal'] for v in m.vertices])
    vote = 0.0
    for _, _, _, (a, b, c) in m.triangles:
        fn = np.cross(pos[b] - pos[a], pos[c] - pos[a])
        vote += float(fn @ (nrm[a] + nrm[b] + nrm[c]))
    # Doom 3 wants cross(b - a, c - a) pointing away from the front
    flip = vote > 0

    eyes = eye_uvs(m)
    by_mat = {}
    for bp, mi, mat, tri in m.triangles:
        by_mat.setdefault(mat, []).append(tri)

    with open(path, 'w') as f:
        f.write('MD5Version 10\ncommandline "hl2_to_md5.py %s"\n\n' % os.path.basename(path))
        f.write('numJoints %d\nnumMeshes %d\n\njoints {\n' % (len(joints), len(by_mat)))
        for (name, parent), (p, q) in zip(joints, world):
            f.write('\t"%s"\t%d ( %s ) ( %s )\n' % (name, parent, fmt(p), fmt(md5q(q)[:3])))
        f.write('}\n')

        for mat, tris in sorted(by_mat.items()):
            used = sorted({v for t in tris for v in t})
            remap = {v: i for i, v in enumerate(used)}
            f.write('\nmesh {\n\tshader "%s/%s"\n\n\tnumverts %d\n' % (mat_prefix, material_names[mat].lower().replace(" ", "_"), len(used)))
            weights = []
            for vi in used:
                v = m.vertices[vi]
                start = len(weights)
                for bone, w in v['weights']:
                    ptb = m.bones[bone]['pose_to_bone']
                    local = ptb[:, :3] @ np.array(v['pos']) + ptb[:, 3]
                    weights.append((bone + 1, w, local))
                f.write('\tvert %d ( %s ) %d %d\n' % (remap[vi], fmt(eyes.get(vi, v['uv'])), start, len(v['weights'])))
            # triangles of no area (the vertex list keeps their vertices: .md5flex indexes them): Source draws nothing
            # for them, Doom's tangent derivation divides by their area, and the NaN normals spread to the vertices
            # around: G-Man's forehead lit in flickering dark triangles (user 2026-11-16)
            keep = []
            flat = []
            for a, b, c in tris:
                if np.linalg.norm(np.cross(pos[b] - pos[a], pos[c] - pos[a])) > 1e-6:
                    keep.append((a, b, c))
                else:
                    flat.append((a, b, c))
            # such a triangle stitches a T-junction: its three vertices on one line, the middle one on the long edge of
            # the triangle next to it. Dropped alone it left that edge open, and the two sides of it interpolated
            # their lighting from different vertices: a block of light with straight edges on G-Man's forehead under
            # the intro's near lights (user 2026-11-16). The triangle along the long edge is cut at the middle vertex
            for a, b, c in flat:
                pts = (a, b, c)
                far = max(((p, q) for p in pts for q in pts if p < q), key=lambda e: np.linalg.norm(pos[e[1]] - pos[e[0]]))
                mid = next(v for v in pts if v not in far)
                if np.linalg.norm(pos[far[1]] - pos[far[0]]) < 1e-6 or mid in far:
                    continue
                for ti, t in enumerate(keep):
                    for k in range(3):
                        p, q, r = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
                        if {p, q} == set(far):
                            keep[ti] = (p, mid, r)
                            keep.append((mid, q, r))
                            break
                    else:
                        continue
                    break
            tris = keep
            f.write('\n\tnumtris %d\n' % len(tris))
            for ti, (a, b, c) in enumerate(tris):
                if flip:
                    b, c = c, b
                f.write('\ttri %d %d %d %d\n' % (ti, remap[a], remap[b], remap[c]))
            f.write('\n\tnumweights %d\n' % len(weights))
            for wi, (j, w, local) in enumerate(weights):
                f.write('\tweight %d %d %.10g ( %s )\n' % (wi, j, w, fmt(local)))
            f.write('}\n')
    return flip


def write_anim(m, seq, path, joints, locals_for, ai=None):
    ai = seq['anims'][0] if ai is None else ai
    a = m.anims[ai]
    frames = [locals_for(f) for f in m.decode_anim(ai)]
    parents = [p for _, p in joints]
    nj = len(joints)
    with open(path, 'w') as f:
        f.write('MD5Version 10\ncommandline "hl2_to_md5.py %s"\n\n' % seq['label'])
        f.write('numFrames %d\nnumJoints %d\nframeRate %d\nnumAnimatedComponents %d\n\n' % (
            len(frames), nj, round(a['fps']), nj * 6))
        f.write('hierarchy {\n')
        for i, (name, parent) in enumerate(joints):
            f.write('\t"%s"\t%d 63 %d\n' % (name, parent, i * 6))
        f.write('}\n\nbounds {\n')
        for fr in frames:
            world = h.world_pose(parents, fr)
            skinned = m.skin(world[1:1 + len(m.bones)])
            f.write('\t( %s ) ( %s )\n' % (fmt(skinned.min(0)), fmt(skinned.max(0))))
        f.write('}\n\nbaseframe {\n')
        for p, q in frames[0]:
            f.write('\t( %s ) ( %s )\n' % (fmt(p), fmt(md5q(q)[:3])))
        f.write('}\n')
        for fi, fr in enumerate(frames):
            f.write('\nframe %d {\n' % fi)
            for p, q in fr:
                f.write('\t%s %s\n' % (fmt(p), fmt(md5q(q)[:3])))
            f.write('}\n')
    return len(frames), a['fps']


def main(mdl, out_dir, mat_prefix):
    m = h.Model(mdl)
    assert m.check_pose_to_bone() < 1e-3 and m.check_skinning() < 1e-2, 'model self-check failed'
    os.makedirs(out_dir, exist_ok=True)
    joints, locals_for = build_skeleton(m)
    stem = os.path.splitext(os.path.basename(mdl))[0]
    # a prop (no multi-frame sequence) is drawn in its one-frame pose, which can differ from the bones' bind
    # pose (studiomdl folds a root rotation into the animation: w_missile and crossbow_bolt point along +X
    # only in their pose); its static bake (md5_to_ase.py) must see that pose
    pose = None
    if m.sequences and all(m.anims[seq['anims'][0]]['numframes'] < 2 for seq in m.sequences):
        try:
            pose = m.decode_anim(m.sequences[0]['anims'][0])[0]
        except (IndexError, NotImplementedError, ValueError) as e:
            print('pose not decoded (%s), bind pose kept' % e)
    flip = write_mesh(m, os.path.join(out_dir, stem + '.md5mesh'), mat_prefix, joints, locals_for, pose)
    lines = []
    for seq in m.sequences:
        a = m.anims[seq['anims'][0]]
        if a['numframes'] < 2:
            continue            # one-frame poses (third-person gestures) are not view anims
        n, fps = write_anim(m, seq, os.path.join(out_dir, seq['label'] + '.md5anim'), joints, locals_for)
        ev = ' '.join('%s@%.3f:%s' % (e['event'], e['cycle'], e['options'] or e['name']) for e in seq['events'])
        lines.append('%s %s frames=%d fps=%g %s' % (seq['label'], seq['activity'], n, fps, ev))
    # autoplay blend layers (STUDIO_AUTOPLAY): HL2 lays them over every sequence, weighted by a pose parameter
    # (the gravity gun's prong_blend: ProngsShut..ProngsOpen by "active"); each pose goes out as a one-frame anim
    # named after it, which the game blends itself (idHL2GravityGun claws)
    for seq in m.sequences:
        if seq['flags'] & 0x8 and len(seq['anims']) > 1:
            for ai in seq['anims']:
                name = m.anims[ai]['name'].lstrip('@').lower()
                n, fps = write_anim(m, seq, os.path.join(out_dir, name + '.md5anim'), joints, locals_for, ai)
                lines.append('%s POSE:%s frames=%d fps=%g ' % (name, seq['label'], n, fps))
    with open(os.path.join(out_dir, 'sequences.txt'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print('joints', len(joints), 'winding flipped' if flip else 'winding kept', 'materials',
          [m.textures[i] for i in m.skins[0]])
    print('\n'.join(lines))


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
