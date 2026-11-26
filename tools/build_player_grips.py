"""Fit the player's support arm to converted weapons while retaining Doom's animation timing."""
import os
import re

import numpy as np

import build_hl2_arms as arms
import hl2_to_md5
import md5_pose


SOURCE_RELOAD = {
    'pistol': ('pistol', 'idle01', 'ValveBiped.Bip01_R_Hand', 'ValveBiped.Bip01_L_Hand'),
    'bfg': ('357', 'idle01', 'Hand', 'Bip01_L_Hand'),
    'machinegun': ('smg1', 'idle01', 'ValveBiped.handle', 'ValveBiped.Bip01_L_Hand'),
    'chaingun': ('ar2', 'IR_idle', 'Base', None),
    'plasmagun': ('crossbow', 'idle', 'Crossbow_model.Crossbow_base', 'Crossbow_model.Bip01_L_Hand'),
    'shotgun': ('shotgun', 'idle01', 'ValveBiped.Bip01_R_Hand', 'ValveBiped.Bip01_L_Hand'),
    'rocketlauncher': ('rpg', 'idle1', 'base', 'arm'),
}


def blend_rotation(first, second, amount):
    u, _, vt = np.linalg.svd((1 - amount) * first + amount * second)
    return u @ np.diag([1, 1, np.linalg.det(u @ vt)]) @ vt


def rotate_between(first, second):
    first, second = arms.normal(first), arms.normal(second)
    cross = np.cross(first, second)
    cosine = np.clip(np.dot(first, second), -1, 1)
    if cosine < -0.9999:
        basis = np.eye(3)[np.argmin(np.abs(first))]
        axis = arms.normal(np.cross(first, basis))
        return 2 * np.outer(axis, axis) - np.eye(3)
    skew = np.array([[0, -cross[2], cross[1]], [cross[2], 0, -cross[0]], [-cross[1], cross[0], 0]])
    return np.eye(3) + skew + skew @ skew / max(1 + cosine, 1e-6)


def fit_arm(pose, target, hand_rotation, side='L'):
    names = {name: i for i, (name, _, _, _) in enumerate(pose)}
    shoulder, elbow, wrist = (names[side + name] for name in ('uparm', 'loarm', 'hand1'))
    a, b, c = (pose[i][2].copy() for i in (shoulder, elbow, wrist))
    upper, lower = np.linalg.norm(b - a), np.linalg.norm(c - b)
    direction = arms.normal(target - a)
    distance = np.clip(np.linalg.norm(target - a), abs(upper - lower) + 0.01, upper + lower - 0.01)
    end = a + direction * distance
    along = (upper * upper - lower * lower + distance * distance) / (2 * distance)
    bend_vector = b - a - direction * np.dot(b - a, direction)
    if np.linalg.norm(bend_vector) < 1e-5:
        bend_vector = np.cross(direction, np.eye(3)[np.argmin(np.abs(direction))])
    bend = arms.normal(bend_vector)
    middle = a + direction * along + bend * np.sqrt(max(upper * upper - along * along, 0))
    upper_rotation = rotate_between(b - a, middle - a)
    lower_rotation = rotate_between(c - b, end - middle)
    wrist_rotation = hand_rotation @ pose[wrist][3].T
    for i, (name, parent, pos, rot) in enumerate(pose):
        ancestor = i
        while ancestor >= 0 and ancestor not in (shoulder, elbow, wrist):
            ancestor = pose[ancestor][1]
        if ancestor == wrist:
            pose[i] = (name, parent, end + wrist_rotation @ (pos - c), wrist_rotation @ rot)
        elif ancestor == elbow:
            pose[i] = (name, parent, middle + lower_rotation @ (pos - b), lower_rotation @ rot)
        elif ancestor == shoulder:
            pose[i] = (name, parent, a + upper_rotation @ (pos - a), upper_rotation @ rot)


def write_animation(text, path, contact, anchor, palm_offset, hand_orientation, reference_palm, reload=False, crowbar=False,
                    source_reload=None):
    count = int(re.search(r'numFrames\s+(\d+)', text)[1])
    rate = int(re.search(r'frameRate\s+(\d+)', text)[1])
    frames = []
    hierarchy = None
    if source_reload:
        count, rate, reload_pose = source_reload
    for frame in range(count):
        pose = reload_pose(frame) if source_reload else md5_pose.anim_frame(text, frame)
        by_name = {name: (pos, rot) for name, _, pos, rot in pose}
        anchor_pos, anchor_rot = by_name[anchor]
        if crowbar:
            # The fist animations turn the wrist towards the face. A long tool
            # must keep pointing forward and outside the head throughout the jab.
            rotation = rotate_between(anchor_rot @ contact, np.array([0.45, -0.35, 0.82]))
            indices = {name: i for i, (name, _, _, _) in enumerate(pose)}
            wrist = indices[anchor]
            for i, (name, parent, pos, rot) in enumerate(pose):
                ancestor = i
                while ancestor >= 0 and ancestor != wrist:
                    ancestor = pose[ancestor][1]
                if ancestor == wrist:
                    pose[i] = (name, parent, anchor_pos + rotation @ (pos - anchor_pos), rotation @ rot)
        wrist_rot = anchor_rot @ hand_orientation
        palm_target = anchor_pos + anchor_rot @ contact
        if reload and not source_reload:
            # Rebase the authored magazine/shell excursion onto the new grip.
            # The opening and closing frames meet the fitted idle pose.
            phase = frame / max(count - 1, 1)
            release = min(1.0, phase / 0.15, (1.0 - phase) / 0.15)
            release = release * release * (3 - 2 * release)
            original_pos, original_rot = by_name['Lhand1']
            original_palm = anchor_rot.T @ (original_pos + original_rot @ palm_offset - anchor_pos)
            palm_target += anchor_rot @ (original_palm - reference_palm) * release
            u, _, vt = np.linalg.svd((1 - release) * wrist_rot + release * original_rot)
            wrist_rot = u @ np.diag([1, 1, np.linalg.det(u @ vt)]) @ vt
        if not crowbar and not source_reload:
            fit_arm(pose, palm_target - wrist_rot @ palm_offset, wrist_rot)
        components = []
        for name, parent, pos, rot in pose:
            if parent >= 0:
                parent_pos, parent_rot = pose[parent][2:]
                pos, rot = parent_rot.T @ (pos - parent_pos), parent_rot.T @ rot
            quat = hl2_to_md5.md5q(hl2_to_md5.mat_to_quat(rot))
            components.extend([*pos, *quat[:3]])
        frames.append(components)
        hierarchy = [(name, parent) for name, parent, _, _ in pose]
    with open(path, 'w', newline='\n') as output:
        output.write('MD5Version 10\ncommandline "build_player_grips.py"\n')
        output.write('numFrames %d\nnumJoints %d\nframeRate %d\nnumAnimatedComponents %d\n' %
                     (count, len(hierarchy), rate, len(frames[0])))
        output.write('hierarchy {\n')
        for i, (name, parent) in enumerate(hierarchy):
            output.write('"%s" %d 63 %d\n' % (name, parent, i * 6))
        output.write('}\nbounds {\n')
        bounds = re.search(r'bounds\s*\{([^}]*)\}', text)[1]
        source_bounds = re.findall(r'\(\s*([^()]*)\)\s*\(\s*([^()]*)\)', bounds)
        for frame in range(count):
            minimum, maximum = source_bounds[min(frame, len(source_bounds) - 1)]
            low = np.fromstring(minimum, sep=' ') - 16
            high = np.fromstring(maximum, sep=' ') + 16
            output.write('( %s ) ( %s )\n' % (' '.join(map(str, low)), ' '.join(map(str, high))))
        output.write('}\nbaseframe {\n')
        for i in range(len(hierarchy)):
            values = frames[0][i * 6:i * 6 + 6]
            output.write('( %s ) ( %s )\n' % (' '.join(map(str, values[:3])), ' '.join(map(str, values[3:]))))
        output.write('}\n')
        for i, components in enumerate(frames):
            output.write('frame %d {\n%s\n}\n' % (i, ' '.join('%.7f' % value for value in components)))


def source_reload(mod, slot, action, reference, contact, anchor, palm_offset, hand_orientation):
    """Use the converted HL2 hand/weapon motion, never Doom's magazine gestures.

    Viewmodels and world models share Source units and forward/up axes. Calibrate
    their motion against the held body pose; IK retains the body's arm lengths.
    """
    if slot not in SOURCE_RELOAD:
        return None
    weapon, idle, source_anchor, source_left = SOURCE_RELOAD[slot]
    clip = {'chaingun': 'IR_reload'}.get(slot, 'reload')
    if slot == 'shotgun':
        clip = {'reload_start': 'reload1', 'reload_loop': 'reload2', 'reload_end': 'reload3'}[action]
    folder = os.path.join(mod, 'models/md5/weapons/hl2_%s_view' % weapon)
    def read(name):
        with open(os.path.join(folder, name + '.md5anim')) as source:
            return source.read()
    source_text = read(clip)
    idle_pose = {n: (p, r) for n, _, p, r in md5_pose.anim_frame(read(idle), 0)}
    # Some HL2 weapons omit the rigid right arm from their skeleton.
    if source_anchor not in idle_pose:
        source_anchor = 'ValveBiped.Gun'
    source_origin, source_rotation = idle_pose[source_anchor]
    reference = [(n, p, v.copy(), r.copy()) for n, p, v, r in reference]
    original = {n: (v, r) for n, _, v, r in reference}
    anchor_pos, anchor_rot = original[anchor]
    left_rot = anchor_rot @ hand_orientation
    if anchor == 'Rhand1':
        fit_arm(reference, anchor_pos + anchor_rot @ contact - left_rot @ palm_offset, left_rot)
    held = {n: (v, r) for n, _, v, r in reference}
    # Forward axis of the mounted weapon in the body reference frame.
    world_suffix = {'pistol': 'w_pistol_pistol_attacher', 'bfg': 'w_357_bfg_attacher',
                    'machinegun': 'w_smg1_mgattacher', 'chaingun': 'w_irifle_chaingun_attacher',
                    'shotgun': 'w_shotgun_shotgun_attacher', 'plasmagun': 'w_crossbow_pgattacher',
                    'rocketlauncher': 'w_rocket_launcher_rl_attacher'}[slot]
    world_path = os.path.join(mod, 'models/md5/hl2/freeman/world_' + world_suffix + '.md5mesh')
    world, _ = arms.parse(open(world_path, encoding='latin1').read())
    # Barrel is an authored muzzle attachment; remove the wrist/grip translation.
    muzzle = world.get('barrel') or world.get('flash')
    forward = anchor_rot @ muzzle['pos'] if muzzle else np.array([1., 0., 0.])
    turn = arms.frame(forward, np.array([0., 0., 1.]))
    count = int(re.search(r'numFrames\s+(\d+)', source_text)[1])
    rate = int(re.search(r'frameRate\s+(\d+)', source_text)[1])
    left_reference = idle_pose.get(source_left)
    if slot == 'pistol':
        # HL2's idle left arm is hidden beside the body. Frame 30 seats the
        # magazine; that contact, rather than the hidden idle arm, is our origin.
        contact_pose = {n: (p, r) for n, _, p, r in md5_pose.anim_frame(source_text, 30)}
        left_reference = contact_pose[source_left]
    def pose(frame):
        output = [(n, p, v.copy(), r.copy()) for n, p, v, r in reference]
        sample = {n: (v, r) for n, _, v, r in md5_pose.anim_frame(source_text, frame)}
        pos, rot = sample[source_anchor]
        move = turn @ (pos - source_origin)
        delta = turn @ rot @ source_rotation.T @ turn.T
        primary, secondary = ('L', 'R') if anchor == 'Lhand1' else ('R', 'L')
        right_pos, right_rot = held[primary + 'hand1']
        fit_arm(output, right_pos + move, delta @ right_rot, primary)
        left_pos, left_rot = held[secondary + 'hand1']
        if source_left:
            src_pos, src_rot = sample[source_left]
            ref_pos, ref_rot = left_reference
            excursion = turn @ ((src_pos - pos) - (ref_pos - source_origin))
            phase = frame / max(count - 1, 1)
            # Enter and leave the two-handed held pose smoothly. Split shotgun
            # clips keep their authored connections across start/loop/end.
            weight = min(1., phase / .12, (1. - phase) / .12) if slot != 'shotgun' else 1.
            weight = weight * weight * (3 - 2 * weight)
            left_pos = left_pos + move + excursion * weight
            left_rot = blend_rotation(delta @ left_rot,
                turn @ src_rot @ ref_rot.T @ turn.T @ held[secondary + 'hand1'][1], weight)
        else:
            left_pos, left_rot = held['Rhand1'][0] + move + delta @ (left_pos - held['Rhand1'][0]), delta @ left_rot
        fit_arm(output, left_pos, left_rot, secondary)
        return output
    return count, rate, pose


def main(base, mod, mounts):
    path = os.path.join(mod, 'def', 'player.def')
    text = open(path, encoding='latin1').read()
    folder = 'models/md5/hl2/freeman/grips'
    os.makedirs(os.path.join(mod, folder), exist_ok=True)
    for slot, (contact, anchor) in mounts.items():
        idle = re.search(r'^\s*anim ' + slot + r'_idle[ \t]+([^\n]+)', text, re.M)[1]
        clips = re.findall(r'([^\s,]+\.md5anim)', idle)
        clip = re.sub(r'models/md5/hl2/freeman/grips/[^/]+/', '', clips[len(clips) // 2])
        reference = md5_pose.anim_frame(arms.newest(base, clip), 0)
        pose = {name: (pos, rot) for name, _, pos, rot in reference}
        palm = sum(pose['L' + digit + segment][0] for digit in ('index', 'fings') for segment in ('1', '3')) / 4
        palm_offset = pose['Lhand1'][1].T @ (palm - pose['Lhand1'][0])
        hand_orientation = pose[anchor][1].T @ pose['Lhand1'][1]
        reference_palm = pose[anchor][1].T @ (palm - pose[anchor][0])
        def patch_line(match):
            reload = bool(re.match(r'\s*anim\s+\w+_reload', match[0]))
            action = re.match(r'\s*anim\s+\w+?_(reload\w*)', match[0])[1] if reload else None
            def patch_clip(clip_match):
                source = re.sub(r'models/md5/hl2/freeman/grips/[^/]+/', '', clip_match[0])
                relative = folder + '/' + slot + '/' + source
                destination = os.path.join(mod, relative)
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                write_animation(arms.newest(base, source), destination, contact, anchor, palm_offset,
                                hand_orientation, reference_palm, reload, slot == 'fists',
                                source_reload(mod, slot, action, reference, contact, anchor, palm_offset,
                                              hand_orientation) if reload else None)
                return relative
            return re.sub(r'[^\s,]+\.md5anim', patch_clip, match[0])
        actions = r'(?:idle|aim|punch_\w+|raise|lower)' if slot == 'fists' else r'(?:idle|aim|fire\w*|startfire|reload\w*)'
        if slot == 'rocketlauncher':
            actions = r'reload'
        text = re.sub(r'^\s*anim ' + slot + '_' + actions + r'[ \t]+[^\n]+',
                      patch_line, text, flags=re.M)
    with open(path, 'w', encoding='latin1', newline='') as output:
        output.write(text)
