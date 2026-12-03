"""Read Source engine models (MDL v44-v49 + VVD + VTX): skeleton, skinned mesh, attachments,
sequences with events, and bone-by-frame animations.

Layouts are the 32-bit on-disk structs of HL2's code (v44-v49 share them, see
Studio_ConvertStudioHdrToNewVersion) and optimize.h for VTX. Method and self-checks follow universal-modder's
techniques/reading-Source engine-models-and-animations.md.

Source model space: X forward, Y left, Z up, inches (same axes as Doom 3).
"""
import math
import os
import struct

import numpy as np

# ---------------------------------------------------------------- math

def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def quat_rotate(q, v):
    x, y, z, w = q
    # v + 2w(q x v) + 2 q x (q x v)
    cx, cy, cz = y * v[2] - z * v[1], z * v[0] - x * v[2], x * v[1] - y * v[0]
    cx2, cy2, cz2 = y * cz - z * cy, z * cx - x * cz, x * cy - y * cx
    return (v[0] + 2 * (w * cx + cx2), v[1] + 2 * (w * cy + cy2), v[2] + 2 * (w * cz + cz2))


def quat_conj(q):
    return (-q[0], -q[1], -q[2], q[3])


def quat_normalize(q):
    n = math.sqrt(sum(c * c for c in q))
    return tuple(c / n for c in q)


def angle_quaternion(rx, ry, rz):
    """Source AngleQuaternion(RadianEuler): matrix = Rz * Ry * Rx."""
    sr, cr = math.sin(rx * 0.5), math.cos(rx * 0.5)
    sp, cp = math.sin(ry * 0.5), math.cos(ry * 0.5)
    sy, cy = math.sin(rz * 0.5), math.cos(rz * 0.5)
    return (sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy,
            cr * cp * sy - sr * sp * cy,
            cr * cp * cy + sr * sp * sy)


def quat_matrix(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def world_pose(parents, local):
    """local: list of (pos, quat) parent-relative -> list of (pos, quat) in model space."""
    out = []
    for i, (p, q) in enumerate(local):
        par = parents[i]
        if par < 0:
            out.append((tuple(p), q))
        else:
            pp, pq = out[par]
            r = quat_rotate(pq, p)
            out.append(((pp[0] + r[0], pp[1] + r[1], pp[2] + r[2]), quat_normalize(quat_mul(pq, q))))
    return out


def half_to_float(h):
    return float(np.frombuffer(struct.pack('<H', h), dtype=np.float16)[0])

# ---------------------------------------------------------------- reader

class Reader:
    def __init__(self, data):
        self.d = data

    def i32(self, o):
        return struct.unpack_from('<i', self.d, o)[0]

    def u32(self, o):
        return struct.unpack_from('<I', self.d, o)[0]

    def i16(self, o):
        return struct.unpack_from('<h', self.d, o)[0]

    def u16(self, o):
        return struct.unpack_from('<H', self.d, o)[0]

    def u8(self, o):
        return self.d[o]

    def f32(self, o):
        return struct.unpack_from('<f', self.d, o)[0]

    def vec(self, o, n=3):
        return struct.unpack_from('<%df' % n, self.d, o)

    def cstr(self, o):
        e = self.d.index(b'\0', o)
        return self.d[o:e].decode('latin1')


BONE_SIZE, BODYPART_SIZE, MODEL_SIZE, MESH_SIZE = 216, 16, 148, 116
TEXTURE_SIZE, ANIMDESC_SIZE, SEQDESC_SIZE, EVENT_SIZE, ATTACHMENT_SIZE = 64, 100, 212, 80, 92

ANIM_RAWPOS, ANIM_RAWROT, ANIM_ANIMPOS, ANIM_ANIMROT, ANIM_DELTA, ANIM_RAWROT2 = 1, 2, 4, 8, 16, 32
ANIMDESC_FRAMEANIM = 0x40   # frame-by-bone style (later engines); not handled
STUDIO_DELTA = 0x0004


class Model:
    def __init__(self, mdl_path):
        stem = mdl_path[:-4]
        self.r = r = Reader(open(mdl_path, 'rb').read())
        assert r.d[:4] == b'IDST', 'not an MDL'
        self.version = r.i32(4)
        self.checksum = r.i32(8)
        self.name = r.cstr(12)

        # bones
        nb, bi = r.i32(156), r.i32(160)
        self.bones = []
        for i in range(nb):
            o = bi + i * BONE_SIZE
            pose_to_bone = np.array(r.vec(o + 96, 12)).reshape(3, 4)
            self.bones.append({
                'name': r.cstr(o + r.i32(o)), 'parent': r.i32(o + 4),
                'pos': r.vec(o + 32), 'quat': r.vec(o + 44, 4), 'rot': r.vec(o + 60),
                'posscale': r.vec(o + 72), 'rotscale': r.vec(o + 84), 'pose_to_bone': pose_to_bone,
            })
        self.parents = [b['parent'] for b in self.bones]

        # textures, texture dirs, skins
        nt, ti = r.i32(204), r.i32(208)
        self.textures = [r.cstr(ti + i * TEXTURE_SIZE + r.i32(ti + i * TEXTURE_SIZE)) for i in range(nt)]
        ncd, cdi = r.i32(212), r.i32(216)
        self.cdtextures = [r.cstr(r.i32(cdi + i * 4)) for i in range(ncd)]
        nskinref, nfam, si = r.i32(220), r.i32(224), r.i32(228)
        self.skins = [[r.i16(si + (f * nskinref + k) * 2) for k in range(nskinref)] for f in range(nfam)]

        # attachments
        na, ai = r.i32(240), r.i32(244)
        self.attachments = []
        for i in range(na):
            o = ai + i * ATTACHMENT_SIZE
            self.attachments.append({'name': r.cstr(o + r.i32(o)), 'bone': r.i32(o + 8),
                                     'local': np.array(r.vec(o + 12, 12)).reshape(3, 4)})

        self._read_bodyparts()
        if os.path.exists(stem + '.vvd'):
            self._read_vvd(stem + '.vvd')
            self._read_vtx(stem + '.dx90.vtx')
        else:
            # animation-only models ($includemodel, gman_gestures.mdl): no mesh
            self.vertices, self.triangles = [], []
        # animation blocks: animations stored in <model>.ani (mstudioanimblock_t datastart / dataend into it)
        nab, abi = r.i32(352), r.i32(356)
        self.animblocks = [(r.i32(abi + k * 8), r.i32(abi + k * 8 + 4)) for k in range(nab)]
        self.ani = Reader(open(stem + '.ani', 'rb').read()) if nab and os.path.exists(stem + '.ani') else None
        self._read_animdescs()
        self._read_sequences()

    # ------------------------------------------------------------ geometry
    def _read_bodyparts(self):
        r = self.r
        nbp, bpi = r.i32(232), r.i32(236)
        self.bodyparts = []
        for b in range(nbp):
            o = bpi + b * BODYPART_SIZE
            models = []
            nm, mi = r.i32(o + 4), r.i32(o + 12)
            for m in range(nm):
                mo = o + mi + m * MODEL_SIZE
                meshes = []
                nmesh, meshi = r.i32(mo + 72), r.i32(mo + 76)
                for k in range(nmesh):
                    me = mo + meshi + k * MESH_SIZE
                    meshes.append({'material': r.i32(me), 'numvertices': r.i32(me + 8), 'vertexoffset': r.i32(me + 12)})
                # eyeballs (mstudioeyeball_t, 172 bytes): the eyes shader projects the iris from these
                eyes = []
                for k in range(r.i32(mo + 100)):
                    eo = mo + r.i32(mo + 104) + k * 172
                    eyes.append({'bone': r.i32(eo + 4), 'org': r.vec(eo + 8), 'zoffset': r.f32(eo + 20),
                                 'radius': r.f32(eo + 24), 'up': r.vec(eo + 28), 'forward': r.vec(eo + 40),
                                 'texture': r.i32(eo + 52), 'iris_scale': r.f32(eo + 60)})
                models.append({'name': r.cstr(mo), 'numvertices': r.i32(mo + 80),
                               'vertexindex': r.i32(mo + 84) // 48, 'meshes': meshes, 'eyeballs': eyes})
            self.bodyparts.append({'name': r.cstr(o + r.i32(o)), 'models': models})

    def _read_vvd(self, path):
        r = Reader(open(path, 'rb').read())
        assert r.d[:4] == b'IDSV'
        assert r.i32(8) == self.checksum, 'VVD checksum differs from MDL'
        nfix, fixstart, vstart = r.i32(48), r.i32(52), r.i32(56)
        nlod0 = r.i32(16)
        raw = np.frombuffer(r.d, dtype=np.uint8)

        def verts(start, count):
            out = []
            for v in range(start, start + count):
                o = vstart + v * 48
                w = r.vec(o, 3)
                bones = [r.u8(o + 12), r.u8(o + 13), r.u8(o + 14)]
                n = r.u8(o + 15)
                out.append({'weights': [(bones[k], w[k]) for k in range(n)],
                            'pos': r.vec(o + 16), 'normal': r.vec(o + 28), 'uv': r.vec(o + 40, 2)})
            return out

        if nfix:
            vs = []
            for f in range(nfix):
                lod, src, num = r.i32(fixstart + f * 12), r.i32(fixstart + f * 12 + 4), r.i32(fixstart + f * 12 + 8)
                if lod >= 0:
                    vs += verts(src, num)
            self.vertices = vs
        else:
            self.vertices = verts(0, nlod0)

    def _read_vtx(self, path):
        r = Reader(open(path, 'rb').read())
        # header: version, vertCacheSize, maxBonesPerStrip (u16), maxBonesPerTri (u16), maxBonesPerVert,
        # checksum @16, numLODs, materialReplacementListOffset, numBodyParts @28, bodyPartOffset @32
        assert r.i32(16) == self.checksum, 'VTX checksum differs from MDL'
        nbp, bpo = r.i32(28), r.i32(32)
        self.triangles = []   # (bodypart, model, material index, (v0, v1, v2) into self.vertices)
        for b in range(nbp):
            bo = bpo + b * 8
            nm, mo = r.i32(bo), r.i32(bo + 4)
            for m in range(nm):
                mho = bo + mo + m * 8
                nlod, lodo = r.i32(mho), r.i32(mho + 4)
                lo = mho + lodo            # LOD 0 only
                nmesh, mesho = r.i32(lo), r.i32(lo + 4)
                model = self.bodyparts[b]['models'][m]
                for k in range(nmesh):
                    meo = lo + mesho + k * 9
                    nsg, sgo = r.i32(meo), r.i32(meo + 4)
                    mesh = model['meshes'][k]
                    for g in range(nsg):
                        go = meo + sgo + g * 25
                        nv, vo, ni, io = r.i32(go), r.i32(go + 4), r.i32(go + 8), r.i32(go + 12)
                        nstrip, so = r.i32(go + 16), r.i32(go + 20)
                        for s in range(nstrip):
                            st = go + so + s * 27
                            sflags = r.u8(st + 18)
                            assert sflags & 1, 'only triangle-list strips are handled'
                        orig = [r.u16(go + vo + v * 9 + 4) for v in range(nv)]
                        idx = [r.u16(go + io + i * 2) for i in range(ni)]
                        base = model['vertexindex'] + mesh['vertexoffset']
                        for t in range(0, ni, 3):
                            tri = tuple(base + orig[idx[t + j]] for j in range(3))
                            self.triangles.append((b, m, mesh['material'], tri))

    # ------------------------------------------------------------ animation
    def _read_animdescs(self):
        r = self.r
        n, ai = r.i32(180), r.i32(184)
        self.anims = []
        for i in range(n):
            o = ai + i * ANIMDESC_SIZE
            self.anims.append({'offset': o, 'name': r.cstr(o + r.i32(o + 4)), 'fps': r.f32(o + 8),
                               'flags': r.i32(o + 12), 'numframes': r.i32(o + 16),
                               'animblock': r.i32(o + 52), 'animindex': r.i32(o + 56),
                               'sectionindex': r.i32(o + 80),
                               'sectionframes': r.i32(o + 84)})

    def _read_sequences(self):
        r = self.r
        n, si = r.i32(188), r.i32(192)
        self.sequences = []
        for i in range(n):
            o = si + i * SEQDESC_SIZE
            events = []
            for e in range(r.i32(o + 24)):
                eo = o + r.i32(o + 28) + e * EVENT_SIZE
                nameidx = r.i32(eo + 76)
                events.append({'cycle': r.f32(eo), 'event': r.i32(eo + 4), 'type': r.i32(eo + 8),
                               'options': r.cstr(eo + 12), 'name': r.cstr(eo + nameidx) if nameidx else ''})
            gx, gy = r.i32(o + 68), r.i32(o + 72)
            blends = [r.i16(o + r.i32(o + 60) + k * 2) for k in range(gx * gy)]
            self.sequences.append({'label': r.cstr(o + r.i32(o + 4)), 'activity': r.cstr(o + r.i32(o + 8)),
                                   'flags': r.i32(o + 12), 'actweight': r.i32(o + 20), 'events': events,
                                   'anims': blends, 'fadein': r.f32(o + 104), 'fadeout': r.f32(o + 108)})

    def _anim_value(self, o, frame, scale, r=None):
        """ExtractAnimValue: RLE runs of (valid, total) followed by `valid` shorts."""
        r = r or self.r
        k = frame
        while True:
            valid, total = r.u8(o), r.u8(o + 1)
            if total == 0:
                raise ValueError('bad anim value run')
            if total > k:
                break
            k -= total
            o += (valid + 1) * 2
        if valid > k:
            return r.i16(o + (k + 1) * 2) * scale
        return r.i16(o + valid * 2) * scale

    def _anim_frame_data(self, a, frame):
        """Resolve a section and its local frame, as mstudioanimdesc_t::pAnim does."""
        block, index = a['animblock'], a['animindex']
        size = a['sectionframes']
        if size:
            if a['numframes'] > size and frame == a['numframes'] - 1:
                section, frame = a['numframes'] // size + 1, 0
            else:
                section, frame = divmod(frame, size)
            entry = a['offset'] + a['sectionindex'] + section * 8
            block, index = self.r.i32(entry), self.r.i32(entry + 4)
        if block == -1:
            raise ValueError('animation block is unavailable; model needs recompilation')
        if block == 0:
            return self.r, a['offset'] + index, frame
        if self.ani is None:
            raise NotImplementedError('animation in an external .ani block, no .ani')
        return self.ani, self.animblocks[block][0] + index, frame

    def decode_anim(self, ai):
        """Return frames: list (numframes) of list (bones) of (pos, quat), parent-relative."""
        r = self.r
        a = self.anims[ai]
        if a['flags'] & ANIMDESC_FRAMEANIM:
            raise NotImplementedError('frame-by-bone animation style')
        delta = bool(a['flags'] & STUDIO_DELTA)
        frames = []
        for f in range(a['numframes']):
            r, start, local_frame = self._anim_frame_data(a, f)
            pose = []
            for b in self.bones:
                if delta:
                    pose.append(((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
                else:
                    pose.append((b['pos'], b['quat']))
            o = start
            while True:
                bone, flags, nexto = r.u8(o), r.u8(o + 1), r.i16(o + 2)
                if bone == 255:
                    break       # no animated bones: the rest pose (the gravity gun's ProngsOpen)
                b = self.bones[bone]
                data = o + 4
                pos, quat = pose[bone]
                if flags & ANIM_RAWROT:
                    x, y, zw = r.u16(data), r.u16(data + 2), r.u16(data + 4)
                    qx, qy, qz = (x - 32768) / 32768.0, (y - 32768) / 32768.0, ((zw & 0x7FFF) - 16384) / 16384.0
                    qw = math.sqrt(max(0.0, 1.0 - qx * qx - qy * qy - qz * qz))
                    quat = (qx, qy, qz, -qw if zw & 0x8000 else qw)
                elif flags & ANIM_RAWROT2:
                    v = struct.unpack_from('<Q', r.d, data)[0]
                    qx = ((v & 0x1FFFFF) - 1048576) / 1048576.5
                    qy = (((v >> 21) & 0x1FFFFF) - 1048576) / 1048576.5
                    qz = (((v >> 42) & 0x1FFFFF) - 1048576) / 1048576.5
                    qw = math.sqrt(max(0.0, 1.0 - qx * qx - qy * qy - qz * qz))
                    quat = (qx, qy, qz, -qw if v >> 63 else qw)
                elif flags & ANIM_ANIMROT:
                    ang = []
                    for c in range(3):
                        off = r.i16(data + c * 2)
                        v = self._anim_value(data + off, local_frame, b['rotscale'][c], r) if off > 0 else 0.0
                        ang.append(v if delta else v + b['rot'][c])
                    quat = angle_quaternion(*ang)
                if flags & ANIM_RAWPOS:
                    po = data + (6 if flags & ANIM_RAWROT else 0) + (8 if flags & ANIM_RAWROT2 else 0)
                    pos = tuple(half_to_float(r.u16(po + c * 2)) for c in range(3))
                elif flags & ANIM_ANIMPOS:
                    pv = data + (6 if flags & ANIM_ANIMROT else 0)
                    p = []
                    for c in range(3):
                        off = r.i16(pv + c * 2)
                        v = self._anim_value(pv + off, local_frame, b['posscale'][c], r) if off > 0 else 0.0
                        p.append(v if delta else v + b['pos'][c])
                    pos = tuple(p)
                pose[bone] = (pos, quat)
                if nexto == 0:
                    break
                o += nexto
            frames.append(pose)
        return frames

    # ------------------------------------------------------------ checks
    def bind_pose(self):
        return world_pose(self.parents, [(b['pos'], b['quat']) for b in self.bones])

    def check_pose_to_bone(self):
        """world bind matrix x poseToBone must be identity for every bone."""
        worst = 0.0
        for (p, q), b in zip(self.bind_pose(), self.bones):
            m = np.eye(4)
            m[:3, :3] = quat_matrix(q)
            m[:3, 3] = p
            ptb = np.eye(4)
            ptb[:3, :] = b['pose_to_bone']
            worst = max(worst, np.abs(m @ ptb - np.eye(4)).max())
        return worst

    def skin(self, world, used=None):
        """Skin vertices with a world pose using poseToBone; returns Nx3."""
        mats = []
        for (p, q), b in zip(world, self.bones):
            m = np.eye(4)
            m[:3, :3] = quat_matrix(q)
            m[:3, 3] = p
            ptb = np.eye(4)
            ptb[:3, :] = b['pose_to_bone']
            mats.append(m @ ptb)
        out = np.zeros((len(self.vertices), 3))
        for i, v in enumerate(self.vertices):
            acc = np.zeros(3)
            for bone, w in v['weights']:
                acc += w * (mats[bone] @ np.array([*v['pos'], 1.0]))[:3]
            out[i] = acc
        return out

    def check_skinning(self):
        raw = np.array([v['pos'] for v in self.vertices])
        return np.abs(self.skin(self.bind_pose()) - raw).max()


if __name__ == '__main__':
    import sys
    m = Model(sys.argv[1])
    print('version', m.version, 'bones', len(m.bones), 'verts', len(m.vertices), 'tris', len(m.triangles))
    print('textures', m.textures, 'cd', m.cdtextures, 'skins', m.skins)
    print('bodyparts', [(bp['name'], [mm['name'] for mm in bp['models']]) for bp in m.bodyparts])
    print('attachments', [(a['name'], m.bones[a['bone']]['name']) for a in m.attachments])
    print('poseToBone worst', m.check_pose_to_bone(), 'skinning worst', m.check_skinning())
    for s in m.sequences:
        print('seq', s['label'], s['activity'], 'anims', s['anims'], 'events',
              [(round(e['cycle'], 3), e['event'], e['options'] or e['name']) for e in s['events']])
    for i, a in enumerate(m.anims):
        print('anim', i, a['name'], a['fps'], a['numframes'], hex(a['flags']), 'block', a['animblock'], 'sect', a['sectionframes'])
