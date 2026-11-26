"""Port Half-Life 2 view models into the mod: extract from the VPKs, convert the model and its materials.

Usage: port_viewmodels.py <hl2 game dir> <mod dir> [weapon ...]
  e.g. port_viewmodels.py game/hl2 d3/d3hl2 pistol smg1

Per weapon (WEAPONS below) it extracts models/weapons/<mdl>.{mdl,vvd,dx90.vtx} and the VMTs/VTFs of skin 0
into work/hl2, then runs hl2_to_md5.py into <mod>/models/md5/weapons/hl2_<weapon>_view and hl2_materials.py
into <mod>/models/weapons/hl2/<weapon> + materials/hl2_<weapon>.mtr.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import hl2_materials  # noqa: E402
import hl2_mdl  # noqa: E402
import hl2_to_md5  # noqa: E402
import vpk_extract  # noqa: E402

WORK = os.environ.get('D3HL2_WORK') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'hl2')

# weapon -> view model (scripts/weapon_*.txt "viewmodel")
WEAPONS = {
    'crowbar': 'v_crowbar', 'physcannon': 'v_physcannon', 'pistol': 'v_pistol', '357': 'v_357',
    'smg1': 'v_smg1', 'ar2': 'v_irifle', 'shotgun': 'v_shotgun', 'crossbow': 'v_crossbow',
    'frag': 'v_grenade', 'rpg': 'v_rpg', 'hands': 'v_hands',
    'superphyscannon': 'v_superphyscannon',     # the gravity gun from hell1 on (idPlayer::hl2MegaPhysCannon)
}

# projectiles and props: name -> model path without .mdl; converted to models/md5/hl2/<name>/ with materials
# under models/hl2/<name>
PROPS = {
    'ar2_grenade': 'models/weapons/ar2_grenade', 'missile': 'models/weapons/w_missile',
    'crossbow_bolt': 'models/crossbow_bolt', 'w_grenade': 'models/weapons/w_grenade',
    'combineball': 'models/effects/combineball',
    'gman': 'models/gman_high',      # the intro (docs/INTRO.md)
    # the world models in Gordon's hand in the cutscenes (build_freeman_body.py)
    'w_pistol': 'models/weapons/w_pistol', 'w_shotgun': 'models/weapons/w_shotgun', 'w_smg1': 'models/weapons/w_smg1',
    # and in his hand in mirrors (the player's world weapons, build_freeman_body.py world_models)
    'w_crowbar': 'models/weapons/w_crowbar', 'w_357': 'models/weapons/w_357', 'w_irifle': 'models/weapons/w_irifle',
    'w_crossbow': 'models/weapons/w_crossbow', 'w_rocket_launcher': 'models/weapons/w_rocket_launcher',
    'w_physics': 'models/weapons/w_physics',
}


class Vpks:
    def __init__(self, game_dir):
        self.where = {}
        for name in sorted(os.listdir(game_dir)):
            if name.endswith('_dir.vpk'):
                path = os.path.join(game_dir, name)
                entries, _ = vpk_extract.index(path)
                for k in entries:
                    self.where.setdefault(k, path)

    def get(self, rel):
        """Extract rel into WORK unless it is there already; return the local path or None."""
        rel = rel.replace('\\', '/').lower()
        out = os.path.join(WORK, rel)
        if not os.path.exists(out):
            if rel not in self.where:
                return None
            vpk_extract.extract(self.where[rel], WORK, [rel])
        return out


def vmt_textures(path):
    text = re.sub(r'//[^\n]*', '', open(path, encoding='latin1').read())
    return {k.lower(): v for k, v in re.findall(r'"?(\$\w+)"?\s+"?([^"\n]*?)"?\s*\n', text)}


def port(vpks, mod, weapon, namespace='hl2'):
    if weapon in PROPS:
        rel = PROPS[weapon]
        out_dir = os.path.join(mod, 'models', 'md5', namespace, weapon)
        prefix = 'models/' + namespace + '/' + weapon
    else:
        rel = 'models/weapons/' + WEAPONS[weapon]
        out_dir = os.path.join(mod, 'models', 'md5', 'weapons', 'hl2_%s_view' % weapon)
        prefix = 'models/weapons/hl2/' + weapon
    for ext in ('.mdl', '.vvd', '.dx90.vtx'):
        assert vpks.get(rel + ext), rel + ext
    mdl_path = os.path.join(WORK, rel + '.mdl')
    m = hl2_mdl.Model(mdl_path)

    vmts = []
    for ti in sorted(set(m.skins[0])):
        tex = m.textures[ti]
        for cd in m.cdtextures:
            rel = re.sub(r'/+', '/', 'materials/%s/%s.vmt' % (cd.replace('\\', '/'), tex))
            if vpks.get(rel):
                keys = vmt_textures(os.path.join(WORK, rel))
                for k in ('$basetexture', '$bumpmap'):
                    if k in keys:
                        assert vpks.get('materials/%s.vtf' % keys[k]), (rel, keys[k])
                vmts.append(rel.lower())
                break
        else:
            print('  no vmt for texture', tex, m.cdtextures)

    hl2_to_md5.main(mdl_path, out_dir, prefix)
    hl2_materials.main(WORK, mod, prefix, namespace + '_' + weapon, *vmts)


def main(game_dir, mod, *weapons):
    vpks = Vpks(game_dir)
    for w in weapons or list(WEAPONS) + list(PROPS):
        print('==', w)
        port(vpks, mod, w)


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
