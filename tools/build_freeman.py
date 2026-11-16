"""Gordon Freeman's body for the cutscenes and mirrors, from Sirgibsalot's "Enhanced Survivor Gordon Freeman"
(https://steamcommunity.com/sharedfiles/filedetails/?id=155216268; credits in docs/ROADMAP.md, README).

Usage: build_freeman.py <gordon_survivor.gma or its unpacked folder> <hl2 game dir> <mod dir>
       build_freeman.py --pack <gordon_survivor.gma or its unpacked folder> <hl2 game dir> <out dir>
  --pack: only the addon's files the build reads (the model, its used materials and textures, as build_freeman
  fixes them) into <out dir>, with CREDITS.txt: thirdparty/freeman/, which the installer carries
  <hl2 game dir> holds hl2_pak_dir.vpk: the eyes' textures come from HL2 itself (models/humans, models/police)

The model's bodygroups go out as two md5meshes on one skeleton (67 ValveBiped bones):
  models/md5/hl2/freeman/freeman_hev.md5mesh        head + glasses + Romka's HEV suit
  models/md5/hl2/freeman/freeman_scientist.md5mesh  head + glasses + the Black Mesa scientist's clothes (before the suit)
materials: models/hl2/freeman/<texture> in materials/hl2_freeman.mtr (hl2_materials.py), skin 0 (HL2's own look).
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gma_extract  # noqa: E402
import hl2_materials  # noqa: E402
import hl2_mdl  # noqa: E402
import hl2_to_md5  # noqa: E402
import port_viewmodels  # noqa: E402

WORK = os.environ.get('D3HL2_WORK_FREEMAN') or os.path.join(os.path.dirname(HERE), 'work', 'gordon_survivor')
MDL = 'models/sirgibs/ragdolls/gordon_survivor.mdl'
PREFIX = 'models/hl2/freeman'
FREEMAN_AMBIENT = 0.3
# variant -> {bodypart: model} (bodyparts left out keep their first model)
VARIANTS = {
    'freeman_hev': {'body': 'body_hev_romka.smd'},
    'freeman_scientist': {'body': 'body_scientist.smd'},
}


def unpack(src):
    """a folder to work in: the .gma unpacked into WORK, or a copy of a folder (thirdparty/freeman is read only in
    the installer: build_freeman fixes materials and adds HL2's textures in place)"""
    if os.path.isdir(src):
        if os.path.realpath(src) == os.path.realpath(WORK):
            return src
        work = os.path.join(os.environ.get('D3HL2_WORK') or os.path.dirname(WORK), 'freeman_src')
        if os.path.exists(work):
            shutil.rmtree(work)
        shutil.copytree(src, work)
        return work
    if not os.path.exists(os.path.join(WORK, MDL)):
        gma_extract.extract(src, WORK)
    return WORK


CREDITS = """Gordon Freeman's body in Half-Doom 3: "Enhanced Survivor Gordon Freeman" by Sirgibsalot
https://steamcommunity.com/sharedfiles/filedetails/?id=155216268

The addon's own credits:
  Base models and textures: Valve, Taito
  Rebuilt head and glasses: Gordon Freakman
  Original release: Marphy Black
  Romka's HEV: Romka
  HEV MK5 helmet: Dark Interval Mod
  Black Mesa HEV and scientist bodies: Crowbar Collective

These files are the parts of the addon tools/build_freeman.py reads (the eyes' and the HEV's materials as it fixes
them). They are not under this project's licence; they belong to their authors.
"""


def pack(src, game, out):
    """the files main() reads, copied from the unpacked addon into out; textures HL2 itself has are left out"""
    root = unpack(src)
    m = hl2_mdl.Model(os.path.join(root, MDL))
    used = set()
    for pick in VARIANTS.values():
        chosen = {bi: ([mm['name'] for mm in bp['models']].index(pick[bp['name']]) if bp['name'] in pick else 0)
                  for bi, bp in enumerate(m.bodyparts)}
        used |= {m.skins[0][t[2]] for t in m.triangles if chosen[t[0]] == t[1]}
    vmts = [rel for rel in (vmt_for(root, m, m.textures[ti]) for ti in sorted(used)) if rel]
    eyes(root, vmts)
    suit_glow(root, vmts)
    files = [os.path.splitext(MDL)[0] + ext for ext in ('.mdl', '.vvd', '.dx90.vtx')] + vmts
    for rel in vmts:
        for key, tex in hl2_materials.parse_vmt(os.path.join(root, rel)).items():
            vtf = 'materials/%s.vtf' % tex.replace('\\', '/').lower()
            if key in ('$basetexture', '$bumpmap', '$iris', '$selfillummask') and os.path.exists(os.path.join(root, vtf)) \
                    and not vtf.startswith('materials/models/humans/'):
                files.append(vtf)
    if os.path.exists(out):
        shutil.rmtree(out)
    for rel in sorted(set(files)):
        os.makedirs(os.path.dirname(os.path.join(out, rel)), exist_ok=True)
        shutil.copy2(os.path.join(root, rel), os.path.join(out, rel))
    with open(os.path.join(out, 'CREDITS.txt'), 'w', newline='\n') as f:
        f.write(CREDITS)
    print('packed', len(set(files)), 'files into', out)


def vmt_for(root, m, tex):
    for cd in m.cdtextures:
        rel = 'materials/%s/%s.vmt' % (cd.replace('\\', '/').strip('/'), tex)
        rel = rel.lower()
        if os.path.exists(os.path.join(root, rel)):
            return rel
    return None


def eyes(root, vmts):
    """the eyes are EyeRefract, whose DX8 fallback names an old HL2 path (models/humans/eyeball_r, now under male/)
    and the police's iris: for hl2_materials' eyes, HL2's citizen sclera and Gordon's own green iris (grn_pupil)"""
    for rel in vmts:
        side = os.path.basename(rel)[:-4]
        if side in ('eyeball_l', 'eyeball_r') and hl2_materials.shader_of(os.path.join(root, rel)) == 'eyerefract':
            with open(os.path.join(root, rel), 'w', newline='\n') as f:
                f.write('"Eyes"\n{\n\t"$basetexture" "models/humans/male/%s"\n'
                        '\t"$iris" "models/sirgibs/gordon_survivor/grn_pupil_%s"\n}\n' % (side, side[-1]))


def suit_glow(root, vmts):
    """Romka's HEV sets $selfillum on a base without alpha (all 255): converted as is, the whole suit glowed in the
    dark (user 2026-11-16). The addon carries the glow's mask, hevsuit_illum (its lamps, 0.1% of the sheet)"""
    for rel in vmts:
        if os.path.basename(rel) == 'hevsuit_sheet.vmt':
            p = os.path.join(root, rel)
            text = open(p, encoding='latin1').read()
            if '$selfillummask' not in text.lower():
                text = text.replace('"$selfillum" "1"', '"$selfillum" "1"\n\t"$selfillummask" '
                                    '"models/sirgibs/gordon_survivor/hevsuit_illum"', 1)
                assert '$selfillummask' in text, rel
                open(p, 'w', encoding='latin1', newline='\n').write(text)


def from_hl2(root, game, vmts):
    """the textures the addon's materials name but leave to HL2's VPKs, copied into the unpacked addon"""
    eyes(root, vmts)
    suit_glow(root, vmts)
    vpks = None
    for rel in vmts:
        for key, tex in hl2_materials.parse_vmt(os.path.join(root, rel)).items():
            vtf = 'materials/%s.vtf' % tex.replace('\\', '/').lower()
            if key in ('$basetexture', '$bumpmap', '$iris') and not os.path.exists(os.path.join(root, vtf)):
                vpks = vpks or port_viewmodels.Vpks(game)
                got = vpks.get(vtf)
                assert got, vtf
                os.makedirs(os.path.dirname(os.path.join(root, vtf)), exist_ok=True)
                shutil.copy2(got, os.path.join(root, vtf))


def write_bind(m, path, joints, locals_for):
    """a two-frame md5anim of the bind pose (arms out): Doom draws an md5 model only through an animation"""
    frame = locals_for([(b['pos'], b['quat']) for b in m.bones])
    world = hl2_to_md5.h.world_pose([p for _, p in joints], frame)
    skinned = m.skin(world[1:1 + len(m.bones)])
    fmt, q3 = hl2_to_md5.fmt, lambda q: hl2_to_md5.md5q(q)[:3]
    nj = len(joints)
    with open(path, 'w') as f:
        f.write('MD5Version 10\ncommandline "build_freeman.py bind"\n\n')
        f.write('numFrames 2\nnumJoints %d\nframeRate 30\nnumAnimatedComponents %d\n\nhierarchy {\n' % (nj, nj * 6))
        for i, (name, parent) in enumerate(joints):
            f.write('\t"%s"\t%d 63 %d\n' % (name, parent, i * 6))
        box = '\t( %s ) ( %s )\n' % (fmt(skinned.min(0)), fmt(skinned.max(0)))
        f.write('}\n\nbounds {\n%s%s}\n\nbaseframe {\n' % (box, box))
        for p, q in frame:
            f.write('\t( %s ) ( %s )\n' % (fmt(p), fmt(q3(q))))
        f.write('}\n')
        for fi in range(2):
            f.write('\nframe %d {\n' % fi)
            for p, q in frame:
                f.write('\t%s %s\n' % (fmt(p), fmt(q3(q))))
            f.write('}\n')


def main(src, game, mod):
    root = unpack(src)
    out_dir = os.path.join(mod, 'models', 'md5', 'hl2', 'freeman')
    os.makedirs(out_dir, exist_ok=True)
    m = hl2_mdl.Model(os.path.join(root, MDL))
    assert m.check_pose_to_bone() < 1e-3 and m.check_skinning() < 1e-2, 'model self-check failed'
    joints, locals_for = hl2_to_md5.build_skeleton(m)
    every = m.triangles
    used = set()
    for name, pick in VARIANTS.items():
        chosen = {}
        for bi, bp in enumerate(m.bodyparts):
            names = [mm['name'] for mm in bp['models']]
            chosen[bi] = names.index(pick[bp['name']]) if bp['name'] in pick else 0
        m.triangles = [t for t in every if chosen[t[0]] == t[1]]
        used |= {m.skins[0][t[2]] for t in m.triangles}
        hl2_to_md5.write_mesh(m, os.path.join(out_dir, name + '.md5mesh'), PREFIX, joints, locals_for)
        print(name, len(m.triangles), 'triangles')
    m.triangles = every
    write_bind(m, os.path.join(out_dir, 'bind.md5anim'), joints, locals_for)
    vmts = []
    for ti in sorted(used):
        rel = vmt_for(root, m, m.textures[ti])
        if rel:
            vmts.append(rel)
        else:
            print('  no vmt for', m.textures[ti])
    from_hl2(root, game, vmts)
    # HL2 lights him half-Lambert ($halflambert) with an ambient cube: no side of him falls black. Doom's lights
    # fall off to nothing: the head went dark next to the suit (user 2026-11-16). More of the diffuse added
    hl2_materials.WORLD_AMBIENT = hl2_materials.EYE_AMBIENT = FREEMAN_AMBIENT
    hl2_materials.main(root, mod, PREFIX, 'hl2_freeman', *vmts)
    hl2_materials.cast_shadows(os.path.join(mod, 'materials', 'hl2_freeman.mtr'))


if __name__ == '__main__':
    if len(sys.argv) == 5 and sys.argv[1] == '--pack':
        pack(*sys.argv[2:])
    elif len(sys.argv) == 4:
        main(*sys.argv[1:])
    else:
        sys.exit(__doc__)
