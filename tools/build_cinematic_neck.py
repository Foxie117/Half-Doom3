"""Rebase Gordon's cinematic neck joints while preserving the mesh at rest."""
import os
import re

import numpy as np

import build_hl2_arms as arms


def mesh(text, offsets):
    if '// D3HL2 neck pivot' in text:
        return text
    joints, order = arms.parse(text)
    def joint(match):
        name = match[1]
        position = joints[name]['pos'] + offsets.get(name, np.zeros(3))
        return match[0][:match[0].index('(') + 1] + ' %.8f %.8f %.8f ' % tuple(position) + ')'
    text = re.sub(r'"([^"]+)"\s+-?\d+\s*\(\s*[-+\deE. ]+\)', joint, text)
    def weight(match):
        index = int(match[2])
        name = order[index]
        if name not in offsets:
            return match[0]
        position = np.fromstring(match[4], sep=' ') - joints[name]['rot'].T @ offsets[name]
        return '%s%s%s( %.8f %.8f %.8f )' % (match[1], match[2], match[3], *position)
    text = re.sub(r'(\bweight\s+\d+\s+)(\d+)(\s+[-\d.]+\s*)\(\s*([^()]*)\)', weight, text)
    return '// D3HL2 neck pivot\n' + text


def animation(text, offsets, joints):
    hierarchy = [line.split() for line in re.search(r'hierarchy\s*\{([^}]*)\}', text)[1].splitlines() if line.strip()]
    base = re.search(r'baseframe\s*\{([^}]*)\}', text)
    values = [list(map(float, re.findall(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', line)))
              for line in base[1].splitlines() if line.strip()]
    deltas = {}
    for i, row in enumerate(hierarchy):
        name, parent, flags, start = row[0].strip('"'), int(row[1]), int(row[2]), int(row[3])
        if name not in offsets and (parent < 0 or hierarchy[parent][0].strip('"') not in offsets):
            continue
        parent_name = hierarchy[parent][0].strip('"')
        delta = joints[parent_name]['rot'].T @ (offsets.get(name, np.zeros(3)) -
                                                offsets.get(parent_name, np.zeros(3)))
        component = start
        for axis in range(6):
            if axis < 3:
                values[i][axis] += delta[axis]
                if flags & (1 << axis):
                    deltas[component] = delta[axis]
            if flags & (1 << axis):
                component += 1
    replacement = 'baseframe {\n' + ''.join('( %s ) ( %s )\n' %
                  (' '.join(map(str, row[:3])), ' '.join(map(str, row[3:]))) for row in values) + '}'
    text = text[:base.start()] + replacement + text[base.end():]
    def frame(match):
        data = list(map(float, match[2].split()))
        for index, delta in deltas.items():
            data[index] += delta
        return match[1] + '\n' + ' '.join('%.8f' % value for value in data) + '\n}'
    return re.sub(r'(\bframe\s+\d+\s*\{)([^}]*)\}', frame, text)


def main(base, mod, meshes):
    original = arms.newest(base, 'models/md5/chars/tshirt.md5mesh')
    joints, _ = arms.parse(original)
    offsets = {'neckcontrol': np.array([0., 0., -3.25]), 'headcontrol': np.array([0., 0., -4.25])}
    for path in meshes:
        full = os.path.join(mod, path)
        with open(full, encoding='latin1') as source:
            fitted = mesh(source.read(), offsets)
        with open(full, 'w', encoding='latin1', newline='\n') as output:
            output.write(fitted)
    path = os.path.join(mod, 'def', 'map_marscity.def')
    text = open(path, encoding='latin1').read()
    base_def = arms.newest(base, 'def/npcs.def')
    base_model = re.search(r'model\s+npc_base\s*\{(.*?)\n\}', base_def, re.S)[1]
    inherited = base_model[base_model.index('\tanim'):]
    def model(match):
        body = match[0]
        if '/neck/models/' not in body:
            body = body[:-1] + inherited + '\n}'
        def clip(clip_match):
            source = clip_match[0].replace('models/md5/hl2/freeman/neck/', '')
            relative = 'models/md5/hl2/freeman/neck/' + source
            destination = os.path.join(mod, relative)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with open(destination, 'w', newline='\n') as output:
                output.write(animation(arms.newest(base, source), offsets, joints))
            return relative
        return re.sub(r'models/[^\s,{}]+\.md5anim', clip, body)
    text = re.sub(r'model\s+marscity_(?:cinematic|hangar)_player\s*\{.*?\n\}', model, text, flags=re.S)
    with open(path, 'w', encoding='latin1', newline='\n') as output:
        output.write(text)
