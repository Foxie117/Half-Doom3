// D3HL2: Half-Life 2 crossbow bolt, see D3HL2_CrossbowBolt.h

#include "sys/platform.h"

#include "gamesys/SysCvar.h"
#include "physics/Physics_AF.h"
#include "Actor.h"
#include "AFEntity.h"
#include "Moveable.h"
#include "WorldSpawn.h"
#include "D3HL2_Missile.h"

#include "D3HL2_CrossbowBolt.h"

CLASS_DECLARATION( idProjectile, idHL2CrossbowBolt )
END_CLASS

idHL2CrossbowBolt::idHL2CrossbowBolt( void ) {
	reflectPending = false;
	reflectVelocity.Zero();
}

void idHL2CrossbowBolt::Save( idSaveGame *savefile ) const {
	savefile->WriteBool( reflectPending );
	savefile->WriteVec3( reflectVelocity );
}

void idHL2CrossbowBolt::Restore( idRestoreGame *savefile ) {
	savefile->ReadBool( reflectPending );
	savefile->ReadVec3( reflectVelocity );
}

void idHL2CrossbowBolt::Think( void ) {
	if ( reflectPending ) {
		reflectPending = false;
		physicsObj.SetLinearVelocity( reflectVelocity );
		physicsObj.SetGravity( gameLocal.GetGravity() );		// SetGravity( 1.0f ): start to sink faster
	}
	idProjectile::Think();
	if ( state == LAUNCHED ) {
		idVec3 dir = physicsObj.GetLinearVelocity();
		if ( dir.Normalize() > 1.0f ) {
			physicsObj.SetAxis( idHL2Missile::ModelAxis( dir ) );
		}
	}
}

// what a bolt stays in: the world and what stands like it, as doors and movers (HL2: MOVETYPE_NONE and pushers)
static bool HL2BoltSolid( idEntity *ent ) {
	if ( !ent ) {
		return false;
	}
	return ent == gameLocal.world || ( !ent->fl.takedamage && !ent->IsType( idActor::Type ) &&
		!ent->IsType( idAFAttachment::Type ) && !ent->IsType( idMoveable::Type ) );
}

// the bolt in the surface it hit; the model's pivot is 8 units back from its tip (CreateCrossbowBolt). HL2 keeps it
// for good in single player (FTENT_NEVERDIE; the stuck bolts went after 2 s here, user 2026-11-16: "didn't see the
// bolts' model work"); seconds 0 keeps it, the oldest of more than HL2_MAX_STUCK_BOLTS going
static const int HL2_MAX_STUCK_BOLTS = 64;
static idList< idEntityPtr<idEntity> > hl2StuckBolts;

void idHL2CrossbowBolt::Stick( const idVec3 &wall, const idVec3 &dir, float seconds ) {
	idDict args;
	args.Set( "classname", "func_static" );
	args.Set( "model", spawnArgs.GetString( "model" ) );
	args.Set( "noclipmodel", "1" );
	args.Set( "solid", "0" );
	args.SetVector( "origin", wall - dir * 8.0f );
	idEntity *ent = NULL;
	gameLocal.SpawnEntityDef( args, &ent );
	if ( ent ) {
		ent->SetAxis( idHL2Missile::ModelAxis( dir ) );
		if ( seconds > 0.0f ) {
			ent->PostEventSec( &EV_Remove, seconds );
		} else {
			for ( int i = hl2StuckBolts.Num() - 1; i >= 0; i-- ) {
				if ( !hl2StuckBolts[ i ].GetEntity() ) {
					hl2StuckBolts.RemoveIndex( i );		// gone with an earlier level, or removed
				}
			}
			while ( hl2StuckBolts.Num() >= HL2_MAX_STUCK_BOLTS ) {
				hl2StuckBolts[ 0 ].GetEntity()->PostEventMS( &EV_Remove, 0 );
				hl2StuckBolts.RemoveIndex( 0 );
			}
			idEntityPtr<idEntity> p;
			p = ent;
			hl2StuckBolts.Append( p );
		}
	}
}

// BoltTouch: a wall within 128 units behind the hit; StickRagdollNow: the body is pulled to the bolt
void idHL2CrossbowBolt::Pin( idActor *actor, const idVec3 &point, const idVec3 &dir ) {
	trace_t tr;
	gameLocal.clip.TracePoint( tr, point, point + dir * 128.0f, MASK_SOLID, actor );
	if ( tr.fraction >= 1.0f || !HL2BoltSolid( gameLocal.entities[ tr.c.entityNum ] ) ) {
		return;
	}
	Stick( tr.endpos, dir, spawnArgs.GetFloat( "pin_time", "60" ) );
	if ( actor->health > 0 || !actor->GetPhysics()->IsType( idPhysics_AF::Type ) ) {
		return;
	}
	idPhysics_AF *af = static_cast<idPhysics_AF *>( actor->GetPhysics() );
	idAFBody *nearest = NULL;
	float best = idMath::INFINITY;
	for ( int i = 0; i < af->GetNumBodies(); i++ ) {
		idAFBody *body = af->GetBody( i );
		const float d = ( body->GetWorldOrigin() - point ).LengthSqr();
		if ( d < best ) {
			best = d;
			nearest = body;
		}
	}
	if ( !nearest ) {
		return;
	}
	idAFConstraint_Spring *spring = new idAFConstraint_Spring( va( "hl2_bolt_pin%d", gameLocal.time ), nearest, NULL );	// a body can take several
	spring->SetAnchor( nearest->GetWorldOrigin(), tr.endpos - dir * 8.0f );
	spring->SetSpring( spawnArgs.GetFloat( "pin_spring", "6000" ), spawnArgs.GetFloat( "pin_spring", "6000" ), 60.0f, 0.0f );
	af->AddConstraint( spring );
	af->Activate();
	actor->StartSoundShader( declManager->FindSound( "hl2_weapon_crossbow_boltskewer" ), SND_CHANNEL_ANY, 0, false, NULL );
}

bool idHL2CrossbowBolt::Collide( const trace_t &collision, const idVec3 &velocity ) {
	if ( state == EXPLODED || state == FIZZLED || gameLocal.isClient ) {
		return idProjectile::Collide( collision, velocity );
	}
	idEntity *ent = gameLocal.entities[ collision.c.entityNum ];
	if ( ent && ent->IsType( idAFAttachment::Type ) ) {
		ent = static_cast<idAFAttachment *>( ent )->GetBody();
	}
	idVec3 dir = velocity;
	const float speed = dir.Normalize();
	const idVec3 point = collision.endpos;
	const bool noImpact = collision.c.material && ( collision.c.material->GetSurfaceFlags() & SURF_NOIMPACT );
	const bool world = HL2BoltSolid( ent );

	if ( world && !noImpact ) {
		// glance off a shallow hit
		const float hitDot = collision.c.normal * -dir;
		if ( hitDot < 0.5f && speed > 100.0f ) {
			StartSound( "snd_ricochet", SND_CHANNEL_ITEM, 0, true, NULL );
			reflectVelocity = ( collision.c.normal * ( 2.0f * hitDot ) + dir ) * speed * 0.75f;
			reflectPending = true;
			return false;
		}
	}

	const bool stopped = idProjectile::Collide( collision, velocity );
	if ( world && !noImpact ) {
		Stick( point, dir, spawnArgs.GetFloat( "stuck_time", "0" ) );
	} else if ( ent && ent->IsType( idActor::Type ) ) {
		Pin( static_cast<idActor *>( ent ), point, dir );
	}
	return stopped;
}
