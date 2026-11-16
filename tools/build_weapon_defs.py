"""Build d3hl2/def/weapon_<doom>.def for the HL2 weapons that replace Doom 3's, plus ammo.def and doom_main.script.

Usage: build_weapon_defs.py <doom3 base dir> <mod dir>

Every Doom weapon keeps its def name, pickups, world model and moveable item, so maps, monster drops and
"give" still work; only the weapon's keys change (HL2 view model, script, ammo, clip, projectile, slot in
HL2's selection, numbers). The table WEAPONS below is the conversion (docs/ROADMAP.md "Doom pickups -> HL2").
View model anims come from models/md5/weapons/hl2_<weapon>_view/sequences.txt (tools/port_viewmodels.py);
sound events of a sequence (HL2 "Weapon_X.Y" names) become frame commands. Fire / empty / reload sounds are
played by the scripts from the snd_fire / snd_empty / snd_reload keys, as HL2 plays them from code.
Numbers: HL2 skill.cfg (sk_plr_dmg_*, sk_max_*), the weapon scripts (clip_size, default_clip, bucket) and
the weapon code (fire rates, cones); see the comments per weapon.
"""
import glob
import os
import re
import sys
import zipfile

# HL2's damage is made for Combine soldiers of 50 health; Doom's monsters have 100 (zombie) to 1000 or more. Testers
# needed 25 pistol shots for an imp, so the player's weapons hit DOOM_SCALE times harder, blasts BLAST_SCALE times
# (scale_damage, on every damage_hl2_ def in the weapon defs; the combine ball dissolves whatever it hits anyway)
DOOM_SCALE = 2.5
BLAST_SCALE = 1.5

# shared bullet projectile, as projectile_hl2_buckshot in weapon_shotgun.def
BULLET = '''
entityDef damage_hl2_{name} {{
	"damage"			"{damage}"			// {why}
	"kickDir"			"1 0 0"
	"knockback"			"{knockback}"
	"gib"				"1"
	"smoke_wound_flesh"	"bloodwound.smoke"
	"mtr_wound_flesh"	"textures/decals/hurt02"
	"mtr_wound_metal"	"textures/decals/hurtmetal"
	"mtr_splat_flesh"	"textures/decals/dsplat2"
	"mtr_splat_flesh2"	"textures/decals/dsplat5"
	"mtr_splat_flesh3"	"textures/decals/dsplat7"
	"mtr_splat_flesh4"	"textures/decals/dsplat11"
	"kick_time"			"400"
	"kick_amplitude"	"1"
}}

entityDef projectile_hl2_{name} {{
	"spawnclass"				"idProjectile"
	"mins"						"-1 -1 -1"
	"maxs"						"1 1 1"
	"cone"						"3"
	"scale"						"0.1"
	"noshadows"					"1"
	"snd_flesh"					"bullet_impact_flesh"
	"snd_metal"					"bullet_impact_metal"
	"snd_stone"					"bullet_impact_stone"
	"snd_wood"					"bullet_impact_wood"
	"snd_cardboard"				"bullet_impact_cardboard"
	"snd_glass"					"bullet_impact_glass"
	"snd_liquid"				"bullet_impact_liquid"
	"snd_ricochet"				"bullet_ricochet"
	"snd_plastic"				"small_plastic"
	"def_damage"				"damage_hl2_{name}"
	"launchFromBarrel"			"0"
	"health"					"0"
	"tracers"					"1"			// FireBulletsInfo_t.m_iTracerFreq 2: every other shot on average
	"model_tracer"				"models/particles/tracer/tracer.lwo"
	"velocity"					"7200 0 0"
	"angular_velocity"			"0 0 0"
	"thrust"					"0"
	"linear_friction"			"0"
	"angular_friction"			"0"
	"contact_friction"			"0"
	"bounce"					"0.6"
	"mass"						"1.0"
	"gravity"					"0"
	"fuse"						"4"
	"detonate_on_fuse"			"0"
	"detonate_on_death"			"0"
	"detonate_on_world"			"1"
	"detonate_on_actor"			"1"
	"impact_damage_effect"		"1"
	"impact_gib"				"1"
	"mtr_detonate"				"textures/decals/bulleth02"
	"mtr_detonate_glass"		"textures/decals/testbulletglass1"
	"decal_size"				"6"
	"model_smokespark"			"sgsmokeandspark.prt"
	"model_ricochet"			"bulletricochet.prt"
	"smoke_fly"					""
	"smoke_detonate"			"smokeandspark.smoke"
	"smoke_bounce"				"sparkdebris.smoke"
	"smoke_fuse"				""
	"mtr_light_shader"			""
	"light_color"				"0 0 0"
	"light_radius"				"0"
	"mtr_explode_light_shader"	""
	"explode_light_color"		"0 0 0"
	"explode_light_radius"		"0"
	"explode_light_fadetime"	"0"
}}
'''

CROWBAR_DAMAGE = '''
entityDef damage_hl2_crowbar {
	"damage"			"10"			// sk_plr_dmg_crowbar
	"kickDir"			"1 0 0"
	"knockback"			"5"
	"mtr_wound_flesh"	"textures/decals/hurt02"
	"mtr_splat_flesh"	"textures/decals/dsplat2"
	"smoke_wound_flesh"	"bloodwound.smoke"
	"kick_time"			"400"
	"kick_amplitude"	"1"
	"push"				"20000"		// as Doom's fists: testers missed objects flying from the hit (HL2's ImpactTrace force)
	// the player's crowbar sounds like what it hits: HL2 surfaceproperties "impacthard" through UTIL_ImpactTrace
	// (Weapon_Crowbar.Melee_Hit / HitWorld are the NPC sounds). Doom surface type -> HL2 surfaceprop.
	"snd_hit"			"hl2_flesh_impacthard"
	"snd_flesh"			"hl2_flesh_impacthard"
	"snd_metal"			"hl2_solidmetal_impacthard"
	"snd_ricochet"		"hl2_solidmetal_impacthard"
	"snd_stone"			"hl2_concrete_impacthard"
	"snd_wood"			"hl2_wood_impacthard"
	"snd_cardboard"		"hl2_cardboard_impacthard"
	"snd_glass"			"hl2_glass_impacthard"
	"snd_plastic"		"hl2_plastic_box_impacthard"
	"snd_liquid"		"hl2_water_bulletimpact"
	"snd_miss"			""
}
'''

SMG1_GRENADE = """
// SMG1 secondary: grenade_ar2.cpp. Thrown along the view at 1000, gravity 400 ("easier to see"), explodes on
// touch: sk_plr_dmg_smg1_grenade 100, sk_smg1_grenade_radius 250. Own blasts hurt the player fully, as in HL2.
entityDef projectile_hl2_smg1_grenade {
	"spawnclass"				"idProjectile"
	"mins"						"-3 -3 -3"
	"maxs"						"3 3 3"
	"model"						"models/hl2/ar2_grenade/ar2_grenade.ase"
	"def_damage"				"damage_hl2_smg1_grenade_direct"
	"def_splash_damage"			"damage_hl2_smg1_grenade"
	"launchFromBarrel"			"0"
	"health"					"0"
	"velocity"					"1000 0 0"
	"angular_velocity"			"0 0 0"
	"thrust"					"0"
	"linear_friction"			"0"
	"angular_friction"			"0"
	"contact_friction"			"0"
	"bounce"					"0"
	"mass"						"5"
	"gravity"					"400"
	"fuse"						"10"
	"detonate_on_fuse"			"1"
	"detonate_on_death"			"1"
	"detonate_on_world"			"1"
	"detonate_on_actor"			"1"
	"impact_damage_effect"		"1"
	"impact_gib"				"1"
	"mtr_detonate"				"textures/decals/ballburn01"
	"decal_size"				"150"
	"smoke_fly"					"rockettrail.prt"
	"model_detonate"			"rocketExplosion.prt"
	"debris_count"				"3"
	"def_debris"				"debris_largeshrapnel"
	"def_shrapnel"				"debris_shrapnel"
	"mtr_explode_light_shader"	"muzzleflash"
	"explode_light_color"		"2 1.6 0.8"
	"explode_light_radius"		"300"
	"explode_light_fadetime"	"0.5"
	"snd_explode"				"hl2_baseexplosioneffect_sound"
	// ViewPunch is not set for it in HL2; the launch thump comes from the anim
}

entityDef damage_hl2_smg1_grenade_direct {
	"damage"					"100"
	"push"						"1000"
	"gib"						"1"
	"smoke_wound_flesh"			"bloodwound.prt"
}

entityDef damage_hl2_smg1_grenade {
	"damage"					"100"		// sk_plr_dmg_smg1_grenade
	"radius"					"250"		// sk_smg1_grenade_radius
	"knockback"					"60"
	"push"						"8000"
	"attackerDamageScale"		"1"
	"attackerPushScale"			"0.5"
	"gib"						"1"
}
"""

AR2_BALL = """
// AR2 secondary: prop_combine_ball.cpp via CWeaponAR2::DelayedAttack. Speed 1000, radius 10, lives
// sk_weapon_ar2_alt_fire_duration 2 s, bounces off the world without slowing and goes through what it kills
// (DMG_DISSOLVE: player balls kill NPCs outright), then explodes. The launch flashes the screen white (64/255,
// 0.1 s) and kicks the view ViewPunch( -8..-12, 1..2 ). modsrc D3HL2_CombineBall.cpp idHL2CombineBall: the
// dissolve (the monster's own burn-away, a floating body), bosses detonate it, bounces steer it at enemies.
// The look is the client's halos (tools/build_sprites.py): flicker, animated body, 8 motion blur halos.
entityDef projectile_hl2_combineball {
	"spawnclass"				"idHL2CombineBall"
	"mins"						"-10 -10 -10"
	"maxs"						"10 10 10"
	"model"						"models/hl2/combineball/combineball_sprite.ase"
	"def_damage"				"damage_hl2_combineball"
	"def_splash_damage"			"damage_hl2_combineball_explode"
	"launchFromBarrel"			"0"
	"health"					"0"
	"velocity"					"1000 0 0"
	"angular_velocity"			"0 0 0"
	"thrust"					"0"
	"linear_friction"			"0"
	"angular_friction"			"0"
	"contact_friction"			"0"
	"bounce"					"1"
	"mass"						"150"
	"gravity"					"0"
	"fuse"						"2"
	"detonate_on_fuse"			"1"
	"detonate_on_death"			"0"
	"detonate_on_world"			"0"
	"detonate_on_actor"			"0"
	"impact_damage_effect"		"1"
	"impact_gib"				"1"
	"mtr_light_shader"			"lights/defaultPointLight"
	"light_color"				"0.6 0.8 1"
	"light_radius"				"120"
	"light_offset"				"0 0 0"
	"mtr_explode_light_shader"	"muzzleflash"
	"explode_light_color"		"0.8 0.9 1"
	"explode_light_radius"		"300"
	"explode_light_fadetime"	"0.5"
	"model_detonate"			"hl2_combineball_explode.prt"
	"snd_fly"					"hl2_npc_combineball_launch"
	"snd_bounce"				"hl2_npc_combineball_impact"
	"snd_kill"					"hl2_npc_combineball_killimpact"
	"dissolve_gravity"			"0.1"
	"snd_explode"				"hl2_npc_combineball_explosion"
	"launch_flash"				"1 1 1 0.25"
	"launch_flash_time"			"100"
	"recoilTime"				"200"
	"recoilAngles"				"-2.5 0.4 0"
}

entityDef damage_hl2_combineball {
	"damage"					"1000"		// dissolves what it touches (idHL2CombineBall scales it to kill)
	"push"						"600"
	"gib"						"0"			// dissolved, not torn apart
}

entityDef damage_hl2_combineball_explode {
	"damage"					"15"		// sk_npc_dmg_combineball, the burst at the end
	"radius"					"100"
	"knockback"					"40"
	"push"						"5000"
	"attackerDamageScale"		"0"
}
"""


FRAG_TEMPLATE = """
entityDef projectile_hl2_frag{suffix} {{
	"spawnclass"				"idProjectile"
	"mins"						"-4 -4 -4"			// GRENADE_RADIUS 4
	"maxs"						"4 4 4"
	"model"						"models/hl2/w_grenade/w_grenade.ase"
	"def_damage"				""
	"def_splash_damage"			"damage_hl2_frag"
	"launchFromBarrel"			"0"
	"health"					"0"
	"velocity"					"{velocity}"
	"angular_velocity"			"{spin}"
	"thrust"					"0"
	"linear_friction"			"0.2"
	"angular_friction"			"0.4"
	"contact_friction"			"{friction}"
	"bounce"					"0.4"
	"mass"						"10"
	"gravity"					"600"				// sv_gravity
	"fuse"						"3"					// GRENADE_TIMER
	"detonate_on_fuse"			"1"
	"detonate_on_death"			"0"
	"detonate_on_world"			"0"
	"detonate_on_actor"			"0"
	"impact_damage_effect"		"0"
	"impact_gib"				"1"
	"mtr_detonate"				"textures/decals/ballburn01"
	"decal_size"				"200"
	"model_detonate"			"grenadeExplosion.prt"
	"smoke_fly"					"hl2_fragtrail.prt"			// the red sprite trail of npc_grenade_frag
	"debris_count"				"4"
	"def_debris"				"debris_largeshrapnel"
	"def_shrapnel"				"debris_shrapnel"
	// the blinking red glow of npc_grenade_frag
	"mtr_light_shader"			"lights/defaultPointLight"
	"light_color"				"0.6 0 0"
	"light_radius"				"24"
	"light_offset"				"0 0 0"
	"mtr_explode_light_shader"	"muzzleflash"
	"explode_light_color"		"1 0.8 0.4"
	"explode_light_radius"		"300"
	"explode_light_fadetime"	"0.4"
	"detonation_axis"			"0 0 1"
	"snd_fly"					"hl2_grenade_blips_fuse3"
	"snd_bounce"				"hl2_weaponfrag_roll"
	"snd_explode"				"hl2_baseexplosioneffect_sound"{extra}
}}
"""

FRAG_DEFS = (
    '\n// HL2 frag: grenade_frag.cpp / weapon_frag.cpp. ThrowGrenade forward * 1200, LobGrenade forward * 350 +\n'
    '// up 50, RollGrenade 700 level; fuse GRENADE_TIMER 3 s; sk_plr_dmg_fraggrenade 125, sk_fraggrenade_radius 250\n'
    + FRAG_TEMPLATE.format(suffix='', velocity='1200 0 0', spin='600 0 0', friction='0.3', extra='')
    + FRAG_TEMPLATE.format(suffix='_lob', velocity='350 0 50', spin='200 0 0', friction='0.3', extra='')
    + FRAG_TEMPLATE.format(suffix='_roll', velocity='700 0 0', spin='0 0 720', friction='0.1',
                           extra='\n\t"launch_level"\t\t\t\t"1"')
    + """
entityDef damage_hl2_frag {
	"damage"					"125"		// sk_plr_dmg_fraggrenade
	"radius"					"250"		// sk_fraggrenade_radius
	"knockback"					"80"
	"push"						"10000"
	"attackerDamageScale"		"1"
	"attackerPushScale"			"0.5"
	"gib"						"1"
}
""")


CROSSBOW_BOLT = """
// HL2 crossbow bolt: weapon_crossbow.cpp CCrossbowBolt. BOLT_AIR_VELOCITY 2500, SetGravity( 0.05 ) of 600,
// sk_plr_dmg_crossbow 100, DMG_NEVERGIB. In flight the bolt glows (m_nSkin = BOLT_SKIN_GLOW until it hits); in a wall
// it stays, cold, for the level (BoltImpact's temp model, FTENT_NEVERDIE in single player).
entityDef projectile_hl2_crossbow_bolt {
	"spawnclass"				"idHL2CrossbowBolt"
	"mins"						"-1 -1 -1"
	"maxs"						"1 1 1"
	"model"						"models/hl2/crossbow_bolt/crossbow_bolt.ase"
	"skin"						"skins/hl2/crossbow_bolt_flight"
	"def_damage"				"damage_hl2_crossbow_bolt"
	"launchFromBarrel"			"0"
	"health"					"0"
	"velocity"					"2500 0 0"
	"angular_velocity"			"0 0 0"
	"thrust"					"0"
	"linear_friction"			"0"
	"angular_friction"			"0"
	"contact_friction"			"0"
	"bounce"					"0"
	"mass"						"1"
	"gravity"					"30"
	"fuse"						"10"
	"detonate_on_fuse"			"0"
	"detonate_on_death"			"0"
	"detonate_on_world"			"1"
	"detonate_on_actor"			"1"
	"impact_damage_effect"		"1"
	"impact_gib"				"0"
	"mtr_detonate"				"textures/decals/bulleth02"
	"decal_size"				"8"
	"model_smokespark"			"sgsmokeandspark.prt"
	"smoke_detonate"			"smokeandspark.smoke"
	// the bolt is red hot (rebar_glow)
	"mtr_light_shader"			"lights/defaultPointLight"
	"light_color"				"0.5 0.25 0.05"
	"light_radius"				"30"
	"light_offset"				"0 0 0"
	"snd_metal"					"hl2_weapon_crossbow_bolthitworld"
	"snd_stone"					"hl2_weapon_crossbow_bolthitworld"
	"snd_wood"					"hl2_weapon_crossbow_bolthitworld"
	"snd_cardboard"				"hl2_weapon_crossbow_bolthitworld"
	"snd_glass"					"hl2_weapon_crossbow_bolthitworld"
	"snd_plastic"				"hl2_weapon_crossbow_bolthitworld"
	"snd_ricochet"				"hl2_weapon_crossbow_bolthitworld"
	"snd_flesh"					"hl2_weapon_crossbow_bolthitbody"
	"snd_impact"				"hl2_weapon_crossbow_bolthitworld"
}

entityDef damage_hl2_crossbow_bolt {
	"damage"					"100"		// sk_plr_dmg_crossbow
	"kickDir"					"1 0 0"
	"knockback"					"20"
	"push"						"3000"
	"gib"						"0"
	"smoke_wound_flesh"			"bloodwound.smoke"
	"mtr_wound_flesh"			"textures/decals/hurt02"
	"mtr_splat_flesh"			"textures/decals/dsplat2"
}
"""


RPG_MISSILE = """
// HL2 RPG missile: weapon_rpg.cpp CMissile (modsrc D3HL2_Missile.cpp idHL2Missile). Create: forward * 300 +
// up 128; IgniteThink after 0.3 s: RPG_SPEED 1500 along the launch direction, Missile.Ignite (the flight loop);
// SeekThink: RPG_HOMING_SPEED 0.125 toward the laser dot. Until ignition it falls (MOVETYPE_FLYGRAVITY,
// sv_gravity 600) silent, dark and unlit (w_missile_launch); then w_missile with the motor flame, the
// Missile.Ignite loop, the smoke trail and a faint UTIL_ScreenFade 255 225 205 64 for 0.1 s on the shooter. Explode: damage 200 (CMissile::Spawn SetDamage),
// EXPLOSION_RADIUS 200, BaseExplosionEffect.Sound.
entityDef projectile_hl2_rpg_missile {
	"spawnclass"				"idHL2Missile"
	"mins"						"-3 -3 -3"
	"maxs"						"3 3 3"
	"model"						"models/hl2/missile/w_missile.ase"
	"model_ignite"				"models/hl2/missile/w_missile_lit.ase"
	"def_damage"				"damage_hl2_rpg_direct"
	"def_splash_damage"			"damage_hl2_rpg"
	"launchFromBarrel"			"0"
	"health"					"30"		// CMissile: 100, and it falls apart at 30 lost
	"velocity"					"300 0 128"
	"launch_speed"				"300"
	"launch_up"					"128"
	"ignite_time"				"0.3"
	"launch_gravity"			"600"
	"ignite_flash"				"1 0.88 0.8 0.25"
	"ignite_flash_time"			"100"
	"speed"						"1500"
	"homing"					"0.125"
	"angular_velocity"			"0 0 0"
	"thrust"					"0"
	"linear_friction"			"0"
	"angular_friction"			"0"
	"contact_friction"			"0"
	"bounce"					"0"
	"mass"						"20"
	"gravity"					"0"
	"fuse"						"20"
	"detonate_on_fuse"			"1"
	"detonate_on_death"			"1"
	"detonate_on_world"			"1"
	"detonate_on_actor"			"1"
	"impact_damage_effect"		"1"
	"impact_gib"				"1"
	"mtr_detonate"				"textures/decals/ballburn01"
	"decal_size"				"300"
	"smoke_fly"					""
	"smoke_ignite"				"hl2_rockettrail.prt"
	"model_detonate"			"rocketExplosion.prt"
	"debris_count"				"6"
	"def_debris"				"debris_largeshrapnel"
	"def_shrapnel"				"debris_shrapnel"
	"mtr_light_shader"			"lights/defaultPointLight"
	"light_color"				"1 0.6 0.3"
	"light_radius"				"120"
	"light_offset"				"0 0 -12"				// model axes: the model points along z
	"mtr_explode_light_shader"	"muzzleflash"
	"explode_light_color"		"2 1.6 0.8"
	"explode_light_radius"		"320"
	"explode_light_fadetime"	"0.5"
	"snd_fly"					""
	"snd_ignite"				"hl2_missile_flight"
	"snd_explode"				"hl2_baseexplosioneffect_sound"
}

entityDef damage_hl2_rpg_direct {
	"damage"					"200"
	"push"						"1000"
	"gib"						"1"
	"smoke_wound_flesh"			"bloodwound.prt"
}

entityDef damage_hl2_rpg {
	"damage"					"200"
	"radius"					"200"
	"knockback"					"80"
	"push"						"10000"
	"attackerDamageScale"		"1"
	"attackerPushScale"			"0.5"
	"gib"						"1"
}
"""

# Doom keys every converted weapon clears or resets: muzzle smoke, idle hums, view model GUIs and their
# lights, the plasma gun's nozzle glow, chaingun spin sounds, chainsaw strike effects, BFG overcharge; the
# muzzle flash light is Doom's plain one unless the weapon sets its own
DOOM_EFFECTS_OFF = {
    'smoke_muzzle': '', 'snd_hum': '', 'gui': '', 'mtr_guiLightShader': '', 'nozzleFx': '0',
    'snd_spin': '', 'snd_windup': '', 'snd_winddown': '', 'snd_lowammo': '', 'smoke_strike': '', 'mtr_strike': '',
    'def_overcharge': '', 'def_overcharge_damage': '', 'snd_explode': '',
    'mtr_flashShader': 'muzzleflash', 'flashColor': '1 0.8 0.4', 'flashRadius': '120',
    'snd_acquire': 'hl2_hl2player_pickupweapon',        # HL2Player.PickupWeapon (Doom's raise / acquire sounds)
}

# Doom def name -> HL2 weapon. Recoil: Doom's kick peaks at recoilAngles * (recoilTime ms)^2 * g_kickAmplitude
# (1e-4), so with recoilTime 200 the angles below are HL2's mean ViewPunch / 4.
WEAPONS = [
    dict(doom='fists', hl2='crowbar', mesh='v_crowbar', script='weapon_hl2_crowbar', bucket=0, pos=0,
         name='CROWBAR',
         keys={'def_melee': 'damage_hl2_crowbar', 'melee_distance': '75',          # CROWBAR_RANGE
               'fire_rate': '0.4',                                                  # CROWBAR_REFIRE
               'flashRadius': '0', 'smoke_strike': 'bulletsmokeandspark.prt',       # the impact effect
               'mtr_strike': 'textures/decals/bulleth02',
               'snd_swing': 'hl2_weapon_crowbar_single', 'ammoType': '', 'ammoRequired': '0', 'clipSize': '0',
               'recoilTime': '200', 'recoilAngles': '0.375 -0.375 0'},             # ViewPunch( 1..2, -2..-1 ) / 4
         anims=[('raise', 'draw'), ('idle', 'idle01'), ('hit1', 'hitcenter1'), ('hit2', 'hitcenter2'),
                ('hit3', 'hitcenter3'), ('miss1', 'misscenter1'), ('miss2', 'misscenter2'), ('putaway', 'holster')],
         extra=CROWBAR_DAMAGE),
    dict(doom='pistol', hl2='pistol', mesh='v_pistol', script='weapon_hl2_gun', bucket=1, pos=0, name='9MM PISTOL',
         ammo='ammo_bullets', clip=18, give=18,
         keys={'fire_rate': '0.5', 'fire_rate_click': '0.1',              # GetFireRate, PISTOL_FASTEST_REFIRE_TIME
               'spread': '0.5', 'spread_max': '3',                        # VECTOR_CONE_1DEGREES .. 6DEGREES
               'spread_penalty': '0.2', 'spread_penalty_max': '1.5',      # PISTOL_ACCURACY_*
               'shots_reset_time': '0.5', 'dryfire_delay': '0.2',         # PISTOL_FASTEST_DRY_REFIRE_TIME
               'snd_fire': 'hl2_weapon_pistol_single', 'snd_empty': 'hl2_weapon_pistol_empty',
               'snd_reload': 'hl2_weapon_pistol_reload',
               'recoilTime': '200', 'recoilAngles': '0.094 0 0'},         # ViewPunch( 0.25..0.5, -0.6..0.6 )
         anims=[('raise', 'draw'), ('idle', 'idle01'), ('fire', 'fire'), ('fire1', 'fire1'), ('fire2', 'fire2'),
                ('fire3', 'fire3'), ('noammo', 'fireempty'), ('reload', 'reload'), ('putaway', 'holster')],
         bullet=('pistol', 5, 'sk_plr_dmg_pistol', 2)),
    dict(doom='bfg', hl2='357', mesh='v_357', script='weapon_hl2_gun', bucket=1, pos=1, name='.357 MAGNUM',
         ammo='ammo_bfg', clip=6, give=6,
         keys={'fire_rate': '0.75', 'fire_rate_exact': '0', 'spread': '0', 'dryfire_delay': '0.15',
               'snd_fire': 'hl2_weapon_357_single', 'snd_empty': 'hl2_weapon_pistol_empty',
               'def_ejectBrass': '', 'powerAmmo': '0',          # Doom's BFG spent ammo by charge
               'recoilTime': '200', 'recoilAngles': '-2 0 0',    # ViewPunch( -8, -2..2 ): Doom kicks 4 x
               'hl2_disorient': '1'},                              # SnapEyeAngles +-1
         anims=[('raise', 'draw'), ('idle', 'idle01'), ('fire', 'fire'), ('fire1', 'fire'), ('fire2', 'fire'),
                ('fire3', 'fire'), ('noammo', 'idle01'), ('reload', 'reload'), ('putaway', 'holster')],
         bullet=('357', 40, 'sk_plr_dmg_357', 20)),
    dict(doom='machinegun', hl2='smg1', mesh='v_smg1', script='weapon_hl2_smg1', bucket=2, pos=0,
         name='SMG\\n(SUBMACHINE GUN)', ammo='ammo_clip', clip=45, give=45,
         keys={'fire_rate': '0.075', 'spread': '2.5',                     # 13.3 Hz, VECTOR_CONE_5DEGREES
               'def_projectile_alt': 'projectile_hl2_smg1_grenade', 'ammoType_alt': 'ammo_smg1_grenade',
               'alt_rate': '1.0', 'alt_primary_delay': '0.5', 'alt_empty_delay': '0.5',
               'snd_altfire': 'hl2_weapon_smg1_double',
               'snd_fire': 'hl2_weapon_smg1_single', 'snd_empty': 'hl2_weapon_smg1_empty',
               'snd_reload': 'hl2_weapon_smg1_reload',
               'recoilTime': '200', 'recoilAngles': '-0.15 0 0'},         # DoMachineGunKick, max 1 degree
         anims=[('raise', 'draw'), ('idle', 'idle01'), ('fire', 'fire01'), ('fire1', 'fire02'), ('fire2', 'fire03'),
                ('fire3', 'fire04'), ('altfire', 'altfire'), ('noammo', 'dryfire'), ('reload', 'reload'),
                ('putaway', 'idletolow')],
         bullet=('smg1', 4, 'sk_plr_dmg_smg1', 2), extra=SMG1_GRENADE),
    dict(doom='chaingun', hl2='ar2', mesh='v_irifle', script='weapon_hl2_ar2', bucket=2, pos=1,
         name='OVERWATCH STANDARD ISSUE\\n(PULSE-RIFLE)', ammo='ammo_belt', clip=30, give=30,
         keys={'fire_rate': '0.1', 'spread': '1.5', 'dryfire_delay': '0.5',   # VECTOR_CONE_3DEGREES
               'def_projectile_alt': 'projectile_hl2_combineball', 'ammoType_alt': 'ammo_ar2_altfire',
               'alt_rate': '1.0', 'alt_primary_delay': '0.5', 'alt_empty_delay': '0.5', 'alt_charge': '0.5',
               'snd_altcharge': 'hl2_weapon_combineguard_special1', 'snd_altfire': 'hl2_weapon_irifle_single',
               'snd_fire': 'hl2_weapon_ar2_single', 'snd_empty': 'hl2_weapon_irifle_empty',
               'snd_reload': 'hl2_weapon_ar2_reload', 'def_ejectBrass': '', 'flashColor': '0.6 0.8 1',
               'recoilTime': '200', 'recoilAngles': '-0.25 0 0'},         # DoMachineGunKick, max 8 degrees
         anims=[('raise', 'IR_draw'), ('idle', 'IR_idle'), ('fire', 'IR_fire'), ('fire1', 'fire2'), ('fire2', 'fire3'),
                ('fire3', 'fire4'), ('altcharge', 'shake'), ('altfire', 'IR_fire2'), ('noammo', 'IR_idle'),
                ('reload', 'IR_reload'),
                ('putaway', 'IR_holster')],
         bullet=('ar2', 8, 'sk_plr_dmg_ar2', 4), extra=AR2_BALL),
    # not ported yet: Doom's weapon in HL2's slot until its HL2 version is done
    dict(doom='handgrenade', hl2='frag', mesh='v_grenade', script='weapon_hl2_frag', bucket=4, pos=0, name='GRENADE',
         ammo='ammo_grenades', clip=0, give=1,
         keys={'def_projectile': 'projectile_hl2_frag', 'def_projectile_lob': 'projectile_hl2_frag_lob',
               'def_projectile_roll': 'projectile_hl2_frag_roll', 'snd_throw': 'hl2_weaponfrag_throw',
               'throw_delay': '0.05', 'roll_delay': '0.1',   # EVENT_WEAPON_THROW at 0.091 of 12 frames / 20 fps, THROW2/3 at 0.143 of 15
               'lowAmmo': '1', 'flashRadius': '0'},
         anims=[('raise', 'draw'), ('idle', 'idle01'), ('pullhigh', 'drawbackhigh'), ('pulllow', 'drawbacklow'),
                ('throw', 'throw'), ('lob', 'lob'), ('roll', 'roll'), ('putaway', 'draw')],
         extra=FRAG_DEFS),
    dict(doom='plasmagun', hl2='crossbow', mesh='v_crossbow', script='weapon_hl2_crossbow', bucket=3, pos=1,
         name='CROSSBOW', ammo='ammo_cells', clip=1, give=5,                    # default_clip 5
         keys={'fire_rate': '0.75', 'spread': '0', 'def_projectile': 'projectile_hl2_crossbow_bolt',
               'snd_fire': 'hl2_weapon_crossbow_single', 'snd_empty': 'hl2_weapon_pistol_empty',
               'snd_reload': 'hl2_weapon_crossbow_reload', 'def_ejectBrass': '', 'flashRadius': '0',
               'recoilTime': '200', 'recoilAngles': '-0.5 0 0'},          # ViewPunch( -2, 0, 0 )
         anims=[('raise', 'draw'), ('idle', 'idle'), ('fire', 'fire'), ('fire1', 'fire'), ('fire2', 'fire'),
                ('fire3', 'fire'), ('noammo', 'idle_empty'), ('reload', 'reload'), ('putaway', 'holster')],
         # WeaponSound( SPECIAL2 ) with the shot; DoLoadEffect at the reload's EVENT_WEAPON_RELOAD_FILL_CLIP
         sounds={'fire': [(1, 'hl2_weapon_crossbow_boltfly')], 'reload': [(29, 'hl2_weapon_crossbow_boltelectrify')]},
         # the loaded bolt glows (BOLT_SKIN_GLOW): on at the reload's EVENT_WEAPON_THROW (DoLoadEffect), off with
         # the shot (CHARGER_STATE_DISCHARGE); weapon_hl2_crossbow.script BoltGlow / BoltDischarge
         # the charger sprite (SetChargerState) at the reload's and the draw's events: 3005 load (29), 3013 charge
         # (reload 36, draw 15), 3016 ready (reload 55: the script ends the anim before its last frame, draw 29); off with the shot and when put away
         # (the script plays fire1..3 as well: each needs the discharge)
         frame_cmds={'fire': [(1, 'object_call BoltDischarge')], 'fire1': [(1, 'object_call BoltDischarge')],
                     'fire2': [(1, 'object_call BoltDischarge')], 'fire3': [(1, 'object_call BoltDischarge')],
                     'reload': [(29, 'object_call ChargerLoad'), (36, 'object_call ChargerCharge'),
                                (55, 'object_call ChargerReady')],
                     'raise': [(15, 'object_call RaiseCharge'), (29, 'object_call RaiseReady')],
                     'putaway': [(1, 'object_call BoltDischarge')]},
         extra=CROSSBOW_BOLT),
    dict(doom='rocketlauncher', hl2='rpg', mesh='v_rpg', script='weapon_hl2_rpg', bucket=4, pos=1,
         name='RPG\\n(ROCKET PROPELLED GRENADE)', ammo='ammo_rockets', clip=0, give=3,     # default_clip 3
         keys={'def_projectile': 'projectile_hl2_rpg_missile', 'snd_fire': 'hl2_weapon_rpg_single',
               'snd_laser_on': 'hl2_weapon_rpg_laseron', 'snd_laser_off': 'hl2_weapon_rpg_laseroff',
               'snd_empty': 'hl2_weapon_smg1_empty', 'lowAmmo': '1', 'def_ejectBrass': ''},
         anims=[('raise', 'draw'), ('idle', 'idle1'), ('fire', 'fire'), ('reload', 'reload'), ('putaway', 'up_to_down')],
         extra=RPG_MISSILE),
    dict(doom='chainsaw', hl2='physcannon', mesh='v_physcannon', script='weapon_hl2_physcannon', bucket=0, pos=1,
         name='ZERO-POINT ENERGY GUN\\n(GRAVITY GUN)',
         keys={'ammoType': '', 'ammoRequired': '0', 'clipSize': '0', 'def_ejectBrass': '',
               'snd_launch': 'hl2_weapon_physcannon_launch', 'snd_dryfire': 'hl2_weapon_physcannon_dryfire',
               'snd_pickup': 'hl2_weapon_physcannon_pickup', 'snd_drop': 'hl2_weapon_physcannon_drop',
               'snd_hold': 'hl2_physcannon_hold_loop', 'snd_tooheavy': 'hl2_weapon_physcannon_tooheavy',
               'recoilTime': '200', 'recoilAngles': '0.375 0 0',      # ViewPunch( 1..2, -1..1 ) on a punt
               'flashRadius': '0', 'hl2_beam_material': 'hl2/physbeam', 'hl2_blast_material': 'hl2/physblast', 'hl2_beam_width': '9.6',
               'hl2_beam_spark': 'bulletsmokeandspark.prt', 'hl2_glow1': 'att_fork1b models/hl2/sprites/glow04_16.ase 1 0.5 0 0.25 idle', 'hl2_glow2': 'att_fork1m models/hl2/sprites/glow04_16.ase 1 0.5 0 0.25 idle', 'hl2_glow3': 'att_fork1t models/hl2/sprites/glow04_16.ase 1 0.5 0 0.25 idle', 'hl2_glow4': 'att_fork2b models/hl2/sprites/glow04_16.ase 1 0.5 0 0.25 idle', 'hl2_glow5': 'att_fork2m models/hl2/sprites/glow04_16.ase 1 0.5 0 0.25 idle', 'hl2_glow6': 'att_fork2t models/hl2/sprites/glow04_16.ase 1 0.5 0 0.25 idle', 'hl2_glow7': 'barrel models/hl2/sprites/orangecore1_13.ase 1 1 1 0.5 idle', 'hl2_glow8': 'att_fork1b models/hl2/sprites/glow04_32.ase 1 0.5 0 0.25 hold', 'hl2_glow9': 'att_fork1m models/hl2/sprites/glow04_32.ase 1 0.5 0 0.25 hold', 'hl2_glow10': 'att_fork1t models/hl2/sprites/glow04_32.ase 1 0.5 0 0.25 hold', 'hl2_glow11': 'att_fork2b models/hl2/sprites/glow04_32.ase 1 0.5 0 0.25 hold', 'hl2_glow12': 'att_fork2m models/hl2/sprites/glow04_32.ase 1 0.5 0 0.25 hold', 'hl2_glow13': 'att_fork2t models/hl2/sprites/glow04_32.ase 1 0.5 0 0.25 hold', 'hl2_glow14': 'att_fork1t models/hl2/sprites/orangeflare1_16.ase 1 1 1 1 hold', 'hl2_glow15': 'att_fork2t models/hl2/sprites/orangeflare1_16.ase 1 1 1 1 hold', 'hl2_glow16': 'barrel models/hl2/sprites/orangecore1_26.ase 1 1 1 1 hold', },
         anims=[('raise', 'draw'), ('idle', 'idle'), ('hold', 'hold_idle'), ('punt', 'altfire'),
                ('dryfire', 'fire'), ('putaway', 'holster'),
                ('prongs_shut', 'prongsshut'), ('prongs_open', 'prongsopen')],     # claws: idHL2GravityGun::UpdateClaws
         extra='''
// PuntNonVPhysics: creatures take 1 damage from a punt (DMG_CRUSH | DMG_PHYSGUN) and a shove
entityDef damage_hl2_physcannon_punt {
	"damage"			"1"
	"knockback"			"40"
	"push"				"8000"
	"kickDir"			"1 0 0"
}
'''),
]

# ammo types: Doom's plus two for HL2's secondary ammo. Doom name -> (HL2 ammo, max).
# HL2's sk_max_* is the reserve beside the clip, Doom's max counts the clip too: max = sk_max + clip_size
AMMO = {
    'ammo_bullets': ('Pistol', 150 + 18), 'ammo_clip': ('SMG1', 225 + 45), 'ammo_shells': ('Buckshot', 30 + 6),
    'ammo_belt': ('AR2', 60 + 30), 'ammo_bfg': ('357', 12 + 6), 'ammo_cells': ('XBowBolt', 10 + 1),
    'ammo_rockets': ('RPG_Round', 3), 'ammo_grenades': ('Grenade', 5),
    'ammo_smg1_grenade': ('SMG1_Grenade', 3), 'ammo_ar2_altfire': ('AR2AltFire', 3),
}
# Doom ammo pickups -> HL2 box sizes (items.h SIZE_AMMO_*); Doom's "large" pickups give two boxes
PICKUPS = {
    'ammo_bullets_small': 20, 'ammo_bullets_large': 40, 'ammo_clip_small': 45, 'ammo_clip_large': 90,
    'ammo_shells_small': 10, 'ammo_shells_large': 20, 'ammo_belt_small': 20, 'ammo_cells_small': 2,
    'ammo_cells_large': 6, 'ammo_rockets_small': 1, 'ammo_rockets_large': 2, 'ammo_grenade_small': 2,
    'ammo_bfg_small': 6,
}

# HL2's secondary ammo has no Doom pickup: the rare large rocket / cell pickups carry one each (proposal)
EXTRA_PICKUPS = {'ammo_rockets_large': {'inv_ammo_smg1_grenade': '1'}, 'ammo_cells_large': {'inv_ammo_ar2_altfire': '1'}}


def newest(base, path):
    found = None
    for p in sorted(glob.glob(os.path.join(base, 'pak*.pk4'))):
        if path in zipfile.ZipFile(p).namelist():
            found = p
    return zipfile.ZipFile(found).read(path).decode('latin1')


def decl_span(text, kind, name):
    """(start, end) of 'kind name { ... }' with balanced braces."""
    m = re.search(r'^%s\s+%s\s*\{' % (kind, re.escape(name)), text, re.M)
    assert m, (kind, name)
    depth, i = 0, m.end() - 1
    while True:
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
            if depth == 0:
                return m.start(), i + 1
        i += 1


def set_keys(body, keys):
    for k, v in keys.items():
        line = '\t"%s"\t\t\t\t"%s"' % (k, v)
        pat = re.compile(r'^\s*"%s"\s+"[^"]*"[^\n]*$' % re.escape(k), re.M | re.I)
        if pat.search(body):
            body = pat.sub(lambda _m: line, body, count=1)
        else:
            body = body[:body.rstrip().rfind('}')] + line + '\n}'
    return body


def muzzle_type(mod, hl2):
    """HL2's first person muzzle flash: the type in the fire sequences' muzzle event ("SMG1 MUZZLE", "357 muzzle"),
    read by idWeapon::HL2MuzzleFlash; None for a weapon without one"""
    path = os.path.join(mod, 'models', 'md5', 'weapons', 'hl2_%s_view' % hl2, 'sequences.txt')
    m = re.search(r'\d+@[\d.]+:(\w+) muzzle\b', open(path).read(), re.I)
    return m.group(1).lower() if m else None


def sequences(mod, hl2):
    seqs = {}
    path = os.path.join(mod, 'models', 'md5', 'weapons', 'hl2_%s_view' % hl2, 'sequences.txt')
    for line in open(path):
        parts = line.split()
        if not parts:
            continue
        frames = int(re.search(r'frames=(\d+)', line).group(1))
        events = re.findall(r'(\d+)@([\d.]+):(\S+)', line)
        seqs[parts[0]] = (frames, events)
    return seqs


# HL2 lowers a weapon that has these activities (CBaseHLCombatWeapon::Lower / Ready) where Doom drops it out
# of view (looking at a GUI, talking): Doom anim name -> activity. The sequence names differ per model and
# some are named the wrong way round (357: "idletolow" is ACT_VM_LOWERED_TO_IDLE), so they go by activity.
LOWER_ANIMS = (('lower', 'ACT_VM_IDLE_TO_LOWERED'), ('lowered', 'ACT_VM_IDLE_LOWERED'),
               ('unlower', 'ACT_VM_LOWERED_TO_IDLE'))


def lower_anims(mod, hl2):
    path = os.path.join(mod, 'models', 'md5', 'weapons', 'hl2_%s_view' % hl2, 'sequences.txt')
    by_act = {}
    for line in open(path):
        parts = line.split()
        if len(parts) > 1:
            by_act.setdefault(parts[1], parts[0])
    if all(act in by_act for _, act in LOWER_ANIMS):
        return [(name, by_act[act]) for name, act in LOWER_ANIMS]
    return []


def sound_shaders(mod):
    names = set()
    for p in glob.glob(os.path.join(mod, 'sound', '*.sndshd')):
        names |= set(re.findall(r'^(\w+)\s*\{', open(p).read(), re.M))
    return names


def view_model(spec, mod, shaders):
    hl2 = spec['hl2']
    seqs = sequences(mod, hl2)
    d = 'models/md5/weapons/hl2_%s_view' % hl2
    out = '\n// HL2 %s view model (tools/port_viewmodels.py), 30 fps sequences; sound events -> frame commands\n' % spec['mesh']
    out += 'model viewmodel_hl2_%s {\n\tmesh\t\t%s/%s.md5mesh\n' % (hl2, d, spec['mesh'])
    for name, seq in list(spec['anims']) + lower_anims(mod, hl2):
        frames, events = seqs[seq]
        cmds = []
        for _code, cycle, opt in events:
            shader = 'hl2_' + opt.lower().replace('.', '_')
            if shader in shaders:
                cmds.append('\t\tframe %d\t\tsound_item %s\n' % (1 + round(float(cycle) * (frames - 1)), shader))
        cmds += ['\t\tframe %d\t\tsound_item %s\n' % fs for fs in spec.get('sounds', {}).get(name, [])]
        cmds += ['\t\tframe %d\t\t%s\n' % fc for fc in spec.get('frame_cmds', {}).get(name, [])]
        out += '\tanim %-10s %s/%s.md5anim' % (name, d, seq)
        out += (' {\n' + ''.join(cmds) + '\t}\n') if cmds else '\n'
    return out + '}\n'


KICKS = {'chaingun': (8, 5), 'machinegun': (1, 2)}


def strip_world_sounds(text):
    """Doom's third-person weapon models play their anims too (the player's reload, fire): their sound frame
    commands would sound Doom's weapon under HL2's (the crossbow's plasma_reload). Drop them."""
    def block(m):
        return re.sub(r'^\s*frame\s+\d+\s+sound\w*\s+\S+[^\n]*\n', '', m.group(0), flags=re.M)
    return re.sub(r'model\s+worldmodel_\w+\s*\{.*?\n\}', block, text, flags=re.S)


def build_weapon(base, mod, spec, shaders):
    path = 'def/weapon_%s.def' % spec['doom']
    text = newest(base, path)
    a, b = decl_span(text, 'entityDef', 'weapon_' + spec['doom'])
    body = text[a:b]
    # the pickup gives HL2's default clip of that ammo, nothing else
    body = re.sub(r'^\s*"inv_ammo_\w+"\s+"[^"]*"[^\n]*\n', '', body, flags=re.M)
    if spec.get('doom_view'):
        body = text[a:b]
        keys = {}
    else:
        keys = dict(DOOM_EFFECTS_OFF)
        keys.update({'model_view': 'viewmodel_hl2_' + spec['hl2'], 'weapon_scriptobject': spec['script']})
        muzzle = muzzle_type(mod, spec['hl2'])
        if muzzle:
            keys['hl2_muzzle'] = muzzle
    keys.update({
        'hl2_bucket': str(spec['bucket']), 'hl2_bucket_position': str(spec['pos']), 'hl2_name': spec['name'],
    })
    if 'ammo' in spec:
        keys.update({'ammoType': spec['ammo'], 'ammoRequired': '1', 'clipSize': str(spec['clip']),
                     'lowAmmo': str(max(1, spec['clip'] // 4)), 'inv_ammo_' + spec['ammo'][5:]: str(spec['give'])})
    if 'bullet' in spec:
        keys['def_projectile'] = 'projectile_hl2_' + spec['bullet'][0]
    if not spec.get('doom_view'):
        # Doom's drop out of view is off; weapons with HL2's lowered anims play them (weapon scripts, hl2Lowered)
        keys['hide_distance'] = '0'
        if lower_anims(mod, spec['hl2']):
            keys['hl2_lower'] = '1'
    # AddViewKick: DoMachineGunKick( MAX_VERTICAL_KICK, SLIDE_LIMIT )
    if spec['doom'] in KICKS:
        keys.update({'hl2_kick_max': str(KICKS[spec['doom']][0]), 'hl2_kick_slide': str(KICKS[spec['doom']][1])})
    keys.update(spec['keys'])
    body = set_keys(body, keys)
    header = ('/***********************************************************************\n\n\tweapon_%s.def: Half-Life 2 %s '
              'replacing Doom 3\'s %s.\n\tBuilt by tools/build_weapon_defs.py from Doom\'s def; see the table there.\n\n'
              '***********************************************************************/\n' % (spec['doom'], spec['hl2'], spec['doom']))
    out = header + text[:a] + body + text[b:]
    if not spec.get('doom_view'):
        out = strip_world_sounds(out)
    if not spec.get('doom_view'):
        out += view_model(spec, mod, shaders)
    if 'bullet' in spec:
        name, dmg, why, kb = spec['bullet']
        out += BULLET.format(name=name, damage=dmg, why=why, knockback=kb)
    out += spec.get('extra', '')
    with open(os.path.join(mod, path), 'w', encoding='latin1', newline='\n') as f:
        f.write(out)
    print(path)


def build_ammo(base, mod):
    text = newest(base, 'def/ammo.def')
    for decl, extra in (('ammo_types', '\t"ammo_smg1_grenade"\t"10"\n\t"ammo_ar2_altfire"\t"11"\n'),
                        ('ammo_names', '\t"ammo_smg1_grenade"\t"SMG Grenades"\n\t"ammo_ar2_altfire"\t"Energy Balls"\n')):
        a, b = decl_span(text, 'entityDef', decl)
        body = text[a:b]
        body = body[:body.rstrip().rfind('}')] + extra + '}'
        text = text[:a] + body + text[b:]
    for item, amount in PICKUPS.items():
        a, b = decl_span(text, 'entityDef', item)
        body = re.sub(r'("inv_ammo_\w+"\s+)"[^"]*"', lambda m: '%s"%d"' % (m.group(1), amount), text[a:b])
        if item in EXTRA_PICKUPS:
            body = set_keys(body, EXTRA_PICKUPS[item])
        text = text[:a] + body + text[b:]
    text = '// D3HL2: Doom 3 ammo.def with HL2 amounts per pickup and two HL2 ammo types (tools/build_weapon_defs.py)\n' + text
    with open(os.path.join(mod, 'def', 'ammo.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write(text)
    print('def/ammo.def')


SILENT_PLAYER = ('snd_pain_small', 'snd_pain_medium', 'snd_pain_large', 'snd_pain_huge', 'snd_land_soft', 'snd_land_hard',
                 'snd_heartbeat', 'snd_heartbeat_dying', 'snd_doublevision')


def build_player(base, mod):
    path = os.path.join(mod, 'def', 'player.def')
    text = '// D3HL2: Doom 3 player.def with Half-Life 2 values; changed lines are marked D3HL2.\n' + newest(base, 'def/player.def')
    text, n = re.subn(r'("maxarmor"\s+)"\d+"', r'\1"100"\t// D3HL2: HL2 suit max armor', text)
    assert n == 1
    for ammo, (hl2, mx) in AMMO.items():
        line = '\t"max_%s"\t\t\t\t\t"%d"\t\t\t\t// D3HL2: sk_max_%s' % (ammo, mx, hl2.lower())
        pat = re.compile(r'^\s*"max_%s"[^\n]*$' % ammo, re.M)
        if pat.search(text):
            text = pat.sub(lambda _m: line, text, count=1)
        else:
            text = re.sub(r'(^\s*"max_ammo_belt"[^\n]*$)', lambda m: m.group(1) + '\n' + line, text, count=1, flags=re.M)
    text = re.sub(r'("snd_death"\s+)"[^"]*"', r'\1"hl2_player_death"', text)
    # the suit-up look at the hands waits in the free weapon slot (script weapon_hl2_hands)
    text = re.sub(r'("def_weapon13"\s+)"[^"]*"', r'\1"weapon_hl2_hands"', text)
    # Doom's fists (weapon_fists is the crowbar here), not in the selector: idPlayer::HL2FistsThink
    text = re.sub(r'("def_weapon14"\s+)"[^"]*"', r'\1"weapon_hl2_fists"', text)
    text = re.sub(r'("def_weapon15"\s+)"[^"]*"', r'\1"weapon_hl2_fists_hev"', text)
    # Gordon is silent: no pain voice, Doom's landing grunts, heartbeat or double vision sting
    for key in SILENT_PLAYER:
        text = re.sub(r'("%s"\s+)"[^"]*"' % key, r'\1""', text)
    with open(path, 'w', encoding='latin1', newline='') as f:
        f.write(text)
    print('def/player.def max ammo')


def pickup_sound(name, body):
    """HL2's pickup sounds: batteries for armor, the kit for health, BaseCombatCharacter.AmmoPickup for the rest"""
    if 'armor' in name:
        return 'hl2_item_battery'
    if 'medkit' in name or 'health' in name:
        return 'hl2_item_healthkit'
    return 'hl2_hl2player_pickupweapon'


def build_pickup_sounds(base, mod):
    """every snd_acquire of Doom's items and ammo; ammo.def is already the mod's, items.def comes from Doom"""
    for path, text in (('def/ammo.def', open(os.path.join(mod, 'def', 'ammo.def'), encoding='latin1').read()),
                       ('def/items.def', newest(base, 'def/items.def'))):
        def decl(m):
            return re.sub(r'("snd_acquire"\s+)"[^"]*"', lambda k: '%s"%s"' % (k.group(1), pickup_sound(m.group(1), m.group(0))), m.group(0))
        text = re.sub(r'entityDef\s+(\S+)\s*\{.*?\n\}', decl, text, flags=re.S)
        with open(os.path.join(mod, path), 'w', encoding='latin1', newline='\n') as f:
            f.write(text)
        print(path, 'pickup sounds')


def build_base_script(base, mod):
    """weapon_base.script: WEAPON_ATTACK2, and UpdateSkin applies the def's "skin" (the PDA's HEV gloves)"""
    text = newest(base, 'script/weapon_base.script')
    a = re.search(r'^(\s*boolean\s+WEAPON_ATTACK\s*;[^\n]*\n)', text, re.M)
    assert a
    text = text[:a.end()] + '\tboolean\t\tWEAPON_ATTACK2;\t\t// D3HL2: secondary attack, set by idWeapon::SetAttack2\n' + text[a.end():]
    old = 'setSkin( "" );'
    assert text.count(old) == 1
    text = text.replace(old, 'setSkin( getKey( "skin" ) );\t\t// D3HL2: the def\'s own skin (the PDA\'s HEV gloves)')
    with open(os.path.join(mod, 'script', 'weapon_base.script'), 'w', encoding='latin1', newline='\n') as f:
        f.write('// D3HL2: Doom 3 weapon_base.script with WEAPON_ATTACK2 and the def\'s "skin"\n' + text)
    print('script/weapon_base.script')


def build_main_script(base, mod):
    text = newest(base, 'script/doom_main.script')
    inc = '#include "script/weapon_base.script"'
    assert inc in text
    text = text.replace(inc, inc + '\n\n// D3HL2: Half-Life 2 weapon scripts shared by several weapons\n'
                        '#include "script/weapon_hl2_gun.script"\n#include "script/weapon_hl2_altfire.script"\n'
                        '#include "script/weapon_hl2_crowbar.script"\n#include "script/weapon_hl2_frag.script"\n'
                        '#include "script/weapon_hl2_crossbow.script"\n#include "script/weapon_hl2_rpg.script"\n'
                        '#include "script/weapon_hl2_physcannon.script"\n#include "script/weapon_hl2_hands.script"', 1)
    os.makedirs(os.path.join(mod, 'script'), exist_ok=True)
    with open(os.path.join(mod, 'script', 'doom_main.script'), 'w', encoding='latin1', newline='\n') as f:
        f.write('// D3HL2: Doom 3 doom_main.script with the HL2 weapon scripts included (tools/build_weapon_defs.py)\n' + text)
    print('script/doom_main.script')


def build_events_script(base, mod):
    """doom_events.script declares every script event; add the mod's idWeapon events after melee()."""
    text = newest(base, 'script/doom_events.script')
    anchor = 'scriptEvent\tfloat\tmelee();'
    assert anchor in text
    text = text.replace(anchor, anchor + '\n// D3HL2: modsrc/game/Weapon.cpp\n'
                        'scriptEvent\tfloat\thl2AmmoCount( string ammoName );\n'
                        'scriptEvent\tvoid\thl2UseAmmo( string ammoName, float amount );\n'
                        'scriptEvent\tentity\tlaunchHL2Projectile( string defName, float spread, float pitch );\n'
                        'scriptEvent\tfloat\thl2OwnerCrouched();\n'
                        'scriptEvent\tvoid\thl2Zoom( float fov, float seconds );\n'
                        'scriptEvent\tvoid\thl2Laser( float on );\n'
                        'scriptEvent\tvoid\thl2Charger( float state );\n'
                        'scriptEvent\tfloat\thl2MissileAlive();\n'
                        'scriptEvent\tfloat\thl2Lowered();\n'
                        'scriptEvent\tfloat\thl2PhysPrimary();\n'
                        'scriptEvent\tfloat\thl2PhysSecondary();\n'
                        'scriptEvent\tfloat\thl2PhysHolding();\n'
                        'scriptEvent\tvoid\thl2PhysDrop();', 1)
    with open(os.path.join(mod, 'script', 'doom_events.script'), 'w', encoding='latin1', newline='\n') as f:
        f.write('// D3HL2: Doom 3 doom_events.script plus the mod\'s events (tools/build_weapon_defs.py)\n' + text)
    print('script/doom_events.script')


# HL2's numbers: skill.cfg (sk_plr_dmg_buckshot 8), hl2_gamerules (7 pellets), weapon_shotgun (10 degree cone, clip 6)
SHOTGUN_KEYS = {'inv_ammo_shells': '6', 'model_view': 'viewmodel_hl2_shotgun', 'def_projectile': 'projectile_hl2_buckshot',
                'hl2_bucket': '3', 'hl2_bucket_position': '0', 'hl2_name': 'SHOTGUN', 'clipSize': '6', 'lowAmmo': '1',
                'recoilTime': '200', 'recoilAngles': '-1.5 0 0', 'hide_distance': '0', 'hl2_lower': '1', 'smoke_muzzle': '',
                'ejectBrassDelay': '500', 'spread': '5', 'num_pellets': '7', 'num_pellets_double': '12', 'hl2_muzzle': 'shotgun'}
SHOTGUN_MODEL = '''// HL2 v_shotgun sequences (30 fps). HL2 plays these sounds from code at the start of
// PrimaryAttack, Pump, Reload and DryFire; here they sit on the first frame of each anim.
// The shell is ejected by idWeapon after "ejectBrassDelay", see weapon_shotgun.
model viewmodel_hl2_shotgun {
	mesh						models/md5/weapons/hl2_shotgun_view/v_shotgun.md5mesh

	anim raise					models/md5/weapons/hl2_shotgun_view/draw.md5anim
	anim idle 					models/md5/weapons/hl2_shotgun_view/idle01.md5anim
	anim lower					models/md5/weapons/hl2_shotgun_view/idle_to_lowered.md5anim
	anim lowered				models/md5/weapons/hl2_shotgun_view/lowered.md5anim
	anim unlower				models/md5/weapons/hl2_shotgun_view/lowered_to_idle.md5anim
	anim fire					models/md5/weapons/hl2_shotgun_view/fire01.md5anim {
		frame 1					sound_weapon hl2_shotgun_single
	}
	anim altfire				models/md5/weapons/hl2_shotgun_view/altfire.md5anim {
		frame 1					sound_weapon hl2_shotgun_double
	}
	anim pump					models/md5/weapons/hl2_shotgun_view/pump.md5anim {
		frame 1					sound_item hl2_shotgun_pump
	}
	anim reload_start 			models/md5/weapons/hl2_shotgun_view/reload1.md5anim
	anim reload_loop 			models/md5/weapons/hl2_shotgun_view/reload2.md5anim {
		frame 1					sound_item hl2_shotgun_reload
	}
	anim reload_end 			models/md5/weapons/hl2_shotgun_view/reload3.md5anim
	anim noammo					models/md5/weapons/hl2_shotgun_view/dryfire.md5anim {
		frame 1					sound_item hl2_shotgun_empty
	}
	anim putaway				models/md5/weapons/hl2_shotgun_view/holster.md5anim
}
'''


def build_shotgun(base, mod):
    """weapon_shotgun.def: Doom's file with HL2's numbers, view model and buckshot"""
    text = newest(base, 'def/weapon_shotgun.def').replace('\r\n', '\n')
    a, b = decl_span(text, 'export', 'fred')
    text = text[:a] + text[b:]
    a, b = decl_span(text, 'model', 'viewmodel_shotgun')
    text = text[:a] + SHOTGUN_MODEL + text[b:]
    a, b = decl_span(text, 'entityDef', 'weapon_shotgun')
    text = text[:a] + set_keys(text[a:b], SHOTGUN_KEYS) + text[b:]
    a, b = decl_span(text, 'entityDef', 'damage_shotgun')
    text = text[:a] + set_keys(text[a:b], {'damage': '8'}) + text[b:]
    text = text.replace('damage_shotgun', 'damage_hl2_buckshot').replace('projectile_bullet_shotgun', 'projectile_hl2_buckshot')
    with open(os.path.join(mod, 'def', 'weapon_shotgun.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write(text)


def build_soulcube(base, mod):
    """Doom's Soul Cube stays as it is, on HL2's sixth selector key"""
    text = newest(base, 'def/weapon_soulcube.def').replace('\r\n', '\n')
    a, b = decl_span(text, 'entityDef', 'weapon_soulcube')
    text = text[:a] + set_keys(text[a:b], {'hl2_bucket': '5', 'hl2_bucket_position': '0', 'hl2_name': 'SOUL CUBE'}) + text[b:]
    text = text.replace('models/md5/weapons/soulcube_view/soulcube.md5mesh', 'models/md5/hl2_arms/soulcube.md5mesh')     # build_hl2_arms.py
    with open(os.path.join(mod, 'def', 'weapon_soulcube.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write(text)


def scale_damage(mod):
    """DOOM_SCALE on the player's damage_hl2_ defs, BLAST_SCALE on those with a radius"""
    def block(m):
        text = m.group(0)
        scale = BLAST_SCALE if re.search(r'"radius"', text) else DOOM_SCALE

        def value(v):
            n = float(v.group(2))
            if n >= 1000:
                return v.group(0)
            note = ' x%g for Doom\'s monsters' % scale
            # Doom reads damage as an integer
            return '%s"%d"%s' % (v.group(1), round(n * scale), v.group(3) + note + ',' if v.group(3) else '\t\t//' + note)
        return re.sub(r'("damage"\s+)"([\d.]+)"([ \t]*//)?', value, text, count=1)
    for f in os.listdir(os.path.join(mod, 'def')):
        if not f.startswith('weapon_'):
            continue
        p = os.path.join(mod, 'def', f)
        text = open(p, encoding='latin1').read()
        new = re.sub(r'entityDef\s+damage_hl2_\w+\s*\{.*?\n\}', block, text, flags=re.S)
        if new != text:
            open(p, 'w', encoding='latin1', newline='\n').write(new)


# the supercharged gravity gun's glows. DoEffectIdle runs every frame and sets them whatever the state: the claws'
# blueflare1_noz at 0.15..0.2 x 1.5, brightness 32..48, holding or not; fluttercore in the middle (center sprite) at
# 0.125..0.15, brightness 32..64, 0.2..0.25 while holding; the blast sprite (fluttercore too) while holding at
# 0.125..0.15, brightness 125..150; the end caps (blueflare1_noz on the claw tips) while holding at 0.1..0.15,
# brightness 200..255. Quad sizes in proportion to the claws' blueflare1_12 at 0.175 and the core's fluttercore_13 at
# 0.1375; alpha = brightness / 128. (The hold set was twice too big and full bright: a blue cloud, user 2026-11-16.)
MEGA_GLOWS = (['att_fork%s models/hl2/sprites/blueflare1_12.ase 1 1 1 0.19 idle' % f for f in ('1b', '1m', '1t', '2b', '2m', '2t')]
              + ['barrel models/hl2/sprites/fluttercore_13.ase 1 1 1 0.5 idle']
              + ['att_fork%s models/hl2/sprites/blueflare1_12.ase 1 1 1 0.31 hold' % f for f in ('1b', '1m', '1t', '2b', '2m', '2t')]
              + ['att_fork1t models/hl2/sprites/blueflare1_9.ase 1 1 1 1 hold',
                 'att_fork2t models/hl2/sprites/blueflare1_9.ase 1 1 1 1 hold',
                 'barrel models/hl2/sprites/fluttercore_21.ase 1 1 1 0.375 hold',
                 'barrel models/hl2/sprites/fluttercore_13.ase 1 1 1 1 hold'])


def build_mega_physcannon(mod):
    """def/weapon_hl2_superphyscannon.def: the gravity gun from hell1 on (idPlayer::HL2MegaInit, idWeapon::GetWeaponDef),
    weapon_chainsaw's def with HL2's v_superphyscannon, "hl2_mega" (idHL2GravityGun: reach 850, takes living monsters,
    no mass limit, claws open), blue glows, beam and blast, and the kill it deals"""
    text = open(os.path.join(mod, 'def', 'weapon_chainsaw.def'), encoding='latin1').read()
    weapon = re.search(r'^entityDef weapon_chainsaw \{.*?^\}', text, re.S | re.M).group(0)
    model = re.search(r'^model viewmodel_hl2_physcannon \{.*?^\}', text, re.S | re.M).group(0)
    weapon = weapon.replace('entityDef weapon_chainsaw {', 'entityDef weapon_hl2_superphyscannon {', 1)
    weapon = re.sub(r'^\s*"hl2_glow\d+"[^\n]*\n', '', weapon, flags=re.M)
    keys = {'model_view': 'viewmodel_hl2_superphyscannon', 'hl2_mega': '1', 'hl2_beam_material': 'hl2/megabeam',
            'hl2_blast_material': 'hl2/megablast', 'snd_hold': 'hl2_megaphyscannon_hold_loop',
            # Weapon_MegaPhysCannon.*: the plain gun's waves at their own pitch and louder (sound/hl2_megaphyscannon.sndshd,
            # port_sounds.py --pitch: launch 130-140, dry fire and pickup 70-80, drop 50-60)
            'snd_launch': 'hl2_weapon_megaphyscannon_launch', 'snd_dryfire': 'hl2_weapon_megaphyscannon_dryfire',
            'snd_pickup': 'hl2_weapon_megaphyscannon_pickup', 'snd_drop': 'hl2_weapon_megaphyscannon_drop'}
    keys.update({'hl2_glow%d' % (i + 1): g for i, g in enumerate(MEGA_GLOWS)})
    for k, v in keys.items():
        line = '\t"%s"\t\t\t\t"%s"' % (k, v)
        if re.search(r'^\s*"%s"' % k, weapon, re.M):
            weapon = re.sub(r'^\s*"%s"[^\n]*' % k, lambda m: line, weapon, count=1, flags=re.M)
        else:
            weapon = weapon[:weapon.rstrip().rfind('}')] + line + '\n}'
    model = model.replace('viewmodel_hl2_physcannon', 'viewmodel_hl2_superphyscannon', 1)
    model = model.replace('hl2_physcannon_view/v_physcannon.md5mesh', 'hl2_superphyscannon_view/v_superphyscannon.md5mesh')
    model = model.replace('hl2_physcannon_view/', 'hl2_superphyscannon_view/')
    out = ('// D3HL2: built by tools/build_weapon_defs.py (build_mega_physcannon): the supercharged gravity gun\n\n'
           + weapon + '\n\n' + model + """

// the mega gun's punt or grab of a living monster: CTakeDamageInfo( 10000, DMG_PHYSGUN | DMG_REMOVENORAGDOLL ), a ragdoll
entityDef damage_hl2_megaphyscannon {
	"damage"			"10000"
	"knockback"			"0"
	"gib"				"0"
	"kickDir"			"1 0 0"
	"mtr_blob"			""
	"blob_time"			"0"
}
""")
    with open(os.path.join(mod, 'def', 'weapon_hl2_superphyscannon.def'), 'w', encoding='latin1', newline='\n') as f:
        f.write(out)
    print('def/weapon_hl2_superphyscannon.def')


def main(base, mod):
    shaders = sound_shaders(mod)
    for spec in WEAPONS:
        build_weapon(base, mod, spec, shaders)
    build_mega_physcannon(mod)
    build_shotgun(base, mod)
    build_soulcube(base, mod)
    scale_damage(mod)
    build_ammo(base, mod)
    build_player(base, mod)
    build_pickup_sounds(base, mod)
    build_main_script(base, mod)
    build_base_script(base, mod)
    build_events_script(base, mod)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
