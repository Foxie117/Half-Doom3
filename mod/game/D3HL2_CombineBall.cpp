// D3HL2: Half-Life 2 AR2 energy ball, see D3HL2_CombineBall.h

#include "sys/platform.h"
#include "Player.h"
#include "ai/AI.h"
#include "Game_local.h"
#include "D3HL2_Missile.h"
#include "D3HL2_CombineBall.h"

CLASS_DECLARATION( idProjectile, idHL2CombineBall )
END_CLASS

idHL2CombineBall::idHL2CombineBall( void ) {
	speed = 1000.0f;
	struckEntity = false;
	lastBounceTime = 0;
	deflectPending = false;
}

void idHL2CombineBall::Spawn( void ) {
	speed = spawnArgs.GetVector( "velocity", "1000 0 0" ).Length();
}

void idHL2CombineBall::Save( idSaveGame *savefile ) const {
	savefile->WriteFloat( speed );
	savefile->WriteBool( struckEntity );
	savefile->WriteInt( lastBounceTime );
	savefile->WriteBool( deflectPending );
}

void idHL2CombineBall::Restore( idRestoreGame *savefile ) {
	savefile->ReadFloat( speed );
	savefile->ReadBool( struckEntity );
	savefile->ReadInt( lastBounceTime );
	savefile->ReadBool( deflectPending );
}

void idHL2CombineBall::Think( void ) {
	if ( state == LAUNCHED ) {
		if ( deflectPending ) {
			deflectPending = false;
			Deflect();
		}
		// "make sure we don't slow down"; the sprite model's z axis along the flight
		idVec3 dir = physicsObj.GetLinearVelocity();
		if ( dir.Normalize() > 1.0f ) {
			physicsObj.SetLinearVelocity( dir * speed );
			physicsObj.SetAngularVelocity( vec3_origin );
			physicsObj.SetAxis( idHL2Missile::ModelAxis( dir ) );
		}
	}
	idProjectile::Think();
}

bool idHL2CombineBall::Collide( const trace_t &collision, const idVec3 &velocity ) {
	if ( state == EXPLODED || state == FIZZLED || gameLocal.isClient ) {
		return idProjectile::Collide( collision, velocity );
	}
	idEntity *ent = gameLocal.entities[ collision.c.entityNum ];
	if ( ent && ent->IsType( idAFAttachment::Type ) ) {
		ent = static_cast<idAFAttachment *>( ent )->GetBody();
	}
	if ( ent && ent->IsType( idActor::Type ) && !ent->IsType( idPlayer::Type ) ) {
		idActor *actor = static_cast<idActor *>( ent );
		if ( actor->health > 0 ) {
			if ( actor->spawnArgs.GetBool( "hl2_ball_explode" ) || !idStr::Icmpn( actor->GetEntityDefName(), "monster_boss_", 13 ) ) {
				SetOrigin( collision.endpos );
				Explode( collision, NULL );
				return true;
			}
			idVec3 dir = velocity;
			dir.Normalize();
			Dissolve( actor, collision, dir );
		}
		return false;		// bounce on through
	}
	// the world and props: bounce (idProjectile: the bounce sound, "push"), steer after the physics bounced
	if ( gameLocal.time - lastBounceTime >= 250 ) {
		lastBounceTime = gameLocal.time;
		deflectPending = true;
	}
	return idProjectile::Collide( collision, velocity );
}

// DissolveEntity: the NPC dies at once and dissolves
void idHL2CombineBall::Dissolve( idActor *actor, const trace_t &collision, const idVec3 &dir ) {
	const char *damageDefName = spawnArgs.GetString( "def_damage" );
	const idDict *damageDef = gameLocal.FindEntityDefDict( damageDefName, false );
	if ( !damageDef ) {
		return;
	}
	StartSound( "snd_kill", SND_CHANNEL_ITEM, 0, false, NULL );		// NPC_CombineBall.KillImpact
	// the body burns away from the hit on (below); monster_base::state_Dead would only burn it once the
	// ragdoll has settled, and burning again there would restart the effect: no "burnaway" for it, it just
	// removes the body 3 s after the death
	actor->spawnArgs.SetFloat( "burnaway", 0.0f );
	int damage = damageDef->GetInt( "damage", "1000" );
	float scale = idMath::ClampFloat( 1.0f, 100.0f, ( actor->health + 1.0f ) / Max( damage, 1 ) );
	if ( owner.GetEntity() && owner.GetEntity()->IsType( idPlayer::Type ) ) {
		static_cast<idPlayer *>( owner.GetEntity() )->AddProjectileHits( 1 );
	}
	actor->Damage( this, owner.GetEntity(), dir, damageDefName, scale, CLIPMODEL_ID_TO_JOINT_HANDLE( collision.c.id ) );
	if ( actor->health <= 0 ) {
		struckEntity = true;
		// the dissolving body drifts instead of dropping
		actor->GetPhysics()->SetGravity( gameLocal.GetGravity() * spawnArgs.GetFloat( "dissolve_gravity", "0.1" ) );
		if ( actor->IsType( idAI::Type ) ) {
			// idAI's preBurn / burn events (AI_events.cpp; const globals there, so found by name)
			actor->ProcessEvent( idEventDef::FindEvent( "preBurn" ) );
			actor->ProcessEvent( idEventDef::FindEvent( "burn" ) );
			actor->StartSound( "snd_burn", SND_CHANNEL_BODY, 0, false, NULL );
			// the floating body never settles, so monster_base::state_Dead would never get to remove it
			actor->PostEventSec( &EV_Remove, spawnArgs.GetFloat( "dissolve_time", "3.5" ) );
		}
	}
}

// IsAttractiveTarget: a living, visible enemy of the shooter
bool idHL2CombineBall::IsAttractiveTarget( idActor *actor ) const {
	if ( actor->health <= 0 || actor->IsHidden() || actor->IsType( idPlayer::Type ) ) {
		return false;
	}
	idEntity *shooter = owner.GetEntity();
	if ( shooter && shooter->IsType( idActor::Type ) && static_cast<idActor *>( shooter )->team == actor->team ) {
		return false;
	}
	trace_t tr;
	idVec3 center = actor->GetPhysics()->GetAbsBounds().GetCenter();
	gameLocal.clip.TracePoint( tr, physicsObj.GetOrigin(), center, MASK_SOLID, this );
	return tr.fraction >= 1.0f || gameLocal.entities[ tr.c.entityNum ] == actor;
}

// DeflectTowardEnemy: the nearest target in front within sk_combine_ball_search_radius 512 once the ball has
// killed, else the nearest within 15 degrees (0.966) of the new direction along 2048 units
void idHL2CombineBall::Deflect( void ) {
	idVec3 dir = physicsObj.GetLinearVelocity();
	if ( dir.Normalize() < 1.0f ) {
		return;
	}
	const idVec3 &start = physicsObj.GetOrigin();
	idActor *best = NULL;
	float bestDist = idMath::INFINITY;
	for ( idEntity *ent = gameLocal.spawnedEntities.Next(); ent != NULL; ent = ent->spawnNode.Next() ) {
		if ( !ent->IsType( idAI::Type ) ) {
			continue;
		}
		idActor *actor = static_cast<idActor *>( ent );
		idVec3 delta = actor->GetPhysics()->GetAbsBounds().GetCenter() - start;
		float dist = delta.Normalize();
		if ( struckEntity ) {
			if ( dist > 512.0f || delta * dir <= 0.0f ) {
				continue;
			}
		} else if ( dist > 2048.0f + 256.0f || delta * dir <= 0.966f ) {
			continue;
		}
		if ( dist < bestDist && IsAttractiveTarget( actor ) ) {
			best = actor;
			bestDist = dist;
		}
	}
	if ( best ) {
		idVec3 to = best->GetPhysics()->GetAbsBounds().GetCenter() - start;
		to.Normalize();
		physicsObj.SetLinearVelocity( to * speed );
	}
}
