"""Gordon's body on Doom 3's cutscene skeletons: the marine's cutscene animations play on it as they are.

Usage: build_freeman_body.py <doom3 base dir> <mod dir>

Reads models/md5/hl2/freeman/freeman_<variant>.md5mesh (build_freeman.py: HL2's ValveBiped skeleton) and Doom's
cutscene marine meshes (the player's own pak). As build_hl2_arms.py does for the arms: each ValveBiped bone is matched
to a Doom joint, and every weight offset is carried over through the two bones' frames (along the bone, then a second
axis: forward for the body, across the knuckles for the arm), stretched along the bone to Doom's length and scaled
across it by the bodies' size. Bones with no match go to their nearest matched parent. Doom's own meshes of the marine
(body, head, eyes, teeth, his shadow) go; the rest of his mesh file stays (the weapons in his hands, their flashes:
Doom's skins choose them per scene).

Two skeletons:
  npc     models/md5/chars/tshirt.md5mesh, Mars City (npc_tshirt, before the suit: the scientist). Its head is a
          separate model (def_head) with a face Gordon has none of (he never talks): his head stays in the body on
          neckcontrol / headcontrol, and the def_head goes. Doom's hand there has a thumb, an index and one chain for
          three fingers, rough and curled at rest: Gordon's fingers on them came out as a claw (user 2026-11-16, three
          times), so his hand keeps its own relaxed shape on the hand joint.
  mocap   models/md5/characters/player/mocap/{player,wepplayer,mgplayer}.md5mesh, every later map (the HEV): head in
          the body, five fingers, the forearm in two (loarm, wrist: HL2's Ulna).

Writes models/md5/hl2/freeman/freeman_cin_<variant>.md5mesh (npc) and freeman_<mocap mesh>.md5mesh (mocap, HEV), and
Doom's def files with the cutscene marine, patched (patch_defs).
"""
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_hl2_arms as arms  # noqa: E402  (parse, parse_mesh, mesh_blocks, frame, newest)
import hl2_materials  # noqa: E402  (cast_shadows)
import md5_pose  # noqa: E402  (anim_frame)

OUT = 'models/md5/hl2/freeman'
B = 'ValveBiped.Bip01_'
UP = np.array([0.0, 0.0, 1.0])
# the marine's own meshes in Doom's cutscene mesh files; the others (weapons, flashes, the MG's screen) are kept
MARINE_SHADERS = ('models/characters/player/playerhead', 'models/characters/common/teethplayer',
                  'models/characters/common/leftbrown', 'models/characters/common/rightbrown',
                  'models/characters/player/body', 'models/characters/player/body2', 'models/characters/player/arm2',
                  'textures/common/shadow2', 'models/characters/male_npc/soldier/soldier',
                  'models/characters/male_npc/marine/marine2')


class Target:
    """a Doom skeleton Gordon goes onto: mapping ValveBiped bone -> Doom joint, the frames' axes (ALONG), the turn from
    build_freeman's md5 (faces -Y, his left +X) into the skeleton's model space, its forward and across axes"""

    def __init__(self, name, mapping, along, turn, forward, across_axis, across, knuckles, size_joints, alias=None):
        self.name, self.mapping, self.along = name, mapping, along
        self.turn, self.forward, self.across_axis, self.across = np.array(turn, float), np.array(forward, float), \
            across_axis, across
        self.knuckles = knuckles            # side -> (Doom index joint, Doom little finger side joint)
        self.size_joints = size_joints      # (Doom hips, Doom head): Gordon's Pelvis..Head1 against them
        self.alias = alias or {}            # HL2 helper bone -> the mapped bone its weights follow


def chain_along(sides, chain, hand_to=None):
    """ALONG entries for limb chains: (a, b) -> a's frame along a->b on both skeletons; b None continues the parent"""
    out = {}
    for s in sides:
        for a, b in chain:
            if b is None:
                p = {'Toe0': 'Foot'}.get(a) or a[:-1]
                out[B + s + '_' + a] = ((B + s + '_' + p, B + s + '_' + a), 'parent')
            elif b == 'Finger2' and hand_to:
                out[B + s + '_' + a] = ((B + s + '_' + a, B + s + '_' + b), (s + hand_to[0], s + hand_to[1]))
            else:
                out[B + s + '_' + a] = ((B + s + '_' + a, B + s + '_' + b), None)
    # the feet keep their own rest orientation, flat (UP as the axis): Doom's ankles sit higher and further back of the
    # toes than Gordon's, and the ankle-to-toe line laid his feet on their toes
    for s in sides:
        for a in ('Foot', 'Toe0'):
            if B + s + '_' + a in out:
                out[B + s + '_' + a] = None
    return out


def npc_target():
    mapping = {B + 'Pelvis': 'Hips', B + 'Spine': 'Waist', B + 'Spine2': 'Chest', B + 'Spine4': 'Shoulders',
               B + 'Neck1': 'neckcontrol', B + 'Head1': 'headcontrol'}
    for s in 'LR':
        mapping.update({B + s + '_Clavicle': s + 'shldr', B + s + '_UpperArm': s + 'uparm',
                        B + s + '_Forearm': s + 'loarm', B + s + '_Hand': s + 'hand1',
                        B + s + '_Thigh': s + 'upleg', B + s + '_Calf': s + 'loleg', B + s + '_Foot': s + 'ankle_r',
                        B + s + '_Toe0': s + 'ball_r'})
    along = {
        B + 'Pelvis': None, B + 'Head1': None,
        B + 'Spine': ((B + 'Spine', B + 'Spine2'), None),
        B + 'Spine2': ((B + 'Spine2', B + 'Spine4'), None),
        B + 'Spine4': ((B + 'Spine4', B + 'Neck1'), None),
        B + 'Neck1': ((B + 'Neck1', B + 'Head1'), None),
    }
    along.update(chain_along('LR', [('Clavicle', 'UpperArm'), ('UpperArm', 'Forearm'), ('Forearm', 'Hand'),
                                    ('Hand', 'Finger2'), ('Thigh', 'Calf'), ('Calf', 'Foot'), ('Foot', 'Toe0'),
                                    ('Toe0', None)], hand_to=('hand1', 'fings1')))
    # Doom's NPCs face +X with their left at +Y. The body narrowed across: Doom's marine has a narrow waist and his
    # arms hang close, Gordon's coat and suit are wider at the hips and his hands sank into them (user 2026-11-16);
    # turning the arms out at rest instead put the fingers off their joints
    return Target('npc', mapping, along, [[0, -1, 0], [1, 0, 0], [0, 0, 1]], [1, 0, 0], 1, 0.88,
                  {s: (s + 'index1', s + 'fings1') for s in 'LR'}, ('Hips', 'headcontrol'))


def mocap_target():
    mapping = {B + 'Pelvis': 'Hips', B + 'Spine': 'Waist', B + 'Spine2': 'Chest', B + 'Spine4': 'Shldrs',
               B + 'Neck1': 'Neck', B + 'Head1': 'Head'}
    fingers = {'0': 'thumb', '1': 'index', '2': 'middle', '3': 'ring', '4': 'pinky'}
    for s in 'LR':
        mapping.update({B + s + '_Clavicle': s + 'shldr', B + s + '_UpperArm': s + 'uparm',
                        B + s + '_Forearm': s + 'loarm', B + s + '_Ulna': s + 'wrist', B + s + '_Hand': s + 'hand',
                        B + s + '_Thigh': s + 'upleg', B + s + '_Calf': s + 'loleg', B + s + '_Foot': s + 'ankle_r',
                        B + s + '_Toe0': s + 'ball_r'})
        for f, name in fingers.items():
            for seg, hl2 in enumerate(('', '1', '2')):
                joint = '%s%s%d' % (s, name, seg + 1)
                if s == 'L' and name == 'ring' and seg == 2:
                    joint = 'Lrring3'           # as Doom spelled it
                mapping[B + s + '_Finger' + f + hl2] = joint
    along = {
        B + 'Pelvis': None, B + 'Head1': None,
        B + 'Spine': ((B + 'Spine', B + 'Spine2'), None),
        B + 'Spine2': ((B + 'Spine2', B + 'Spine4'), None),
        B + 'Spine4': ((B + 'Spine4', B + 'Neck1'), None),
        B + 'Neck1': ((B + 'Neck1', B + 'Head1'), None),
    }
    chain = [('Clavicle', 'UpperArm'), ('UpperArm', 'Forearm'), ('Forearm', 'Ulna'), ('Ulna', 'Hand'),
             ('Hand', 'Finger2'), ('Thigh', 'Calf'), ('Calf', 'Foot'), ('Foot', 'Toe0'), ('Toe0', None)]
    for f in '01234':
        chain += [('Finger%s' % f, 'Finger%s1' % f), ('Finger%s1' % f, 'Finger%s2' % f), ('Finger%s2' % f, None)]
    along.update(chain_along('LR', chain))
    # the mocap marine faces -Y with his left at +X, as build_freeman's md5: no turn
    return Target('mocap', mapping, along, np.eye(3), [0, -1, 0], 0, 1.0,
                  {s: (s + 'index1', s + 'pinky1') for s in 'LR'}, ('Hips', 'Head'),
                  alias={B + s + '_Wrist': B + s + '_Ulna' for s in 'LR'})


def build(text_hl2, text_doom, target, keep_doom=True, weapons=False):
    """weapons: the HL2 weapons are in text_hl2 (add_weapons): Doom's go"""
    hl2, hl2_order = arms.parse(text_hl2)
    doom, doom_order = arms.parse(text_doom)
    mapping = target.mapping
    missing = sorted(v for v in mapping.values() if v not in doom)
    assert not missing, (target.name, missing)
    for j in hl2.values():
        j['pos'] = target.turn @ j['pos']
        j['rot'] = target.turn @ j['rot']
    hpos = lambda n: hl2[n]['pos']
    dpos = lambda n: doom[n]['pos']
    forward = target.forward
    side_axis = np.cross(UP, forward)

    # across the bones (and for the head, pelvis, toes) Gordon keeps his own size: the mocap marine's short torso
    # made him 0.9 thin (user 2026-11-16, his back); along the bones he takes Doom's lengths
    thick = 1.0

    def second(bone, along):
        """the frame's second axis: across the knuckles for the arm, hand and fingers, else forward (sideways for
        feet)"""
        s = re.search(r'_([LR])_', bone)
        if s and any(k in bone for k in ('UpperArm', 'Forearm', 'Ulna', 'Hand', 'Finger')):
            # the whole arm turns with the palm: with forward as the second axis the arm's twist came out of the
            # two skeletons' different rest poses, and the elbows and wrists bent sideways (user 2026-11-16)
            side = s.group(1)
            index, little = target.knuckles[side]
            return hpos(B + side + '_Finger1') - hpos(B + side + '_Finger4'), dpos(index) - dpos(little)
        if abs(np.dot(arms.normal(along), forward)) > 0.8:
            return side_axis, side_axis
        return forward, forward

    xforms = {}
    for bone, joint in mapping.items():
        spec = target.along[bone]
        if spec is None:
            halong = dalong = UP
            stretch = thick
        else:
            (ha, hb), how = spec
            halong = hpos(hb) - hpos(ha)
            if isinstance(how, tuple):
                dalong = dpos(how[1]) - dpos(how[0])
                stretch = np.linalg.norm(dalong) / max(np.linalg.norm(halong), 1e-3)
            elif how == 'parent':
                dalong = dpos(joint) - dpos(doom_order[doom[joint]['parent']])
                stretch = thick
            else:
                dalong = dpos(mapping[hb]) - dpos(mapping[ha])
                stretch = np.linalg.norm(dalong) / max(np.linalg.norm(halong), 1e-3)
        hs, ds = second(bone, halong)
        xforms[bone] = arms.frame(dalong, ds) @ np.diag([stretch, thick, thick]) @ arms.frame(halong, hs).T

    squeeze = np.ones(3)
    squeeze[target.across_axis] = target.across

    # the torso in one piece, pelvis to shoulders: the two skeletons split the spine differently (the mocap marine's
    # chest joint sits far below his shoulders), and a stretch per segment pulled the HEV's back 1.36 times long over
    # one segment and squashed the next (user 2026-11-16: "the back's armour stretched")
    # The clavicles go with it: the mocap marine's shoulder joints sit in front of his chest, his clavicle runs back
    # at rest, and Gordon's laid along it turned the HEV's shoulders and back plate out (user 2026-11-16, screenshot)
    th = hpos(B + 'Spine4') - hpos(B + 'Pelvis')
    td = dpos(mapping[B + 'Spine4']) - dpos(mapping[B + 'Pelvis'])
    turn = arms.frame(td, forward) @ arms.frame(th, forward).T
    torso = arms.frame(td, forward) @ np.diag([np.linalg.norm(td) / np.linalg.norm(th), thick, thick]) @ \
        arms.frame(th, forward).T
    top = dpos(mapping[B + 'Pelvis']) + torso @ th          # Gordon's shoulders (Spine4) on Doom's torso

    def place(bone, local):
        """a weight's place on Doom's skeleton at rest, in the model"""
        if re.search(r'(Pelvis|Spine|Clavicle)', bone):
            w = dpos(mapping[B + 'Pelvis']) + torso @ (hpos(bone) + local - hpos(B + 'Pelvis'))
        elif re.search(r'(Neck1|Head1)$', bone):
            # neck and head at Gordon's own height over his torso: the mocap marine's head joint sits 4 units over his
            # shoulders, Gordon's 6.3, and the head sank into the HEV's collar (user 2026-11-16). They still turn
            # about Doom's joints. Over the shoulders at his own neck's length, not squeezed with the torso: the player's
            # and Mars City's skeleton has a short torso (0.86 of his), and the head sank into the collar in the mirror
            w = top + turn @ (hpos(bone) - hpos(B + 'Spine4')) + xforms[bone] @ local
        else:
            w = dpos(mapping[bone]) + xforms[bone] @ local
        if re.search(r'(Pelvis|Spine|Thigh)', bone):
            w = w * squeeze
        return w

    def target_of(bone):
        name = target.alias.get(bone, bone)
        while name not in mapping:
            parent = hl2[name]['parent']
            if parent < 0:
                return None
            name = target.alias.get(hl2_order[parent], hl2_order[parent])
        return name

    meshes = []
    for block in arms.mesh_blocks(text_hl2):
        shader = re.search(r'shader "([^"]+)"', block.group(0)).group(1)
        verts, tris, weights = arms.parse_mesh(block.group(0))
        out_verts, out_weights = [], []
        for s, t, start, count in verts:
            ws = []
            for k in range(start, start + count):
                ji, bias, offset = weights[k]
                src = hl2_order[ji]
                bone = target_of(src) or B + 'Pelvis'
                model = hpos(src) + hl2[src]['rot'] @ offset
                local = model - hpos(bone)
                d = doom[mapping[bone]]
                ws.append((d['index'], bias, d['rot'].T @ (place(bone, local) - d['pos'])))
            out_verts.append((s, t, len(out_weights), len(ws)))
            out_weights += ws
        lines = ['mesh {', '\tshader "%s"' % shader, '', '\tnumverts %d' % len(out_verts)]
        lines += ['\tvert %d ( %.6f %.6f ) %d %d' % (i, *v) for i, v in enumerate(out_verts)]
        lines += ['', '\tnumtris %d' % len(tris)]
        lines += ['\ttri %d %d %d %d' % (i, *t) for i, t in enumerate(tris)]
        lines += ['', '\tnumweights %d' % len(out_weights)]
        lines += ['\tweight %d %d %.6f ( %.6f %.6f %.6f )' % (i, j, b, *o) for i, (j, b, o) in enumerate(out_weights)]
        lines.append('}')
        meshes.append('\n'.join(lines))
    kept = []
    if keep_doom:
        for block in arms.mesh_blocks(text_doom):
            shader = re.search(r'shader "([^"]+)"', block.group(0)).group(1)
            if shader not in MARINE_SHADERS and not (weapons and (shader in WEAPONS or shader in DOOM_WEAPON_PARTS)):
                kept.append(block.group(0))

    joints = re.search(r'joints \{.*?\n\}', text_doom, re.S).group(0)
    head_text = 'MD5Version 10\ncommandline "build_freeman_body.py"\n\nnumJoints %d\nnumMeshes %d\n\n' % (
        len(doom_order), len(meshes) + len(kept))
    return head_text + joints + '\n\n' + '\n\n'.join(meshes + kept) + '\n', thick, len(kept)


# Mars City's cutscenes show the marine on the NPC body (npc_tshirt) with a separate head (def_head *player*): all of
# them come before the suit (the security armory, idPlayer::HL2GiveSuit), so Gordon in the scientist's clothes
NPC_DEFS = {'def/map_marscity.def': 'scientist'}
MOCAP = 'models/md5/characters/player/mocap/'
MOCAP_MESHES = ('player', 'wepplayer', 'mgplayer')


def write_def(mod, rel, text):
    out = os.path.join(mod, rel)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='latin1', newline='\n') as f:
        f.write('// D3HL2: Doom 3\'s %s with Gordon as the cutscene marine (tools/build_freeman_body.py)\n' % rel + text)


def patch_npc_defs(base, mod):
    """the model decls of entities with a player head get Gordon's mesh, the head goes"""
    for rel, variant in NPC_DEFS.items():
        text = arms.newest(base, rel)
        mesh = '%s/freeman_cin_%s.md5mesh' % (OUT, variant)
        models, heads = set(), 0

        def no_head(m):
            nonlocal heads
            body = m.group(2)
            if not re.search(r'"def_head"\s+"[^"]*player[^"]*"', body):
                return m.group(0)
            heads += 1
            model = re.search(r'"model"\s+"([^"]+)"', body)
            if model:
                models.add(model.group(1))
            body = re.sub(r'"def_head"\s+"[^"]*"', '"def_head"\t\t\t\t\t""', body)
            return m.group(1) + body + m.group(3)
        text = re.sub(r'(entityDef\s+\S+\s*\{)(.*?)(\n\})', no_head, text, flags=re.S)
        for name in sorted(models):
            pat = re.compile(r'(model\s+%s\s*\{[^\n]*\n(?:\s*\n)*\s*inherit\s+npc_tshirt[^\n]*\n)' % re.escape(name))
            text, n = pat.subn(lambda m: m.group(1) + '\tmesh\t\t\t\t\t\t\t%s\t// D3HL2: Gordon (build_freeman_body.py)\n' % mesh,
                               text, count=1)
            assert n == 1, (rel, name)
        write_def(mod, rel, text)
        print(rel, variant, 'models', sorted(models), 'heads removed', heads)


def patch_mocap_defs(base, mod):
    """every def file whose model decls take a mocap marine mesh: Gordon's of the same name instead"""
    import glob
    import zipfile
    names = set()
    for p in sorted(glob.glob(os.path.join(base, 'pak*.pk4'))):
        names |= {n for n in zipfile.ZipFile(p).namelist() if n.startswith('def/') and n.endswith('.def')}
    pat = re.compile(r'^(\s*mesh\s+)%s(%s)\.md5mesh' % (re.escape(MOCAP), '|'.join(MOCAP_MESHES)), re.M)
    for rel in sorted(names):
        if rel in NPC_DEFS:
            continue
        text = arms.newest(base, rel)
        text, n = pat.subn(lambda m: '%s%s/freeman_%s.md5mesh' % (m.group(1), OUT, m.group(2)), text)
        if n:
            write_def(mod, rel, text)
            print(rel, 'mocap meshes', n)


PLAYER_MESH = 'models/md5/characters/npcs/playermoves/spplayer.md5mesh'
# the bodies hidden by skin: the player's model holds both Gordons (one head), idPlayer::UpdatePowerUps shows one by the
# suit (idPlayer::HL2BodySkin): no SetModel at the suit, which would set up the player's animator and joints again
SKINS = {'skins/hl2/freeman_hev': ('models/hl2/freeman/body', 'models/hl2/freeman/base_m_d'),
         'skins/hl2/freeman_scientist': ('models/hl2/freeman/hevsuit_sheet',)}


def merge_meshes(first, second):
    """first's md5mesh with the meshes of second whose shader first has not (the scientist's body onto the HEV's)"""
    have = set(re.findall(r'shader "([^"]+)"', first))
    extra = [b.group(0) for b in arms.mesh_blocks(second) if re.search(r'shader "([^"]+)"', b.group(0)).group(1) not in have]
    n = int(re.search(r'numMeshes (\d+)', first).group(1)) + len(extra)
    text = re.sub(r'numMeshes \d+', 'numMeshes %d' % n, first, count=1).rstrip('\n')
    return text + '\n\n' + '\n\n'.join(extra) + '\n', len(extra)


def patch_player(mod):
    """the player's body (mirrors, his shadow): Gordon on Doom's player skeleton, no Doom head; the mod's player.def
    (build_weapon_defs.py) patched in place, once"""
    path = os.path.join(mod, 'def', 'player.def')
    text = open(path, encoding='latin1').read()
    if 'freeman_sp.md5mesh' not in text:
        text, n = re.subn(r'^(\s*mesh\s+)%s' % re.escape(PLAYER_MESH),
                          lambda m: '%s%s/freeman_sp.md5mesh\t// D3HL2: Gordon (build_freeman_body.py)' % (m.group(1), OUT),
                          text, count=1, flags=re.M)
        assert n == 1, 'player mesh'
        block = re.search(r'entityDef\s+player_doommarine\s*\{.*?\n\}', text, re.S)
        body, n = re.subn(r'"def_head"(\s+)"[^"]*"', lambda m: '"def_head"%s""\t// D3HL2: Gordon\'s head is in his body' % m.group(1),
                          block.group(0), count=1)
        assert n == 1, 'player head'
        text = text[:block.start()] + body + text[block.end():]
        with open(path, 'w', encoding='latin1', newline='') as f:
            f.write(text)
    os.makedirs(os.path.join(mod, 'skins'), exist_ok=True)
    with open(os.path.join(mod, 'skins', 'hl2_freeman.skin'), 'w', newline='\n') as f:
        f.write("// D3HL2: the player's Gordon in the HEV or in the scientist's clothes (tools/build_freeman_body.py)\n")
        for name, hide in SKINS.items():
            f.write('\nskin %s {\n%s}\n' % (name, ''.join('\t"%s"\t"textures/common/nodraw"\n' % m for m in hide)))
    print('def/player.def: Gordon, no Doom head; skins', ', '.join(SKINS))


# HL2's world weapons in Gordon's right hand instead of Doom's in the cutscene marine's mesh files: Doom's weapon -> the
# HL2 model (port_viewmodels.py PROPS: models/md5/hl2/<w>/<w>.md5mesh, materials models/hl2/<w>/...). Doom's skins
# choose the weapon per scene by hiding the others' materials: patch_skins() hides the HL2 ones with them
WEAPONS = {'models/weapons/pistol/pistol': 'w_pistol', 'models/weapons/shotgun/w_shotgun2': 'w_shotgun',
           'models/weapons/machinegun/machinegun': 'w_smg1'}
DOOM_WEAPON_PARTS = ('models/weapons/pistol/pistol_clip', 'models/weapons/machinegun/m_gui')
HAND = B + 'R_Hand'


def weapon_materials(mod, w):
    text = open(os.path.join(mod, 'models', 'md5', 'hl2', w, w + '.md5mesh'), encoding='latin1').read()
    return sorted(set(re.findall(r'shader "([^"]+)"', text)))


ATT_RH = 'ValveBiped.Anim_Attachment_RH'
# the player's world weapons (his hand in mirrors, his shadow): Doom's weapon def -> (HL2 world model, Doom's joint the
# world model is bound to). build_weapon_defs.py made the Doom slots these HL2 weapons
WORLD = {'pistol': ('w_pistol', 'PISTOL_ATTACHER'), 'handgrenade': ('w_grenade', 'NADE_ATTACHER'),
         'shotgun': ('w_shotgun', 'SHOTGUN_ATTACHER'), 'machinegun': ('w_smg1', 'MGATTACHER'),
         'chaingun': ('w_irifle', 'CHAINGUN_ATTACHER'), 'bfg': ('w_357', 'BFG_ATTACHER'),
         'plasmagun': ('w_crossbow', 'pgATTACHER'), 'rocketlauncher': ('w_rocket_launcher', 'RL_ATTACHER'),
         'chainsaw': ('w_physics', 'CHAINSAW_ATTACHER'), 'hl2_superphyscannon': ('w_physics', 'CHAINSAW_ATTACHER')}
POINTS = ('barrel', 'flash', 'eject')


def weapon_in_hand(mod, w, gordon):
    """the HL2 world model w in Gordon's right hand bone: [(shader, verts, tris, hand-local positions)] and its
    barrel / flash / eject points, hand-local. A model with HL2's hand bone is bonemerged onto his hand; one without
    (the 357, the crossbow, the gravity gun: HL2 never shows them in a character's hand) sits at his hand attachment"""
    joints, _ = gordon
    hand = joints[HAND]
    text_w = open(os.path.join(mod, 'models', 'md5', 'hl2', w, w + '.md5mesh'), encoding='latin1').read()
    wj, worder = arms.parse(text_w)
    if HAND in wj:
        frame_pos, frame_rot = wj[HAND]['pos'], wj[HAND]['rot']
        to_hand = lambda p: frame_rot.T @ (p - frame_pos)
    else:
        att = joints[ATT_RH]
        to_hand = lambda p: hand['rot'].T @ (att['pos'] + att['rot'] @ p - hand['pos'])
    parts = []
    for block in arms.mesh_blocks(text_w):
        shader = re.search(r'shader "([^"]+)"', block.group(0)).group(1)
        verts, tris, weights = arms.parse_mesh(block.group(0))
        local = []
        for s, t, start, count in verts:
            p = np.zeros(3)
            for j, bias, off in weights[start:start + count]:
                jj = wj[worder[j]]
                p += bias * (jj['pos'] + jj['rot'] @ off)
            local.append(to_hand(p))
        parts.append((shader, verts, tris, local))
    points = {n: to_hand(wj[n]['pos']) for n in POINTS if n in wj}
    return parts, points


def hand_blocks(parts, hand_index, points=None):
    """md5 mesh blocks of parts on the hand joint alone; points as single-vertex meshes named __point_<name>"""
    blocks = []
    for shader, verts, tris, local in parts:
        lines = ['mesh {', '\tshader "%s"' % shader, '', '\tnumverts %d' % len(verts)]
        lines += ['\tvert %d ( %.6f %.6f ) %d 1' % (i, s, t, i) for i, (s, t, _, _) in enumerate(verts)]
        lines += ['', '\tnumtris %d' % len(tris)]
        lines += ['\ttri %d %d %d %d' % (i, *tr) for i, tr in enumerate(tris)]
        lines += ['', '\tnumweights %d' % len(local)]
        lines += ['\tweight %d %d 1 ( %.6f %.6f %.6f )' % (i, hand_index, *o) for i, o in enumerate(local)]
        lines.append('}')
        blocks.append('\n'.join(lines))
    for name, p in (points or {}).items():
        blocks.append('mesh {\n\tshader "__point_%s"\n\n\tnumverts 3\n%s\n\tnumtris 1\n\ttri 0 0 1 2\n\n\tnumweights 1\n'
                      '\tweight 0 %d 1 ( %.6f %.6f %.6f )\n}' % (
                          name, ''.join('\tvert %d ( 0 0 ) 0 1\n' % i for i in range(3)), hand_index, *p))
    return blocks


def with_blocks(text, blocks):
    n = int(re.search(r'numMeshes (\d+)', text).group(1)) + len(blocks)
    return re.sub(r'numMeshes \d+', 'numMeshes %d' % n, text, count=1).rstrip('\n') + '\n\n' + '\n\n'.join(blocks) + '\n'


def add_weapons(text_hl2, mod):
    """Gordon's md5 (HL2 skeleton) with the cutscene marine's HL2 weapons in his right hand"""
    gordon = arms.parse(text_hl2)
    blocks = []
    for w in WEAPONS.values():
        parts, _ = weapon_in_hand(mod, w, gordon)
        blocks += hand_blocks(parts, gordon[0][HAND]['index'])
    return with_blocks(text_hl2, blocks)


def player_anim(base, mod, doom):
    """Doom's player animation <weapon>_idle (grenade_idle for the hand grenade), else idle, from the player's model"""
    text = open(os.path.join(mod, 'def', 'player.def'), encoding='latin1').read()
    block = re.search(r'model\s+model_sp_marine\s*\{(.*?)\n\}', text, re.S).group(1)
    anims = dict(re.findall(r'anim\s+(\S+)\s+(\S+\.md5anim)', block))
    name = {'handgrenade': 'grenade', 'hl2_superphyscannon': 'chainsaw'}.get(doom, doom) + '_idle'
    return arms.newest(base, anims.get(name, anims['idle']))


# Doom's weapon -> (its body joint in the cutscene mesh, a cutscene frame with it in the right hand). Over a held stretch
# the joint keeps one place in the hand (spread 0 in magintro and the monorail crash)
DOOM_GUN = {'models/weapons/pistol/pistol': ('PISTOL_pbody', 'models/md5/cinematics/hellhole/cyberdeath_player_a.md5anim', 8),
            'models/weapons/shotgun/w_shotgun2': ('SHOTGUN_sgbody', 'models/md5/cinematics/alphalabs1/magintro_player.md5anim', 84),
            'models/weapons/machinegun/machinegun': ('MGbody', 'models/md5/cinematics/monorail/crash_player.md5anim', 52)}


def gun_axes(points, grip, muzzle=None):
    """a gun's frame from its vertices: x along the barrel (the long axis, towards the muzzle: the end away from the
    grip), z up (away from the grip, which sits under the barrel), y = z x x; origin at the grip"""
    c = points.mean(0)
    _, _, vt = np.linalg.svd(points - c)
    x = vt[0]
    ahead = (muzzle - grip) if muzzle is not None else (c - grip)
    if np.dot(x, ahead) < 0:
        x = -x
    down = (grip - c) - x * np.dot(grip - c, x)
    z = arms.normal(-down)
    y = np.cross(z, x)
    return np.column_stack((x, y, z))


def doom_gun_blocks(base, mod, text_doom):
    """the HL2 world weapons on the joints of Doom's in the cutscene mesh, laid along Doom's gun with the grip in his
    right hand: both of the marine's hands are where Doom's animators put them on the gun. On HL2's own rule (the gun
    on the right hand bone) the left hand missed the shotgun (user 2026-11-16)"""
    joints, order = arms.parse(text_doom)
    blocks = []
    for doom_shader, w in WEAPONS.items():
        gun_joint, anim, frame = DOOM_GUN[doom_shader]
        if gun_joint not in joints:
            continue
        # Doom's gun in its joint's frame, and the right hand there in a frame where it holds the gun
        pts = []
        for block in arms.mesh_blocks(text_doom):
            if re.search(r'shader "([^"]+)"', block.group(0)).group(1) != doom_shader:
                continue
            verts, tris, weights = arms.parse_mesh(block.group(0))
            gi = joints[gun_joint]['index']
            pts += [off for j, bias, off in weights if j == gi and bias > 0.99]
        pts = np.array(pts)
        pose = {n: (p, r) for n, _, p, r in md5_pose.anim_frame(arms.newest(base, anim), frame)}
        gp, gr = pose[gun_joint]
        hand_in_gun = gr.T @ (pose['Rhand'][0] - gp)
        doom_frame = gun_axes(pts, hand_in_gun)
        # HL2's gun in its model, its grip the hand bone, its muzzle the barrel attachment
        text_w = open(os.path.join(mod, 'models', 'md5', 'hl2', w, w + '.md5mesh'), encoding='latin1').read()
        wj, worder = arms.parse(text_w)
        parts = []
        for block in arms.mesh_blocks(text_w):
            shader = re.search(r'shader "([^"]+)"', block.group(0)).group(1)
            verts, tris, weights = arms.parse_mesh(block.group(0))
            ps = []
            for s, t, start, count in verts:
                p = np.zeros(3)
                for j, bias, off in weights[start:start + count]:
                    jj = wj[worder[j]]
                    p += bias * (jj['pos'] + jj['rot'] @ off)
                ps.append(p)
            parts.append((shader, verts, tris, np.array(ps)))
        allp = np.concatenate([p for *_, p in parts])
        grip = wj[HAND]['pos'] if HAND in wj else allp.mean(0)
        hl2_frame = gun_axes(allp, grip, wj['barrel']['pos'] if 'barrel' in wj else None)
        to_doom = doom_frame @ hl2_frame.T
        for shader, verts, tris, ps in parts:
            local = [hand_in_gun + to_doom @ (p - grip) for p in ps]
            blocks += hand_blocks([(shader, verts, tris, local)], joints[gun_joint]['index'])
    return blocks


def world_models(base, mod, hev_text, npc):
    """models/md5/hl2/freeman/world_<w>.md5mesh: the HL2 weapon as it sits in Gordon's hand on Doom's player skeleton,
    in the frame of the joint Doom binds the world weapon to (origin), with barrel / flash / eject joints; an idle
    anim of its rest. The mod's weapon defs (build_weapon_defs.py) take them as model_world"""
    text_sp = arms.newest(base, PLAYER_MESH)
    gordon = arms.parse(hev_text)
    done = {}
    decls = ['// D3HL2: the player\'s HL2 world weapons, in Gordon\'s hand (tools/build_freeman_body.py)\n']
    for doom, (w, attacher) in sorted(WORLD.items()):
        key = (w, attacher)
        if key not in done:
            parts, points = weapon_in_hand(mod, w, gordon)
            text, _, _ = build(with_blocks(hev_text, hand_blocks(parts, gordon[0][HAND]['index'], points)), text_sp, npc,
                               keep_doom=False)
            # placed in a frame of Doom's own idle of that weapon: the attacher joints sit anywhere at rest (some at the
            # model's origin) and the weapon's animations turn them; the bind frame put the guns 5-16 units out of the
            # hand and out of the mirror. The weapon follows Gordon's right hand (Doom's rocket launcher is on the left)
            _, order = arms.parse(text)
            joints = {n: {'pos': p, 'rot': r} for n, _, p, r in md5_pose.anim_frame(player_anim(base, mod, doom), 0)}
            a = joints[attacher]
            meshes, pts = [], {}
            for block in arms.mesh_blocks(text):
                shader = re.search(r'shader "([^"]+)"', block.group(0)).group(1)
                if not (shader.startswith('__point_') or shader in [p[0] for p in parts]):
                    continue
                verts, tris, weights = arms.parse_mesh(block.group(0))
                local = []
                for s, t, start, count in verts:
                    p = np.zeros(3)
                    for j, bias, off in weights[start:start + count]:
                        jj = joints[order[j]]
                        p += bias * (jj['pos'] + jj['rot'] @ off)
                    local.append(a['rot'].T @ (p - a['pos']))
                if shader.startswith('__point_'):
                    pts[shader[len('__point_'):]] = local[0]
                    continue
                lines = ['mesh {', '\tshader "%s"' % shader, '', '\tnumverts %d' % len(verts)]
                lines += ['\tvert %d ( %.6f %.6f ) %d 1' % (i, s, t, i) for i, (s, t, _, _) in enumerate(verts)]
                lines += ['', '\tnumtris %d' % len(tris)]
                lines += ['\ttri %d %d %d %d' % (i, *tr) for i, tr in enumerate(tris)]
                lines += ['', '\tnumweights %d' % len(local)]
                lines += ['\tweight %d 0 1 ( %.6f %.6f %.6f )' % (i, *o) for i, o in enumerate(local)]
                lines.append('}')
                meshes.append('\n'.join(lines))
            names = ['origin'] + [n for n in POINTS if n in pts]
            jl = ['\t"origin"\t-1 ( 0 0 0 ) ( 0 0 0 )'] + ['\t"%s"\t0 ( %.6f %.6f %.6f ) ( 0 0 0 )' % (n, *pts[n])
                                                            for n in names[1:]]
            stem = 'world_%s_%s' % (w, attacher.lower())
            with open(os.path.join(mod, OUT, stem + '.md5mesh'), 'w', encoding='latin1', newline='\n') as f:
                f.write('MD5Version 10\ncommandline "build_freeman_body.py"\n\nnumJoints %d\nnumMeshes %d\n\njoints {\n%s\n}\n\n%s\n'
                        % (len(names), len(meshes), '\n'.join(jl), '\n\n'.join(meshes)))
            base_lines = ''.join('\t( %s ) ( 0 0 0 )\n' % ('0 0 0' if n == 'origin' else '%.6f %.6f %.6f' % tuple(pts[n]))
                                 for n in names)
            with open(os.path.join(mod, OUT, stem + '.md5anim'), 'w', newline='\n') as f:
                f.write('MD5Version 10\ncommandline "build_freeman_body.py"\n\nnumFrames 2\nnumJoints %d\nframeRate 24\n'
                        'numAnimatedComponents 0\n\nhierarchy {\n%s}\n\nbounds {\n\t( -40 -40 -40 ) ( 40 40 40 )\n'
                        '\t( -40 -40 -40 ) ( 40 40 40 )\n}\n\nbaseframe {\n%s}\n\nframe 0 {\n}\n\nframe 1 {\n}\n' % (
                            len(names), ''.join('\t"%s"\t%d 0 0\n' % (n, -1 if n == 'origin' else 0) for n in names),
                            base_lines))
            decls.append('model worldmodel_hl2_%s_%s {\n\tmesh\t%s/%s.md5mesh\n\tanim idle\t%s/%s.md5anim\n}\n' % (
                w, attacher.lower(), OUT, stem, OUT, stem))
            done[key] = 'worldmodel_hl2_%s_%s' % (w, attacher.lower())
            print(stem, len(meshes), 'meshes, joints', names)
        path = os.path.join(mod, 'def', 'weapon_%s.def' % doom)
        if not os.path.exists(path):
            continue
        text = open(path, encoding='latin1').read()
        text, n = re.subn(r'("model_world"\s+)"[^"]*"', lambda m: '%s"%s"' % (m.group(1), done[key]), text, count=1)
        if n:
            with open(path, 'w', encoding='latin1', newline='') as f:
                f.write(text)
    with open(os.path.join(mod, 'def', 'hl2_world_weapons.def'), 'w', newline='\n') as f:
        f.write('\n'.join(decls))


def patch_skins(base, mod):
    """Doom's skin files that hide a Doom weapon: the HL2 weapon in its place hidden with it; written into the mod
    under their own names (the mod's file wins)"""
    import glob
    import zipfile
    names = set()
    for p in sorted(glob.glob(os.path.join(base, 'pak*.pk4'))):
        names |= {n for n in zipfile.ZipFile(p).namelist() if n.startswith('skins/') and n.endswith('.skin')}
    mats = {doom: weapon_materials(mod, w) for doom, w in WEAPONS.items()}
    for rel in sorted(names):
        text = arms.newest(base, rel)
        count = 0

        def add(m):
            nonlocal count
            doom, to = m.group(2), m.group(3)
            extra = mats.get(re.sub(r'\.tga$', '', doom))
            # only where a skin hides Doom's weapon: one that paints it another texture would paint the HL2 one so
            if not extra or 'nodraw' not in to:
                return m.group(0)
            count += 1
            return m.group(0) + ''.join('\n%s%s\t%s\t// D3HL2: HL2\'s weapon' % (m.group(1), e, to) for e in extra)
        text = re.sub(r'^([ \t]*)"?([\w/.]+)"?[ \t]+"?([\w/.]+)"?[ \t]*$', add, text, flags=re.M)
        if count:
            write_skin = os.path.join(mod, rel)
            os.makedirs(os.path.dirname(write_skin), exist_ok=True)
            with open(write_skin, 'w', encoding='latin1', newline='\n') as f:
                f.write('// D3HL2: Doom 3\'s %s with HL2\'s world weapons hidden as Doom\'s (tools/build_freeman_body.py)\n'
                        % rel + text)
            print(rel, 'weapon lines', count)


def main(base, mod):
    def hl2_text(variant):
        src = os.path.join(mod, OUT, 'freeman_%s.md5mesh' % variant)
        return open(src, encoding='latin1').read().replace('\r\n', '\n')

    npc = npc_target()
    text_doom = arms.newest(base, 'models/md5/chars/tshirt.md5mesh')
    for v in ('hev', 'scientist'):
        text, thick, _ = build(hl2_text(v), text_doom, npc, keep_doom=False)
        with open(os.path.join(mod, OUT, 'freeman_cin_%s.md5mesh' % v), 'w', encoding='latin1', newline='\n') as f:
            f.write(text)
        print('freeman_cin_%s: scale across %.3f' % (v, thick))
    mocap = mocap_target()
    for m in MOCAP_MESHES:
        text_doom = arms.newest(base, MOCAP + m + '.md5mesh')
        has = any(w in text_doom for w in WEAPONS)
        text, thick, kept = build(hl2_text('hev'), text_doom, mocap, weapons=has)
        if has:
            text = with_blocks(text, doom_gun_blocks(base, mod, text_doom))
        with open(os.path.join(mod, OUT, 'freeman_%s.md5mesh' % m), 'w', encoding='latin1', newline='\n') as f:
            f.write(text)
        print('freeman_%s: scale across %.3f, %d of Doom\'s meshes kept' % (m, thick, kept))
    text_sp = arms.newest(base, PLAYER_MESH)
    hev, _, _ = build(hl2_text('hev'), text_sp, npc, keep_doom=False)
    sci, _, _ = build(hl2_text('scientist'), text_sp, npc, keep_doom=False)
    text, extra = merge_meshes(hev, sci)
    with open(os.path.join(mod, OUT, 'freeman_sp.md5mesh'), 'w', encoding='latin1', newline='\n') as f:
        f.write(text)
    print("freeman_sp: the HEV and the scientist (+%d meshes) on the player's skeleton" % extra)
    patch_npc_defs(base, mod)
    patch_mocap_defs(base, mod)
    patch_player(mod)
    patch_skins(base, mod)
    world_models(base, mod, hl2_text('hev'), npc)
    # the weapons in his hands cast shadows with him (their materials are only on world models; the frag's also on the
    # thrown grenade)
    for w in sorted({w for w, _ in WORLD.values()} | set(WEAPONS.values())):
        hl2_materials.cast_shadows(os.path.join(mod, 'materials', 'hl2_%s.mtr' % w))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
