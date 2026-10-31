"""Bake an md5mesh's bind pose into a static ASE model, for entities without an animator (projectiles, props).

Usage: md5_to_ase.py <in.md5mesh> <out.ase> [--zforward]

--zforward: projectiles. Source models face +X, Doom projectiles fly along their model z axis
(idProjectile::Launch), so (x, y, z) becomes (-z, y, x).

Doom 3 draws md5 meshes only on animated entities; idProjectile and friends need a static format. The ASE
reader (dhewm3 renderer/Model_ase.cpp) takes *MESH_FACE A/B/C as Doom indexes 0/2/1 and flips *MESH_TVERT v,
so md5 triangles (a, b, c) are written as A=a B=c C=b and texture v as 1 - v. Each md5 mesh's shader becomes
a *BITMAP "//base/<shader>", which the reader turns back into the material name.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from md5_to_smd import parse_mesh, quat_rotate  # noqa: E402


def bind_vertices(joints, mesh):
    out = []
    for u, v, start, count in mesh['verts']:
        p = [0.0, 0.0, 0.0]
        for j, bias, wpos in mesh['weights'][start:start + count]:
            r = quat_rotate(joints[j]['quat'], wpos)
            for k in range(3):
                p[k] += bias * (joints[j]['pos'][k] + r[k])
        out.append((p, (u, v)))
    return out


def main(src, dst, *opts):
    zforward = '--zforward' in opts
    joints, meshes = parse_mesh(src)
    lines = ['*3DSMAX_ASCIIEXPORT\t200', '*COMMENT "D3HL2: tools/md5_to_ase.py from %s"' % os.path.basename(src),
             '*MATERIAL_LIST {', '\t*MATERIAL_COUNT %d' % len(meshes)]
    for i, m in enumerate(meshes):
        lines += ['\t*MATERIAL %d {' % i, '\t\t*MATERIAL_NAME "%s"' % m['shader'], '\t\t*MAP_DIFFUSE {',
                  '\t\t\t*BITMAP "//base/%s"' % m['shader'], '\t\t}', '\t}']
    lines.append('}')
    for i, m in enumerate(meshes):
        verts = bind_vertices(joints, m)
        if zforward:
            verts = [((-p[2], p[1], p[0]), uv) for p, uv in verts]
        lines += ['*GEOMOBJECT {', '\t*NODE_NAME "mesh%d"' % i, '\t*MESH {',
                  '\t\t*MESH_NUMVERTEX %d' % len(verts), '\t\t*MESH_NUMFACES %d' % len(m['tris']),
                  '\t\t*MESH_VERTEX_LIST {']
        lines += ['\t\t\t*MESH_VERTEX %d\t%.6f\t%.6f\t%.6f' % (k, p[0], p[1], p[2]) for k, (p, _) in enumerate(verts)]
        lines += ['\t\t}', '\t\t*MESH_FACE_LIST {']
        # the reader takes the rest of the line after C (3ds Max writes edge flags, smoothing and material id
        # there); without them it would swallow the next face
        lines += ['\t\t\t*MESH_FACE %d:\tA: %d\tB: %d\tC: %d\tAB: 1\tBC: 1\tCA: 1\t*MESH_SMOOTHING 1\t*MESH_MTLID 0'
                  % (k, a, c, b) for k, (a, b, c) in enumerate(m['tris'])]
        lines += ['\t\t}', '\t\t*MESH_NUMTVERTEX %d' % len(verts), '\t\t*MESH_TVERTLIST {']
        lines += ['\t\t\t*MESH_TVERT %d\t%.6f\t%.6f\t0.000000' % (k, uv[0], 1.0 - uv[1]) for k, (_, uv) in enumerate(verts)]
        lines += ['\t\t}', '\t\t*MESH_NUMTVFACES %d' % len(m['tris']), '\t\t*MESH_TFACELIST {']
        lines += ['\t\t\t*MESH_TFACE %d\t%d\t%d\t%d' % (k, a, c, b) for k, (a, b, c) in enumerate(m['tris'])]
        lines += ['\t\t}', '\t}', '\t*MATERIAL_REF %d' % i, '}']
    with open(dst, 'w', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    print(dst, sum(len(m['tris']) for m in meshes), 'triangles')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
