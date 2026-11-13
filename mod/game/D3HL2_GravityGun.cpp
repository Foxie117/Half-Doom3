// D3HL2: Half-Life 2 gravity gun, see D3HL2_GravityGun.h

#include "sys/platform.h"
#include "gamesys/SysCvar.h"
#include "ai/AI.h"
#include "Player.h"
#include "Moveable.h"
#include "Item.h"
#include "Projectile.h"
#include "AFEntity.h"
#include "WorldSpawn.h"
#include "Game_local.h"
#include "D3HL2_GravityGun.h"

static const float	PHYSCANNON_TRACELENGTH	= 250.0f;	// physcannon_tracelength
static const float	PHYSCANNON_MAXMASS		= 250.0f;	// physcannon_maxmass
static const float	PHYSCANNON_MAXFORCE		= 1500.0f;	// physcannon_maxforce
static const float	PHYSCANNON_MINFORCE		= 700.0f;	// physcannon_minforce
static const float	PHYSCANNON_PULLFORCE	= 4000.0f;	// physcannon_pullforce
static const float	PHYSCANNON_CONE			= 0.97f;	// physcannon_cone
// Doom 3 masses are about ten times HL2's kilograms (coke can 35, chair 260, exploding barrel 918; HL2's
// oil drum is ~100 kg): masses here are HL2 kg = Doom mass / 10, and impulses (HL2 kg * units/s) are scaled
// back up so the velocities come out as in HL2
static const float	D3_MASS_PER_KG			= 10.0f;
static const float	HOLD_SPEED				= 10.0f;	// grab controller: 1/s toward the hold point
static const float	HOLD_MAX_SPEED			= 1500.0f;
static const float	HOLD_LOSE_DISTANCE		= 128.0f;	// beyond this from the hold point the object drops

idHL2GravityGun::idHL2GravityGun( void ) {
	heldBody = 0;
	holdDistance = 0.0f;
	effectPos.Zero();
	pullTime = 0;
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
}

float idHL2GravityGun::EntityMass( idEntity *ent ) {
	idPhysics *phys = ent->GetPhysics();
	float mass = 0.0f;
	for ( int i = 0; i < phys->GetNumClipModels(); i++ ) {
		mass += phys->GetMass( i );
	}
	return ( mass > 0.0f ? mass : phys->GetMass() ) / D3_MASS_PER_KG;
}

// CanPickupObject: loose physics objects and corpses, not living creatures, not too heavy
bool idHL2GravityGun::CanPickup( idEntity *ent ) const {
	if ( !ent || ent == gameLocal.world || ent->IsType( idPlayer::Type ) ) {
		return false;
	}
	if ( ent->IsType( idAI::Type ) ) {
		return static_cast<idAI *>( ent )->health <= 0 && ent->GetPhysics()->IsType( idPhysics_AF::Type );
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
	if ( ent && ( CanPickup( ent ) || ( ent->IsType( idAI::Type ) && static_cast<idAI *>( ent )->health > 0 ) ) ) {
		return ent;
	}

	idEntity *best = NULL;
	float bestDot = PHYSCANNON_CONE;
	idEntity *list[ MAX_GENTITIES ];
	idBounds box( start );
	// FindObjectInCone searches as far as the trace (4x for the pull): at 250 Doom's pickups, which the trace can't hit
	// (trigger contents), were out of the pull's reach (testers 2026-11-13)
	box.ExpandSelf( range );
	int n = gameLocal.clip.EntitiesTouchingBounds( box, -1, list, MAX_GENTITIES );
	for ( int i = 0; i < n; i++ ) {
		if ( !CanPickup( list[ i ] ) && !IsItem( list[ i ] ) ) {
			continue;
		}
		idVec3 to = list[ i ]->GetPhysics()->GetAbsBounds().GetCenter() - start;
		if ( to.Normalize() > range ) {
			continue;
		}
		float dot = to * forward;
		if ( dot > bestDot ) {
			trace_t vis;
			gameLocal.clip.TracePoint( vis, start, list[ i ]->GetPhysics()->GetAbsBounds().GetCenter(), MASK_SOLID, player );
			if ( vis.fraction >= 1.0f || gameLocal.entities[ vis.c.entityNum ] == list[ i ] ) {
				best = list[ i ];
				bestDot = dot;
			}
		}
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
		idPhysics *phys = ent->GetPhysics();
		for ( int i = 0; i < Max( 1, phys->GetNumClipModels() ); i++ ) {
			phys->SetLinearVelocity( phys->GetLinearVelocity( i ) + forward * force, i );
		}
		phys->Activate();
		return PRIMARY_LAUNCHED;
	}

	trace_t tr;
	idEntity *ent = FindTarget( player, tr, PHYSCANNON_TRACELENGTH );
	if ( !ent ) {
		return PRIMARY_DRYFIRE;
	}
	effectPos = tr.endpos;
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
	idEntity *ent = FindTarget( player, tr, PHYSCANNON_TRACELENGTH * 4.0f );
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
	if ( mass > PHYSCANNON_MAXMASS ) {
		return SECONDARY_TOO_HEAVY;
	}
	idPhysics *phys = ent->GetPhysics();
	idVec3 start = player->firstPersonViewOrigin;
	idVec3 center = phys->GetAbsBounds().GetCenter();

	if ( ( center - start ).Length() <= PHYSCANNON_TRACELENGTH ) {
		// AttachObject: held in front at the distance it was caught, at least past its own size
		held = ent;
		heldBody = ( tr.c.id >= 0 && tr.c.id < phys->GetNumClipModels() ) ? tr.c.id : 0;
		float radius = phys->GetAbsBounds().GetRadius( center );
		holdDistance = Max( 24.0f + radius, 48.0f );
		phys->Activate();
		return SECONDARY_PICKED_UP;
	}

	// pull toward the player: ApplyForceCenter( dir * 4000 ), weaker below 50 kg
	idVec3 pull = start - center;
	pull.Normalize();
	pull *= PHYSCANNON_PULLFORCE;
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
	phys->SetAngularVelocity( phys->GetAngularVelocity( heldBody ) * 0.5f, heldBody );
	phys->Activate();
}
