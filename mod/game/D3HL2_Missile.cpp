// D3HL2: Half-Life 2 RPG missile, see D3HL2_Missile.h

#include "sys/platform.h"
#include "Player.h"
#include "Weapon.h"
#include "Game_local.h"
#include "D3HL2_Missile.h"

CLASS_DECLARATION( idProjectile, idHL2Missile )
END_CLASS

idHL2Missile::idHL2Missile( void ) {
	launchDir.Zero();
	launchTime = 0;
	ignited = false;
	igniteTime = 0.3f;
	speed = 1500.0f;
	homing = 0.125f;
	igniteLightRadius.Zero();
}

void idHL2Missile::Spawn( void ) {
	igniteTime = spawnArgs.GetFloat( "ignite_time", "0.3" );
	speed = spawnArgs.GetFloat( "speed", "1500" );
	homing = spawnArgs.GetFloat( "homing", "0.125" );
}

void idHL2Missile::Save( idSaveGame *savefile ) const {
	savefile->WriteVec3( launchDir );
	savefile->WriteInt( launchTime );
	savefile->WriteBool( ignited );
	savefile->WriteFloat( igniteTime );
	savefile->WriteFloat( speed );
	savefile->WriteFloat( homing );
	savefile->WriteVec3( igniteLightRadius );
}

void idHL2Missile::Restore( idRestoreGame *savefile ) {
	savefile->ReadVec3( launchDir );
	savefile->ReadInt( launchTime );
	savefile->ReadBool( ignited );
	savefile->ReadFloat( igniteTime );
	savefile->ReadFloat( speed );
	savefile->ReadFloat( homing );
	savefile->ReadVec3( igniteLightRadius );
}

void idHL2Missile::Launch( const idVec3 &start, const idVec3 &dir, const idVec3 &pushVelocity, const float timeSinceFire, const float launchPower, const float dmgPower ) {
	idProjectile::Launch( start, dir, pushVelocity, timeSinceFire, launchPower, dmgPower );
	// idProjectile keeps only the speed of "velocity"; CMissile::Create adds world up to the forward speed
	physicsObj.SetLinearVelocity( dir * spawnArgs.GetFloat( "launch_speed", "300" ) + idVec3( 0, 0, spawnArgs.GetFloat( "launch_up", "128" ) ) );
	physicsObj.SetAxis( ModelAxis( dir ) );
	// CMissile::Spawn: MOVETYPE_FLYGRAVITY, the unlit w_missile_launch model, no sound, trail or light until
	// IgniteThink (idProjectile::Launch started snd_fly, smoke_fly and the light)
	physicsObj.SetGravity( idVec3( 0, 0, -spawnArgs.GetFloat( "launch_gravity", "600" ) ) );
	StopSound( SND_CHANNEL_BODY, false );
	smokeFlyTime = 0;
	igniteLightRadius = renderLight.lightRadius;
	renderLight.lightRadius.Zero();
	if ( lightDefHandle != -1 ) {
		gameRenderWorld->FreeLightDef( lightDefHandle );
		lightDefHandle = -1;
	}
	launchDir = dir;
	launchTime = gameLocal.time;
	ignited = false;
	if ( owner.GetEntity() && owner.GetEntity()->IsType( idPlayer::Type ) ) {
		idWeapon *weap = static_cast<idPlayer *>( owner.GetEntity() )->weapon.GetEntity();
		if ( weap ) {
			weap->SetHL2Missile( this );
		}
	}
}

// CMissile::IgniteThink: MOVETYPE_FLY at RPG_SPEED along the launch direction, the lit w_missile model (the
// motor flame, C_RocketTrail's muzzleflash sprites), Missile.Ignite (rocket1.wav, which starts with the motor
// catching and loops the burn), the smoke trail, a faint flash on the shooter's screen
void idHL2Missile::Ignite( void ) {
	ignited = true;
	physicsObj.SetGravity( vec3_origin );
	physicsObj.SetLinearVelocity( launchDir * speed );
	const char *lit = spawnArgs.GetString( "model_ignite" );
	if ( *lit ) {
		SetModel( lit );
	}
	StartSound( "snd_ignite", SND_CHANNEL_BODY, 0, false, NULL );
	const char *smokeName = spawnArgs.GetString( "smoke_ignite" );
	if ( *smokeName ) {
		smokeFly = static_cast<const idDeclParticle *>( declManager->FindType( DECL_PARTICLE, smokeName ) );
		smokeFlyTime = gameLocal.time;
	}
	renderLight.lightRadius = igniteLightRadius;
	idVec4 flash = spawnArgs.GetVec4( "ignite_flash", "0 0 0 0" );
	if ( flash.w > 0.0f && owner.GetEntity() && owner.GetEntity()->IsType( idPlayer::Type ) ) {
		static_cast<idPlayer *>( owner.GetEntity() )->playerView.Flash( flash, spawnArgs.GetInt( "ignite_flash_time", "100" ) );
	}
}

// Doom projectile models point along their z axis (idProjectile::Launch, idGuidedProjectile::Think)
idMat3 idHL2Missile::ModelAxis( const idVec3 &dir ) {
	idMat3 axis = dir.ToMat3();
	idVec3 tmp = axis[ 2 ];
	axis[ 2 ] = axis[ 0 ];
	axis[ 0 ] = -tmp;
	return axis;
}

// CMissile::ComputeActualDotPosition: the dot, or the laser line ahead of the missile while it is still
// nearer the shooter than the dot is, or within 512 of the dot
bool idHL2Missile::SeekPos( idVec3 &out ) const {
	if ( !owner.GetEntity() || !owner.GetEntity()->IsType( idPlayer::Type ) ) {
		return false;
	}
	idWeapon *weap = static_cast<idPlayer *>( owner.GetEntity() )->weapon.GetEntity();
	idVec3 laserStart, dot;
	if ( !weap || !weap->GetHL2Laser( laserStart, dot ) ) {
		return false;
	}
	idVec3 laserDir = dot - laserStart;
	float laserLength = laserDir.Normalize();
	const idVec3 &pos = physicsObj.GetOrigin();
	float missileLength = ( pos - laserStart ).Length();
	float targetLength = ( pos - dot ).Length();
	if ( missileLength < laserLength || targetLength <= 512.0f ) {
		// UTIL_PointOnLineNearestPoint clamps to the segment
		float along = idMath::ClampFloat( 0.0f, laserLength, ( pos - laserStart ) * laserDir );
		out = laserStart + laserDir * along + laserDir * 256.0f;
	} else {
		out = dot;
	}
	return true;
}

void idHL2Missile::Think( void ) {
	if ( state == LAUNCHED ) {
		if ( !ignited && gameLocal.time >= launchTime + SEC2MS( igniteTime ) ) {
			Ignite();
		}
		if ( ignited ) {
			idVec3 vel = physicsObj.GetLinearVelocity();
			float curSpeed = vel.Normalize();
			idVec3 seek;
			if ( curSpeed > 0.0f && SeekPos( seek ) ) {
				idVec3 toTarget = seek - physicsObj.GetOrigin();
				if ( toTarget.Normalize() > 0.0f ) {
					// SeekThink runs every server tick (SetNextThink( gpGlobals->curtime ), 66.67 Hz): homing per
					// 0.015 s, scaled to this frame
					float frac = 1.0f - idMath::Pow( 1.0f - homing, MS2SEC( gameLocal.msec ) / 0.015f );
					idVec3 dir = toTarget * frac + vel * ( 1.0f - frac );
					if ( dir.Normalize() < 1e-3f ) {
						dir = toTarget;
					}
					vel = dir;
				}
			}
			physicsObj.SetLinearVelocity( vel * curSpeed );
			physicsObj.SetAxis( ModelAxis( vel ) );
		}
	}
	idProjectile::Think();
}
