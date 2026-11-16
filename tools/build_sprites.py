"""Build sprite models for HL2 effects that HL2 draws from client code (camera-facing halos).

Usage: build_sprites.py <hl2 work dir (VTFs extracted)> <mod dir>

Combine ball (client/hl2/c_prop_combine_ball.cpp, C_PropCombineBall::DrawModel):
- body: effects/ar2_altfire1 = the 27-frame effects/comball/comball at 25 fps, halo of half size m_flRadius 10
- flicker: effects/combinemuzzle1, half size radius * 1.5..2.5, grey 0.2..0.3 picked every frame
- motion blur (DrawMotionBlur): 8 halos of effects/ar2_altfire1b, half size 10, every min(speed / 2, 4)
  units back along the flight, grey base * (1 - i / 12), base = RemapValClamped(units per frame, 4, 32, 0, 1)
  (1000 u/s at 60 fps: 16.7 -> 0.45, step 4)
All additive. Doom: an ASE of camera-facing quads ("deform sprite" makes each quad face the view), the
animation as a strip stepped by a snap table, the flicker brightness and size from tables of random levels;
the projectile (idHL2CombineBall) turns the model's z axis along its flight so the blur trails behind.

Sprite quads keep their four corners off one plane (quad_geoms): the deform reads only their midpoint and
the first corner's distance, and a flat quad would give the model flat bounds, which clip the drawn sprite
when seen edge on (the "halved" ball).
"""
import os
import random
import re
import subprocess
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import vtf  # noqa: E402

extract = None      # set by build_all: pulls a file out of HL2's VPKs into work
SLOTS = 32          # strip width in frames (power of two; the comball has 27)


def vtf_path(work, tex):
    if extract:
        extract('materials/%s.vtf' % tex)
    return os.path.join(work, 'materials', tex + '.vtf')


def vtf_frames(work, tex, tmp):
    os.makedirs(tmp, exist_ok=True)
    src = vtf_path(work, tex)
    out = os.path.join(tmp, os.path.basename(tex) + '.tga')
    vtf.to_tga(src, out)
    stem = out[:-4]
    frames = sorted(f for f in os.listdir(tmp) if f.startswith(os.path.basename(tex)) and f.endswith('.tga'))
    many = [f for f in frames if f[len(os.path.basename(tex)):-4].isdigit()]
    names = many or [os.path.basename(out)]
    return [np.asarray(Image.open(os.path.join(tmp, n)).convert('RGB')) for n in names]


def ase_materials(mats, base=0):
    lines = []
    for i, mat in enumerate(mats):
        lines += ['\t*MATERIAL %d {' % (base + i), '\t\t*MATERIAL_NAME "%s"' % mat, '\t\t*MAP_DIFFUSE {',
                  '\t\t\t*BITMAP "//base/%s"' % mat, '\t\t}', '\t}']
    return lines


def quad_ase(meshes):
    """meshes: [(material, half size)] -> ASE text, each a quad in the YZ plane facing +X"""
    lines = ['*3DSMAX_ASCIIEXPORT\t200', '*MATERIAL_LIST {', '\t*MATERIAL_COUNT %d' % len(meshes)]
    lines += ase_materials([mat for mat, _ in meshes])
    lines.append('}')
    lines += quad_geoms([(i, h, 0.0) for i, (_, h) in enumerate(meshes)])
    return '\n'.join(lines) + '\n'


def quad_geoms(quads):
    """quads: [(material index, half size, z of the centre)] -> ASE GEOMOBJECT lines"""
    lines = []
    for q, (i, h, z) in enumerate(quads):
        # corner 0 at h * sqrt(2) from the midpoint (the sprite's half size is that / sqrt(2)); the others
        # spread the bounds over all three axes
        r = h * 2 ** 0.5
        v = [(0, -h, z - h), (0, h, z + h), (r, 0, z), (-r, 0, z)]
        uv = [(0, 1), (1, 1), (1, 0), (0, 0)]       # ASE v is flipped by the reader
        tris = [(0, 1, 2), (0, 2, 3)]
        lines += ['*GEOMOBJECT {', '\t*NODE_NAME "sprite%d"' % q, '\t*MESH {', '\t\t*MESH_NUMVERTEX 4',
                  '\t\t*MESH_NUMFACES 2', '\t\t*MESH_VERTEX_LIST {']
        lines += ['\t\t\t*MESH_VERTEX %d\t%g\t%g\t%g' % (k, *p) for k, p in enumerate(v)]
        lines += ['\t\t}', '\t\t*MESH_FACE_LIST {']
        lines += ['\t\t\t*MESH_FACE %d:\tA: %d\tB: %d\tC: %d\tAB: 1\tBC: 1\tCA: 1\t*MESH_SMOOTHING 1\t*MESH_MTLID 0'
                  % (k, *t) for k, t in enumerate(tris)]
        lines += ['\t\t}', '\t\t*MESH_NUMTVERTEX 4', '\t\t*MESH_TVERTLIST {']
        lines += ['\t\t\t*MESH_TVERT %d\t%g\t%g\t0' % (k, *t) for k, t in enumerate(uv)]
        lines += ['\t\t}', '\t\t*MESH_NUMTVFACES 2', '\t\t*MESH_TFACELIST {']
        lines += ['\t\t\t*MESH_TFACE %d\t%d\t%d\t%d' % (k, *t) for k, t in enumerate(tris)]
        lines += ['\t\t}', '\t}', '\t*MATERIAL_REF %d' % i, '}']
    return lines


def add_quads(ase, mats, quads):
    """Append sprite quads (material indexes into mats) to an ASE model's text."""
    n = int(re.search(r'\*MATERIAL_COUNT (\d+)', ase).group(1))
    ase = ase.replace('*MATERIAL_COUNT %d' % n, '*MATERIAL_COUNT %d' % (n + len(mats)), 1)
    head, sep, rest = ase.partition('*GEOMOBJECT')
    head = head.rstrip()
    assert head.endswith('}')
    head = head[:-1] + '\n'.join(ase_materials(mats, n)) + '\n}\n'
    geoms = quad_geoms([(n + i, h, z) for i, h, z in quads])
    return head + sep + rest.rstrip('\n') + '\n' + '\n'.join(geoms) + '\n'


def main(work, mod):
    tmp = os.path.join(os.path.dirname(work.rstrip('/\\')), 'tga', 'sprites')
    out_dir = os.path.join(mod, 'models', 'hl2', 'combineball')
    os.makedirs(out_dir, exist_ok=True)

    frames = vtf_frames(work, 'effects/comball/comball', tmp)
    h, w = frames[0].shape[:2]
    strip = np.zeros((h, w * SLOTS, 3), dtype=np.uint8)
    for i, f in enumerate(frames):
        strip[:, i * w:(i + 1) * w] = f
    Image.fromarray(strip).save(os.path.join(out_dir, 'comball_strip.tga'))
    flicker = vtf_frames(work, 'effects/combinemuzzle1', tmp)[0]
    Image.fromarray(flicker).save(os.path.join(out_dir, 'combinemuzzle1.tga'))

    n = len(frames)
    rng = np.random.default_rng(1)
    levels = ', '.join('%.3f' % x for x in rng.uniform(0.2, 0.3, 16))
    flick_sizes = ', '.join('%.3f' % (2.5 / x) for x in rng.uniform(1.5, 2.5, 16))   # quad at 2.5 x radius
    blur = vtf_frames(work, 'effects/ar2_altfire1b', tmp)[0]
    Image.fromarray(blur).save(os.path.join(out_dir, 'ar2_altfire1b.tga'))
    mtr = f'''// D3HL2: built by tools/build_sprites.py, HL2 combine ball halos (c_prop_combine_ball.cpp)

table hl2_comball_frame {{ snap {{ {', '.join(str(i) for i in range(n))} }} }}
table hl2_comball_flicker {{ snap {{ {levels} }} }}
table hl2_comball_flicksize {{ snap {{ {flick_sizes} }} }}

hl2/combineball_body
{{
	noshadows
	translucent
	twoSided
	deform sprite
	{{
		blend	add
		map		models/hl2/combineball/comball_strip.tga
		scale	{1.0 / SLOTS:.6f}, 1
		translate	hl2_comball_frame[ time * {25.0 / n:.4f} ] * {1.0 / SLOTS:.6f}, 0
	}}
}}

hl2/combineball_flicker
{{
	noshadows
	translucent
	twoSided
	deform sprite
	{{
		blend	add
		map		models/hl2/combineball/combinemuzzle1.tga
		zeroclamp
		rgb		hl2_comball_flicker[ time * 4 ]
		centerScale	hl2_comball_flicksize[ time * 4.27 ], hl2_comball_flicksize[ time * 4.27 ]
	}}
}}
'''
    for i in range(8):
        mtr += ('\nhl2/combineball_blur%d\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\tdeform sprite\n\t{\n'
                '\t\tblend\tadd\n\t\tmap\t\tmodels/hl2/combineball/ar2_altfire1b.tga\n\t\trgb\t\t%.3f\n\t}\n}\n'
                % (i, 0.45 * (1 - i / 12.0)))
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'w', newline='\n') as f:
        f.write(mtr)
    with open(os.path.join(out_dir, 'combineball_sprite.ase'), 'w', newline='\n') as f:
        mats = ['hl2/combineball_flicker', 'hl2/combineball_body'] + ['hl2/combineball_blur%d' % i for i in range(8)]
        quads = [(0, 25.0, 0.0), (1, 10.0, 0.0)] + [(2 + i, 10.0, -4.0 * (i + 1)) for i in range(8)]
        lines = ['*3DSMAX_ASCIIEXPORT\t200', '*MATERIAL_LIST {', '\t*MATERIAL_COUNT %d' % len(mats)]
        f.write('\n'.join(lines + ase_materials(mats) + ['}'] + quad_geoms(quads)) + '\n')
    print('combine ball sprite:', n, 'frames')

    # RPG laser dot (weapon_rpg.cpp CLaserDot::Create): sprites/redglow1, SetScale( 0.5 ): world size = width * 0.5
    dot = vtf_frames(work, 'sprites/redglow1', tmp)[0]
    dot_dir = os.path.join(mod, 'models', 'hl2', 'laserdot')
    os.makedirs(dot_dir, exist_ok=True)
    Image.fromarray(dot).save(os.path.join(dot_dir, 'redglow1.tga'))
    half = dot.shape[1] * 0.5 / 2
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write('''
hl2/laserdot
{
	noshadows
	translucent
	twoSided
	deform sprite
	{
		blend	add
		map		models/hl2/laserdot/redglow1.tga
	}
}
''')
    with open(os.path.join(dot_dir, 'laserdot.ase'), 'w', newline='\n') as f:
        f.write(quad_ase([('hl2/laserdot', half)]))
    print('laser dot: %dpx -> half size %g' % (dot.shape[1], half))

    # view model glow sprites (idWeapon hl2_glow* keys): gravity gun glows (weapon_physcannon.cpp
    # PHYSCANNON_GLOW_SPRITE / CENTER_GLOW / ENDCAP_SPRITE); colour from the entity's shaderParms ("colored"),
    # drawn on a unit camera-facing quad scaled by the code. Prints each texture's width (sprite size = width * scale).
    glow_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    os.makedirs(glow_dir, exist_ok=True)
    glow_mtr = '\n// view model glow sprites (D3HL2 idWeapon::UpdateHL2Glows)\n'
    for tex in ('sprites/glow04', 'sprites/orangecore1', 'sprites/orangeflare1'):   # glow04_noz.vmt uses glow04
        img = vtf_frames(work, tex, tmp)[0]
        name = os.path.basename(tex)
        Image.fromarray(img).save(os.path.join(glow_dir, name + '.tga'))
        glow_mtr += ('\nhl2/%s\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\tdeform sprite\n\t{\n\t\tblend\tadd\n'
                     '\t\tmap\t\tmodels/hl2/sprites/%s.tga\n\t\tcolored\n\t}\n}\n' % (name, name))
        print('glow sprite %s: %dpx' % (name, img.shape[1]))
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(glow_mtr)
    # one quad per material and size (deform sprite would square an entity scale): width px * scale / 2
    for name, px, sc in (('glow04', 64, 0.25), ('glow04', 64, 0.5), ('orangecore1', 128, 0.1),
                         ('orangecore1', 128, 0.2), ('orangeflare1', 64, 0.25)):
        with open(os.path.join(glow_dir, '%s_%d.ase' % (name, round(px * sc))), 'w', newline='\n') as f:
            f.write(quad_ase([('hl2/' + name, px * sc / 2)]))

    rocket_flame(work, mod, tmp)
    muzzle_flashes(work, mod, tmp)
    dissolve(work, mod, tmp)
    crossbow_charger(work, mod, tmp)
    mega_physcannon(work, mod, tmp)
    phys_beam(work, mod, tmp)
    phys_blast(work, mod, tmp)

    # particle versions (particles/hl2.prt): no deform, colour and fade from the particle's vertex colour
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(f'''
// particle materials for particles/hl2.prt
hl2/combineball_body_p
{{
	noshadows
	translucent
	twoSided
	{{
		blend	add
		map		models/hl2/combineball/comball_strip.tga
		vertexColor
		scale	{1.0 / SLOTS:.6f}, 1
		translate	hl2_comball_frame[ time * {25.0 / n:.4f} ] * {1.0 / SLOTS:.6f}, 0
	}}
}}

hl2/combineball_flicker_p
{{
	noshadows
	translucent
	twoSided
	{{
		blend	add
		map		models/hl2/combineball/combinemuzzle1.tga
		vertexColor
	}}
}}

// grenade_frag.cpp: the trail is sprites/bluelaser1 tinted red; redglow1 gives the same soft red streak
hl2/fragtrail
{{
	noshadows
	translucent
	twoSided
	{{
		blend	add
		map		models/hl2/laserdot/redglow1.tga
		vertexColor
	}}
}}
''')



def phys_blast(work, mod, tmp):
    """m_hBlastSprite: sprites/orangecore2 at the muzzle (idWeapon::UpdateHL2Beam, the _SPRITE model)"""
    img = vtf_frames(work, 'sprites/orangecore2', tmp)[0]
    Image.fromarray(img).convert('RGB').save(os.path.join(mod, 'models', 'hl2', 'sprites', 'physblast.tga'))
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write('''
hl2/physblast
{
	noshadows
	translucent
	twoSided
	{
		blend	add
		map		models/hl2/sprites/physblast.tga
		clamp
		colored
	}
}
''')


def phys_beam(work, mod, tmp):
    """Gravity gun shot beam (weapon_physcannon.cpp DoEffectLaunch: a 0.1 s CBeam of sprites/orangelight1
    from the muzzle to the hit, white, additive). Doom's _BEAM model runs s along the beam and t across it,
    so the material samples the glow's middle column: a soft line, bright in the middle of its width."""
    sprite_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    # soft across the width, a white core in orange: the joints of the jagged beam (CBeam noise) don't show
    t = np.linspace(-1.0, 1.0, 64)
    glow = np.exp(-(t * 2.6) ** 2)
    core = np.exp(-(t * 7.0) ** 2)
    rgb = np.stack([glow * 255, glow * 150 + core * 105, glow * 50 + core * 205], axis=1)
    beam = np.repeat(np.clip(rgb, 0, 255).astype(np.uint8)[:, None, :], 8, axis=1)
    Image.fromarray(beam).save(os.path.join(sprite_dir, 'physbeam.tga'))
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write('''
// gravity gun beam (D3HL2 idWeapon::UpdateHL2Beam, the _BEAM model)
hl2/physbeam
{
	noshadows
	translucent
	twoSided
	{
		blend	add
		map		models/hl2/sprites/physbeam.tga
		clamp
		colored
	}
}
''')


def muzzle_flashes(work, mod, tmp):
    """First person muzzle flashes (client/c_te_legacytempents.cpp MuzzleFlash_*_Player): rows of sprites of
    effects/muzzleflash1..4_noz (combinemuzzle1..2_noz for the AR2), drawn by idWeapon::UpdateHL2Muzzle on the
    engine's _sprite model; the particle colour is the vertex colour, additive. The _noz variants are the same
    textures without the depth test; Doom keeps the test (the view model's depth hack keeps them off the walls)."""
    sprite_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    for k in (1, 2):
        Image.fromarray(vtf_frames(work, 'effects/combinemuzzle%d' % k, tmp)[0]).save(
            os.path.join(sprite_dir, 'combinemuzzle%d.tga' % k))
    mtr = '\n// first person muzzle flashes (D3HL2 build_sprites.py muzzle_flashes; idWeapon::UpdateHL2Muzzle)\n'
    for name in ['muzzleflash%d' % k for k in range(1, 5)] + ['combinemuzzle%d' % k for k in (1, 2)]:
        mtr += ('\nhl2/muzzle_%s\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\t{\n\t\tblend\tadd\n'
                '\t\tmap\t\tmodels/hl2/sprites/%s.tga\n\t\tzeroclamp\n\t\tvertexColor\n\t}\n}\n') % (name, name)
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(mtr)


def dissolve(work, mod, tmp):
    """The AR2 ball's dissolve (client/c_entitydissolve.cpp C_EntityDissolve): per hitbox and frame, white sparks of
    effects/spark rising, short blue glows of effects/combinemuzzle2 and now and then a tesla_glow flash. Doom: the
    particle hl2_dissolve (particles/hl2.prt) on each ragdoll body's joint, these three additive materials."""
    sprite_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    for tex in ('effects/spark', 'effects/tesla_glow'):
        Image.fromarray(vtf_frames(work, tex, tmp)[0]).save(os.path.join(sprite_dir, os.path.basename(tex) + '.tga'))
    mtr = '\n// AR2 dissolve particles (D3HL2 build_sprites.py dissolve; particles/hl2.prt hl2_dissolve)\n'
    for name, tga in (('spark', 'models/hl2/sprites/spark.tga'), ('tesla', 'models/hl2/sprites/tesla_glow.tga'),
                      ('glow', 'models/hl2/sprites/combinemuzzle2.tga')):
        mtr += ('\nhl2/dissolve_%s\n{\n\tnoshadows\n\ttranslucent\n\t{\n\t\tblend\tadd\n\t\tmap\t\t%s\n'
                '\t\tzeroclamp\n\t\tvertexColor\n\t}\n}\n') % (name, tga)
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(mtr)


def mega_physcannon(work, mod, tmp):
    """The supercharged gravity gun's look (weapon_physcannon.cpp MEGACANNON_*): glows sprites/blueflare1_noz and
    effects/fluttercore as the plain gun's camera-facing quads (models/hl2/sprites/<name>_<size>.ase, "colored"),
    the beam sprites/lgtning (hl2/megabeam, the _BEAM model), the blast effects/fluttercore (hl2/megablast)"""
    sprite_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    mtr = '\n// supercharged gravity gun (D3HL2 build_sprites.py mega_physcannon)\n'
    for tex in ('sprites/blueflare1', 'effects/fluttercore', 'sprites/lgtning'):
        img = vtf_frames(work, tex, tmp)[0]
        name = os.path.basename(tex)
        Image.fromarray(img).convert('RGB').save(os.path.join(sprite_dir, name + '.tga'))
        print('mega sprite %s: %dpx' % (name, img.shape[1]))
    for name in ('blueflare1', 'fluttercore'):
        mtr += ('\nhl2/%s\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\tdeform sprite\n\t{\n\t\tblend\tadd\n'
                '\t\tmap\t\tmodels/hl2/sprites/%s.tga\n\t\tcolored\n\t}\n}\n' % (name, name))
    for name, tga in (('megabeam', 'lgtning'), ('megablast', 'fluttercore')):
        mtr += ('\nhl2/%s\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\t{\n\t\tblend\tadd\n'
                '\t\tmap\t\tmodels/hl2/sprites/%s.tga\n\t\tclamp\n\t\tcolored\n\t}\n}\n' % (name, tga))
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(mtr)
    # quads by size (width), as the plain gun's glow04_16 / _32, orangecore1_13 / _26, orangeflare1_16
    for name, width in (('blueflare1', 9), ('blueflare1', 12), ('blueflare1', 16), ('blueflare1', 24), ('fluttercore', 13),
                        ('fluttercore', 21), ('fluttercore', 26)):
        with open(os.path.join(sprite_dir, '%s_%d.ase' % (name, width)), 'w', newline='\n') as f:
            f.write(quad_ase([('hl2/' + name, width / 2.0)]))


def crossbow_charger(work, mod, tmp):
    """The crossbow's charger (server/hl2/weapon_crossbow.cpp CreateChargerEffects / DoLoadEffect): an orange
    sprites/light_glow02_noz on the bolt tip and a white sprites/blueflare1 flash at the load; drawn by
    idWeapon::UpdateHL2Charger on the engine's _sprite model. _noz: ignoreDepth."""
    sprite_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    for tex in ('sprites/light_glow02', 'sprites/blueflare1'):
        Image.fromarray(vtf_frames(work, tex, tmp)[0]).save(os.path.join(sprite_dir, os.path.basename(tex) + '.tga'))
    mtr = ('\n// crossbow charger (D3HL2 build_sprites.py crossbow_charger; idWeapon::UpdateHL2Charger)\n'
           '\nhl2/xbow_charger\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\t{\n\t\tblend\tadd\n'
           '\t\tmap\t\tmodels/hl2/sprites/light_glow02.tga\n\t\tzeroclamp\n\t\tvertexColor\n\t\tignoreDepth\n\t}\n}\n'
           '\nhl2/xbow_blast\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\t{\n\t\tblend\tadd\n'
           '\t\tmap\t\tmodels/hl2/sprites/blueflare1.tga\n\t\tzeroclamp\n\t\tvertexColor\n\t}\n}\n')
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(mtr)


def rocket_flame(work, mod, tmp):
    """RPG motor flame (client/c_smoke_trail.cpp C_RocketTrail::Update): every frame 8 sprites of
    effects/muzzleflash1..4 (one picked at random each) behind the missile at i * 2 * m_flFlareScale (1.5,
    smoke_trail.cpp), half size rand(5, 6) * (12 - i) / 9 * flScale, flScale = rand(1, 2) per frame; white,
    additive, gone after a frame. Doom: a lit copy of the missile (models/hl2/missile/w_missile_lit.ase, the
    projectile's model_ignite) with 8 sprite quads at the largest size; each phase material redraws its
    texture and size from random tables 60 times a second (stage conditions, centerScale on zeroclamp).
    Also the trail's smoke textures (g_Mat_DustPuff: particle/particle_smokegrenade, particle_noisesphere)."""
    sprite_dir = os.path.join(mod, 'models', 'hl2', 'sprites')
    for k in range(1, 5):
        Image.fromarray(vtf_frames(work, 'effects/muzzleflash%d' % k, tmp)[0]).save(
            os.path.join(sprite_dir, 'muzzleflash%d.tga' % k))
    for tex in ('particle/particle_smokegrenade', 'particle/particle_noisesphere'):
        src = vtf_path(work, tex)
        out = os.path.join(sprite_dir, os.path.basename(tex) + '.tga')
        vtf.to_tga(src, out)

    rng = random.Random(1500)
    n = 64
    picks = [rng.randrange(4) for _ in range(n)]
    sizes = [2.0 / rng.uniform(1.0, 2.0) for _ in range(n)]      # texture scale: largest quad / flScale
    # a table's last value only closes the wrap (idDeclTable::TableLookup), so it repeats the first
    mtr = ('\n// RPG motor flame (D3HL2 build_sprites.py rocket_flame): random muzzleflash texture and size per 1/60 s\n'
           'table hl2_flame_pick { snap { %s } }\n'
           'table hl2_flame_size { snap { %s } }\n' % (', '.join(str(p) for p in picks + picks[:1]),
                                                      ', '.join('%.3f' % v for v in sizes + sizes[:1])))
    phases = 4
    for ph in range(phases):
        at = 'time * %.4f + %.3f' % (60.0 / n, ph * 0.29)
        mtr += '\nhl2/rocketflame%d\n{\n\tnoshadows\n\ttranslucent\n\ttwoSided\n\tdeform sprite\n' % ph
        for k in range(4):
            mtr += ('\t{\n\t\tif ( hl2_flame_pick[ %s ] == %d )\n\t\tblend\tadd\n'
                    '\t\tmap\t\tmodels/hl2/sprites/muzzleflash%d.tga\n\t\tzeroclamp\n'
                    '\t\tcenterScale\thl2_flame_size[ %s ], hl2_flame_size[ %s ]\n\t}\n') % (at, k, k + 1, at, at)
        mtr += '}\n'
    mtr += '''
// RPG smoke trail (C_RocketTrail, g_Mat_DustPuff): alpha blended puffs tinted by the particle colour
hl2/rocketsmoke1
{
	noshadows
	translucent
	twoSided
	{
		blend	blend
		map		models/hl2/sprites/particle_smokegrenade.tga
		vertexColor
	}
}

hl2/rocketsmoke2
{
	noshadows
	translucent
	twoSided
	{
		blend	blend
		map		models/hl2/sprites/particle_noisesphere.tga
		vertexColor
	}
}
'''
    with open(os.path.join(mod, 'materials', 'hl2_sprites.mtr'), 'a', newline='\n') as f:
        f.write(mtr)

    missile = os.path.join(mod, 'models', 'hl2', 'missile')
    ase = open(os.path.join(missile, 'w_missile.ase')).read()
    # the model points along +z (md5_to_ase.py --zforward): the flame trails along -z from the origin
    quads = [(i % phases, 5.5 * (12 - i) / 9 * 2.0, -i * 2 * 1.5) for i in range(1, 9)]
    with open(os.path.join(missile, 'w_missile_lit.ase'), 'w', newline='\n') as f:
        f.write(add_quads(ase, ['hl2/rocketflame%d' % ph for ph in range(phases)], quads))
    print('rocket flame: %d quads, half sizes %s' % (len(quads), [round(h, 1) for _, h, _ in quads]))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
