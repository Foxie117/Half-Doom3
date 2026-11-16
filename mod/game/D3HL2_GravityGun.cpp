// D3HL2: Half-Life 2 gravity gun, see D3HL2_GravityGun.h

#include "sys/platform.h"
#include "idlib/geometry/JointTransform.h"
#include "gamesys/SysCvar.h"
#include "ai/AI.h"
#include "Player.h"
#include "Moveable.h"
#include "Item.h"
#include "Projectile.h"
#include "AFEntity.h"
#include "WorldSpawn.h"
#include "SmokeParticles.h"
#include "Game_local.h"
#include "D3HL2_GravityGun.h"
#include "D3HL2_CombineBall.h"

static const float	PHYSCANNON_TRACELENGTH	= 250.0f;	// physcannon_tracelength
static const float	PHYSCANNON_MAXMASS		= 250.0f;	// physcannon_maxmass
static const float	PHYSCANNON_MAXFORCE		= 1500.0f;	// physcannon_maxforce
static const float	PHYSCANNON_MINFORCE		= 700.0f;	// physcannon_minforce
static const float	PHYSCANNON_PULLFORCE	= 4000.0f;	// physcannon_pullforce
static const float	PHYSCANNON_MEGA_TRACELENGTH	= 850.0f;	// physcannon_mega_tracelength
static const float	PHYSCANNON_MEGA_PULLFORCE	= 8000.0f;	// physcannon_mega_pullforce
static const float	PHYSCANNON_BALL_CONE	= 0.997f;	// physcannon_ball_cone
static const float	PHYSCANNON_CONE			= 0.97f;	// physcannon_cone
// Doom 3 masses are about ten times HL2's kilograms (coke can 35, chair 260, exploding barrel 918; HL2's
// oil drum is ~100 kg): masses here are HL2 kg = Doom mass / 10, and impulses (HL2 kg * units/s) are scaled
// back up so the velocities come out as in HL2
static const float	D3_MASS_PER_KG			= 10.0f;
static const float	HOLD_SPEED				= 10.0f;	// grab controller: 1/s toward the hold point
static const float	HOLD_MAX_SPEED			= 1500.0f;
static const float	HOLD_MAX_ANGULAR		= 20.0f;	// rad/s; HL2's DEFAULT_MAX_ANGULAR is 3600 deg/s, scaled down by mass
static const float	HOLD_LOSE_DISTANCE		= 128.0f;	// beyond this from the hold point the object drops

idHL2GravityGun::idHL2GravityGun( void ) {
	heldBody = 0;
	holdDistance = 0.0f;
	heldAxisPlayer.Identity();
	heldAxisValid = false;
	effectPos.Zero();
	pullTime = 0;
	boogieStart = boogieEnd = boogieNext = 0;
	mega = false;
	clawPos = clawDest = 0.0f;
	clawsOpen = false;
	clawChange = CLAWS_NONE;
	clawDebounce = clawSuppress = 0;
	wasHolding = false;
	clawModel = NULL;
	numClawJoints = 0;
}

void idHL2GravityGun::Save( idSaveGame *savefile ) const {
	held.Save( savefile );
	savefile->WriteInt( heldBody );
	savefile->WriteFloat( holdDistance );
}

void idHL2GravityGun::Restore( idRestoreGame *savefile ) {
	held.Restore( savefile );
	savefile->ReadInt( heldBody );
	savefile->ReadFloat( holdDistance );
	heldAxisValid = false;
}

float idHL2GravityGun::EntityMass( idEntity *ent ) {
	idPhysics *phys = ent->GetPhysics();
	float mass = 0.0f;
	for ( int i = 0; i < phys->GetNumClipModels(); i++ ) {
		mass += phys->GetMass( i );
	}
	return ( mass > 0.0f ? mass : phys->GetMass() ) / D3_MASS_PER_KG;
}

// HL2 props' physgun_interactions: only props_junk/propane_tank001a has preferred_carryangles ("-90 0 0": carried on
// its side, the valve toward the player) with "onfirstimpact" "break" (props_junk/harpoon002a: 0 0 0, impale). Doom's air
// tanks are the propane tank's counterpart
static bool HL2PropaneTank( idEntity *ent ) {
	const char *def = ent ? ent->GetEntityDefName() : "";
	return !idStr::Icmp( def, "moveable_explodingtank" ) || !idStr::Icmp( def, "moveable_burningtank" );
}

// PROPINTER_PHYSGUN_FIRST_BREAK: thrown or punted, the next hard impact breaks it
static void HL2ArmFirstImpact( idEntity *ent ) {
	if ( HL2PropaneTank( ent ) && ent->IsType( idMoveable::Type ) ) {
		static_cast<idMoveable *>( ent )->hl2BreakOnImpact = gameLocal.time + 5000;
	}
}

// VPhysicsIsFlesh: a monster's ragdoll, a bleeding ragdoll (Doom's env_ragdoll bodies), or one with flesh on its model
bool idHL2GravityGun::IsFlesh( idEntity *ent ) {
	if ( !ent || !ent->GetPhysics()->IsType( idPhysics_AF::Type ) ) {
		return false;
	}
	if ( ent->IsType( idAI::Type ) ) {
		return true;
	}
	// Doom's env_ragdoll bodies bleed ("bleed", "smoke_wound_flesh"); their materials carry no flesh surface type
	if ( ent->spawnArgs.GetBool( "bleed" ) || *ent->spawnArgs.GetString( "smoke_wound_flesh" ) ) {
		return true;
	}
	const renderEntity_t *re = ent->GetRenderEntity();
	if ( !re || !re->hModel ) {
		return false;
	}
	for ( int i = 0; i < re->hModel->NumSurfaces(); i++ ) {
		const modelSurface_t *surf = re->hModel->Surface( i );
		if ( surf && surf->shader && surf->shader->GetSurfaceType() == SURFTYPE_FLESH ) {
			return true;
		}
	}
	return false;
}

// CanPickupObject: loose physics objects, not living creatures, not too heavy; corpses only for the supercharged
// gun (HL2: the plain one turns away VPhysicsIsFlesh, both to the pickup and to the punt, which dry-fires)
bool idHL2GravityGun::CanPickup( idEntity *ent ) const {
	if ( !ent || ent == gameLocal.world || ent->IsType( idPlayer::Type ) ) {
		return false;
	}
	if ( IsFlesh( ent ) ) {
		return mega;
	}
	if ( ent->IsType( idAI::Type ) ) {
		return false;
	}
	idPhysics *phys = ent->GetPhysics();
	return phys->IsType( idPhysics_RigidBody::Type ) || phys->IsType( idPhysics_AF::Type );
}

// D3HL2: Doom's pickups float in place with no rigid body; HL2's gun pulls its items in, so here they are taken
bool idHL2GravityGun::IsItem( idEntity *ent ) {
	return ent && ent->IsType( idItem::Type ) && !ent->IsHidden() && ent->GetPhysics()->GetContents() != 0;
}

// FindObjectTrace + FindObjectInCone: what the view points at within range, else the nearest object in the cone
idEntity *idHL2GravityGun::FindTarget( idPlayer *player, trace_t &tr, float range ) const {
	idVec3 start = player->firstPersonViewOrigin;
	idVec3 forward = player->firstPersonViewAxis[ 0 ];
	gameLocal.clip.TracePoint( tr, start, start + forward * range, MASK_SHOT_RENDERMODEL, player );
	idEntity *ent = tr.fraction < 1.0f ? gameLocal.entities[ tr.c.entityNum ] : NULL;
	// a living creature (punt) or a loose object under the crosshair; anything else (walls, decorations,
	// panels) falls through to the cone around the view, as FindObjectInCone after a failed trace
	// (a corpse under the plain gun's crosshair is the target too: it dry-fires at it, as HL2)
	if ( ent && ( CanPickup( ent ) || IsFlesh( ent ) || ( ent->IsType( idAI::Type ) && static_cast<idAI *>( ent )->health > 0 ) ) ) {
		return ent;
	}

	idEntity *best = NULL;
	float bestDot = PHYSCANNON_CONE;
	// MegaPhysCannonFindObjectInCone: an AR2 ball in the narrow ball cone wins over anything else, the nearest one
	idEntity *ball = NULL;
	float ballDist = idMath::INFINITY;
	idEntity *list[ MAX_GENTITIES ];
	idBounds box( start );
	// FindObjectInCone searches as far as the trace (4x for the pull): at 250 Doom's pickups, which the trace can't hit
	// (trigger contents), were out of the pull's reach (testers 2026-11-13)
	box.ExpandSelf( range );
	int n = gameLocal.clip.EntitiesTouchingBounds( box, -1, list, MAX_GENTITIES );
	for ( int i = 0; i < n; i++ ) {
		if ( !CanPickup( list[ i ] ) && !IsItem( list[ i ] ) && !MegaTakes( list[ i ] ) ) {
			continue;
		}
		idVec3 to = list[ i ]->GetPhysics()->GetAbsBounds().GetCenter() - start;
		if ( to.Normalize() > range ) {
			continue;
		}
		float dot = to * forward;
		if ( mega && list[ i ]->IsType( idHL2CombineBall::Type ) && dot >= PHYSCANNON_BALL_CONE ) {
			float dist = ( list[ i ]->GetPhysics()->GetAbsBounds().GetCenter() - start ).LengthFast();
			if ( dist < ballDist ) {
				ball = list[ i ];
				ballDist = dist;
			}
		}
		if ( dot > bestDot ) {
			trace_t vis;
			gameLocal.clip.TracePoint( vis, start, list[ i ]->GetPhysics()->GetAbsBounds().GetCenter(), MASK_SOLID, player );
			if ( vis.fraction >= 1.0f || gameLocal.entities[ vis.c.entityNum ] == list[ i ] ) {
				best = list[ i ];
				bestDot = dot;
			}
		}
	}
	if ( ball ) {
		best = ball;
	}
	if ( best ) {
		tr.c.entityNum = best->entityNumber;
		tr.c.id = 0;
		tr.endpos = best->GetPhysics()->GetAbsBounds().GetCenter();
		tr.fraction = ( tr.endpos - start ).Length() / range;
	}
	return best;
}

/*
================
idHL2GravityGun::Primary
================
*/
int idHL2GravityGun::Primary( idPlayer *player ) {
	idVec3 forward = player->firstPersonViewAxis[ 0 ];

	// LaunchObject: Pickup_DefaultPhysGunLaunchVelocity, 1500 up to 100 kg, down to 700 at 600
	if ( Holding() ) {
		idEntity *ent = held.GetEntity();
		float mass = EntityMass( ent );
		float force = PHYSCANNON_MAXFORCE;
		if ( mass > 100.0f ) {
			float f = idMath::ClampFloat( 0.0f, 1.0f, ( Min( mass, 1000.0f ) - 100.0f ) / 500.0f );
			f = f * f * ( 3.0f - 2.0f * f );		// SimpleSpline
			force = PHYSCANNON_MAXFORCE + ( PHYSCANNON_MINFORCE - PHYSCANNON_MAXFORCE ) * f;
		}
		effectPos = ent->GetPhysics()->GetAbsBounds().GetCenter();
		Drop();
		HL2ArmFirstImpact( ent );
		idPhysics *phys = ent->GetPhysics();
		for ( int i = 0; i < Max( 1, phys->GetNumClipModels() ); i++ ) {
			phys->SetLinearVelocity( phys->GetLinearVelocity( i ) + forward * force, i );
		}
		phys->Activate();
		if ( mega && IsFlesh( ent ) ) {
			Boogie( ent );		// CRagdollProp::OnPhysGunDrop
		}
		return PRIMARY_LAUNCHED;
	}

	trace_t tr;
	idEntity *ent = FindTarget( player, tr, Range() );
	if ( !ent ) {
		return PRIMARY_DRYFIRE;
	}
	effectPos = tr.endpos;
	if ( MegaTakes( ent ) ) {
		// PrimaryAttack, mega: the monster becomes a ragdoll (killed: DMG_PHYSGUN 10000) and is punted
		PuntRagdoll( MegaKill( player, ent, forward ), forward );
		return PRIMARY_PUNTED;
	}
	if ( mega && IsFlesh( ent ) ) {
		PuntRagdoll( ent, forward );
		return PRIMARY_PUNTED;
	}
	if ( ent->IsType( idAI::Type ) && static_cast<idAI *>( ent )->health > 0 ) {
		// PuntNonVPhysics: a shove of 1 damage (DMG_CRUSH | DMG_PHYSGUN)
		ent->Damage( player, player, forward, "damage_hl2_physcannon_punt", 1.0f, INVALID_JOINT );
		return PRIMARY_PUNTED;
	}
	if ( IsItem( ent ) ) {
		static_cast<idItem *>( ent )->HL2Physics( true );		// D3HL2: Doom's pickups are punted too
	}
	if ( !CanPickup( ent ) ) {
		return PRIMARY_DRYFIRE;
	}
	if ( ent->IsType( idProjectile::Type ) ) {
		static_cast<idProjectile *>( ent )->HL2SetOwner( player );
	}

	// PuntVPhysics: ApplyForceCenter( forward * 15000 ) + ApplyForceOffset( forward * min( mass, 250 ) * 600, hit )
	if ( forward.z < 0.0f ) {
		forward.z *= -0.65f;
	}
	idPhysics *phys = ent->GetPhysics();
	int body = ( tr.c.id >= 0 && tr.c.id < phys->GetNumClipModels() ) ? tr.c.id : 0;
	float mass = Min( EntityMass( ent ), PHYSCANNON_MAXMASS );
	phys->ApplyImpulse( body, phys->GetAbsBounds( body ).GetCenter(), forward * 15000.0f * D3_MASS_PER_KG );
	phys->ApplyImpulse( body, tr.endpos, forward * mass * 600.0f * D3_MASS_PER_KG );
	phys->Activate();
	HL2ArmFirstImpact( ent );
	return PRIMARY_PUNTED;
}

/*
================
idHL2GravityGun::Secondary

called every frame while attack2 is held, until it returns PICKED_UP, DROPPED or TOO_HEAVY
================
*/
int idHL2GravityGun::Secondary( idPlayer *player ) {
	if ( Holding() ) {
		Drop();
		return SECONDARY_DROPPED;
	}

	trace_t tr;
	idEntity *ent = FindTarget( player, tr, Range() * 4.0f );
	if ( MegaTakes( ent ) && ( tr.endpos - player->firstPersonViewOrigin ).LengthFast() <= Range() ) {
		// AttachObject, mega: the monster becomes a ragdoll in the claws, held by the body nearest the hit
		const idVec3 hit = tr.endpos;
		ent = MegaKill( player, ent, player->firstPersonViewAxis[ 0 ] );
		idPhysics *phys = ent->GetPhysics();
		int best = 0;
		float bestDist = idMath::INFINITY;
		for ( int i = 0; i < phys->GetNumClipModels(); i++ ) {
			float d = ( phys->GetAbsBounds( i ).GetCenter() - hit ).LengthSqr();
			if ( d < bestDist ) {
				bestDist = d;
				best = i;
			}
		}
		held = ent;
		heldAxisValid = false;
		heldBody = best;
		holdDistance = Max( 24.0f + phys->GetAbsBounds( best ).GetRadius( phys->GetAbsBounds( best ).GetCenter() ), 48.0f );
		phys->Activate();
		return SECONDARY_PICKED_UP;
	}
	// the item being pulled stays the target while the button is held, wherever the view turns
	if ( pullItem.GetEntity() && gameLocal.time - pullTime <= 250 && IsItem( pullItem.GetEntity() ) ) {
		ent = pullItem.GetEntity();
	}
	if ( IsItem( ent ) ) {
		// a Doom pickup gets a rigid body (idItem::HL2Physics) and is dragged in as an object, around and off what
		// it lies on, until it touches the player and is taken (testers 2026-11-13: flown in by hand it stopped
		// short, and nothing came from a ledge); one the player can't use is then held as any object
		idItem *item = static_cast<idItem *>( ent );
		item->HL2Physics( true );
		idPhysics *phys = item->GetPhysics();
		const idBounds &playerBounds = player->GetPhysics()->GetAbsBounds();
		if ( playerBounds.Expand( 24.0f ).IntersectsBounds( phys->GetAbsBounds() ) ) {
			pullItem = NULL;
			if ( item->Pickup( player ) ) {
				return SECONDARY_ITEM_TAKEN;
			}
			// not needed (full health, full ammo): caught as any object below
		} else if ( phys->IsType( idPhysics_RigidBody::Type ) ) {
			// at the player's middle, speeding up to 900: HL2's pull of 4000 on a few kilograms
			idVec3 dir = playerBounds.GetCenter() - phys->GetAbsBounds().GetCenter();
			dir.Normalize();
			float speed = Max( phys->GetLinearVelocity() * dir, 150.0f );
			phys->SetLinearVelocity( dir * Min( speed + 3000.0f * MS2SEC( gameLocal.msec ), 900.0f ) );
			phys->Activate();
			pullItem = item;
			pullTime = gameLocal.time;
			return SECONDARY_ITEM_PULLING;
		}
	}
	if ( !ent || !CanPickup( ent ) ) {
		return SECONDARY_NOTHING;
	}
	if ( ent->IsType( idProjectile::Type ) ) {
		static_cast<idProjectile *>( ent )->HL2SetOwner( player );
	}
	float mass = EntityMass( ent );
	if ( mass > PHYSCANNON_MAXMASS && !mega ) {		// CBasePlayer::CanPickupObject( pTarget, 0, 0 ) for the mega gun
		return SECONDARY_TOO_HEAVY;
	}
	idPhysics *phys = ent->GetPhysics();
	idVec3 start = player->firstPersonViewOrigin;
	idVec3 center = phys->GetAbsBounds().GetCenter();

	if ( ( center - start ).Length() <= Range() ) {
		// AttachObject: held in front at the distance it was caught, at least past its own size
		held = ent;
		heldAxisValid = false;		// AttachEntity: the orientation it has now, relative to the player, is kept
		if ( HL2PropaneTank( ent ) ) {
			// ... unless the prop has preferred_carryangles: m_attachedAnglesPlayerSpace = those. The propane tank's
			// -90 0 0 lays its long axis (model Z, Doom's air tank's too) along the view, the valve toward the player
			heldAxisPlayer = idAngles( -90.0f, 0.0f, 0.0f ).ToMat3();
			heldAxisValid = true;
		}
		heldBody = ( tr.c.id >= 0 && tr.c.id < phys->GetNumClipModels() ) ? tr.c.id : 0;
		float radius = phys->GetAbsBounds().GetRadius( center );
		holdDistance = Max( 24.0f + radius, 48.0f );
		phys->Activate();
		return SECONDARY_PICKED_UP;
	}

	// pull toward the player: ApplyForceCenter( dir * 4000 ), weaker below 50 kg
	idVec3 pull = start - center;
	pull.Normalize();
	pull *= mega ? PHYSCANNON_MEGA_PULLFORCE : PHYSCANNON_PULLFORCE;
	if ( mass < 50.0f ) {
		pull *= ( mass + 0.5f ) / 50.0f;
	}
	phys->ApplyImpulse( 0, center, pull * D3_MASS_PER_KG );
	phys->Activate();
	return SECONDARY_PULLING;
}

void idHL2GravityGun::Drop( void ) {
	held = NULL;
}

// TraceLength: 850 for the mega gun
float idHL2GravityGun::Range( void ) const {
	return mega ? PHYSCANNON_MEGA_TRACELENGTH : PHYSCANNON_TRACELENGTH;
}

// the mega gun takes living monsters that can become ragdolls (CanBecomeRagdoll); Doom's bosses are out, as HL2's
// striders and gunships (EFL_NO_MEGAPHYSCANNON_RAGDOLL)
bool idHL2GravityGun::MegaTakes( idEntity *ent ) const {
	if ( !mega || !ent || !ent->IsType( idAI::Type ) ) {
		return false;
	}
	idAI *ai = static_cast<idAI *>( ent );
	if ( ai->health <= 0 || ai->IsHidden() || !idStr::Icmpn( ai->GetEntityDefName(), "monster_boss", 12 ) ) {
		return false;
	}
	return ai->GetAFPhysics()->GetNumBodies() > 0;
}

// CRagdollBoogie, SF_RAGDOLL_BOOGIE_ELECTRICAL for 3 s: a monster does it itself (idAI::HL2Boogie: kicks, sparks, arcs);
// another ragdoll gets the kicks and the sparks here (HL2 boogies any ragdoll the supercharged gun punts or throws)
void idHL2GravityGun::Boogie( idEntity *ent ) {
	if ( ent->IsType( idAI::Type ) ) {
		static_cast<idAI *>( ent )->HL2Boogie( 3000 );
		return;
	}
	if ( !ent->GetPhysics()->IsType( idPhysics_AF::Type ) ) {
		return;
	}
	boogieEnt = ent;
	boogieStart = boogieNext = gameLocal.time;
	boogieEnd = gameLocal.time + 3000;
}

// every 0.1..0.2 s each body a random kick of up to 150 u/s per axis; the electric sparks (hl2_boogie) on every body
void idHL2GravityGun::UpdateBoogie( void ) {
	idEntity *ent = boogieEnt.GetEntity();
	if ( !ent || gameLocal.time >= boogieEnd || !ent->GetPhysics()->IsType( idPhysics_AF::Type ) ) {
		boogieEnt = NULL;
		return;
	}
	idPhysics_AF *phys = static_cast<idPhysics_AF *>( ent->GetPhysics() );
	const idDeclParticle *sparks = static_cast<const idDeclParticle *>( declManager->FindType( DECL_PARTICLE, "hl2_boogie" ) );
	for ( int i = 0; i < phys->GetNumBodies(); i++ ) {
		if ( sparks ) {
			gameLocal.smokeParticles->EmitSmoke( sparks, boogieStart, ( i + 1 ) * 0.137f, phys->GetOrigin( i ), phys->GetAxis( i ) );
		}
	}
	if ( gameLocal.time < boogieNext ) {
		return;
	}
	for ( int i = 0; i < phys->GetNumBodies(); i++ ) {
		idVec3 kick( gameLocal.random.CRandomFloat(), gameLocal.random.CRandomFloat(), gameLocal.random.CRandomFloat() );
		phys->SetLinearVelocity( phys->GetLinearVelocity( i ) + kick * 150.0f, i );
	}
	phys->Activate();
	boogieNext = gameLocal.time + 100 + gameLocal.random.RandomInt( 101 );
}

// CreateServerRagdoll + TakeDamage( 10000, DMG_PHYSGUN | DMG_REMOVENORAGDOLL ): dead, a ragdoll at once, no gibs
idEntity *idHL2GravityGun::MegaKill( idPlayer *player, idEntity *ent, const idVec3 &dir ) {
	idAI *ai = static_cast<idAI *>( ent );
	ai->Damage( player, player, dir, "damage_hl2_megaphyscannon", 1.0f, INVALID_JOINT );
	if ( !ai->IsActiveAF() ) {
		ai->StartRagdoll();
	}
	return ai;
}

// PuntRagdoll: every body at its velocity plus forward * 1500 (a downward shot flattened), the electric boogie
void idHL2GravityGun::PuntRagdoll( idEntity *ent, idVec3 forward ) {
	if ( forward.z < 0.0f ) {
		forward.z *= -0.65f;
	}
	idPhysics *phys = ent->GetPhysics();
	for ( int i = 0; i < Max( 1, phys->GetNumClipModels() ); i++ ) {
		phys->SetLinearVelocity( phys->GetLinearVelocity( i ) + forward * 1500.0f, i );
	}
	phys->Activate();
	Boogie( ent );		// OnPhysGunPickup, PUNTED_BY_CANNON: electrical, 3 s
}

/*
================
idHL2GravityGun::ReadClawPoses

the view model's "prongs_shut" and "prongs_open" anims (HL2's prong_blend layer, tools/hl2_to_md5.py): the joints that
differ between them are the claws
================
*/
bool idHL2GravityGun::ReadClawPoses( idWeapon *weapon ) {
	idAnimator *animator = weapon->GetAnimator();
	const idDeclModelDef *modelDef = animator->ModelDef();
	if ( modelDef == clawModel ) {
		return numClawJoints > 0;
	}
	// another view model, or the gun drawn again: the claws start shut (Deploy / Holster close them)
	clawModel = modelDef;
	numClawJoints = 0;
	clawPos = clawDest = 0.0f;
	clawsOpen = false;
	clawChange = CLAWS_NONE;
	int shutNum = animator->GetAnim( "prongs_shut" ), openNum = animator->GetAnim( "prongs_open" );
	const idAnim *shut = shutNum ? animator->GetAnim( shutNum ) : NULL;
	const idAnim *open = openNum ? animator->GetAnim( openNum ) : NULL;
	if ( !shut || !open || !shut->MD5Anim( 0 ) || !open->MD5Anim( 0 ) ) {
		return false;
	}
	const int numJoints = animator->NumJoints();
	if ( shut->MD5Anim( 0 )->NumJoints() != numJoints || open->MD5Anim( 0 )->NumJoints() != numJoints ) {
		return false;
	}
	idList<idJointQuat> a, b;
	idList<int> index;
	a.SetNum( numJoints );
	b.SetNum( numJoints );
	index.SetNum( numJoints );
	for ( int i = 0; i < numJoints; i++ ) {
		index[ i ] = i;
	}
	shut->MD5Anim( 0 )->GetSingleFrame( 0, a.Ptr(), index.Ptr(), numJoints );
	open->MD5Anim( 0 )->GetSingleFrame( 0, b.Ptr(), index.Ptr(), numJoints );
	for ( int i = 0; i < numJoints && numClawJoints < MAX_CLAW_JOINTS; i++ ) {
		if ( a[ i ].t.Compare( b[ i ].t, 0.001f ) && a[ i ].q.Compare( b[ i ].q, 0.0001f ) ) {
			continue;
		}
		clawJoints[ numClawJoints ] = (jointHandle_t)i;
		clawShutQ[ numClawJoints ] = a[ i ].q;
		clawShutT[ numClawJoints ] = a[ i ].t;
		clawOpenQ[ numClawJoints ] = b[ i ].q;
		clawOpenT[ numClawJoints ] = b[ i ].t;
		numClawJoints++;
	}
	return numClawJoints > 0;
}

void idHL2GravityGun::OpenClaws( idWeapon *weapon ) {
	if ( clawsOpen ) {
		return;
	}
	weapon->StartSoundShader( declManager->FindSound( "hl2_weapon_physcannon_openclaws" ), SND_CHANNEL_ITEM, 0, false, NULL );
	clawDest = 1.0f;
	clawsOpen = true;
}

void idHL2GravityGun::CloseClaws( idWeapon *weapon ) {
	if ( !clawsOpen ) {
		return;
	}
	weapon->StartSoundShader( declManager->FindSound( "hl2_weapon_physcannon_closeclaws" ), SND_CHANNEL_ITEM, 0, false, NULL );
	clawDest = 0.0f;
	clawsOpen = false;
}

// after a punt or a throw: closed half a second later, no target check for a quarter (PuntVPhysics, LaunchObject)
void idHL2GravityGun::ClawsAfterPrimary( int result ) {
	if ( result != PRIMARY_DRYFIRE ) {
		clawChange = CLAWS_CLOSED;
		clawDebounce = gameLocal.time + 500;
		clawSuppress = gameLocal.time + 250;
	}
}

// nothing found: closed at once (OBJECT_NOT_FOUND); the open and the drop follow the held object in UpdateClaws
void idHL2GravityGun::ClawsAfterSecondary( int result ) {
	if ( result == SECONDARY_NOTHING ) {
		clawChange = CLAWS_NONE;
		clawDest = 0.0f;
		clawsOpen = false;
	}
}

/*
================
idHL2GravityGun::UpdateClaws

every frame while the gravity gun is out: CheckForTarget, the delayed state change of ItemPostFrame and the pose blend
of ItemPreFrame. Open on a loose object or a Doom pickup within 250, or while holding; closed half a second after
nothing is in reach
================
*/
void idHL2GravityGun::UpdateClaws( idPlayer *player, idWeapon *weapon ) {
	if ( !ReadClawPoses( weapon ) ) {
		return;
	}
	const bool holding = Holding();
	if ( holding || mega ) {
		// the mega gun's claws never close (CloseElements opens them)
		clawChange = CLAWS_NONE;
		OpenClaws( weapon );
	} else {
		if ( wasHolding ) {
			// DetachObject: closed shortly after the drop
			clawChange = CLAWS_CLOSED;
			clawDebounce = gameLocal.time + 100;
			clawSuppress = gameLocal.time + 250;
		}
		if ( clawSuppress <= gameLocal.time ) {
			trace_t tr;
			idEntity *ent = FindTarget( player, tr, PHYSCANNON_TRACELENGTH );
			if ( ent && ( CanPickup( ent ) || IsItem( ent ) ) && ( tr.endpos - player->firstPersonViewOrigin ).LengthFast() <= PHYSCANNON_TRACELENGTH ) {
				clawChange = CLAWS_NONE;
				OpenClaws( weapon );
			} else if ( clawDebounce < gameLocal.time && clawChange == CLAWS_NONE ) {
				clawChange = CLAWS_CLOSED;
				clawDebounce = gameLocal.time + 500;
			}
		}
		if ( clawDebounce < gameLocal.time && clawChange != CLAWS_NONE ) {
			if ( clawChange == CLAWS_OPEN ) {
				OpenClaws( weapon );
			} else {
				CloseClaws( weapon );
			}
			clawChange = CLAWS_NONE;
		}
	}
	wasHolding = holding;

	// UTIL_Approach by 0.1 a tick (66 ticks a second in HL2)
	const float step = 6.6f * MS2SEC( gameLocal.msec );
	if ( clawPos < clawDest ) {
		clawPos = Min( clawDest, clawPos + step );
	} else {
		clawPos = Max( clawDest, clawPos - step );
	}
	idAnimator *animator = weapon->GetAnimator();
	for ( int i = 0; i < numClawJoints; i++ ) {
		idQuat q;
		q.Slerp( clawShutQ[ i ], clawOpenQ[ i ], clawPos );
		animator->SetJointAxis( clawJoints[ i ], JOINTMOD_LOCAL_OVERRIDE, q.ToMat3() );
		animator->SetJointPos( clawJoints[ i ], JOINTMOD_LOCAL_OVERRIDE, clawShutT[ i ] * ( 1.0f - clawPos ) + clawOpenT[ i ] * clawPos );
	}
}

/*
================
idHL2GravityGun::Update

the grab controller: drive the held body toward the hold point, calm its spin; drop it when it is stuck
================
*/
void idHL2GravityGun::Update( idPlayer *player ) {
	idEntity *ent = held.GetEntity();
	if ( !ent ) {
		return;
	}
	if ( IsItem( ent ) ) {
		static_cast<idItem *>( ent )->HL2Physics( true );		// held: it must not go still at rest
	}
	if ( player->health <= 0 || ( ent->IsType( idAI::Type ) && static_cast<idAI *>( ent )->health > 0 ) ) {
		Drop();
		return;
	}
	idPhysics *phys = ent->GetPhysics();
	idVec3 target = player->firstPersonViewOrigin + player->firstPersonViewAxis[ 0 ] * holdDistance;
	idVec3 center = phys->GetAbsBounds( heldBody ).GetCenter();
	idVec3 delta = target - center;
	if ( delta.Length() > HOLD_LOSE_DISTANCE ) {
		Drop();
		return;
	}
	idVec3 vel = delta * HOLD_SPEED + player->GetPhysics()->GetLinearVelocity();
	if ( vel.Length() > HOLD_MAX_SPEED ) {
		vel *= HOLD_MAX_SPEED / vel.Length();
	}
	phys->SetLinearVelocity( vel, heldBody );

	// HL2 keeps the object turned as it was taken, relative to the player's yaw (TransformAnglesToPlayerSpace /
	// FromPlayerSpace with the player entity's transform, no pitch): it turns with the player. A ragdoll's body only
	// calms its spin
	const idMat3 yaw = idAngles( 0.0f, player->viewAngles.yaw, 0.0f ).ToMat3();
	const idMat3 axis = phys->GetAxis( heldBody );
	if ( !heldAxisValid ) {
		heldAxisPlayer = axis * yaw.Transpose();
		heldAxisValid = true;
	}
	if ( phys->IsType( idPhysics_RigidBody::Type ) ) {
		// the turn from where it is to where it should be, as an angular velocity reaching it in about 1 / HOLD_SPEED s
		const idMat3 want = heldAxisPlayer * yaw;
		idRotation turn = ( axis.Transpose() * want ).ToRotation();
		float angle = turn.GetAngle();
		if ( angle > 180.0f ) {
			angle -= 360.0f;
		}
		// idMat3::ToRotation turns the other way round from Doom's angular velocity (measured: the object spun away)
		idVec3 omega = turn.GetVec() * ( -DEG2RAD( angle ) * HOLD_SPEED );
		if ( omega.Length() > HOLD_MAX_ANGULAR ) {
			omega *= HOLD_MAX_ANGULAR / omega.Length();
		}
		static_cast<idPhysics_RigidBody *>( phys )->HL2SetWorldAngularVelocity( omega );
	} else {
		phys->SetAngularVelocity( phys->GetAngularVelocity( heldBody ) * 0.5f, heldBody );
	}
	phys->Activate();
}
