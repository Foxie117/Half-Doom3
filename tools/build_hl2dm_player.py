"""HL2 Deathmatch third-person animation reader and native Source player rig.

The user's HL2DM files are read only. Keep all Source finger bones; Doom's
original joints remain as compatibility joints for physics and script queries.
"""
import functools
import os
import re

import numpy as np

import build_freeman_body as body
import build_hl2_arms as arms
import hl2_mdl as mdl
import hl2_to_md5 as md5
import md5_pose
import vpk_extract

TURN = np.array([[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]])
FOLDER = 'models/md5/hl2/freeman/deathmatch'


def slerp(first, second, weight):
    first, second = np.asarray(first), np.asarray(second)
    cosine = np.dot(first, second)
    if cosine < 0:
        second, cosine = -second, -cosine
    if cosine > .9995:
        return mdl.quat_normalize(first + weight * (second - first))
    angle = np.arccos(np.clip(cosine, -1, 1))
    return (np.sin((1 - weight) * angle) * first + np.sin(weight * angle) * second) / np.sin(angle)


class Deathmatch:
    def __init__(self, game, cache):
        package = os.path.join(game, 'hl2mp', 'hl2mp_pak_dir.vpk')
        if not os.path.isfile(package):
            raise ValueError('Half-Life 2 Deathmatch: hl2mp/hl2mp_pak_dir.vpk not found')
        entries, _ = vpk_extract.index(package)
        files = [name for name in ('models/player/male_anims.mdl', 'models/player/male_anims.ani') if name in entries]
        if not files or files[0] != 'models/player/male_anims.mdl':
            raise ValueError('HL2DM male player animations not found in the supplied game')
        vpk_extract.extract(package, cache, files)
        self.model = mdl.Model(os.path.join(cache, files[0]))
        self.by_label = {s['label']: i for i, s in enumerate(self.model.sequences)}
        self.parameters = []
        r = self.model.r
        for i in range(r.i32(300)):
            o = r.i32(304) + i * 20
            self.parameters.append((r.cstr(o + r.i32(o)), r.f32(o + 8), r.f32(o + 12)))

    @functools.lru_cache(maxsize=None)
    def animation(self, index):
        return self.model.decode_anim(index)

    def sample_animation(self, index, cycle):
        frames = self.animation(index)
        time = np.clip(cycle, 0, 1) * (len(frames) - 1)
        first, last = int(time), min(int(time) + 1, len(frames) - 1)
        weight = time - first
        if weight < 1e-8 or first == last:
            return [(np.asarray(p), q) for p, q in frames[first]]
        return [(np.asarray(p) * (1 - weight) + np.asarray(q) * weight, slerp(a, b, weight))
                for (p, a), (q, b) in zip(frames[first], frames[last])]

    def info(self, label):
        sequence = self.model.sequences[self.by_label[label]]
        anim = self.model.anims[sequence['anims'][len(sequence['anims']) // 2]]
        return anim['numframes'], round(anim['fps'])

    def aim_grid(self, label, depth=0):
        """The actual three pitch keys of this weapon's authored aim layer."""
        if depth > 8:
            raise ValueError('Cyclic aim layers')
        index = self.by_label[label]
        r = self.model.r
        o = r.i32(192) + index * mdl.SEQDESC_SIZE
        for axis in range(2):
            if r.i32(o + 68 + axis * 4) > 1:
                parameter = r.i32(o + 76 + axis * 4)
                if self.parameters[parameter][0] == 'aim_pitch':
                    low, high = r.f32(o + 84 + axis * 4), r.f32(o + 92 + axis * 4)
                    return low, (low + high) * .5, high
        for layer in range(r.i32(o + 148)):
            child = r.i16(o + r.i32(o + 152) + layer * 24)
            result = self.aim_grid(self.model.sequences[child]['label'], depth + 1)
            if result:
                return result
        return None

    def sample(self, label, cycle, parameters=None, depth=0):
        if depth > 8:
            raise ValueError('HL2DM cyclic animation layers: ' + label)
        parameters = parameters or {}
        sequence_index = self.by_label[label]
        sequence = self.model.sequences[sequence_index]
        r = self.model.r
        o = r.i32(192) + sequence_index * mdl.SEQDESC_SIZE
        gx, gy = r.i32(o + 68), r.i32(o + 72)
        def coordinate(axis, size):
            if size == 1:
                return 0.
            parameter = r.i32(o + 76 + axis * 4)
            name = self.parameters[parameter][0]
            low, high = r.f32(o + 84 + axis * 4), r.f32(o + 92 + axis * 4)
            return float(np.clip((parameters.get(name, 0.) - low) / (high - low), 0, 1) * (size - 1))
        x, y = coordinate(0, gx), coordinate(1, gy)
        def blend(first, second, weight):
            if weight < 1e-8:
                return first
            if weight > 1 - 1e-8:
                return second
            return [(p * (1 - weight) + q * weight, slerp(a, b, weight))
                    for (p, a), (q, b) in zip(first, second)]
        def row(iy):
            left, right = int(x), min(int(x) + 1, gx - 1)
            first = self.sample_animation(sequence['anims'][iy * gx + left], cycle)
            return first if left == right or x == left else blend(first,
                self.sample_animation(sequence['anims'][iy * gx + right], cycle), x - left)
        pose = row(int(y))
        if y != int(y):
            pose = blend(pose, row(min(int(y) + 1, gy - 1)), y - int(y))
        for layer in range(r.i32(o + 148)):
            lo = o + r.i32(o + 152) + layer * 24
            si, flags = r.i16(lo), r.i32(lo + 4)
            start, peak, tail, end = r.vec(lo + 8, 4)
            weight = 1.
            if end > start:
                weight = min((cycle - start) / max(peak - start, 1e-6),
                             (end - cycle) / max(end - tail, 1e-6), 1.)
                weight = float(np.clip(weight, 0, 1))
            if weight > 0:
                layer_sequence = self.model.sequences[si]
                extra = self.sample(layer_sequence['label'], cycle, parameters, depth + 1)
                pose = self.accumulate(pose, extra, si, weight)
        return pose

    def accumulate(self, base, layer, sequence_index, weight=1.):
        sequence = self.model.sequences[sequence_index]
        r = self.model.r
        o = r.i32(192) + sequence_index * mdl.SEQDESC_SIZE
        weights = r.vec(o + r.i32(o + 156), len(self.model.bones))
        result = []
        for (p, q), (dp, dq), mask in zip(base, layer, weights):
            w = weight * mask
            if sequence['flags'] & 4:
                rotation = slerp((0., 0., 0., 1.), dq, w)
                rotation = mdl.quat_mul(q, rotation) if sequence['flags'] & 16 else mdl.quat_mul(rotation, q)
                result.append((np.asarray(p) + np.asarray(dp) * w, rotation))
            else:
                result.append((np.asarray(p) * (1 - w) + np.asarray(dp) * w, slerp(q, dq, w)))
        return result


def write_animation(path, frames, rate):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    names = [(n, p) for n, p, _, _ in frames[0]]
    values = []
    for frame in frames:
        row = []
        for name, parent, position, rotation in frame:
            if parent >= 0:
                pp, pr = frame[parent][2:]
                position, rotation = pr.T @ (position - pp), pr.T @ rotation
            row.extend([*position, *md5.md5q(md5.mat_to_quat(rotation))[:3]])
        if not np.isfinite(row).all():
            raise ValueError('Non-finite HL2DM animation: ' + path)
        values.append(row)
    with open(path, 'w', newline='\n') as output:
        output.write('MD5Version 10\ncommandline "build_hl2dm_player.py"\n')
        output.write('numFrames %d\nnumJoints %d\nframeRate %d\nnumAnimatedComponents %d\n' %
                     (len(frames), len(names), rate, len(names) * 6))
        output.write('hierarchy {\n')
        for i, (name, parent) in enumerate(names):
            output.write('"%s" %d 63 %d\n' % (name, parent, i * 6))
        output.write('}\nbounds {\n')
        for frame in frames:
            positions = np.asarray([p for _, _, p, _ in frame])
            output.write('( %s ) ( %s )\n' % (md5.fmt(positions.min(0) - 20), md5.fmt(positions.max(0) + 20)))
        output.write('}\nbaseframe {\n')
        for i in range(len(names)):
            output.write('( %s ) ( %s )\n' % (md5.fmt(values[0][i*6:i*6+3]), md5.fmt(values[0][i*6+3:i*6+6])))
        output.write('}\n')
        for i, row in enumerate(values):
            output.write('frame %d {\n%s\n}\n' % (i, md5.fmt(row)))


def skeleton_text(pose):
    lines = []
    for name, parent, pos, rot in pose:
        lines.append('"%s" %d ( %s ) ( %s )' %
                     (name, parent, md5.fmt(pos), md5.fmt(md5.md5q(md5.mat_to_quat(rot))[:3])))
    return 'joints {\n' + '\n'.join(lines) + '\n}'


def source_mesh(text, target):
    source, order = arms.parse(text)
    target_names = {n: (i, p, r) for i, (n, _, p, r) in enumerate(target)}
    def weight(match):
        name = order[int(match[2])]
        src = source[name]
        while name not in target_names:
            name = order[source[name]['parent']]
        index, pos, rot = target_names[name]
        offset = np.fromstring(match[4], sep=' ')
        world = TURN @ (src['pos'] + src['rot'] @ offset)
        return '%s%d%s( %s )' % (match[1], index, match[3], md5.fmt(rot.T @ (world - pos)))
    text = re.sub(r'(\bweight\s+\d+\s+)(\d+)(\s+[-\d.]+\s*)\(\s*([^()]*)\)', weight, text)
    text = re.sub(r'numJoints\s+\d+', 'numJoints %d' % len(target), text)
    return re.sub(r'joints\s*\{[^}]*\}', lambda _: skeleton_text(target), text)


class PlayerRig:
    def __init__(self, source, base):
        self.source = source
        self.doom, self.order = arms.parse(arms.newest(base, body.PLAYER_MESH))
        self.doom_rest = [(n, self.doom[n]['parent'], self.doom[n]['pos'], self.doom[n]['rot']) for n in self.order]
        self.native_rest = [(b['name'], b['parent'], TURN @ np.asarray(p), TURN @ mdl.quat_matrix(q))
                            for b, (p, q) in zip(source.model.bones, source.model.bind_pose())]
        self.mapping = body.player_target().mapping
        self.reverse = {}
        for name, joint in self.mapping.items():
            if name in {n for n, _, _, _ in self.native_rest} and ('Finger3' not in name and 'Finger4' not in name):
                self.reverse[joint] = name
        self.indices = {n: i for i, (n, _, _, _) in enumerate(self.native_rest)}
        self.rest = self.combine(self.native_rest)

    def combine(self, native):
        by_name = {n: (p, r) for n, _, p, r in native}
        original = {n: (p, r) for n, _, p, r in self.native_rest}
        doom = []
        for name, parent, pos, rot in self.doom_rest:
            if name in self.reverse:
                source_name = self.reverse[name]
                sp, sr = by_name[source_name]
                bp, br = original[source_name]
                delta = sr @ br.T
                pos, rot = sp + delta @ (pos - bp), delta @ rot
            elif parent >= 0:
                pp, pr = doom[parent][2:]
                bp, br = self.doom_rest[parent][2:]
                pos, rot = pp + pr @ br.T @ (pos - bp), pr @ br.T @ rot
            doom.append((name, parent, pos, rot))
        offset = len(doom)
        return doom + [(n, parent + offset if parent >= 0 else 0, p, r) for n, parent, p, r in native]

    def deathmatch(self, label, cycle, pitch=0, gesture=None, move_yaw=0):
        local = self.source.sample(label, cycle, {'aim_pitch': pitch, 'move_yaw': move_yaw})
        if gesture:
            index = self.source.by_label[gesture]
            local = self.source.accumulate(local, self.source.sample(gesture, cycle), index)
        world = mdl.world_pose(self.source.model.parents, local)
        # The reference skeleton faces -Y, but compiled gameplay sequences
        # already face +X. TURN is for the bind mesh and Doom adapters only.
        return self.combine([(b['name'], b['parent'], np.asarray(p), mdl.quat_matrix(q))
                             for b, (p, q) in zip(self.source.model.bones, world)])

    def doom_frame(self, pose):
        animated = {n: (p, r) for n, _, p, r in pose}
        native = []
        for name, parent, pos, rot in self.native_rest:
            joint = self.mapping.get(name)
            if joint and joint in animated:
                dp, dr = animated[joint]
                rest = self.doom[joint]
                rotation = dr @ rest['rot'].T @ rot
            elif parent >= 0:
                rotation = native[parent][3] @ self.native_rest[parent][3].T @ rot
            else:
                rotation = rot
            if parent >= 0:
                pp, pr = native[parent][2:]
                bp, br = self.native_rest[parent][2:]
                pos = pp + pr @ br.T @ (pos - bp)
            elif joint:
                pos = pos + animated[joint][0] - self.doom[joint]['pos']
            native.append((name, parent, pos, rotation))
        offset = len(pose)
        return pose + [(n, parent + offset if parent >= 0 else 0, p, r) for n, parent, p, r in native]


WEAPON_POSES = {'fists': 'melee', 'pistol': 'pistol', 'bfg': 'pistol', 'machinegun': 'smg1',
                'chaingun': 'ar2', 'shotgun': 'shotgun', 'plasmagun': 'crossbow',
                'rocketlauncher': 'rpg', 'handgrenade': 'grenade', 'chainsaw': 'gravgun',
                'hl2_superphyscannon': 'gravgun'}

PITCH_ACTIONS = ('idle', 'aim', 'fire', 'punch', 'startfire')


def action_clips(source, rig, mod, slot, action, label, gesture):
    count, rate = source.info(gesture or label)
    grid = source.aim_grid('idle_' + WEAPON_POSES[slot]) or (-90., 0., 90.)
    pitches = ((grid[2], 'down'), (grid[1], 'centre'), (grid[0], 'up')) if action in PITCH_ACTIONS else ((0, 'centre'),)
    clips = []
    for pitch, suffix in pitches:
        relative = FOLDER + '/%s_%s_%s.md5anim' % (slot, action, suffix)
        frames = [rig.deathmatch(label, i / max(count - 1, 1), pitch, gesture) for i in range(count)]
        write_animation(os.path.join(mod, relative), frames, rate)
        clips.append(relative)
    return clips


def aim_fields(text, source):
    fields = []
    for slot, weapon in WEAPON_POSES.items():
        match = re.search(r'"def_weapon(\d+)"\s+"weapon_' + slot + '"', text)
        if not match:
            continue
        field = 'hl2dm_pitch' + match[1]
        grid = source.aim_grid('idle_' + weapon) or (-90., 0., 90.)
        text = re.sub(r'^\s*"' + field + r'"[^\n]+\n', '', text, flags=re.M)
        fields.append('\t"%s" "%s"' % (field, md5.fmt(grid)))
    start = text.index('{', text.index('entityDef player_base')) + 1
    return text[:start] + '\n' + '\n'.join(fields) + text[start:]


def build_player(source, base, mod):
    rig = PlayerRig(source, base)
    meshes = []
    for variant in ('hev', 'scientist'):
        path = os.path.join(mod, body.OUT, 'freeman_' + variant + '.md5mesh')
        with open(path, encoding='latin1') as original:
            meshes.append(source_mesh(original.read(), rig.rest))
    combined, _ = body.merge_meshes(*meshes)
    folder = os.path.join(mod, FOLDER)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'player.md5mesh'), 'w') as output:
        output.write(combined)
    path = os.path.join(mod, 'def/player.def')
    with open(path, encoding='latin1') as definitions:
        text = definitions.read()
    text = re.sub(r'models/md5/hl2/freeman/(?:deathmatch/player|freeman_sp)\.md5mesh', FOLDER + '/player.md5mesh', text)
    text = re.sub(r'channel torso[^\n]+', 'channel torso ( *Waist *ValveBiped.Bip01_Spine )', text)
    text = re.sub(r'channel legs[^\n]+', 'channel legs ( *origin -*Waist -*ValveBiped.Bip01_Spine SPINNER eyecontrol )', text)
    done = {}
    def fallback(match):
        original = match[0]
        original = re.sub(re.escape(FOLDER) + r'/doom/', '', original)
        original = re.sub(r'models/md5/hl2/freeman/grips/[^/]+/', '', original)
        if original not in done:
            try:
                animation = arms.newest(base, original)
            except AttributeError as error:
                raise ValueError('Missing Doom compatibility animation: ' + original) from error
            count = int(re.search(r'numFrames\s+(\d+)', animation)[1])
            rate = int(re.search(r'frameRate\s+(\d+)', animation)[1])
            relative = FOLDER + '/doom/' + original
            frames = [rig.doom_frame(md5_pose.anim_frame(animation, i)) for i in range(count)]
            write_animation(os.path.join(mod, relative), frames, rate)
            done[original] = relative
        return done[original]
    # Every clip on this model needs the same joint list, including Doom fists,
    # locomotion and AF/IK poses. NPC cinematic models use their separate rig.
    text = re.sub(r'^\s*anim[ \t]+[^\n]+',
                  lambda line: re.sub(r'models/[^\s,{}]+\.md5anim', fallback, line[0]), text, flags=re.M)
    doom_fists = dict(re.findall(r'^\s*anim fists_(\w+)[ \t]+([^\n{]+)', text, re.M))
    # DM's shotgun reload is one complete gesture, not Doom's three-part
    # start/loop/end action. Do not replay the complete gesture three times.
    text = re.sub(r'(^\s*anim shotgun_)reload_start([ \t]+)', r'\1reload\2', text, flags=re.M)
    text = re.sub(r'^\s*anim shotgun_reload_(?:loop|end)[ \t]+[^\n]+\n', '', text, flags=re.M)
    # These sounds are intentionally empty in build_weapon_defs.SILENT_PLAYER.
    text = re.sub(r'^\s*frame\s+\d+\s+sound_voice2\s+snd_land_(?:soft|hard)\s*$', '', text, flags=re.M)
    for slot, weapon in WEAPON_POSES.items():
        for action in ('idle', 'aim', 'fire', 'startfire', 'punch', 'reload', 'reload_start', 'reload_loop', 'reload_end', 'raise', 'lower'):
            pattern = r'(^\s*anim ' + slot + '_' + action + r'\w*[ \t]+)([^\n{]+)'
            if not re.search(pattern, text, re.M):
                continue
            idle = 'idle_' + weapon
            gesture = 'range_' + weapon if action in ('fire', 'punch', 'startfire') and not (action == 'startfire' and slot == 'handgrenade') else None
            label = 'reload_' + weapon if action.startswith('reload') and 'reload_' + weapon in source.by_label else idle
            # HL2DM has no separate .357 activity; its weapon uses the pistol
            # pose. Unsupported reloads stay on the proper held pose.
            clips = action_clips(source, rig, mod, slot, action, label, gesture)
            text = re.sub(pattern, lambda m: m[1] + ', '.join(clips), text, flags=re.M)
        additions = []
        for action, label, yaw in [('walk', 'run_', 0), ('walk_backwards', 'run_', 180),
                ('walk_strafe_left', 'run_', 90), ('walk_strafe_right', 'run_', -90),
                ('run_forward', 'run_', 0), ('run_backwards', 'run_', 180),
                ('run_strafe_left', 'run_', 90), ('run_strafe_right', 'run_', -90),
                ('crouch', 'cidle_', 0), ('crouch_walk', 'cwalk_', 0),
                ('crouch_walk_backwards', 'cwalk_', 180), ('jump', 'jump_', 0), ('run_jump', 'jump_', 0)]:
            label += weapon
            count, rate = source.info(label)
            relative = FOLDER + '/%s_%s.md5anim' % (slot, action)
            frames = [rig.deathmatch(label, i / max(count - 1, 1), move_yaw=yaw) for i in range(count)]
            write_animation(os.path.join(mod, relative), frames, rate)
            additions.append('\tanim %s_%s %s' % (slot, action, relative))
        # Prefix lookups select the active weapon's native gait. The unarmed
        # hl2_fists prefixes deliberately keep the converted Doom animations.
        insert = text.index('\n}', text.index('model model_sp_marine'))
        text = text[:insert] + '\n' + '\n'.join(additions) + text[insert:]
    additions = ['\tanim fists_fire ' + ', '.join(FOLDER + '/fists_punch_' + suffix + '.md5anim'
                                               for suffix in ('down', 'centre', 'up'))]
    for prefix in ('hl2_fists', 'hl2_fists_hev'):
        for action, clips in doom_fists.items():
            additions.append('\tanim %s_%s %s' % (prefix, action, clips))
    insert = text.index('\n}', text.index('model model_sp_marine'))
    text = text[:insert] + '\n' + '\n'.join(additions) + text[insert:]
    text = aim_fields(text, source)
    # The animated/physical legs must drive the native bones too. Compatibility
    # joints remain available for game code, but do not own the skinned body.
    for key, name in {'ik_waist': 'ValveBiped.Bip01_Pelvis',
            'ik_hip1': 'ValveBiped.Bip01_L_Thigh', 'ik_hip2': 'ValveBiped.Bip01_R_Thigh',
            'ik_knee1': 'ValveBiped.Bip01_L_Calf', 'ik_knee2': 'ValveBiped.Bip01_R_Calf',
            'ik_ankle1': 'ValveBiped.Bip01_L_Foot', 'ik_ankle2': 'ValveBiped.Bip01_R_Foot',
            'ik_foot1': 'ValveBiped.Bip01_L_Toe0', 'ik_foot2': 'ValveBiped.Bip01_R_Toe0',
            'ragdoll': 'player_hl2dm', 'bone_hips': 'ValveBiped.Bip01_Pelvis',
            'bone_chest': 'ValveBiped.Bip01_Spine4', 'bone_head': 'ValveBiped.Bip01_Head1',
            'bone_focus': 'ValveBiped.Bip01_Head1',
            'damage_zone head': '*ValveBiped.Bip01_Neck1',
            'damage_zone chest': '*ValveBiped.Bip01_Spine -*ValveBiped.Bip01_Neck1 -*ValveBiped.Bip01_L_Clavicle -*ValveBiped.Bip01_R_Clavicle',
            'damage_zone left_arm': '*ValveBiped.Bip01_L_Clavicle',
            'damage_zone right_arm': '*ValveBiped.Bip01_R_Clavicle',
            'damage_zone legs': '*ValveBiped.Bip01_L_Thigh *ValveBiped.Bip01_R_Thigh ValveBiped.Bip01_Pelvis'}.items():
        text = re.sub(r'("' + key + r'"\s+)"[^"]*"', lambda m: m[1] + '"' + name + '"', text)
    af = arms.newest(base, 'af/player_npcs.af')
    names = dict(rig.reverse, Loneck='ValveBiped.Bip01_Neck1')
    af = re.sub(r'\b(?:' + '|'.join(map(re.escape, names)) + r')\b', lambda m: names[m[0]], af)
    af = af.replace('articulatedFigure player_npcs', 'articulatedFigure player_hl2dm')
    af = af.replace('model "model_mp_marine"', 'model "model_sp_marine"')
    os.makedirs(os.path.join(mod, 'af'), exist_ok=True)
    with open(os.path.join(mod, 'af/player_hl2dm.af'), 'w') as output:
        output.write(af)
    with open(path, 'w', encoding='latin1') as definitions:
        definitions.write(text)
    print('HL2DM player:', len(rig.rest), 'joints;', len(done), 'Doom compatibility clips')
    return rig


def update_aim(game, base, mod, cache):
    """Regenerate just the aim keys when adapting the runtime pitch blender."""
    source = Deathmatch(game, cache)
    rig = PlayerRig(source, base)
    path = os.path.join(mod, 'def/player.def')
    with open(path) as definitions:
        text = definitions.read()
    for slot, weapon in WEAPON_POSES.items():
        for action in PITCH_ACTIONS:
            pattern = r'(^\s*anim ' + slot + '_' + action + r'\w*[ \t]+)([^\n{]+)'
            if not re.search(pattern, text, re.M):
                continue
            gesture = 'range_' + weapon if action in ('fire', 'punch', 'startfire') and not (action == 'startfire' and slot == 'handgrenade') else None
            clips = action_clips(source, rig, mod, slot, action, 'idle_' + weapon, gesture)
            text = re.sub(pattern, lambda m: m[1] + ', '.join(clips), text, flags=re.M)
    with open(path, 'w') as definitions:
        definitions.write(aim_fields(text, source))


def build_weapons(mod):
    declarations = []
    for slot, weapon in body.WORLD.items():
        path = os.path.join(mod, 'models/md5/hl2dm', weapon, weapon + '.md5mesh')
        with open(path, encoding='latin1') as original:
            text = original.read()
        native, order = arms.parse(text)
        hand = 'ValveBiped.Bip01_R_Hand'
        merged = hand in native
        if not merged:
            raise ValueError('HL2DM world weapon has no native right-hand bone: ' + weapon)
        attach = hand if merged else 'ValveBiped.Anim_Attachment_RH'
        def local(point):
            return native[hand]['rot'].T @ (point - native[hand]['pos']) if merged else point
        parts, points = body.weapon_geometry(mod, weapon, 'hl2dm')
        blocks = body.hand_blocks([(shader, verts, tris, [local(p) for p in ps])
                                   for shader, verts, tris, ps in parts], 0)
        pose = [('origin', -1, np.zeros(3), np.eye(3))]
        pose += [(name, 0, local(pos), np.eye(3)) for name, pos in points.items()]
        stem = FOLDER + '/world_' + weapon
        mesh = ('MD5Version 10\ncommandline "build_hl2dm_player.py"\nnumJoints %d\nnumMeshes %d\n%s\n%s\n' %
                (len(pose), len(blocks), skeleton_text(pose), '\n\n'.join(blocks)))
        with open(os.path.join(mod, stem + '.md5mesh'), 'w') as output:
            output.write(mesh)
        write_animation(os.path.join(mod, stem + '.md5anim'), [pose, pose], 24)
        name = 'worldmodel_hl2dm_' + weapon
        declaration = 'model %s {\n mesh %s.md5mesh\n anim idle %s.md5anim\n}\n' % (name, stem, stem)
        if declaration not in declarations:
            declarations.append(declaration)
        definition = os.path.join(mod, 'def/weapon_' + slot + '.def')
        with open(definition, encoding='latin1') as original:
            text = original.read()
        for field, value in (('model_world', name), ('joint_attach', attach)):
            text = re.sub(r'("' + field + r'"\s+)"[^"]*"', lambda m: m[1] + '"' + value + '"', text, count=1)
        with open(definition, 'w', encoding='latin1') as output:
            output.write(text)
    with open(os.path.join(mod, 'def/hl2dm_world_weapons.def'), 'w') as output:
        output.write('\n'.join(declarations))


def main(game, base, mod):
    cache = os.path.join(os.environ.get('D3HL2_WORK', os.path.join(os.path.dirname(os.path.dirname(__file__)), 'work')), 'hl2dm')
    source = Deathmatch(game, cache)
    # Regenerate the Doom declarations first: this also discards obsolete grip
    # clip paths when the converter is run a second time.
    import build_weapon_defs
    build_weapon_defs.build_player(base, mod)
    body.patch_player(mod)
    build_player(source, base, mod)
    import_world_weapons(game, mod, cache)
    build_weapons(mod)


def import_world_weapons(game, mod, cache):
    import port_viewmodels
    # HL2DM overrides several w_ models with proper player hand bones. Its
    # shared HL2 package supplies the others; keep this content separate from
    # the campaign's existing HL2 cinematic attachments and first-person guns.
    packages = port_viewmodels.Vpks(os.path.join(game, 'hl2'))
    packages.where.update(port_viewmodels.Vpks(os.path.join(game, 'hl2mp')).where)
    previous = port_viewmodels.WORK
    port_viewmodels.WORK = os.path.join(cache, 'world')
    try:
        for weapon in sorted(set(body.WORLD.values())):
            port_viewmodels.port(packages, mod, weapon, namespace='hl2dm')
            import hl2_materials
            hl2_materials.cast_shadows(os.path.join(mod, 'materials', 'hl2dm_' + weapon + '.mtr'))
    finally:
        port_viewmodels.WORK = previous


def preview(game, mod, cache):
    """Export layered source sequences for rig/weapon placement inspection."""
    source = Deathmatch(game, cache)
    m = source.model
    folder = os.path.join(mod, FOLDER, 'source')
    os.makedirs(folder, exist_ok=True)
    reference = [('origin', -1, np.zeros(3), np.eye(3))] + [
        (b['name'], b['parent'] + 1, TURN @ np.asarray(p), TURN @ mdl.quat_matrix(q))
        for b, (p, q) in zip(m.bones, m.bind_pose())]
    source_body = os.path.join(mod, body.OUT, 'freeman_hev.md5mesh')
    with open(source_body, encoding='latin1') as mesh:
        native = source_mesh(mesh.read(), reference)
    with open(os.path.join(folder, 'freeman_native.md5mesh'), 'w') as output:
        output.write(native)
    for weapon in ('pistol', 'shotgun', 'smg1', 'ar2', 'gravgun', 'grenade', 'rpg', 'crossbow', 'melee'):
        label = 'idle_' + weapon
        count, rate = source.info(label)
        frames = []
        for i in range(count):
            world = mdl.world_pose(m.parents, source.sample(label, i / max(count - 1, 1)))
            frames.append([('origin', -1, np.zeros(3), np.eye(3))] +
                          [(bone['name'], bone['parent'] + 1, np.asarray(p), mdl.quat_matrix(q))
                           for bone, (p, q) in zip(m.bones, world)])
        write_animation(os.path.join(folder, label + '.md5anim'), frames, rate)
        print(label, count, 'frames')
    return source


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 4:
        raise SystemExit('build_hl2dm_player.py <HL2DM game folder> <Doom base folder> <mod folder>')
    main(*sys.argv[1:])
