"""HL2's HEV arms as a model on Doom 3's first-person animations.

Usage: build_hl2_arms.py <doom3 base dir> <mod dir>

Doom's view models keep their skeletons and animations; only the arm mesh is replaced by HL2's v_hands mesh (ported by
port_viewmodels.py, models/md5/weapons/hl2_hands_view). Each HL2 bone is matched to a Doom joint, and every weight offset
is carried over: the bone's frame (along the bone, then across the knuckles) on HL2's skeleton is turned onto the same frame
on Doom's, stretched along the bone to Doom's length. Bones with no match go to their nearest matched parent. Vertices
of an arm the target has no joints for are dropped with their triangles (the Soul Cube is one arm).

Writes models/md5/hl2_arms/<target>.md5mesh, and the defs that use them: weapon_pda.def, hl2_fists.def. Fists are two
weapons, Doom's arms before the suit and HEV after it (idPlayer::HL2FistsThink); weapon_fists is HL2's crowbar here.
"""
import glob
import os
import re
import sys
import zipfile

import numpy as np

HL2_MESH = 'models/md5/weapons/hl2_hands_view/v_hands.md5mesh'
ARM_SHADER = 'models/weapons/hl2/hands/v_hand_sheet'
# the fists bend HL2's open hand into Doom's fist: inner faces of the fingers turn away from the view and the closed hand
# looked hollow in some frames. The fists get a two-sided copy of the material (materials/hl2_arms.mtr)
FISTS_SHADER = ARM_SHADER + '_fists'
HL2_BONE = 'ValveBiped.Bip01_%s_%s'
FINGERS = ('Finger0', 'Finger1', 'Finger2', 'Finger3', 'Finger4')      # thumb to little finger


def full_hand(side, suffix=''):
    """Doom's skeletons with every finger: PDA, Soul Cube"""
    out = {}
    names = ('thumb', 'index', 'middle', 'ring', 'pinky')
    for finger, name in zip(FINGERS, names):
        for seg, hl2 in enumerate(('', '1', '2')):
            joint = '%s%s%d%s' % (side, name, seg + 1, suffix)
            if name == 'ring' and seg == 2:
                joint = '%srring3%s' % (side, suffix)      # as Doom spelled it
            out[HL2_BONE % (side, finger + hl2)] = joint
    out[HL2_BONE % (side, 'Hand')] = '%shand%s' % (side, suffix)
    out[HL2_BONE % (side, 'Forearm')] = '%sloarm%s' % (side, suffix)
    out[HL2_BONE % (side, 'UpperArm')] = '%suparm%s' % (side, suffix)
    return out


def fists_hand(side):
    """the fists model moves all four fingers as one"""
    out = {}
    for finger in FINGERS[1:]:
        for seg, hl2 in enumerate(('', '1', '2')):
            out[HL2_BONE % (side, finger + hl2)] = '%sfings%d' % (side, seg + 1)
    for seg, hl2 in enumerate(('', '1', '2')):
        out[HL2_BONE % (side, 'Finger0' + hl2)] = '%sthumb%d' % (side, seg + 1)
    out[HL2_BONE % (side, 'Hand')] = side + 'hand'
    out[HL2_BONE % (side, 'Forearm')] = side + 'loarm'
    out[HL2_BONE % (side, 'UpperArm')] = side + 'uparm'
    return out


TARGETS = {
    'pda': ('models/md5/items/pda_view/idle.md5mesh', 'models/characters/player/arm2', {**full_hand('L'), **full_hand('R')}),
    'soulcube': ('models/md5/weapons/soulcube_view/soulcube.md5mesh', 'models/characters/player/arm2', {
        k: v for k, v in full_hand('R', '1').items() if 'uparm' not in v}),
    'fists': ('models/md5/weapons/fists_view/fists.md5mesh', 'models/weapons/berserk/fist', {**fists_hand('L'), **fists_hand('R')}),
}


def quat_w(q):
    return -np.sqrt(max(0.0, 1.0 - float(np.dot(q, q))))


def quat_matrix(q):
    x, y, z = q
    w = quat_w(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def parse(text):
    joints = {}
    order = []
    block = re.search(r'joints \{(.*?)\n\}', text, re.S).group(1)
    num = r'(-?[\d.]+(?:e-?\d+)?)'
    for m in re.finditer(r'"([^"]+)"\s+(-?\d+)\s+\(\s*%s\s+%s\s+%s\s*\)\s+\(\s*%s\s+%s\s+%s\s*\)' % ((num,) * 6), block):
        g = m.groups()
        joints[g[0]] = {'index': len(order), 'parent': int(g[1]), 'pos': np.array(g[2:5], float), 'rot': quat_matrix(np.array(g[5:8], float))}
        order.append(g[0])
    return joints, order


def mesh_blocks(text):
    return list(re.finditer(r'mesh \{.*?\n\}', text, re.S))


def parse_mesh(block):
    verts = [(float(a), float(b), int(c), int(d)) for a, b, c, d in re.findall(r'vert \d+ \( (\S+) (\S+) \) (\d+) (\d+)', block)]
    tris = [(int(a), int(b), int(c)) for a, b, c in re.findall(r'tri \d+ (\d+) (\d+) (\d+)', block)]
    weights = [(int(a), float(b), np.array([float(c), float(d), float(e)])) for a, b, c, d, e in
               re.findall(r'weight \d+ (\d+) (\S+) \( (\S+) (\S+) (\S+) \)', block)]
    return verts, tris, weights


def normal(v):
    return v / max(np.linalg.norm(v), 1e-6)


def frame(along, thumb):
    a = normal(along)
    b = normal(thumb - a * np.dot(thumb, a))
    return np.column_stack((a, b, np.cross(a, b)))


def knuckles(side, hl2, doom, mapping):
    """the axis across the knuckles, towards the index finger, on both skeletons: it stays still while the fingers curl"""
    bone = lambda name: HL2_BONE % (side, name)
    thumb = doom[mapping[bone('Finger0')]]['pos'] - doom[mapping[bone('Hand')]]['pos']
    first, last = mapping[bone('Finger1')], mapping[bone('Finger4')]
    if first == last:
        # one chain for four fingers: the normal of its curl
        a, b, c = (doom[mapping[bone('Finger2' + seg)]]['pos'] for seg in ('', '1', '2'))
        axis = np.cross(b - a, c - b)
        axis = axis if np.dot(axis, thumb) > 0 else -axis
    else:
        axis = doom[first]['pos'] - doom[last]['pos']
    return hl2[bone('Finger1')]['pos'] - hl2[bone('Finger4')]['pos'], axis


def child_of(bone):
    """the HL2 bone the frame's axis points to"""
    m = re.match(r'(.*_([LR])_)(\w+)$', bone)
    head, side, name = m.group(1), m.group(2), m.group(3)
    if name == 'UpperArm':
        return head + 'Forearm'
    if name == 'Forearm':
        return head + 'Hand'
    if name == 'Hand':
        return head + 'Finger2'
    f = re.match(r'(Finger\d)(\d?)$', name)
    if f:
        seg = int(f.group(2) or 0)
        if seg < 2:
            return head + f.group(1) + str(seg + 1 if seg else 1)
    return None


def build(text_hl2, text_doom, doom_shader, mapping, arm_shader=ARM_SHADER):
    hl2, hl2_order = parse(text_hl2)
    doom, doom_order = parse(text_doom)
    missing = sorted(set(v for v in mapping.values() if v not in doom))
    assert not missing, missing
    hverts, htris, hweights = parse_mesh(mesh_blocks(text_hl2)[0].group(0))

    # hand size, for the thickness of everything
    sizes = []
    for bone, joint in mapping.items():
        c = child_of(bone)
        if c and c in mapping and mapping[c] != joint and bone.endswith('Hand'):
            sizes.append(np.linalg.norm(doom[mapping[c]]['pos'] - doom[joint]['pos']) / np.linalg.norm(hl2[c]['pos'] - hl2[bone]['pos']))
    thick = float(np.mean(sizes))

    axes = {side: knuckles(side, hl2, doom, mapping) for side in set(re.search(r'_([LR])_', b).group(1) for b in mapping)}
    xforms = {}
    for bone, joint in mapping.items():
        side = re.search(r'_([LR])_', bone).group(1)
        c = child_of(bone)
        if c is None or c not in mapping or mapping[c] == joint:
            # a last segment continues its parent
            prev = hl2[hl2_order[hl2[bone]['parent']]]
            parent_joint = doom_order[doom[joint]['parent']]
            halong = hl2[bone]['pos'] - prev['pos']
            dalong = doom[joint]['pos'] - doom[parent_joint]['pos']
            stretch = 1.0
        else:
            halong = hl2[c]['pos'] - hl2[bone]['pos']
            dalong = doom[mapping[c]]['pos'] - doom[joint]['pos']
            stretch = np.linalg.norm(dalong) / max(np.linalg.norm(halong), 1e-3)
        fh = frame(halong, axes[side][0])
        fd = frame(dalong, axes[side][1])
        xforms[bone] = fd @ np.diag([stretch, thick, thick]) @ fh.T

    def anchor(bone):
        """fingers sharing a joint keep their places around the middle one, which is the bone that joint carries"""
        middle = re.sub(r'Finger[134]', 'Finger2', bone)
        return middle if mapping.get(middle) == mapping[bone] else bone

    def target_of(bone):
        """the matched bone for a weight: the bone itself or its nearest matched parent"""
        name = bone
        while name not in mapping:
            parent = hl2[name]['parent']
            if parent < 0:
                return None
            name = hl2_order[parent]
        return name

    out_verts, out_weights, index = [], [], {}
    for i, (s, t, start, count) in enumerate(hverts):
        ws = []
        for k in range(start, start + count):
            joint_index, bias, offset = hweights[k]
            bone = target_of(hl2_order[joint_index])
            if bone is None:
                ws = None
                break
            model = hl2[hl2_order[joint_index]]['pos'] + hl2[hl2_order[joint_index]]['rot'] @ offset
            bone = anchor(bone)
            local = model - hl2[bone]['pos']
            d = doom[mapping[bone]]
            ws.append((d['index'], bias, d['rot'].T @ (xforms[bone] @ local)))
        if ws is None:
            continue
        index[i] = len(out_verts)
        out_verts.append((s, t, len(out_weights), len(ws)))
        out_weights += ws
    out_tris = [(index[a], index[b], index[c]) for a, b, c in htris if a in index and b in index and c in index]

    lines = ['mesh {', '\tshader "%s"' % arm_shader, '', '\tnumverts %d' % len(out_verts)]
    lines += ['\tvert %d ( %.6f %.6f ) %d %d' % (i, *v) for i, v in enumerate(out_verts)]
    lines += ['', '\tnumtris %d' % len(out_tris)]
    lines += ['\ttri %d %d %d %d' % (i, *t) for i, t in enumerate(out_tris)]
    lines += ['', '\tnumweights %d' % len(out_weights)]
    lines += ['\tweight %d %d %.6f ( %.6f %.6f %.6f )' % (i, j, b, *o) for i, (j, b, o) in enumerate(out_weights)]
    lines.append('}')
    new_mesh = '\n'.join(lines)

    done = False

    def swap(m):
        nonlocal done
        if ('shader "%s"' % doom_shader) in m.group(0) and not done:
            done = True
            return new_mesh
        return m.group(0)
    text = re.sub(r'mesh \{.*?\n\}', swap, text_doom, flags=re.S)
    assert done, doom_shader
    return text, len(out_verts), len(out_tris)


def newest(base, name):
    data = None
    for p in sorted(glob.glob(os.path.join(base, 'pak*.pk4'))):
        z = zipfile.ZipFile(p)
        if name in z.namelist():
            data = z.read(name)
    return data.decode('latin1').replace('\r\n', '\n')


def main(base, mod):
    text_hl2 = open(os.path.join(mod, HL2_MESH), encoding='latin1').read().replace('\r\n', '\n')
    out = os.path.join(mod, 'models', 'md5', 'hl2_arms')
    os.makedirs(out, exist_ok=True)
    for name, (path, shader, mapping) in TARGETS.items():
        text, verts, tris = build(text_hl2, newest(base, path), shader, mapping,
                                  FISTS_SHADER if name == 'fists' else ARM_SHADER)
        with open(os.path.join(out, name + '.md5mesh'), 'w', encoding='latin1', newline='\n') as f:
            f.write(text)
        print('hl2_arms', name, verts, 'verts', tris, 'tris')
    build_pda_def(base, mod)
    build_fists_def(base, mod)
    fists_material(mod)


def fists_material(mod):
    """materials/hl2_arms.mtr: v_hand_sheet as converted (hl2_hands.mtr), two-sided, for the fists"""
    mtr = open(os.path.join(mod, 'materials', 'hl2_hands.mtr'), encoding='latin1').read()
    m = re.search(r'^%s\s*\{.*?^\}' % re.escape(ARM_SHADER), mtr, re.S | re.M)
    assert m, ARM_SHADER
    block = m.group(0).replace(ARM_SHADER, FISTS_SHADER, 1).replace('{', '{\n\ttwoSided', 1)
    with open(os.path.join(mod, 'materials', 'hl2_arms.mtr'), 'w', encoding='latin1', newline='\n') as f:
        f.write('// D3HL2: built by tools/build_hl2_arms.py: the HEV hand for the fists, two-sided\n\n' + block + '\n')


def build_pda_def(base, mod):
    text = newest(base, 'def/weapon_pda.def')
    assert TARGETS['pda'][0] in text
    with open(os.path.join(mod, 'def', 'weapon_pda.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write("// D3HL2: Doom 3 weapon_pda.def on HL2's HEV arms (tools/build_hl2_arms.py)\n")
        f.write(text.replace(TARGETS['pda'][0], 'models/md5/hl2_arms/pda.md5mesh'))
        # before the suit the PDA comes up in the marine's own arms (user 2026-11-16), as the fists do:
        # idWeapon::GetWeaponDef takes weapon_pda_doom while the player has no suit
        doom_model = re.search(r'^model viewmodel_pda \{.*?^\}', text, re.S | re.M).group(0)
        f.write('\n// the PDA before the suit: Doom\'s arms (idWeapon::GetWeaponDef)\n'
                'entityDef weapon_pda_doom {\n\t"inherit"\t\t\t\t\t"weapon_pda"\n'
                '\t"model_view"\t\t\t\t"viewmodel_pda_doom"\n}\n\n'
                + doom_model.replace('model viewmodel_pda {', 'model viewmodel_pda_doom {', 1) + '\n')


FISTS_OFFSET = '( -2 0 -5.5 )'     # Doom's sat for 4:3: at 16:9 the idle fists were under the screen's edge

FISTS_WEAPON = '''
entityDef %(name)s {
	"model_view"				"%(model)s"
	"inv_name"					"Fists"
	"inv_weapon"				"%(name)s"
	"hl2_bucket"				"0"
	"hl2_bucket_position"		"2"
	"hl2_name"					"FISTS"
	"weapon_scriptobject"		"weapon_fists"
	"def_melee"					"damage_fists"
	"melee_distance"			"48"
	"ammoType"					""
	"ammoRequired"				"0"
	"clipSize"					"0"
	"mtr_flashShader"			""
	"flashColor"				""
	"flashRadius"				"0"
	"silent_fire"				"1"
	"hide_time"					"0.3"
	"hide_distance"				"-15"
	"impact_damage_effect"		"1"
	"skin_invisible"			"skins/fists_invis"
}
'''


def build_fists_def(base, mod):
    text = newest(base, 'def/weapon_fists.def')
    model = re.search(r'model viewmodel_fists \{.*?\n\}\n', text, re.S).group(0)
    assert '( -10 0 -6.5 )' in model
    model = model.replace('( -10 0 -6.5 )', FISTS_OFFSET)
    with open(os.path.join(mod, 'def', 'hl2_fists.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write("// D3HL2: Doom 3's fists, built by tools/build_hl2_arms.py\n")
        f.write(FISTS_WEAPON % {'name': 'weapon_hl2_fists', 'model': 'viewmodel_hl2_fists'})
        f.write(FISTS_WEAPON % {'name': 'weapon_hl2_fists_hev', 'model': 'viewmodel_hl2_fists_hev'})
        f.write('\n' + model.replace('viewmodel_fists', 'viewmodel_hl2_fists'))
        f.write('\n' + model.replace('viewmodel_fists', 'viewmodel_hl2_fists_hev').replace(TARGETS['fists'][0], 'models/md5/hl2_arms/fists.md5mesh'))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
