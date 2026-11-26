/*
===========================================================================

Doom 3 GPL Source Code
Copyright (C) 1999-2011 id Software LLC, a ZeniMax Media company.

This file is part of the Doom 3 GPL Source Code ("Doom 3 Source Code").

Doom 3 Source Code is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

Doom 3 Source Code is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Doom 3 Source Code.  If not, see <http://www.gnu.org/licenses/>.

In addition, the Doom 3 Source Code is also subject to certain additional terms. You should have received a copy of these additional terms immediately following the terms and conditions of the GNU General Public License which accompanied the Doom 3 Source Code.  If not, please request a copy in writing from id Software at the address below.

If you have questions concerning this license or the applicable additional terms, you may contact in writing id Software LLC, c/o ZeniMax Media Inc., Suite 120, Rockville, Maryland 20850 USA.

===========================================================================
*/

#include "sys/platform.h"
#include "framework/DeclEntityDef.h"
#include "framework/DeclSkin.h"
#include "renderer/ModelManager.h"	// D3HL2: RPG laser dot
#include "D3HL2_Missile.h"

#include "gamesys/SysCvar.h"
#include "ai/AI.h"
#include "Player.h"
#include "Trigger.h"
#include "SmokeParticles.h"
#include "Light.h"			// D3HL2: the view model's minimum light
#include "WorldSpawn.h"

#include "Weapon.h"

/***********************************************************************

  idWeapon

***********************************************************************/

//
// event defs
//
const idEventDef EV_Weapon_Clear( "<clear>" );
const idEventDef EV_Weapon_GetOwner( "getOwner", NULL, 'e' );
const idEventDef EV_Weapon_Next( "nextWeapon" );
const idEventDef EV_Weapon_State( "weaponState", "sd" );
const idEventDef EV_Weapon_UseAmmo( "useAmmo", "d" );
const idEventDef EV_Weapon_AddToClip( "addToClip", "d" );
const idEventDef EV_Weapon_AmmoInClip( "ammoInClip", NULL, 'f' );
const idEventDef EV_Weapon_AmmoAvailable( "ammoAvailable", NULL, 'f' );
const idEventDef EV_Weapon_TotalAmmoCount( "totalAmmoCount", NULL, 'f' );
const idEventDef EV_Weapon_ClipSize( "clipSize", NULL, 'f' );
const idEventDef EV_Weapon_WeaponOutOfAmmo( "weaponOutOfAmmo" );
const idEventDef EV_Weapon_WeaponReady( "weaponReady" );
const idEventDef EV_Weapon_WeaponReloading( "weaponReloading" );
const idEventDef EV_Weapon_WeaponHolstered( "weaponHolstered" );
const idEventDef EV_Weapon_WeaponRising( "weaponRising" );
const idEventDef EV_Weapon_WeaponLowering( "weaponLowering" );
const idEventDef EV_Weapon_Flashlight( "flashlight", "d" );
const idEventDef EV_Weapon_LaunchProjectiles( "launchProjectiles", "dffff" );
const idEventDef EV_Weapon_CreateProjectile( "createProjectile", NULL, 'e' );
const idEventDef EV_Weapon_EjectBrass( "ejectBrass" );
const idEventDef EV_Weapon_Melee( "melee", NULL, 'd' );
const idEventDef EV_Weapon_GetWorldModel( "getWorldModel", NULL, 'e' );
const idEventDef EV_Weapon_AllowDrop( "allowDrop", "d" );
const idEventDef EV_Weapon_AutoReload( "autoReload", NULL, 'f' );
const idEventDef EV_Weapon_NetReload( "netReload" );
const idEventDef EV_Weapon_IsInvisible( "isInvisible", NULL, 'f' );
const idEventDef EV_Weapon_NetEndReload( "netEndReload" );
// D3HL2
const idEventDef EV_Weapon_HL2AmmoCount( "hl2AmmoCount", "s", 'f' );
const idEventDef EV_Weapon_HL2UseAmmo( "hl2UseAmmo", "sd" );
const idEventDef EV_Weapon_LaunchHL2Projectile( "launchHL2Projectile", "sff", 'e' );
const idEventDef EV_Weapon_HL2OwnerCrouched( "hl2OwnerCrouched", NULL, 'd' );
const idEventDef EV_Weapon_HL2Zoom( "hl2Zoom", "ff" );
const idEventDef EV_Weapon_HL2Laser( "hl2Laser", "d" );
const idEventDef EV_Weapon_HL2Charger( "hl2Charger", "d" );
/*
================
HL2LightAt

D3HL2: a rough brightness of the map's lights at a point: falloff of point and projected lights, their current colour;
no shadows, no light textures
================
*/
static float HL2LightAt( const idVec3 &point ) {
	float sum = 0.0f;
	for ( idEntity *ent = gameLocal.spawnedEntities.Next(); ent != NULL; ent = ent->spawnNode.Next() ) {
		if ( !ent->IsType( idLight::Type ) ) {
			continue;
		}
		const renderLight_t &rl = static_cast<idLight *>( ent )->HL2RenderLight();
		float bright = Max( rl.shaderParms[ SHADERPARM_RED ], Max( rl.shaderParms[ SHADERPARM_GREEN ], rl.shaderParms[ SHADERPARM_BLUE ] ) );
		if ( bright <= 0.0f || rl.parallel ) {
			continue;
		}
		const idVec3 local = ( point - rl.origin ) * rl.axis.Transpose();
		float f = 0.0f;
		if ( rl.pointLight ) {
			if ( rl.lightRadius.x <= 0.0f || rl.lightRadius.y <= 0.0f || rl.lightRadius.z <= 0.0f ) {
				continue;
			}
			const idVec3 n( local.x / rl.lightRadius.x, local.y / rl.lightRadius.y, local.z / rl.lightRadius.z );
			f = 1.0f - n.Length();
		} else {
			// the frustum: target is the axis, right and up its half widths at the target's distance
			const float tl = rl.target.Length(), rl2 = rl.right.LengthSqr(), ul2 = rl.up.LengthSqr();
			if ( tl <= 0.0f || rl2 <= 0.0f || ul2 <= 0.0f ) {
				continue;
			}
			const float d = ( local * rl.target ) / ( tl * tl );
			if ( d <= 0.0f || d >= 1.0f ) {
				continue;
			}
			const float u = idMath::Fabs( ( local * rl.right ) / rl2 ) / d;
			const float w = idMath::Fabs( ( local * rl.up ) / ul2 ) / d;
			f = ( 1.0f - d ) * ( 1.0f - Max( u, w ) );
		}
		if ( f > 0.0f ) {
			sum += bright * f;
		}
	}
	return sum;
}

/*
================
idWeapon::HL2UpdateMinLight

D3HL2: HL2 view models are never black (their light comes from the world's ambient cube); Doom has no ambient light, so
the hl2_* materials add their own texture times shaderParm10, more where the lights around the player are weak
================
*/
void idWeapon::HL2UpdateMinLight( void ) {
	if ( owner == NULL || owner != gameLocal.GetLocalPlayer() ) {
		return;
	}
	const float light = HL2LightAt( owner->firstPersonViewOrigin );
	const float target = g_hl2ViewModelMinLight.GetFloat() * idMath::ClampFloat( 0.0f, 1.0f, 1.0f - light / 0.6f );
	// eased over about half a second, so passing a lamp doesn't flicker
	hl2MinLight += ( target - hl2MinLight ) * Min( 1.0f, MS2SEC( gameLocal.msec ) * 4.0f );
	renderEntity.shaderParms[ 10 ] = hl2MinLight;
}

// D3HL2: HL2's bullet spread: a square cone with two random values summed per axis, so shots gather at the centre.
// Doom's is an even random angle in a circle
static idVec3 HL2SpreadDir( const idMat3 &axis, float spreadRad ) {
	float size = idMath::Sin( spreadRad );
	float x = ( gameLocal.random.RandomFloat() + gameLocal.random.RandomFloat() - 1.0f ) * size;
	float y = ( gameLocal.random.RandomFloat() + gameLocal.random.RandomFloat() - 1.0f ) * size;
	idVec3 dir = axis[ 0 ] + axis[ 2 ] * y - axis[ 1 ] * x;
	dir.Normalize();
	return dir;
}

const idEventDef EV_Weapon_HL2Lowered( "hl2Lowered", NULL, 'd' );
const idEventDef EV_Weapon_HL2MissileAlive( "hl2MissileAlive", NULL, 'd' );
const idEventDef EV_Weapon_HL2PhysPrimary( "hl2PhysPrimary", NULL, 'd' );
const idEventDef EV_Weapon_HL2PhysSecondary( "hl2PhysSecondary", NULL, 'd' );
const idEventDef EV_Weapon_HL2PhysHolding( "hl2PhysHolding", NULL, 'd' );
const idEventDef EV_Weapon_HL2PhysDrop( "hl2PhysDrop" );

//
// class def
//
CLASS_DECLARATION( idAnimatedEntity, idWeapon )
	EVENT( EV_Weapon_Clear,						idWeapon::Event_Clear )
	EVENT( EV_Weapon_GetOwner,					idWeapon::Event_GetOwner )
	EVENT( EV_Weapon_State,						idWeapon::Event_WeaponState )
	EVENT( EV_Weapon_WeaponReady,				idWeapon::Event_WeaponReady )
	EVENT( EV_Weapon_WeaponOutOfAmmo,			idWeapon::Event_WeaponOutOfAmmo )
	EVENT( EV_Weapon_WeaponReloading,			idWeapon::Event_WeaponReloading )
	EVENT( EV_Weapon_WeaponHolstered,			idWeapon::Event_WeaponHolstered )
	EVENT( EV_Weapon_WeaponRising,				idWeapon::Event_WeaponRising )
	EVENT( EV_Weapon_WeaponLowering,			idWeapon::Event_WeaponLowering )
	EVENT( EV_Weapon_UseAmmo,					idWeapon::Event_UseAmmo )
	EVENT( EV_Weapon_AddToClip,					idWeapon::Event_AddToClip )
	EVENT( EV_Weapon_AmmoInClip,				idWeapon::Event_AmmoInClip )
	EVENT( EV_Weapon_AmmoAvailable,				idWeapon::Event_AmmoAvailable )
	EVENT( EV_Weapon_TotalAmmoCount,			idWeapon::Event_TotalAmmoCount )
	EVENT( EV_Weapon_ClipSize,					idWeapon::Event_ClipSize )
	EVENT( AI_PlayAnim,							idWeapon::Event_PlayAnim )
	EVENT( AI_PlayCycle,						idWeapon::Event_PlayCycle )
	EVENT( AI_SetBlendFrames,					idWeapon::Event_SetBlendFrames )
	EVENT( AI_GetBlendFrames,					idWeapon::Event_GetBlendFrames )
	EVENT( AI_AnimDone,							idWeapon::Event_AnimDone )
	EVENT( EV_Weapon_Next,						idWeapon::Event_Next )
	EVENT( EV_SetSkin,							idWeapon::Event_SetSkin )
	EVENT( EV_Weapon_Flashlight,				idWeapon::Event_Flashlight )
	EVENT( EV_Light_GetLightParm,				idWeapon::Event_GetLightParm )
	EVENT( EV_Light_SetLightParm,				idWeapon::Event_SetLightParm )
	EVENT( EV_Light_SetLightParms,				idWeapon::Event_SetLightParms )
	EVENT( EV_Weapon_LaunchProjectiles,			idWeapon::Event_LaunchProjectiles )
	EVENT( EV_Weapon_CreateProjectile,			idWeapon::Event_CreateProjectile )
	EVENT( EV_Weapon_EjectBrass,				idWeapon::Event_EjectBrass )
	EVENT( EV_Weapon_Melee,						idWeapon::Event_Melee )
	EVENT( EV_Weapon_GetWorldModel,				idWeapon::Event_GetWorldModel )
	EVENT( EV_Weapon_AllowDrop,					idWeapon::Event_AllowDrop )
	EVENT( EV_Weapon_AutoReload,				idWeapon::Event_AutoReload )
	EVENT( EV_Weapon_NetReload,					idWeapon::Event_NetReload )
	EVENT( EV_Weapon_IsInvisible,				idWeapon::Event_IsInvisible )
	EVENT( EV_Weapon_NetEndReload,				idWeapon::Event_NetEndReload )
	EVENT( EV_Weapon_HL2AmmoCount,				idWeapon::Event_HL2AmmoCount )
	EVENT( EV_Weapon_HL2UseAmmo,				idWeapon::Event_HL2UseAmmo )
	EVENT( EV_Weapon_LaunchHL2Projectile,		idWeapon::Event_LaunchHL2Projectile )
	EVENT( EV_Weapon_HL2OwnerCrouched,			idWeapon::Event_HL2OwnerCrouched )
	EVENT( EV_Weapon_HL2Zoom,					idWeapon::Event_HL2Zoom )
	EVENT( EV_Weapon_HL2Laser,					idWeapon::Event_HL2Laser )
	EVENT( EV_Weapon_HL2Charger,				idWeapon::Event_HL2Charger )
	EVENT( EV_Weapon_HL2Lowered,				idWeapon::Event_HL2Lowered )
	EVENT( EV_Weapon_HL2MissileAlive,			idWeapon::Event_HL2MissileAlive )
	EVENT( EV_Weapon_HL2PhysPrimary,			idWeapon::Event_HL2PhysPrimary )
	EVENT( EV_Weapon_HL2PhysSecondary,			idWeapon::Event_HL2PhysSecondary )
	EVENT( EV_Weapon_HL2PhysHolding,			idWeapon::Event_HL2PhysHolding )
	EVENT( EV_Weapon_HL2PhysDrop,				idWeapon::Event_HL2PhysDrop )
END_CLASS

/***********************************************************************

	init

***********************************************************************/

/*
================
idWeapon::idWeapon()
================
*/
idWeapon::idWeapon() {
	hl2DotHandle			= -1;	// D3HL2: read by Clear()
	for ( int i = 0; i < HL2_BEAM_SEGMENTS; i++ ) {
		hl2BeamHandle[ i ] = -1;
	}
	hl2BlastHandle			= -1;
	hl2BeamStart			= 0;
	for ( int i = 0; i < HL2_MAX_MUZZLE; i++ ) {
		hl2Muzzle[ i ].handle = -1;
		hl2Muzzle[ i ].endTime = 0;
	}
	hl2ChargerHandle = -1;
	hl2LoadFlashHandle = -1;
	for ( int i = 0; i < HL2_MAX_SMOKE; i++ ) {
		hl2Smoke[ i ].handle = -1;
		hl2Smoke[ i ].life = 0;
	}
	for ( int i = 0; i < HL2_MAX_GLOWS; i++ ) {
		hl2GlowHandle[ i ] = -1;
	}
	for ( int i = 0; i < HL2_ZAP_SEGMENTS; i++ ) {
		hl2ZapHandle[ i ] = -1;
	}
	hl2ZapStart = hl2ZapLife = 0;
	hl2ZapFork = 1;
	hl2ZapEndWidth = 4.0f;
	owner					= NULL;
	worldModel				= NULL;
	weaponDef				= NULL;
	thread					= NULL;

	memset( &guiLight, 0, sizeof( guiLight ) );
	memset( &muzzleFlash, 0, sizeof( muzzleFlash ) );
	memset( &worldMuzzleFlash, 0, sizeof( worldMuzzleFlash ) );
	memset( &nozzleGlow, 0, sizeof( nozzleGlow ) );

	muzzleFlashEnd			= 0;
	flashColor				= vec3_origin;
	muzzleFlashHandle		= -1;
	worldMuzzleFlashHandle	= -1;
	guiLightHandle			= -1;
	nozzleGlowHandle		= -1;
	modelDefHandle			= -1;

	berserk					= 2;
	brassDelay				= 0;

	allowDrop				= true;

	Clear();

	fl.networkSync = true;
}

/*
================
idWeapon::~idWeapon()
================
*/
idWeapon::~idWeapon() {
	Clear();
	delete worldModel.GetEntity();
}


/*
================
idWeapon::Spawn
================
*/
void idWeapon::Spawn( void ) {
	if ( !gameLocal.isClient ) {
		// setup the world model
		worldModel = static_cast< idAnimatedEntity * >( gameLocal.SpawnEntityType( idAnimatedEntity::Type, NULL ) );
		worldModel.GetEntity()->fl.networkSync = true;
	}

	thread = new idThread();
	thread->ManualDelete();
	thread->ManualControl();
}

/*
================
idWeapon::SetOwner

Only called at player spawn time, not each weapon switch
================
*/
void idWeapon::SetOwner( idPlayer *_owner ) {
	assert( !owner );
	owner = _owner;
	SetName( va( "%s_weapon", owner->name.c_str() ) );

	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->SetName( va( "%s_weapon_worldmodel", owner->name.c_str() ) );
	}
}

/*
================
idWeapon::ShouldConstructScriptObjectAtSpawn

Called during idEntity::Spawn to see if it should construct the script object or not.
Overridden by subclasses that need to spawn the script object themselves.
================
*/
bool idWeapon::ShouldConstructScriptObjectAtSpawn( void ) const {
	return false;
}

/*
================
idWeapon::CacheWeapon
================
*/
void idWeapon::CacheWeapon( const char *weaponName ) {
	const idDeclEntityDef *weaponDef;
	const char *brassDefName;
	const char *clipModelName;
	idTraceModel trm;
	const char *guiName;

	weaponDef = gameLocal.FindEntityDef( weaponName, false );
	if ( !weaponDef ) {
		return;
	}

	// precache the brass collision model
	brassDefName = weaponDef->dict.GetString( "def_ejectBrass" );
	if ( brassDefName[0] ) {
		const idDeclEntityDef *brassDef = gameLocal.FindEntityDef( brassDefName, false );
		if ( brassDef ) {
			brassDef->dict.GetString( "clipmodel", "", &clipModelName );
			if ( !clipModelName[0] ) {
				clipModelName = brassDef->dict.GetString( "model" );		// use the visual model
			}
			// load the trace model
			collisionModelManager->TrmFromModel( clipModelName, trm );
		}
	}

	guiName = weaponDef->dict.GetString( "gui" );
	if ( guiName[0] ) {
		uiManager->FindGui( guiName, true, false, true );
	}
}

/*
================
idWeapon::Save
================
*/
void idWeapon::Save( idSaveGame *savefile ) const {

	savefile->WriteInt( status );
	savefile->WriteObject( thread );
	savefile->WriteString( state );
	savefile->WriteString( idealState );
	savefile->WriteInt( animBlendFrames );
	savefile->WriteInt( animDoneTime );
	savefile->WriteBool( isLinked );

	savefile->WriteObject( owner );
	worldModel.Save( savefile );

	savefile->WriteInt( hideTime );
	savefile->WriteFloat( hideDistance );
	savefile->WriteInt( hideStartTime );
	savefile->WriteFloat( hideStart );
	savefile->WriteFloat( hideEnd );
	savefile->WriteFloat( hideOffset );
	savefile->WriteBool( hide );
	savefile->WriteBool( disabled );

	savefile->WriteInt( berserk );

	savefile->WriteVec3( playerViewOrigin );
	savefile->WriteMat3( playerViewAxis );

	savefile->WriteVec3( viewWeaponOrigin );
	savefile->WriteMat3( viewWeaponAxis );

	savefile->WriteVec3( muzzleOrigin );
	savefile->WriteMat3( muzzleAxis );

	savefile->WriteVec3( pushVelocity );

	savefile->WriteString( weaponDef->GetName() );
	savefile->WriteFloat( meleeDistance );
	savefile->WriteString( meleeDefName );
	savefile->WriteInt( brassDelay );
	savefile->WriteString( icon );

	savefile->WriteInt( guiLightHandle );
	savefile->WriteRenderLight( guiLight );

	savefile->WriteInt( muzzleFlashHandle );
	savefile->WriteRenderLight( muzzleFlash );

	savefile->WriteInt( worldMuzzleFlashHandle );
	savefile->WriteRenderLight( worldMuzzleFlash );

	savefile->WriteVec3( flashColor );
	savefile->WriteInt( muzzleFlashEnd );
	savefile->WriteInt( flashTime );

	savefile->WriteBool( lightOn );
	savefile->WriteBool( silent_fire );

	savefile->WriteInt( kick_endtime );
	savefile->WriteInt( muzzle_kick_time );
	savefile->WriteInt( muzzle_kick_maxtime );
	savefile->WriteAngles( muzzle_kick_angles );
	savefile->WriteVec3( muzzle_kick_offset );

	savefile->WriteInt( ammoType );
	savefile->WriteInt( ammoRequired );
	savefile->WriteInt( clipSize );
	savefile->WriteInt( ammoClip );
	savefile->WriteInt( lowAmmo );
	savefile->WriteBool( powerAmmo );

	// savegames <= 17
	savefile->WriteInt( 0 );

	savefile->WriteInt( zoomFov );

	savefile->WriteJoint( barrelJointView );
	savefile->WriteJoint( flashJointView );
	savefile->WriteJoint( ejectJointView );
	savefile->WriteJoint( guiLightJointView );
	savefile->WriteJoint( ventLightJointView );

	savefile->WriteJoint( flashJointWorld );
	savefile->WriteJoint( barrelJointWorld );
	savefile->WriteJoint( ejectJointWorld );

	savefile->WriteBool( hasBloodSplat );

	savefile->WriteSoundShader( sndHum );

	savefile->WriteParticle( weaponSmoke );
	savefile->WriteInt( weaponSmokeStartTime );
	savefile->WriteBool( continuousSmoke );
	savefile->WriteParticle( strikeSmoke );
	savefile->WriteInt( strikeSmokeStartTime );
	savefile->WriteVec3( strikePos );
	savefile->WriteMat3( strikeAxis );
	savefile->WriteInt( nextStrikeFx );

	savefile->WriteBool( nozzleFx );
	savefile->WriteInt( nozzleFxFade );

	savefile->WriteInt( lastAttack );

	savefile->WriteInt( nozzleGlowHandle );
	savefile->WriteRenderLight( nozzleGlow );

	savefile->WriteVec3( nozzleGlowColor );
	savefile->WriteMaterial( nozzleGlowShader );
	savefile->WriteFloat( nozzleGlowRadius );

	savefile->WriteInt( weaponAngleOffsetAverages );
	savefile->WriteFloat( weaponAngleOffsetScale );
	savefile->WriteFloat( weaponAngleOffsetMax );
	savefile->WriteFloat( weaponOffsetTime );
	savefile->WriteFloat( weaponOffsetScale );

	savefile->WriteBool( allowDrop );
	savefile->WriteObject( projectileEnt );

}

/*
================
idWeapon::Restore
================
*/
void idWeapon::Restore( idRestoreGame *savefile ) {

	savefile->ReadInt( (int &)status );
	savefile->ReadObject( reinterpret_cast<idClass *&>( thread ) );
	savefile->ReadString( state );
	savefile->ReadString( idealState );
	savefile->ReadInt( animBlendFrames );
	savefile->ReadInt( animDoneTime );
	savefile->ReadBool( isLinked );

	// Re-link script fields
	WEAPON_ATTACK.LinkTo(		scriptObject, "WEAPON_ATTACK" );
	WEAPON_ATTACK2.LinkTo(		scriptObject, "WEAPON_ATTACK2" );
	WEAPON_RELOAD.LinkTo(		scriptObject, "WEAPON_RELOAD" );
	WEAPON_NETRELOAD.LinkTo(	scriptObject, "WEAPON_NETRELOAD" );
	WEAPON_NETENDRELOAD.LinkTo(	scriptObject, "WEAPON_NETENDRELOAD" );
	WEAPON_NETFIRING.LinkTo(	scriptObject, "WEAPON_NETFIRING" );
	WEAPON_RAISEWEAPON.LinkTo(	scriptObject, "WEAPON_RAISEWEAPON" );
	WEAPON_LOWERWEAPON.LinkTo(	scriptObject, "WEAPON_LOWERWEAPON" );

	savefile->ReadObject( reinterpret_cast<idClass *&>( owner ) );
	worldModel.Restore( savefile );
	checkRestoredWorldBinding = true;

	savefile->ReadInt( hideTime );
	savefile->ReadFloat( hideDistance );
	savefile->ReadInt( hideStartTime );
	savefile->ReadFloat( hideStart );
	savefile->ReadFloat( hideEnd );
	savefile->ReadFloat( hideOffset );
	savefile->ReadBool( hide );
	savefile->ReadBool( disabled );

	savefile->ReadInt( berserk );

	savefile->ReadVec3( playerViewOrigin );
	savefile->ReadMat3( playerViewAxis );

	savefile->ReadVec3( viewWeaponOrigin );
	savefile->ReadMat3( viewWeaponAxis );

	savefile->ReadVec3( muzzleOrigin );
	savefile->ReadMat3( muzzleAxis );

	savefile->ReadVec3( pushVelocity );

	idStr objectname;
	savefile->ReadString( objectname );
	weaponDef = gameLocal.FindEntityDef( objectname );
	meleeDef = gameLocal.FindEntityDef( weaponDef->dict.GetString( "def_melee" ), false );

	const idDeclEntityDef *projectileDef = gameLocal.FindEntityDef( weaponDef->dict.GetString( "def_projectile" ), false );
	if ( projectileDef ) {
		projectileDict = projectileDef->dict;
	} else {
		projectileDict.Clear();
	}

	const idDeclEntityDef *brassDef = gameLocal.FindEntityDef( weaponDef->dict.GetString( "def_ejectBrass" ), false );
	if ( brassDef ) {
		brassDict = brassDef->dict;
	} else {
		brassDict.Clear();
	}

	savefile->ReadFloat( meleeDistance );
	savefile->ReadString( meleeDefName );
	savefile->ReadInt( brassDelay );
	savefile->ReadString( icon );

	savefile->ReadInt( guiLightHandle );
	savefile->ReadRenderLight( guiLight );
	// DG: we need to get a fresh handle, otherwise this will be tied to a completely unrelated light!
	if ( guiLightHandle != -1 ) {
		guiLightHandle = gameRenderWorld->AddLightDef( &guiLight );
	}
	savefile->ReadInt( muzzleFlashHandle );
	savefile->ReadRenderLight( muzzleFlash );
	if ( muzzleFlashHandle != -1 ) { // DG: enforce getting fresh handle
		muzzleFlashHandle = gameRenderWorld->AddLightDef( &muzzleFlash );
	}

	savefile->ReadInt( worldMuzzleFlashHandle );
	savefile->ReadRenderLight( worldMuzzleFlash );
	if ( worldMuzzleFlashHandle != -1 ) { // DG: enforce getting fresh handle
		worldMuzzleFlashHandle = gameRenderWorld->AddLightDef( &worldMuzzleFlash );
	}

	savefile->ReadVec3( flashColor );
	savefile->ReadInt( muzzleFlashEnd );
	savefile->ReadInt( flashTime );

	savefile->ReadBool( lightOn );
	savefile->ReadBool( silent_fire );

	savefile->ReadInt( kick_endtime );
	savefile->ReadInt( muzzle_kick_time );
	savefile->ReadInt( muzzle_kick_maxtime );
	savefile->ReadAngles( muzzle_kick_angles );
	savefile->ReadVec3( muzzle_kick_offset );

	savefile->ReadInt( (int &)ammoType );
	savefile->ReadInt( ammoRequired );
	savefile->ReadInt( clipSize );
	savefile->ReadInt( ammoClip );
	savefile->ReadInt( lowAmmo );
	savefile->ReadBool( powerAmmo );

	// savegame versions <= 17
	int foo;
	savefile->ReadInt( foo );

	savefile->ReadInt( zoomFov );

	savefile->ReadJoint( barrelJointView );
	savefile->ReadJoint( flashJointView );
	savefile->ReadJoint( ejectJointView );
	savefile->ReadJoint( guiLightJointView );
	savefile->ReadJoint( ventLightJointView );

	savefile->ReadJoint( flashJointWorld );
	savefile->ReadJoint( barrelJointWorld );
	savefile->ReadJoint( ejectJointWorld );

	savefile->ReadBool( hasBloodSplat );

	savefile->ReadSoundShader( sndHum );

	savefile->ReadParticle( weaponSmoke );
	savefile->ReadInt( weaponSmokeStartTime );
	savefile->ReadBool( continuousSmoke );
	savefile->ReadParticle( strikeSmoke );
	savefile->ReadInt( strikeSmokeStartTime );
	savefile->ReadVec3( strikePos );
	savefile->ReadMat3( strikeAxis );
	savefile->ReadInt( nextStrikeFx );

	savefile->ReadBool( nozzleFx );
	savefile->ReadInt( nozzleFxFade );

	savefile->ReadInt( lastAttack );

	savefile->ReadInt( nozzleGlowHandle );
	savefile->ReadRenderLight( nozzleGlow );
	if ( nozzleGlowHandle != -1 ) { // DG: enforce getting fresh handle
		nozzleGlowHandle = gameRenderWorld->AddLightDef( &nozzleGlow );
	}

	savefile->ReadVec3( nozzleGlowColor );
	savefile->ReadMaterial( nozzleGlowShader );
	savefile->ReadFloat( nozzleGlowRadius );

	savefile->ReadInt( weaponAngleOffsetAverages );
	savefile->ReadFloat( weaponAngleOffsetScale );
	savefile->ReadFloat( weaponAngleOffsetMax );
	savefile->ReadFloat( weaponOffsetTime );
	savefile->ReadFloat( weaponOffsetScale );

	savefile->ReadBool( allowDrop );
	savefile->ReadObject( reinterpret_cast<idClass *&>( projectileEnt ) );
}

/***********************************************************************

	Weapon definition management

***********************************************************************/

/*
================
idWeapon::Clear
================
*/
void idWeapon::Clear( void ) {
	CancelEvents( &EV_Weapon_Clear );

	// D3HL2: RPG laser
	if ( hl2DotHandle != -1 && gameRenderWorld ) {
		gameRenderWorld->FreeEntityDef( hl2DotHandle );
	}
	hl2DotHandle = -1;
	memset( &hl2DotEntity, 0, sizeof( hl2DotEntity ) );
	hl2LaserOn = false;
	hl2LaserStart.Zero();
	hl2LaserDot.Zero();
	hl2Missile = NULL;
	hl2MinLight = 0.0f;
	hl2Gravity.Drop();
	for ( int i = 0; i < HL2_BEAM_SEGMENTS; i++ ) {
		if ( hl2BeamHandle[ i ] != -1 && gameRenderWorld ) {
			gameRenderWorld->FreeEntityDef( hl2BeamHandle[ i ] );
		}
		hl2BeamHandle[ i ] = -1;
	}
	if ( hl2BlastHandle != -1 && gameRenderWorld ) {
		gameRenderWorld->FreeEntityDef( hl2BlastHandle );
	}
	hl2BlastHandle = -1;
	memset( hl2BeamEntity, 0, sizeof( hl2BeamEntity ) );
	memset( &hl2BlastEntity, 0, sizeof( hl2BlastEntity ) );
	hl2BeamEnd = 0;
	hl2BeamTarget.Zero();
	FreeHL2Muzzle();
	if ( hl2ChargerHandle != -1 && gameRenderWorld ) {
		gameRenderWorld->FreeEntityDef( hl2ChargerHandle );
	}
	if ( hl2LoadFlashHandle != -1 && gameRenderWorld ) {
		gameRenderWorld->FreeEntityDef( hl2LoadFlashHandle );
	}
	hl2ChargerHandle = hl2LoadFlashHandle = -1;
	for ( int i = 0; i < HL2_MAX_SMOKE; i++ ) {
		if ( hl2Smoke[ i ].handle != -1 && gameRenderWorld ) {
			gameRenderWorld->FreeEntityDef( hl2Smoke[ i ].handle );
		}
		hl2Smoke[ i ].handle = -1;
		hl2Smoke[ i ].life = 0;
	}
	memset( &hl2ChargerBright, 0, sizeof( hl2ChargerBright ) );
	memset( &hl2ChargerScale, 0, sizeof( hl2ChargerScale ) );
	hl2LoadFlashStart = 0;
	for ( int i = 0; i < HL2_MAX_GLOWS; i++ ) {
		if ( hl2GlowHandle[ i ] != -1 && gameRenderWorld ) {
			gameRenderWorld->FreeEntityDef( hl2GlowHandle[ i ] );
		}
		hl2GlowHandle[ i ] = -1;
		memset( &hl2GlowEntity[ i ], 0, sizeof( hl2GlowEntity[ i ] ) );
	}
	for ( int i = 0; i < HL2_ZAP_SEGMENTS; i++ ) {
		if ( hl2ZapHandle[ i ] != -1 && gameRenderWorld ) {
			gameRenderWorld->FreeEntityDef( hl2ZapHandle[ i ] );
		}
		hl2ZapHandle[ i ] = -1;
		memset( &hl2ZapEntity[ i ], 0, sizeof( hl2ZapEntity[ i ] ) );
	}
	hl2ZapLife = 0;

	DeconstructScriptObject();
	scriptObject.Free();

	WEAPON_ATTACK.Unlink();
	WEAPON_ATTACK2.Unlink();
	WEAPON_RELOAD.Unlink();
	WEAPON_NETRELOAD.Unlink();
	WEAPON_NETENDRELOAD.Unlink();
	WEAPON_NETFIRING.Unlink();
	WEAPON_RAISEWEAPON.Unlink();
	WEAPON_LOWERWEAPON.Unlink();

	if ( muzzleFlashHandle != -1 ) {
		gameRenderWorld->FreeLightDef( muzzleFlashHandle );
		muzzleFlashHandle = -1;
	}
	if ( muzzleFlashHandle != -1 ) {
		gameRenderWorld->FreeLightDef( muzzleFlashHandle );
		muzzleFlashHandle = -1;
	}
	if ( worldMuzzleFlashHandle != -1 ) {
		gameRenderWorld->FreeLightDef( worldMuzzleFlashHandle );
		worldMuzzleFlashHandle = -1;
	}
	if ( guiLightHandle != -1 ) {
		gameRenderWorld->FreeLightDef( guiLightHandle );
		guiLightHandle = -1;
	}
	if ( nozzleGlowHandle != -1 ) {
		gameRenderWorld->FreeLightDef( nozzleGlowHandle );
		nozzleGlowHandle = -1;
	}

	memset( &renderEntity, 0, sizeof( renderEntity ) );
	renderEntity.entityNum	= entityNumber;

	renderEntity.noShadow		= true;
	renderEntity.noSelfShadow	= true;
	renderEntity.customSkin		= NULL;

	// set default shader parms
	renderEntity.shaderParms[ SHADERPARM_RED ]	= 1.0f;
	renderEntity.shaderParms[ SHADERPARM_GREEN ]= 1.0f;
	renderEntity.shaderParms[ SHADERPARM_BLUE ]	= 1.0f;
	renderEntity.shaderParms[3] = 1.0f;
	renderEntity.shaderParms[ SHADERPARM_TIMEOFFSET ] = 0.0f;
	renderEntity.shaderParms[5] = 0.0f;
	renderEntity.shaderParms[6] = 0.0f;
	renderEntity.shaderParms[7] = 0.0f;

	if ( refSound.referenceSound ) {
		refSound.referenceSound->Free( true );
	}
	memset( &refSound, 0, sizeof( refSound_t ) );

	// setting diversity to 0 results in no random sound.  -1 indicates random.
	refSound.diversity = -1.0f;

	if ( owner ) {
		// don't spatialize the weapon sounds
		refSound.listenerId = owner->GetListenerId();
	}

	// clear out the sounds from our spawnargs since we'll copy them from the weapon def
	const idKeyValue *kv = spawnArgs.MatchPrefix( "snd_" );
	while( kv ) {
		spawnArgs.Delete( kv->GetKey() );
		kv = spawnArgs.MatchPrefix( "snd_" );
	}

	hideTime		= 300;
	hideDistance	= -15.0f;
	hideStartTime	= gameLocal.time - hideTime;
	hideStart		= 0.0f;
	hideEnd			= 0.0f;
	hideOffset		= 0.0f;
	hide			= false;
	disabled		= false;

	weaponSmoke		= NULL;
	weaponSmokeStartTime = 0;
	continuousSmoke = false;
	strikeSmoke		= NULL;
	strikeSmokeStartTime = 0;
	strikePos.Zero();
	strikeAxis = mat3_identity;
	nextStrikeFx = 0;

	icon			= "";

	playerViewAxis.Identity();
	playerViewOrigin.Zero();
	viewWeaponAxis.Identity();
	viewWeaponOrigin.Zero();
	muzzleAxis.Identity();
	muzzleOrigin.Zero();
	pushVelocity.Zero();

	status			= WP_HOLSTERED;
	state			= "";
	idealState		= "";
	animBlendFrames	= 0;
	animDoneTime	= 0;

	projectileDict.Clear();
	meleeDef		= NULL;
	meleeDefName	= "";
	meleeDistance	= 0.0f;
	brassDict.Clear();

	flashTime		= 250;
	lightOn			= false;
	silent_fire		= false;

	ammoType		= 0;
	ammoRequired	= 0;
	ammoClip		= 0;
	clipSize		= 0;
	lowAmmo			= 0;
	powerAmmo		= false;

	kick_endtime		= 0;
	muzzle_kick_time	= 0;
	muzzle_kick_maxtime	= 0;
	muzzle_kick_angles.Zero();
	muzzle_kick_offset.Zero();

	zoomFov = 90;

	barrelJointView		= INVALID_JOINT;
	flashJointView		= INVALID_JOINT;
	ejectJointView		= INVALID_JOINT;
	guiLightJointView	= INVALID_JOINT;
	ventLightJointView	= INVALID_JOINT;

	barrelJointWorld	= INVALID_JOINT;
	flashJointWorld		= INVALID_JOINT;
	ejectJointWorld		= INVALID_JOINT;

	hasBloodSplat		= false;
	nozzleFx			= false;
	nozzleFxFade		= 1500;
	lastAttack			= 0;
	nozzleGlowHandle	= -1;
	nozzleGlowShader	= NULL;
	nozzleGlowRadius	= 10;
	nozzleGlowColor.Zero();

	weaponAngleOffsetAverages	= 0;
	weaponAngleOffsetScale		= 0.0f;
	weaponAngleOffsetMax		= 0.0f;
	weaponOffsetTime			= 0.0f;
	weaponOffsetScale			= 0.0f;

	allowDrop			= true;

	animator.ClearAllAnims( gameLocal.time, 0 );
	FreeModelDef();

	sndHum				= NULL;

	isLinked			= false;
	projectileEnt		= NULL;

	isFiring			= false;
}

/*
================
idWeapon::InitWorldModel
================
*/
void idWeapon::InitWorldModel( const idDeclEntityDef *def ) {
	checkRestoredWorldBinding = false;
	idEntity *ent;

	ent = worldModel.GetEntity();

	assert( ent );
	assert( def );

	const char *model = def->dict.GetString( "model_world" );
	const char *attach = def->dict.GetString( "joint_attach" );

	ent->SetSkin( NULL );
	if ( model[0] && attach[0] ) {
		ent->Show();
		ent->SetModel( model );
		if ( ent->GetAnimator()->ModelDef() ) {
			ent->SetSkin( ent->GetAnimator()->ModelDef()->GetDefaultSkin() );
		}
		ent->GetPhysics()->SetContents( 0 );
		ent->GetPhysics()->SetClipModel( NULL, 1.0f );
		ent->BindToJoint( owner, attach, true );
		ent->GetPhysics()->SetOrigin( vec3_origin );
		ent->GetPhysics()->SetAxis( mat3_identity );

		// supress model in player views, but allow it in mirrors and remote views
		renderEntity_t *worldModelRenderEntity = ent->GetRenderEntity();
		if ( worldModelRenderEntity ) {
			worldModelRenderEntity->suppressSurfaceInViewID = owner->entityNumber+1;
			worldModelRenderEntity->suppressShadowInViewID = owner->entityNumber+1;
			worldModelRenderEntity->suppressShadowInLightID = LIGHTID_VIEW_MUZZLE_FLASH + owner->entityNumber;
		}
	} else {
		ent->SetModel( "" );
		ent->Hide();
	}

	flashJointWorld = ent->GetAnimator()->GetJointHandle( "flash" );
	barrelJointWorld = ent->GetAnimator()->GetJointHandle( "muzzle" );
	ejectJointWorld = ent->GetAnimator()->GetJointHandle( "eject" );
}

/*
================
idWeapon::GetWeaponDef
================
*/
void idWeapon::GetWeaponDef( const char *objectname, int ammoinclip ) {
	// D3HL2: the gravity gun is the supercharged one from hell1 on (idPlayer::HL2MegaInit); the player's slot keeps
	// weapon_chainsaw, so pickups, HUD and PDA go on as before
	if ( owner && owner->hl2MegaPhysCannon && objectname && !idStr::Icmp( objectname, "weapon_chainsaw" ) ) {
		objectname = "weapon_hl2_superphyscannon";
	}
	// D3HL2: the PDA comes up in the marine's own arms before the suit (weapon_pda_doom, tools/build_hl2_arms.py)
	if ( owner && !owner->HL2HasSuit() && objectname && !idStr::Icmp( objectname, "weapon_pda" ) &&
		gameLocal.FindEntityDefDict( "weapon_pda_doom", false ) ) {
		objectname = "weapon_pda_doom";
	}
	const char *shader;
	const char *objectType;
	const char *vmodel;
	const char *guiName;
	const char *projectileName;
	const char *brassDefName;
	const char *smokeName;
	int			ammoAvail;

	Clear();

	if ( !objectname || !objectname[ 0 ] ) {
		return;
	}

	assert( owner );

	weaponDef			= gameLocal.FindEntityDef( objectname );

	ammoType			= GetAmmoNumForName( weaponDef->dict.GetString( "ammoType" ) );
	ammoRequired		= weaponDef->dict.GetInt( "ammoRequired" );
	clipSize			= weaponDef->dict.GetInt( "clipSize" );
	lowAmmo				= weaponDef->dict.GetInt( "lowAmmo" );

	icon				= weaponDef->dict.GetString( "icon" );
	silent_fire			= weaponDef->dict.GetBool( "silent_fire" );
	powerAmmo			= weaponDef->dict.GetBool( "powerAmmo" );

	muzzle_kick_time	= SEC2MS( weaponDef->dict.GetFloat( "muzzle_kick_time" ) );
	muzzle_kick_maxtime	= SEC2MS( weaponDef->dict.GetFloat( "muzzle_kick_maxtime" ) );
	muzzle_kick_angles	= weaponDef->dict.GetAngles( "muzzle_kick_angles" );
	muzzle_kick_offset	= weaponDef->dict.GetVector( "muzzle_kick_offset" );

	hideTime			= SEC2MS( weaponDef->dict.GetFloat( "hide_time", "0.3" ) );
	hideDistance		= weaponDef->dict.GetFloat( "hide_distance", "-15" );

	// muzzle smoke
	smokeName = weaponDef->dict.GetString( "smoke_muzzle" );
	if ( *smokeName != '\0' ) {
		weaponSmoke = static_cast<const idDeclParticle *>( declManager->FindType( DECL_PARTICLE, smokeName ) );
	} else {
		weaponSmoke = NULL;
	}
	continuousSmoke = weaponDef->dict.GetBool( "continuousSmoke" );
	weaponSmokeStartTime = ( continuousSmoke ) ? gameLocal.time : 0;

	smokeName = weaponDef->dict.GetString( "smoke_strike" );
	if ( *smokeName != '\0' ) {
		strikeSmoke = static_cast<const idDeclParticle *>( declManager->FindType( DECL_PARTICLE, smokeName ) );
	} else {
		strikeSmoke = NULL;
	}
	strikeSmokeStartTime = 0;
	strikePos.Zero();
	strikeAxis = mat3_identity;
	nextStrikeFx = 0;

	// setup gui light
	memset( &guiLight, 0, sizeof( guiLight ) );
	const char *guiLightShader = weaponDef->dict.GetString( "mtr_guiLightShader" );
	if ( *guiLightShader != '\0' ) {
		guiLight.shader = declManager->FindMaterial( guiLightShader, false );
		guiLight.lightRadius[0] = guiLight.lightRadius[1] = guiLight.lightRadius[2] = 3;
		guiLight.pointLight = true;
	}

	// setup the view model
	vmodel = weaponDef->dict.GetString( "model_view" );
	SetModel( vmodel );

	// setup the world model
	InitWorldModel( weaponDef );

	// copy the sounds from the weapon view model def into out spawnargs
	const idKeyValue *kv = weaponDef->dict.MatchPrefix( "snd_" );
	while( kv ) {
		spawnArgs.Set( kv->GetKey(), kv->GetValue() );
		kv = weaponDef->dict.MatchPrefix( "snd_", kv );
	}

	// find some joints in the model for locating effects
	barrelJointView = animator.GetJointHandle( "barrel" );
	flashJointView = animator.GetJointHandle( "flash" );
	ejectJointView = animator.GetJointHandle( "eject" );
	guiLightJointView = animator.GetJointHandle( "guiLight" );
	ventLightJointView = animator.GetJointHandle( "ventLight" );

	// get the projectile
	projectileDict.Clear();

	projectileName = weaponDef->dict.GetString( "def_projectile" );
	if ( projectileName[0] != '\0' ) {
		const idDeclEntityDef *projectileDef = gameLocal.FindEntityDef( projectileName, false );
		if ( !projectileDef ) {
			gameLocal.Warning( "Unknown projectile '%s' in weapon '%s'", projectileName, objectname );
		} else {
			const char *spawnclass = projectileDef->dict.GetString( "spawnclass" );
			idTypeInfo *cls = idClass::GetClass( spawnclass );
			if ( !cls || !cls->IsType( idProjectile::Type ) ) {
				gameLocal.Warning( "Invalid spawnclass '%s' on projectile '%s' (used by weapon '%s')", spawnclass, projectileName, objectname );
			} else {
				projectileDict = projectileDef->dict;
			}
		}
	}

	// set up muzzleflash render light
	const idMaterial*flashShader;
	idVec3			flashTarget;
	idVec3			flashUp;
	idVec3			flashRight;
	float			flashRadius;
	bool			flashPointLight;

	weaponDef->dict.GetString( "mtr_flashShader", "", &shader );
	flashShader = declManager->FindMaterial( shader, false );
	flashPointLight = weaponDef->dict.GetBool( "flashPointLight", "1" );
	weaponDef->dict.GetVector( "flashColor", "0 0 0", flashColor );
	flashRadius		= (float)weaponDef->dict.GetInt( "flashRadius" );	// if 0, no light will spawn
	flashTime		= SEC2MS( weaponDef->dict.GetFloat( "flashTime", "0.25" ) );
	flashTarget		= weaponDef->dict.GetVector( "flashTarget" );
	flashUp			= weaponDef->dict.GetVector( "flashUp" );
	flashRight		= weaponDef->dict.GetVector( "flashRight" );

	memset( &muzzleFlash, 0, sizeof( muzzleFlash ) );
	muzzleFlash.lightId = LIGHTID_VIEW_MUZZLE_FLASH + owner->entityNumber;
	muzzleFlash.allowLightInViewID = owner->entityNumber+1;

	// the weapon lights will only be in first person
	guiLight.allowLightInViewID = owner->entityNumber+1;
	nozzleGlow.allowLightInViewID = owner->entityNumber+1;

	muzzleFlash.pointLight								= flashPointLight;
	muzzleFlash.shader									= flashShader;
	muzzleFlash.shaderParms[ SHADERPARM_RED ]			= flashColor[0];
	muzzleFlash.shaderParms[ SHADERPARM_GREEN ]			= flashColor[1];
	muzzleFlash.shaderParms[ SHADERPARM_BLUE ]			= flashColor[2];
	muzzleFlash.shaderParms[ SHADERPARM_TIMESCALE ]		= 1.0f;

	muzzleFlash.lightRadius[0]							= flashRadius;
	muzzleFlash.lightRadius[1]							= flashRadius;
	muzzleFlash.lightRadius[2]							= flashRadius;

	if ( !flashPointLight ) {
		muzzleFlash.target								= flashTarget;
		muzzleFlash.up									= flashUp;
		muzzleFlash.right								= flashRight;
		muzzleFlash.end									= flashTarget;
	}

	// the world muzzle flash is the same, just positioned differently
	worldMuzzleFlash = muzzleFlash;
	worldMuzzleFlash.suppressLightInViewID = owner->entityNumber+1;
	worldMuzzleFlash.allowLightInViewID = 0;
	worldMuzzleFlash.lightId = LIGHTID_WORLD_MUZZLE_FLASH + owner->entityNumber;

	//-----------------------------------

	nozzleFx			= weaponDef->dict.GetBool("nozzleFx");
	nozzleFxFade		= weaponDef->dict.GetInt("nozzleFxFade", "1500");
	nozzleGlowColor		= weaponDef->dict.GetVector("nozzleGlowColor", "1 1 1");
	nozzleGlowRadius	= weaponDef->dict.GetFloat("nozzleGlowRadius", "10");
	weaponDef->dict.GetString( "mtr_nozzleGlowShader", "", &shader );
	nozzleGlowShader = declManager->FindMaterial( shader, false );

	// get the melee damage def
	meleeDistance = weaponDef->dict.GetFloat( "melee_distance" );
	meleeDefName = weaponDef->dict.GetString( "def_melee" );
	if ( meleeDefName.Length() ) {
		meleeDef = gameLocal.FindEntityDef( meleeDefName, false );
		if ( !meleeDef ) {
			gameLocal.Error( "Unknown melee '%s'", meleeDefName.c_str() );
		}
	}

	// get the brass def
	brassDict.Clear();
	brassDelay = weaponDef->dict.GetInt( "ejectBrassDelay", "0" );
	brassDefName = weaponDef->dict.GetString( "def_ejectBrass" );

	if ( brassDefName[0] ) {
		const idDeclEntityDef *brassDef = gameLocal.FindEntityDef( brassDefName, false );
		if ( !brassDef ) {
			gameLocal.Warning( "Unknown brass '%s'", brassDefName );
		} else {
			brassDict = brassDef->dict;
		}
	}

	if ( ( ammoType < 0 ) || ( ammoType >= AMMO_NUMTYPES ) ) {
		gameLocal.Warning( "Unknown ammotype in object '%s'", objectname );
	}

	ammoClip = ammoinclip;
	if ( ( ammoClip < 0 ) || ( ammoClip > clipSize ) ) {
		// first time using this weapon so have it fully loaded to start
		ammoClip = clipSize;
		ammoAvail = owner->inventory.HasAmmo( ammoType, ammoRequired );
		if ( ammoClip > ammoAvail ) {
			ammoClip = ammoAvail;
		}
	}

	renderEntity.gui[ 0 ] = NULL;
	guiName = weaponDef->dict.GetString( "gui" );
	if ( guiName[0] ) {
		renderEntity.gui[ 0 ] = uiManager->FindGui( guiName, true, false, true );
	}

	zoomFov = weaponDef->dict.GetInt( "zoomFov", "70" );
	berserk = weaponDef->dict.GetInt( "berserk", "2" );

	weaponAngleOffsetAverages = weaponDef->dict.GetInt( "weaponAngleOffsetAverages", "10" );
	weaponAngleOffsetScale = weaponDef->dict.GetFloat( "weaponAngleOffsetScale", "0.25" );
	weaponAngleOffsetMax = weaponDef->dict.GetFloat( "weaponAngleOffsetMax", "10" );

	weaponOffsetTime = weaponDef->dict.GetFloat( "weaponOffsetTime", "400" );
	weaponOffsetScale = weaponDef->dict.GetFloat( "weaponOffsetScale", "0.005" );

	if ( !weaponDef->dict.GetString( "weapon_scriptobject", NULL, &objectType ) ) {
		gameLocal.Error( "No 'weapon_scriptobject' set on '%s'.", objectname );
	}

	// setup script object
	if ( !scriptObject.SetType( objectType ) ) {
		gameLocal.Error( "Script object '%s' not found on weapon '%s'.", objectType, objectname );
	}

	WEAPON_ATTACK.LinkTo(		scriptObject, "WEAPON_ATTACK" );
	WEAPON_ATTACK2.LinkTo(		scriptObject, "WEAPON_ATTACK2" );
	WEAPON_RELOAD.LinkTo(		scriptObject, "WEAPON_RELOAD" );
	WEAPON_NETRELOAD.LinkTo(	scriptObject, "WEAPON_NETRELOAD" );
	WEAPON_NETENDRELOAD.LinkTo(	scriptObject, "WEAPON_NETENDRELOAD" );
	WEAPON_NETFIRING.LinkTo(	scriptObject, "WEAPON_NETFIRING" );
	WEAPON_RAISEWEAPON.LinkTo(	scriptObject, "WEAPON_RAISEWEAPON" );
	WEAPON_LOWERWEAPON.LinkTo(	scriptObject, "WEAPON_LOWERWEAPON" );

	spawnArgs = weaponDef->dict;

	shader = spawnArgs.GetString( "snd_hum" );
	if ( shader && *shader ) {
		sndHum = declManager->FindSound( shader );
		StartSoundShader( sndHum, SND_CHANNEL_BODY, 0, false, NULL );
	}

	isLinked = true;

	// call script object's constructor
	ConstructScriptObject();

	// make sure we have the correct skin
	UpdateSkin();
}

/***********************************************************************

	GUIs

***********************************************************************/

/*
================
idWeapon::Icon
================
*/
const char *idWeapon::Icon( void ) const {
	return icon;
}

/*
================
idWeapon::UpdateGUI
================
*/
void idWeapon::UpdateGUI( void ) {
	if ( !renderEntity.gui[ 0 ] ) {
		return;
	}

	if ( status == WP_HOLSTERED ) {
		return;
	}

	if ( owner->weaponGone ) {
		// dropping weapons was implemented wierd, so we have to not update the gui when it happens or we'll get a negative ammo count
		return;
	}

	if ( gameLocal.localClientNum != owner->entityNumber ) {
		// if updating the hud for a followed client
		if ( gameLocal.localClientNum >= 0 && gameLocal.entities[ gameLocal.localClientNum ] && gameLocal.entities[ gameLocal.localClientNum ]->IsType( idPlayer::Type ) ) {
			idPlayer *p = static_cast< idPlayer * >( gameLocal.entities[ gameLocal.localClientNum ] );
			if ( !p->spectating || p->spectator != owner->entityNumber ) {
				return;
			}
		} else {
			return;
		}
	}

	int inclip = AmmoInClip();
	int ammoamount = AmmoAvailable();

	if ( ammoamount < 0 ) {
		// show infinite ammo
		renderEntity.gui[ 0 ]->SetStateString( "player_ammo", "" );
	} else {
		// show remaining ammo
		renderEntity.gui[ 0 ]->SetStateString( "player_totalammo", va( "%i", ammoamount - inclip) );
		renderEntity.gui[ 0 ]->SetStateString( "player_ammo", ClipSize() ? va( "%i", inclip ) : "--" );
		renderEntity.gui[ 0 ]->SetStateString( "player_clips", ClipSize() ? va("%i", ammoamount / ClipSize()) : "--" );
		renderEntity.gui[ 0 ]->SetStateString( "player_allammo", va( "%i/%i", inclip, ammoamount - inclip ) );
	}
	renderEntity.gui[ 0 ]->SetStateBool( "player_ammo_empty", ( ammoamount == 0 ) );
	renderEntity.gui[ 0 ]->SetStateBool( "player_clip_empty", ( inclip == 0 ) );
	renderEntity.gui[ 0 ]->SetStateBool( "player_clip_low", ( inclip <= lowAmmo ) );
}

/***********************************************************************

	Model and muzzleflash

***********************************************************************/

/*
================
idWeapon::UpdateFlashPosition
================
*/
void idWeapon::UpdateFlashPosition( void ) {
	// the flash has an explicit joint for locating it
	GetGlobalJointTransform( true, flashJointView, muzzleFlash.origin, muzzleFlash.axis );

	// if the desired point is inside or very close to a wall, back it up until it is clear
	idVec3	start = muzzleFlash.origin - playerViewAxis[0] * 16;
	idVec3	end = muzzleFlash.origin + playerViewAxis[0] * 8;
	trace_t	tr;
	gameLocal.clip.TracePoint( tr, start, end, MASK_SHOT_RENDERMODEL, owner );
	// be at least 8 units away from a solid
	muzzleFlash.origin = tr.endpos - playerViewAxis[0] * 8;

	// put the world muzzle flash on the end of the joint, no matter what
	GetGlobalJointTransform( false, flashJointWorld, worldMuzzleFlash.origin, worldMuzzleFlash.axis );
}

/*
================
idWeapon::MuzzleFlashLight
================
*/
void idWeapon::MuzzleFlashLight( void ) {
	HL2MuzzleFlash();		// D3HL2: every shot that lights Doom's flash

	if ( !lightOn && ( !g_muzzleFlash.GetBool() || !muzzleFlash.lightRadius[0] ) ) {
		return;
	}

	if ( flashJointView == INVALID_JOINT ) {
		return;
	}

	UpdateFlashPosition();

	// these will be different each fire
	muzzleFlash.shaderParms[ SHADERPARM_TIMEOFFSET ]	= -MS2SEC( gameLocal.time );
	muzzleFlash.shaderParms[ SHADERPARM_DIVERSITY ]		= renderEntity.shaderParms[ SHADERPARM_DIVERSITY ];

	worldMuzzleFlash.shaderParms[ SHADERPARM_TIMEOFFSET ]	= -MS2SEC( gameLocal.time );
	worldMuzzleFlash.shaderParms[ SHADERPARM_DIVERSITY ]	= renderEntity.shaderParms[ SHADERPARM_DIVERSITY ];

	// the light will be removed at this time
	muzzleFlashEnd = gameLocal.time + flashTime;

	if ( muzzleFlashHandle != -1 ) {
		gameRenderWorld->UpdateLightDef( muzzleFlashHandle, &muzzleFlash );
		gameRenderWorld->UpdateLightDef( worldMuzzleFlashHandle, &worldMuzzleFlash );
	} else {
		muzzleFlashHandle = gameRenderWorld->AddLightDef( &muzzleFlash );
		worldMuzzleFlashHandle = gameRenderWorld->AddLightDef( &worldMuzzleFlash );
	}
}

/*
================
idWeapon::UpdateSkin
================
*/
bool idWeapon::UpdateSkin( void ) {
	const function_t *func;

	if ( !isLinked ) {
		return false;
	}

	func = scriptObject.GetFunction( "UpdateSkin" );
	if ( !func ) {
		common->Warning( "Can't find function 'UpdateSkin' in object '%s'", scriptObject.GetTypeName() );
		return false;
	}

	// use the frameCommandThread since it's safe to use outside of framecommands
	gameLocal.frameCommandThread->CallFunction( this, func, true );
	gameLocal.frameCommandThread->Execute();

	return true;
}

/*
================
idWeapon::SetModel
================
*/
void idWeapon::SetModel( const char *modelname ) {
	assert( modelname );

	if ( modelDefHandle >= 0 ) {
		gameRenderWorld->RemoveDecals( modelDefHandle );
	}

	renderEntity.hModel = animator.SetModel( modelname );
	if ( renderEntity.hModel ) {
		renderEntity.customSkin = animator.ModelDef()->GetDefaultSkin();
		animator.GetJoints( &renderEntity.numJoints, &renderEntity.joints );
	} else {
		renderEntity.customSkin = NULL;
		renderEntity.callback = NULL;
		renderEntity.numJoints = 0;
		renderEntity.joints = NULL;
	}

	// hide the model until an animation is played
	Hide();
}

/*
================
idWeapon::GetGlobalJointTransform

This returns the offset and axis of a weapon bone in world space, suitable for attaching models or lights
================
*/
bool idWeapon::GetGlobalJointTransform( bool viewModel, const jointHandle_t jointHandle, idVec3 &offset, idMat3 &axis ) {
	if ( viewModel ) {
		// view model
		if ( animator.GetJointTransform( jointHandle, gameLocal.time, offset, axis ) ) {
			offset = offset * viewWeaponAxis + viewWeaponOrigin;
			axis = axis * viewWeaponAxis;
			return true;
		}
	} else {
		// world model
		if ( worldModel.GetEntity() && worldModel.GetEntity()->GetAnimator()->GetJointTransform( jointHandle, gameLocal.time, offset, axis ) ) {
			offset = worldModel.GetEntity()->GetPhysics()->GetOrigin() + offset * worldModel.GetEntity()->GetPhysics()->GetAxis();
			axis = axis * worldModel.GetEntity()->GetPhysics()->GetAxis();
			return true;
		}
	}
	offset = viewWeaponOrigin;
	axis = viewWeaponAxis;
	return false;
}

/*
================
idWeapon::SetPushVelocity
================
*/
void idWeapon::SetPushVelocity( const idVec3 &pushVelocity ) {
	this->pushVelocity = pushVelocity;
}


/***********************************************************************

	State control/player interface

***********************************************************************/

/*
================
idWeapon::Think
================
*/
void idWeapon::Think( void ) {
	// do nothing because the present is called from the player through PresentWeapon
}

/*
================
idWeapon::Raise
================
*/
void idWeapon::Raise( void ) {
	if ( isLinked ) {
		WEAPON_RAISEWEAPON = true;
	}
}

/*
================
idWeapon::PutAway
================
*/
void idWeapon::PutAway( void ) {
	hasBloodSplat = false;
	if ( isLinked ) {
		WEAPON_LOWERWEAPON = true;
	}
}

/*
================
idWeapon::Reload
NOTE: this is only for impulse-triggered reload, auto reload is scripted
================
*/
void idWeapon::Reload( void ) {
	if ( isLinked ) {
		WEAPON_RELOAD = true;
	}
}

/*
================
idWeapon::LowerWeapon
================
*/
void idWeapon::LowerWeapon( void ) {
	if ( !hide ) {
		hideStart	= 0.0f;
		hideEnd		= hideDistance;
		// D3HL2: HL2 weapons lower in place (hide_distance 0, the scripts play the lowered anims), but a map
		// without weapons (Mars City) must still drop them out of view
		if ( gameLocal.world && gameLocal.world->spawnArgs.GetBool( "no_Weapons" ) && hideEnd == 0.0f ) {
			hideEnd = -60.0f;	// the crowbar's tip stayed in view at -15
		}
		if ( gameLocal.time - hideStartTime < hideTime ) {
			hideStartTime = gameLocal.time - ( hideTime - ( gameLocal.time - hideStartTime ) );
		} else {
			hideStartTime = gameLocal.time;
		}
		hide = true;
	}
}

/*
================
idWeapon::RaiseWeapon
================
*/
void idWeapon::RaiseWeapon( void ) {
	Show();

	if ( hide ) {
		hideStart	= hideDistance;
		hideEnd		= 0.0f;
		if ( gameLocal.time - hideStartTime < hideTime ) {
			hideStartTime = gameLocal.time - ( hideTime - ( gameLocal.time - hideStartTime ) );
		} else {
			hideStartTime = gameLocal.time;
		}
		hide = false;
	}
}

/*
================
idWeapon::HideWeapon
================
*/
void idWeapon::HideWeapon( void ) {
	Hide();
	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->Hide();
	}
	muzzleFlashEnd = 0;
}

/*
================
idWeapon::ShowWeapon
================
*/
void idWeapon::ShowWeapon( void ) {
	Show();
	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->Show();
	}
	if ( lightOn ) {
		MuzzleFlashLight();
	}
}

/*
================
idWeapon::HideWorldModel
================
*/
void idWeapon::HideWorldModel( void ) {
	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->Hide();
	}
}

/*
================
idWeapon::ShowWorldModel
================
*/
void idWeapon::ShowWorldModel( void ) {
	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->Show();
	}
}

/*
================
idWeapon::OwnerDied
================
*/
void idWeapon::OwnerDied( void ) {
	if ( isLinked ) {
		SetState( "OwnerDied", 0 );
		thread->Execute();
	}

	Hide();
	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->Hide();
	}

	// don't clear the weapon immediately since the owner might have killed himself by firing the weapon
	// within the current stack frame
	PostEventMS( &EV_Weapon_Clear, 0 );
}

/*
================
idWeapon::BeginAttack
================
*/
void idWeapon::BeginAttack( void ) {
	if ( status != WP_OUTOFAMMO ) {
		lastAttack = gameLocal.time;
	}

	if ( !isLinked ) {
		return;
	}

	if ( !WEAPON_ATTACK ) {
		if ( sndHum ) {
			StopSound( SND_CHANNEL_BODY, false );
		}
	}
	WEAPON_ATTACK = true;
}

/*
================
idWeapon::SetAttack2

D3HL2: secondary attack state for weapon scripts (WEAPON_ATTACK2)
================
*/
void idWeapon::SetAttack2( bool down ) {
	if ( !isLinked || !WEAPON_ATTACK2.IsLinked() ) {
		return;
	}
	WEAPON_ATTACK2 = down;
}

/*
================
idWeapon::GetWeaponDefName

D3HL2: entityDef name of the weapon, for the autotest log
================
*/
const char *idWeapon::GetWeaponDefName( void ) const {
	return weaponDef ? weaponDef->GetName() : "";
}

/*
================
idWeapon::EndAttack
================
*/
void idWeapon::EndAttack( void ) {
	if ( !WEAPON_ATTACK.IsLinked() ) {
		return;
	}
	if ( WEAPON_ATTACK ) {
		WEAPON_ATTACK = false;
		if ( sndHum ) {
			StartSoundShader( sndHum, SND_CHANNEL_BODY, 0, false, NULL );
		}
	}
}

/*
================
idWeapon::isReady
================
*/
bool idWeapon::IsReady( void ) const {
	return !hide && !IsHidden() && ( ( status == WP_RELOAD ) || ( status == WP_READY ) || ( status == WP_OUTOFAMMO ) );
}

/*
================
idWeapon::IsReloading
================
*/
bool idWeapon::IsReloading( void ) const {
	return ( status == WP_RELOAD );
}

/*
================
idWeapon::IsHolstered
================
*/
bool idWeapon::IsHolstered( void ) const {
	return ( status == WP_HOLSTERED );
}

/*
================
idWeapon::ShowCrosshair
================
*/
bool idWeapon::ShowCrosshair( void ) const {
	return !( state == idStr( WP_RISING ) || state == idStr( WP_LOWERING ) || state == idStr( WP_HOLSTERED ) );
}

/*
=====================
idWeapon::CanDrop
=====================
*/
bool idWeapon::CanDrop( void ) const {
	if ( !weaponDef || !worldModel.GetEntity() ) {
		return false;
	}
	const char *classname = weaponDef->dict.GetString( "def_dropItem" );
	if ( !classname[ 0 ] ) {
		return false;
	}
	return true;
}

/*
================
idWeapon::WeaponStolen
================
*/
void idWeapon::WeaponStolen( void ) {
	assert( !gameLocal.isClient );
	if ( projectileEnt ) {
		if ( isLinked ) {
			SetState( "WeaponStolen", 0 );
			thread->Execute();
		}
		projectileEnt = NULL;
	}

	// set to holstered so we can switch weapons right away
	status = WP_HOLSTERED;

	HideWeapon();
}

/*
=====================
idWeapon::DropItem
=====================
*/
idEntity * idWeapon::DropItem( const idVec3 &velocity, int activateDelay, int removeDelay, bool died ) {
	if ( !weaponDef || !worldModel.GetEntity() ) {
		return NULL;
	}
	if ( !allowDrop ) {
		return NULL;
	}
	const char *classname = weaponDef->dict.GetString( "def_dropItem" );
	if ( !classname[0] ) {
		return NULL;
	}
	StopSound( SND_CHANNEL_BODY, true );
	StopSound( SND_CHANNEL_BODY3, true );

	return idMoveableItem::DropItem( classname, worldModel.GetEntity()->GetPhysics()->GetOrigin(), worldModel.GetEntity()->GetPhysics()->GetAxis(), velocity, activateDelay, removeDelay );
}

/***********************************************************************

	Script state management

***********************************************************************/

/*
=====================
idWeapon::SetState
=====================
*/
void idWeapon::SetState( const char *statename, int blendFrames ) {
	const function_t *func;

	if ( !isLinked ) {
		return;
	}

	func = scriptObject.GetFunction( statename );
	if ( !func ) {
		assert( 0 );
		gameLocal.Error( "Can't find function '%s' in object '%s'", statename, scriptObject.GetTypeName() );
	}

	thread->CallFunction( this, func, true );
	state = statename;

	animBlendFrames = blendFrames;
	if ( g_debugWeapon.GetBool() ) {
		gameLocal.Printf( "%d: weapon state : %s\n", gameLocal.time, statename );
	}

	idealState = "";
}


/***********************************************************************

	Particles/Effects

***********************************************************************/

/*
================
idWeapon::UpdateNozzelFx
================
*/
void idWeapon::UpdateNozzleFx( void ) {
	if ( !nozzleFx ) {
		return;
	}

	//
	// shader parms
	//
	int la = gameLocal.time - lastAttack + 1;
	float s = 1.0f;
	float l = 0.0f;
	if ( la < nozzleFxFade ) {
		s = ((float)la / nozzleFxFade);
		l = 1.0f - s;
	}
	renderEntity.shaderParms[5] = s;
	renderEntity.shaderParms[6] = l;

	if ( ventLightJointView == INVALID_JOINT ) {
		return;
	}

	//
	// vent light
	//
	if ( nozzleGlowHandle == -1 ) {
		memset(&nozzleGlow, 0, sizeof(nozzleGlow));
		if ( owner ) {
			nozzleGlow.allowLightInViewID = owner->entityNumber+1;
		}
		nozzleGlow.pointLight = true;
		nozzleGlow.noShadows = true;
		nozzleGlow.lightRadius.x = nozzleGlowRadius;
		nozzleGlow.lightRadius.y = nozzleGlowRadius;
		nozzleGlow.lightRadius.z = nozzleGlowRadius;
		nozzleGlow.shader = nozzleGlowShader;
		nozzleGlow.shaderParms[ SHADERPARM_TIMESCALE ]	= 1.0f;
		nozzleGlow.shaderParms[ SHADERPARM_TIMEOFFSET ]	= -MS2SEC( gameLocal.time );
		GetGlobalJointTransform( true, ventLightJointView, nozzleGlow.origin, nozzleGlow.axis );
		nozzleGlowHandle = gameRenderWorld->AddLightDef(&nozzleGlow);
	}

	GetGlobalJointTransform( true, ventLightJointView, nozzleGlow.origin, nozzleGlow.axis );

	nozzleGlow.shaderParms[ SHADERPARM_RED ] = nozzleGlowColor.x * s;
	nozzleGlow.shaderParms[ SHADERPARM_GREEN ] = nozzleGlowColor.y * s;
	nozzleGlow.shaderParms[ SHADERPARM_BLUE ] = nozzleGlowColor.z * s;
	gameRenderWorld->UpdateLightDef(nozzleGlowHandle, &nozzleGlow);
}


/*
================
idWeapon::BloodSplat
================
*/
bool idWeapon::BloodSplat( float size ) {
	float s, c;
	idMat3 localAxis, axistemp;
	idVec3 localOrigin, normal;

	if ( hasBloodSplat ) {
		return true;
	}

	hasBloodSplat = true;

	if ( modelDefHandle < 0 ) {
		return false;
	}

	if ( !GetGlobalJointTransform( true, ejectJointView, localOrigin, localAxis ) ) {
		return false;
	}

	localOrigin[0] += gameLocal.random.RandomFloat() * -10.0f;
	localOrigin[1] += gameLocal.random.RandomFloat() * 1.0f;
	localOrigin[2] += gameLocal.random.RandomFloat() * -2.0f;

	normal = idVec3( gameLocal.random.CRandomFloat(), -gameLocal.random.RandomFloat(), -1 );
	normal.Normalize();

	idMath::SinCos16( gameLocal.random.RandomFloat() * idMath::TWO_PI, s, c );

	localAxis[2] = -normal;
	localAxis[2].NormalVectors( axistemp[0], axistemp[1] );
	localAxis[0] = axistemp[ 0 ] * c + axistemp[ 1 ] * -s;
	localAxis[1] = axistemp[ 0 ] * -s + axistemp[ 1 ] * -c;

	localAxis[0] *= 1.0f / size;
	localAxis[1] *= 1.0f / size;

	idPlane		localPlane[2];

	localPlane[0] = localAxis[0];
	localPlane[0][3] = -(localOrigin * localAxis[0]) + 0.5f;

	localPlane[1] = localAxis[1];
	localPlane[1][3] = -(localOrigin * localAxis[1]) + 0.5f;

	const idMaterial *mtr = declManager->FindMaterial( "textures/decals/duffysplatgun" );

	gameRenderWorld->ProjectOverlay( modelDefHandle, localPlane, mtr );

	return true;
}


/***********************************************************************

	Visual presentation

***********************************************************************/

/*
================
idWeapon::MuzzleRise

The machinegun and chaingun will incrementally back up as they are being fired
================
*/
void idWeapon::MuzzleRise( idVec3 &origin, idMat3 &axis ) {
	int			time;
	float		amount;
	idAngles	ang;
	idVec3		offset;

	time = kick_endtime - gameLocal.time;
	if ( time <= 0 ) {
		return;
	}

	if ( muzzle_kick_maxtime <= 0 ) {
		return;
	}

	if ( time > muzzle_kick_maxtime ) {
		time = muzzle_kick_maxtime;
	}

	amount = ( float )time / ( float )muzzle_kick_maxtime;
	ang		= muzzle_kick_angles * amount;
	offset	= muzzle_kick_offset * amount;

	origin = origin - axis * offset;
	axis = ang.ToMat3() * axis;
}

/*
================
idWeapon::ConstructScriptObject

Called during idEntity::Spawn.  Calls the constructor on the script object.
Can be overridden by subclasses when a thread doesn't need to be allocated.
================
*/
idThread *idWeapon::ConstructScriptObject( void ) {
	const function_t *constructor;

	thread->EndThread();

	// call script object's constructor
	constructor = scriptObject.GetConstructor();
	if ( !constructor ) {
		gameLocal.Error( "Missing constructor on '%s' for weapon", scriptObject.GetTypeName() );
	}

	// init the script object's data
	scriptObject.ClearObject();
	thread->CallFunction( this, constructor, true );
	thread->Execute();

	return thread;
}

/*
================
idWeapon::DeconstructScriptObject

Called during idEntity::~idEntity.  Calls the destructor on the script object.
Can be overridden by subclasses when a thread doesn't need to be allocated.
Not called during idGameLocal::MapShutdown.
================
*/
void idWeapon::DeconstructScriptObject( void ) {
	const function_t *destructor;

	if ( !thread ) {
		return;
	}

	// don't bother calling the script object's destructor on map shutdown
	if ( gameLocal.GameState() == GAMESTATE_SHUTDOWN ) {
		return;
	}

	thread->EndThread();

	// call script object's destructor
	destructor = scriptObject.GetDestructor();
	if ( destructor ) {
		// start a thread that will run immediately and end
		thread->CallFunction( this, destructor, true );
		thread->Execute();
		thread->EndThread();
	}

	// clear out the object's memory
	scriptObject.ClearObject();
}

/*
================
idWeapon::UpdateScript
================
*/
void idWeapon::UpdateScript( void ) {
	int	count;

	if ( !isLinked ) {
		return;
	}

	// only update the script on new frames
	if ( !gameLocal.isNewFrame ) {
		return;
	}

	if ( idealState.Length() ) {
		SetState( idealState, animBlendFrames );
	}

	// update script state, which may call Event_LaunchProjectiles, among other things
	count = 10;
	while( ( thread->Execute() || idealState.Length() ) && count-- ) {
		// happens for weapons with no clip (like grenades)
		if ( idealState.Length() ) {
			SetState( idealState, animBlendFrames );
		}
	}

	WEAPON_RELOAD = false;
}

/*
================
idWeapon::AlertMonsters
================
*/
void idWeapon::AlertMonsters( void ) {
	trace_t	tr;
	idEntity *ent;
	idVec3 end = muzzleFlash.origin + muzzleFlash.axis * muzzleFlash.target;

	gameLocal.clip.TracePoint( tr, muzzleFlash.origin, end, CONTENTS_OPAQUE | MASK_SHOT_RENDERMODEL | CONTENTS_FLASHLIGHT_TRIGGER, owner );
	if ( g_debugWeapon.GetBool() ) {
		gameRenderWorld->DebugLine( colorYellow, muzzleFlash.origin, end, 0 );
		gameRenderWorld->DebugArrow( colorGreen, muzzleFlash.origin, tr.endpos, 2, 0 );
	}

	if ( tr.fraction < 1.0f ) {
		ent = gameLocal.GetTraceEntity( tr );
		if ( ent->IsType( idAI::Type ) ) {
			static_cast<idAI *>( ent )->TouchedByFlashlight( owner );
		} else if ( ent->IsType( idTrigger::Type ) ) {
			ent->Signal( SIG_TOUCH );
			ent->ProcessEvent( &EV_Touch, owner, &tr );
		}
	}

	// jitter the trace to try to catch cases where a trace down the center doesn't hit the monster
	end += muzzleFlash.axis * muzzleFlash.right * idMath::Sin16( MS2SEC( gameLocal.time ) * 31.34f );
	end += muzzleFlash.axis * muzzleFlash.up * idMath::Sin16( MS2SEC( gameLocal.time ) * 12.17f );
	gameLocal.clip.TracePoint( tr, muzzleFlash.origin, end, CONTENTS_OPAQUE | MASK_SHOT_RENDERMODEL | CONTENTS_FLASHLIGHT_TRIGGER, owner );
	if ( g_debugWeapon.GetBool() ) {
		gameRenderWorld->DebugLine( colorYellow, muzzleFlash.origin, end, 0 );
		gameRenderWorld->DebugArrow( colorGreen, muzzleFlash.origin, tr.endpos, 2, 0 );
	}

	if ( tr.fraction < 1.0f ) {
		ent = gameLocal.GetTraceEntity( tr );
		if ( ent->IsType( idAI::Type ) ) {
			static_cast<idAI *>( ent )->TouchedByFlashlight( owner );
		} else if ( ent->IsType( idTrigger::Type ) ) {
			ent->Signal( SIG_TOUCH );
			ent->ProcessEvent( &EV_Touch, owner, &tr );
		}
	}
}

/*
================
idWeapon::PresentWeapon
================
*/
void idWeapon::PresentWeapon( bool showViewModel ) {
	// Older saves restore the world model on the weapon-specific joint.
	// Rebind it to the wrist after the owner and weapon model have been restored.
	if ( checkRestoredWorldBinding && weaponDef && worldModel.GetEntity() ) {
		checkRestoredWorldBinding = false;
		idEntity *world = worldModel.GetEntity();
		const char *attach = weaponDef->dict.GetString( "joint_attach" );
		if ( !idStr::Icmp( attach, "Rhand1" ) || !idStr::Icmp( attach, "Lhand1" ) ) {
			if ( world->GetBindMaster() != owner ) {
				InitWorldModel( weaponDef );
				if ( IsHidden() ) {
					world->Hide();
				}
			} else if ( world->GetBindJoint() != owner->GetAnimator()->GetJointHandle( attach ) ) {
				world->BindToJoint( owner, attach, true );
				world->GetPhysics()->SetOrigin( vec3_origin );
				world->GetPhysics()->SetAxis( mat3_identity );
			}
		}
	}

	playerViewOrigin = owner->firstPersonViewOrigin;
	playerViewAxis = owner->firstPersonViewAxis;

	// calculate weapon position based on player movement bobbing
	owner->CalculateViewWeaponPos( viewWeaponOrigin, viewWeaponAxis );

	// hide offset is for dropping the gun when approaching a GUI or NPC
	// This is simpler to manage than doing the weapon put-away animation
	if ( gameLocal.time - hideStartTime < hideTime ) {
		float frac = ( float )( gameLocal.time - hideStartTime ) / ( float )hideTime;
		if ( hideStart < hideEnd ) {
			frac = 1.0f - frac;
			frac = 1.0f - frac * frac;
		} else {
			frac = frac * frac;
		}
		hideOffset = hideStart + ( hideEnd - hideStart ) * frac;
	} else {
		hideOffset = hideEnd;
		if ( hide && disabled ) {
			Hide();
		}
	}
	viewWeaponOrigin += hideOffset * viewWeaponAxis[ 2 ];

	// kick up based on repeat firing
	MuzzleRise( viewWeaponOrigin, viewWeaponAxis );

	// set the physics position and orientation
	GetPhysics()->SetOrigin( viewWeaponOrigin );
	GetPhysics()->SetAxis( viewWeaponAxis );
	HL2UpdateMinLight();
	UpdateVisuals();

	// update the weapon script
	UpdateScript();

	UpdateGUI();

	// update animation
	UpdateAnimation();

	// only show the surface in player view
	renderEntity.allowSurfaceInViewID = owner->entityNumber+1;

	// crunch the depth range so it never pokes into walls this breaks the machine gun gui
	renderEntity.weaponDepthHack = true;

	// present the model
	if ( showViewModel ) {
		Present();
	} else {
		FreeModelDef();
	}

	if ( worldModel.GetEntity() && worldModel.GetEntity()->GetRenderEntity() ) {
		// deal with the third-person visible world model
		// don't show shadows of the world model in first person
		if ( gameLocal.isMultiplayer || g_showPlayerShadow.GetBool() || pm_thirdPerson.GetBool() ) {
			worldModel.GetEntity()->GetRenderEntity()->suppressShadowInViewID	= 0;
		} else {
			worldModel.GetEntity()->GetRenderEntity()->suppressShadowInViewID	= owner->entityNumber+1;
			worldModel.GetEntity()->GetRenderEntity()->suppressShadowInLightID = LIGHTID_VIEW_MUZZLE_FLASH + owner->entityNumber;
		}
	}

	if ( nozzleFx ) {
		UpdateNozzleFx();
	}

	// muzzle smoke
	if ( showViewModel && !disabled && weaponSmoke && ( weaponSmokeStartTime != 0 ) ) {
		// use the barrel joint if available
		if ( barrelJointView ) {
			GetGlobalJointTransform( true, barrelJointView, muzzleOrigin, muzzleAxis );
		} else {
			// default to going straight out the view
			muzzleOrigin = playerViewOrigin;
			muzzleAxis = playerViewAxis;
		}
		// spit out a particle
		if ( !gameLocal.smokeParticles->EmitSmoke( weaponSmoke, weaponSmokeStartTime, gameLocal.random.RandomFloat(), muzzleOrigin, muzzleAxis ) ) {
			weaponSmokeStartTime = ( continuousSmoke ) ? gameLocal.time : 0;
		}
	}

	if ( showViewModel && strikeSmoke && strikeSmokeStartTime != 0 ) {
		// spit out a particle
		if ( !gameLocal.smokeParticles->EmitSmoke( strikeSmoke, strikeSmokeStartTime, gameLocal.random.RandomFloat(), strikePos, strikeAxis ) ) {
			strikeSmokeStartTime = 0;
		}
	}

	// remove the muzzle flash light when it's done
	if ( ( !lightOn && ( gameLocal.time >= muzzleFlashEnd ) ) || IsHidden() ) {
		if ( muzzleFlashHandle != -1 ) {
			gameRenderWorld->FreeLightDef( muzzleFlashHandle );
			muzzleFlashHandle = -1;
		}
		if ( worldMuzzleFlashHandle != -1 ) {
			gameRenderWorld->FreeLightDef( worldMuzzleFlashHandle );
			worldMuzzleFlashHandle = -1;
		}
	}

	// update the muzzle flash light, so it moves with the gun
	if ( muzzleFlashHandle != -1 ) {
		UpdateFlashPosition();
		gameRenderWorld->UpdateLightDef( muzzleFlashHandle, &muzzleFlash );
		gameRenderWorld->UpdateLightDef( worldMuzzleFlashHandle, &worldMuzzleFlash );

		// wake up monsters with the flashlight
		if ( !gameLocal.isMultiplayer && lightOn && !owner->fl.notarget ) {
			AlertMonsters();
		}
	}

	// update the gui light
	if ( guiLight.lightRadius[0] && guiLightJointView != INVALID_JOINT ) {
		GetGlobalJointTransform( true, guiLightJointView, guiLight.origin, guiLight.axis );

		if ( ( guiLightHandle != -1 ) ) {
			gameRenderWorld->UpdateLightDef( guiLightHandle, &guiLight );
		} else {
			guiLightHandle = gameRenderWorld->AddLightDef( &guiLight );
		}
	}

	if ( status != WP_READY && sndHum ) {
		StopSound( SND_CHANNEL_BODY, false );
	}

	UpdateSound();
	UpdateHL2Laser();	// D3HL2
	UpdateHL2Beam();
	UpdateHL2Glows( showViewModel && !hide && status != WP_HOLSTERED && !IsHidden() );
	UpdateHL2Zap( showViewModel && !hide && status != WP_HOLSTERED && !IsHidden() );
	UpdateHL2Muzzle( showViewModel && !hide && status != WP_HOLSTERED && !IsHidden() );
	UpdateHL2Charger( showViewModel && !hide && status != WP_HOLSTERED && !IsHidden() );
	UpdateHL2Smoke( showViewModel && !hide && status != WP_HOLSTERED && !IsHidden() );
	if ( hl2Gravity.Holding() && owner ) {
		hl2Gravity.Update( owner );
	}
	hl2Gravity.UpdateBoogie();
	hl2Gravity.SetMega( weaponDef && weaponDef->dict.GetBool( "hl2_mega" ) );
	if ( owner && owner == gameLocal.GetLocalPlayer() && status != WP_HOLSTERED ) {
		hl2Gravity.UpdateClaws( owner, this );	// only a view model with prongs_shut / prongs_open anims has claws
	}
}

/*
================
idWeapon::UpdateHL2Laser

D3HL2: the RPG's laser dot (weapon_rpg.cpp CLaserDot): where the view hits, drawn as a red glow sprite
(models/hl2/laserdot/laserdot.ase). The missile steers to it (idHL2Missile).
================
*/
void idWeapon::UpdateHL2Laser( void ) {
	if ( !hl2LaserOn || !owner || owner->health <= 0 || gameLocal.inCinematic ) {	// no laser in cutscenes
		if ( hl2DotHandle != -1 ) {
			gameRenderWorld->FreeEntityDef( hl2DotHandle );
			hl2DotHandle = -1;
		}
		return;
	}
	trace_t tr;
	hl2LaserStart = playerViewOrigin;
	idVec3 end = hl2LaserStart + playerViewAxis[ 0 ] * 8192.0f;
	gameLocal.clip.TracePoint( tr, hl2LaserStart, end, MASK_SHOT_RENDERMODEL, owner );
	// SetLaserPosition pulls the sprite slightly off the surface
	hl2LaserDot = tr.endpos - playerViewAxis[ 0 ] * 2.0f;

	if ( !hl2DotEntity.hModel ) {
		memset( &hl2DotEntity, 0, sizeof( hl2DotEntity ) );
		hl2DotEntity.hModel = renderModelManager->FindModel( "models/hl2/laserdot/laserdot.ase" );
		hl2DotEntity.shaderParms[ SHADERPARM_RED ] = 1.0f;
		hl2DotEntity.shaderParms[ SHADERPARM_GREEN ] = 1.0f;
		hl2DotEntity.shaderParms[ SHADERPARM_BLUE ] = 1.0f;
		hl2DotEntity.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		hl2DotEntity.noShadow = true;
		hl2DotEntity.weaponDepthHack = false;
	}
	hl2DotEntity.origin = hl2LaserDot;
	hl2DotEntity.axis = playerViewAxis;
	hl2DotEntity.bounds = hl2DotEntity.hModel->Bounds( &hl2DotEntity );
	if ( hl2DotHandle == -1 ) {
		hl2DotHandle = gameRenderWorld->AddEntityDef( &hl2DotEntity );
	} else {
		gameRenderWorld->UpdateEntityDef( hl2DotHandle, &hl2DotEntity );
	}
}

/*
================
idWeapon::HL2MuzzleFlash

D3HL2: HL2's first person muzzle flash (c_te_legacytempents.cpp MuzzleFlash_<type>_Player), on the view model's
"flash" joint (the "muzzle" attachment, x forward): five sprites in a row along the barrel, each a random one of
effects/muzzleflash1..4 (combinemuzzle1..2 for the AR2), random roll, smaller further out, yellow-white, shown for
the particle's die time but at least one frame. Weapon def key "hl2_muzzle": pistol, smg1, combine, shotgun, 357.
The pistol's and the 357's smoke puffs are not drawn.
================
*/
void idWeapon::HL2MuzzleFlash( void ) {
	const char *type = weaponDef ? weaponDef->dict.GetString( "hl2_muzzle" ) : "";
	if ( !*type || !g_muzzleFlash.GetBool() || owner == NULL || flashJointView == INVALID_JOINT ) {
		return;
	}
	float spacing = 8.0f, minScale = 1.25f, maxScale = 1.5f, shrink = 6.0f, top = 8.0f, life = 0.025f;
	int numMaterials = 4;
	const char *material = "hl2/muzzle_muzzleflash%d";
	if ( !idStr::Icmp( type, "combine" ) ) {
		minScale = 2.0f; maxScale = 2.25f; shrink = 12.0f; top = 12.0f;
		numMaterials = 2;
		material = "hl2/muzzle_combinemuzzle%d";
	} else if ( !idStr::Icmp( type, "pistol" ) ) {
		spacing = 4.0f; minScale = 1.0f; maxScale = 1.25f; life = 0.01f;
	} else if ( !idStr::Icmp( type, "357" ) ) {
		life = 0.01f;
	} else if ( !idStr::Icmp( type, "shotgun" ) ) {
		life = 0.0001f;
	}
	idRandom &rnd = gameLocal.random;
	const float scale = minScale + rnd.RandomFloat() * ( maxScale - minScale );
	// one game frame at least: HL2 draws a particle once even when its die time is shorter than a frame
	const int endTime = gameLocal.time + Max( (int)SEC2MS( life ), gameLocal.msec ) + 1;
	for ( int i = 0; i < 5 && i < HL2_MAX_MUZZLE; i++ ) {
		hl2MuzzleSprite_t &s = hl2Muzzle[ i ];
		renderEntity_t &ent = s.ent;
		memset( &ent, 0, sizeof( ent ) );
		ent.hModel = renderModelManager->FindModel( "_sprite" );
		ent.customShader = declManager->FindMaterial( va( material, 1 + rnd.RandomInt( numMaterials ) ) );
		ent.noShadow = true;
		ent.noSelfShadow = true;
		// drawn with the view model (its fov and depth range: never inside a wall, as HL2's _noz sprites), sized down by
		// HL2ViewModelScale so it shows as big as HL2 draws it with the world's fov (FormatViewModelAttachment)
		ent.weaponDepthHack = true;
		ent.allowSurfaceInViewID = owner->entityNumber + 1;
		const int n = i + 1;
		// m_uchStartSize is the half width
		const float half = ( 6.0f + rnd.RandomFloat() * 2.0f ) * ( top - n ) / shrink * scale;
		ent.shaderParms[ SHADERPARM_RED ] = 1.0f;
		ent.shaderParms[ SHADERPARM_GREEN ] = 1.0f;
		ent.shaderParms[ SHADERPARM_BLUE ] = ( 200 + rnd.RandomInt( 56 ) ) / 255.0f;
		ent.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		s.width = half * 2.0f;
		// the roll goes into the axis: _sprite is a quad in the entity's yz plane
		ent.shaderParms[ 10 ] = rnd.RandomFloat() * 360.0f;
		s.forward = n * spacing * scale;
		s.endTime = endTime;
	}
	UpdateHL2Muzzle( true );

	// the smoke: MuzzleFlash_Pistol_Player (3 shots in 4) / MuzzleFlash_357_Player, a g_Mat_DustPuff particle 8 units
	// out along the muzzle, off forward and a little up, grey 200..255, alpha 64..128 to 0, growing from 2..4 to 4x
	// (357: 8x), slowly rolling
	const bool pistol = !idStr::Icmp( type, "pistol" ), magnum = !idStr::Icmp( type, "357" );
	if ( !( pistol && rnd.RandomInt( 4 ) != 0 ) && !magnum ) {
		return;
	}
	int slot = 0;
	for ( int i = 1; i < HL2_MAX_SMOKE; i++ ) {
		if ( hl2Smoke[ i ].start < hl2Smoke[ slot ].start ) {
			slot = i;
		}
	}
	hl2SmokePuff_t &p = hl2Smoke[ slot ];
	idVec3 origin;
	idMat3 axis;
	GetGlobalJointTransform( true, flashJointView, origin, axis );
	p.origin = origin + axis[ 0 ] * 8.0f;
	p.velocity = axis[ 0 ] * ( magnum ? 8.0f + rnd.RandomFloat() * 56.0f : 48.0f + rnd.RandomFloat() * 16.0f );
	p.velocity.z += 4.0f + rnd.RandomFloat() * 12.0f;
	p.start = gameLocal.time;
	p.life = (int)SEC2MS( magnum ? 0.5f + rnd.RandomFloat() * 0.5f : 0.25f + rnd.RandomFloat() * 0.25f );
	p.width0 = 2.0f * ( 2 + rnd.RandomInt( 3 ) );
	p.width1 = p.width0 * ( magnum ? 8.0f : 4.0f );
	p.alpha = ( 64 + rnd.RandomInt( 65 ) ) / 255.0f;
	p.roll = rnd.RandomFloat() * 360.0f;
	p.rollSpeed = RAD2DEG( ( magnum ? 0.5f : 0.1f ) * rnd.CRandomFloat() );
	const float grey = ( 200 + rnd.RandomInt( 56 ) ) / 255.0f;
	memset( &p.ent, 0, sizeof( p.ent ) );
	p.ent.hModel = renderModelManager->FindModel( "_sprite" );
	p.ent.customShader = declManager->FindMaterial( "hl2/rocketsmoke1" );
	p.ent.noShadow = true;
	p.ent.noSelfShadow = true;
	p.ent.weaponDepthHack = true;
	p.ent.allowSurfaceInViewID = owner->entityNumber + 1;
	p.ent.shaderParms[ SHADERPARM_RED ] = grey;
	p.ent.shaderParms[ SHADERPARM_GREEN ] = grey;
	p.ent.shaderParms[ SHADERPARM_BLUE ] = grey;
	UpdateHL2Smoke( true );
}

void idWeapon::UpdateHL2Smoke( bool show ) {
	for ( int i = 0; i < HL2_MAX_SMOKE; i++ ) {
		hl2SmokePuff_t &p = hl2Smoke[ i ];
		const int age = gameLocal.time - p.start;
		if ( !show || p.life <= 0 || age >= p.life || !p.ent.hModel ) {
			if ( p.handle != -1 ) {
				gameRenderWorld->FreeEntityDef( p.handle );
				p.handle = -1;
			}
			continue;
		}
		const float f = (float)age / p.life;
		const float sec = MS2SEC( age );
		p.ent.origin = p.origin + p.velocity * sec;
		p.ent.axis = idAngles( 0.0f, 0.0f, p.roll + p.rollSpeed * sec ).ToMat3() * playerViewAxis;
		const float width = ( p.width0 + ( p.width1 - p.width0 ) * f ) / HL2ViewModelScale();
		p.ent.shaderParms[ SHADERPARM_ALPHA ] = p.alpha * ( 1.0f - f );
		p.ent.shaderParms[ SHADERPARM_SPRITE_WIDTH ] = width;
		p.ent.shaderParms[ SHADERPARM_SPRITE_HEIGHT ] = width;
		p.ent.bounds = p.ent.hModel->Bounds( &p.ent );
		if ( p.handle == -1 ) {
			p.handle = gameRenderWorld->AddEntityDef( &p.ent );
		} else {
			gameRenderWorld->UpdateEntityDef( p.handle, &p.ent );
		}
	}
}

void idWeapon::UpdateHL2Muzzle( bool show ) {
	for ( int i = 0; i < HL2_MAX_MUZZLE; i++ ) {
		hl2MuzzleSprite_t &s = hl2Muzzle[ i ];
		if ( !show || gameLocal.time >= s.endTime || !s.ent.hModel || flashJointView == INVALID_JOINT ) {
			if ( s.handle != -1 ) {
				gameRenderWorld->FreeEntityDef( s.handle );
				s.handle = -1;
			}
			continue;
		}
		idVec3 origin;
		idMat3 axis;
		GetGlobalJointTransform( true, flashJointView, origin, axis );
		s.ent.origin = origin + axis[ 0 ] * s.forward;
		s.ent.shaderParms[ SHADERPARM_SPRITE_WIDTH ] = s.width / HL2ViewModelScale();
		s.ent.shaderParms[ SHADERPARM_SPRITE_HEIGHT ] = s.ent.shaderParms[ SHADERPARM_SPRITE_WIDTH ];
		s.ent.axis = idAngles( 0.0f, 0.0f, s.ent.shaderParms[ 10 ] ).ToMat3() * playerViewAxis;
		s.ent.bounds = s.ent.hModel->Bounds( &s.ent );
		if ( s.handle == -1 ) {
			s.handle = gameRenderWorld->AddEntityDef( &s.ent );
		} else {
			gameRenderWorld->UpdateEntityDef( s.handle, &s.ent );
		}
	}
}

/*
================
idWeapon::Event_HL2Charger

D3HL2: CWeaponCrossbow::SetChargerState from the crossbow script: 1 load (DoLoadEffect: a white blueflare1 flash,
scale 0.2, brightness 128, fading out), 2 charge (the light_glow02 charger to brightness 32 and scale 0.025 in
0.5 s), 3 ready (to 80 in 1 s, scale 0.1 in 0.5 s), 0 off. The charger is orange (255 128 0), additive, on the
view model's bolt tip (att_bolt_start, BOLT_TIP_ATTACHMENT) and drawn without depth test (_noz)
================
*/
void idWeapon::Event_HL2Charger( int state ) {
	const int now = gameLocal.time;
	switch ( state ) {
	case 1:
		hl2LoadFlashStart = now;
		break;
	case 2:
		hl2ChargerBright.Set( 32.0f, now, 500 );
		hl2ChargerScale.Set( 0.025f, now, 500 );
		break;
	case 3:
		hl2ChargerBright.Set( 80.0f, now, 1000 );
		hl2ChargerScale.Set( 0.1f, now, 500 );
		break;
	default:
		hl2ChargerBright.Set( 0.0f, now, 0 );
		break;
	}
}

void idWeapon::UpdateHL2Charger( bool show ) {
	jointHandle_t joint = animator.GetJointHandle( "att_bolt_start" );
	const int now = gameLocal.time;
	// DoLoadEffect's CrossbowLoad: electric sparks at the spark attachment, at the load flash
	jointHandle_t sparkJoint = animator.GetJointHandle( "att_spark" );
	if ( show && hl2LoadFlashStart && now - hl2LoadFlashStart < 600 && sparkJoint != INVALID_JOINT ) {
		const idDeclParticle *spark = static_cast<const idDeclParticle *>( declManager->FindType( DECL_PARTICLE, "hl2_xbow_spark", false ) );
		if ( spark ) {
			idVec3 sparkOrigin;
			idMat3 sparkAxis;
			GetGlobalJointTransform( true, sparkJoint, sparkOrigin, sparkAxis );
			gameLocal.smokeParticles->EmitSmoke( spark, hl2LoadFlashStart, 0.5f, HL2ViewModelPoint( sparkOrigin ), sparkAxis );
		}
	}
	for ( int k = 0; k < 2; k++ ) {
		renderEntity_t &ent = k ? hl2LoadFlashEnt : hl2ChargerEnt;
		qhandle_t &handle = k ? hl2LoadFlashHandle : hl2ChargerHandle;
		float bright, width;
		const float r = 1.0f, g = k ? 1.0f : 0.5f, b = k ? 1.0f : 0.0f;
		if ( k ) {
			// FadeOutFromSpawn: brightness down from 128 at about 400 a second
			bright = hl2LoadFlashStart ? 128.0f - MS2SEC( now - hl2LoadFlashStart ) * 400.0f : 0.0f;
			width = 0.2f * 64.0f;
		} else {
			bright = hl2ChargerBright.Get( now );
			width = hl2ChargerScale.Get( now ) * 128.0f;
		}
		if ( !show || joint == INVALID_JOINT || bright <= 0.0f || width <= 0.0f || owner == NULL ) {
			if ( handle != -1 ) {
				gameRenderWorld->FreeEntityDef( handle );
				handle = -1;
			}
			continue;
		}
		if ( handle == -1 ) {
			memset( &ent, 0, sizeof( ent ) );
			ent.hModel = renderModelManager->FindModel( "_sprite" );
			ent.customShader = declManager->FindMaterial( k ? "hl2/xbow_blast" : "hl2/xbow_charger" );
			ent.noShadow = true;
			ent.noSelfShadow = true;
			ent.weaponDepthHack = true;
			ent.allowSurfaceInViewID = owner->entityNumber + 1;
		}
		idVec3 origin;
		idMat3 axis;
		GetGlobalJointTransform( true, joint, origin, axis );
		ent.origin = origin;
		ent.axis = playerViewAxis;
		const float level = bright / 255.0f;
		width /= HL2ViewModelScale();
		ent.shaderParms[ SHADERPARM_RED ] = r * level;
		ent.shaderParms[ SHADERPARM_GREEN ] = g * level;
		ent.shaderParms[ SHADERPARM_BLUE ] = b * level;
		ent.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		ent.shaderParms[ SHADERPARM_SPRITE_WIDTH ] = width;
		ent.shaderParms[ SHADERPARM_SPRITE_HEIGHT ] = width;
		ent.bounds = ent.hModel->Bounds( &ent );
		if ( handle == -1 ) {
			handle = gameRenderWorld->AddEntityDef( &ent );
		} else {
			gameRenderWorld->UpdateEntityDef( handle, &ent );
		}
	}
}

void idWeapon::FreeHL2Muzzle( void ) {
	for ( int i = 0; i < HL2_MAX_MUZZLE; i++ ) {
		if ( hl2Muzzle[ i ].handle != -1 && gameRenderWorld ) {
			gameRenderWorld->FreeEntityDef( hl2Muzzle[ i ].handle );
		}
		hl2Muzzle[ i ].handle = -1;
		hl2Muzzle[ i ].endTime = 0;
	}
}

/*
================
idWeapon::UpdateHL2Glows

D3HL2: glow sprites on view model joints, as HL2 attaches CSprites to view model attachments (the gravity
gun's glows, weapon_physcannon.cpp). Weapon def keys "hl2_glow1".."hl2_glow16":
	"<joint> <sprite model> <r> <g> <b> <a> <always|idle|hold>"
idle / hold: only while the gravity gun holds nothing / something. The sprite models are camera-facing quads
(tools/build_sprites.py, material "colored": the colour is r g b times a, additive).
They flicker as HL2's (DoEffectIdle): each frame a brightness of 32..48 (the supercharged gun) or 16..24 (the plain
one) and a scale of 0.15..0.2 or 0.3..0.35, here as factors around the def's values; while an arc runs from a claw
(UpdateHL2Zap) that claw's tip glows up as HL2 turns its end sprite on.
================
*/
void idWeapon::UpdateHL2Glows( bool show ) {
	for ( int i = 0; i < HL2_MAX_GLOWS; i++ ) {
		const char *spec = weaponDef ? weaponDef->dict.GetString( va( "hl2_glow%d", i + 1 ) ) : "";
		bool on = show && *spec;
		char joint[ 64 ], model[ 128 ], mode[ 16 ];
		float r = 1.0f, g = 1.0f, b = 1.0f, a = 1.0f;
		if ( on && sscanf( spec, "%63s %127s %f %f %f %f %15s", joint, model, &r, &g, &b, &a, mode ) != 7 ) {
			on = false;
		}
		if ( on && !idStr::Icmp( mode, "idle" ) && hl2Gravity.Holding() ) {
			on = false;
		}
		if ( on && !idStr::Icmp( mode, "hold" ) && !hl2Gravity.Holding() ) {
			on = false;
		}
		jointHandle_t handle = on ? animator.GetJointHandle( joint ) : INVALID_JOINT;
		if ( handle == INVALID_JOINT ) {
			on = false;
		}
		if ( !on ) {
			if ( hl2GlowHandle[ i ] != -1 ) {
				gameRenderWorld->FreeEntityDef( hl2GlowHandle[ i ] );
				hl2GlowHandle[ i ] = -1;
			}
			continue;
		}
		renderEntity_t &ent = hl2GlowEntity[ i ];
		if ( !ent.hModel ) {
			memset( &ent, 0, sizeof( ent ) );
			ent.hModel = renderModelManager->FindModel( model );
			ent.noShadow = true;
			ent.noSelfShadow = true;
			ent.weaponDepthHack = true;
			ent.allowSurfaceInViewID = owner->entityNumber + 1;
		}
		idVec3 origin;
		idMat3 axis;
		GetGlobalJointTransform( true, handle, origin, axis );
		const bool mega = weaponDef->dict.GetBool( "hl2_mega" );
		float bright = 0.8f + 0.4f * gameLocal.random.RandomFloat();
		const float scale = mega ? ( 0.15f + 0.05f * gameLocal.random.RandomFloat() ) / 0.175f :
			( 0.3f + 0.05f * gameLocal.random.RandomFloat() ) / 0.325f;
		if ( hl2ZapLife > 0 && gameLocal.time - hl2ZapStart < hl2ZapLife && !idStr::Icmp( joint, va( "att_fork%dt", hl2ZapFork ) ) ) {
			bright *= 4.0f;
		}
		ent.origin = origin;
		ent.axis = mat3_identity * scale;
		ent.bounds = ent.hModel->Bounds( &ent );		// the model's own: the axis scales it
		ent.shaderParms[ SHADERPARM_RED ] = r * a * bright;
		ent.shaderParms[ SHADERPARM_GREEN ] = g * a * bright;
		ent.shaderParms[ SHADERPARM_BLUE ] = b * a * bright;
		ent.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		if ( hl2GlowHandle[ i ] == -1 ) {
			hl2GlowHandle[ i ] = gameRenderWorld->AddEntityDef( &ent );
		} else {
			gameRenderWorld->UpdateEntityDef( hl2GlowHandle[ i ], &ent );
		}
	}
}

/*
================
idWeapon::UpdateHL2Zap

D3HL2: the supercharged gravity gun's idle arcs (CWeaponPhysCannon::DoEffectIdle): one chance in 101 each 15 ms tick
a lightning beam (sprites/lgtning_noz: hl2/megabeam) from claw tip fork1t or fork2t to the core, noise 8..16, width
1 to 2..8, white, brightness 128, 0.2..0.4 s; the claw's end sprite on that long and Weapon_MegaPhysCannon.ChargeZap.
Here six _BEAM segments jittered sideways, as idAI's tesla arcs, on the view model (weapon depth hack, the owner's
view only)
================
*/
void idWeapon::UpdateHL2Zap( bool show ) {
	const bool mega = show && weaponDef && weaponDef->dict.GetBool( "hl2_mega" ) && owner;
	const int now = gameLocal.time;
	if ( mega && !( hl2ZapLife > 0 && now - hl2ZapStart < hl2ZapLife ) &&
		gameLocal.random.RandomFloat() < ( 1.0f / 101.0f ) * ( gameLocal.msec / 15.0f ) ) {
		hl2ZapStart = now;
		hl2ZapLife = (int)SEC2MS( 0.2f + 0.2f * gameLocal.random.RandomFloat() );
		hl2ZapFork = 1 + gameLocal.random.RandomInt( 2 );
		hl2ZapEndWidth = 2.0f + 6.0f * gameLocal.random.RandomFloat();
		StartSoundShader( declManager->FindSound( "hl2_megaphyscannon_chargezap" ), SND_CHANNEL_ANY, 0, false, NULL );
	}
	const bool alive = mega && hl2ZapLife > 0 && now - hl2ZapStart < hl2ZapLife;
	jointHandle_t from = alive ? animator.GetJointHandle( va( "att_fork%dt", hl2ZapFork ) ) : INVALID_JOINT;
	jointHandle_t to = alive ? animator.GetJointHandle( "barrel" ) : INVALID_JOINT;
	if ( from == INVALID_JOINT || to == INVALID_JOINT ) {
		for ( int i = 0; i < HL2_ZAP_SEGMENTS; i++ ) {
			if ( hl2ZapHandle[ i ] != -1 ) {
				gameRenderWorld->FreeEntityDef( hl2ZapHandle[ i ] );
				hl2ZapHandle[ i ] = -1;
			}
		}
		return;
	}
	idVec3 a, b;
	idMat3 axis;
	GetGlobalJointTransform( true, from, a, axis );
	GetGlobalJointTransform( true, to, b, axis );
	const idMaterial *mtr = declManager->FindMaterial( "hl2/megabeam" );
	const float level = 128.0f / 255.0f;
	// Source's beam noise is in its own units over the beam; about a quarter of this short beam's length
	const float noise = ( b - a ).LengthFast() * 0.25f;
	idVec3 start = a;
	for ( int j = 0; j < HL2_ZAP_SEGMENTS; j++ ) {
		renderEntity_t &beam = hl2ZapEntity[ j ];
		if ( hl2ZapHandle[ j ] == -1 ) {
			memset( &beam, 0, sizeof( beam ) );
			beam.hModel = renderModelManager->FindModel( "_BEAM" );
			beam.customShader = mtr;
			beam.noShadow = true;
			beam.axis = mat3_identity;
			beam.weaponDepthHack = true;
			beam.allowSurfaceInViewID = owner->entityNumber + 1;
		}
		const float f = (float)( j + 1 ) / HL2_ZAP_SEGMENTS;
		idVec3 end = a + ( b - a ) * f;
		if ( j < HL2_ZAP_SEGMENTS - 1 ) {
			end += idVec3( gameLocal.random.CRandomFloat(), gameLocal.random.CRandomFloat(), gameLocal.random.CRandomFloat() ) * noise;
		}
		beam.shaderParms[ SHADERPARM_RED ] = level;
		beam.shaderParms[ SHADERPARM_GREEN ] = level;
		beam.shaderParms[ SHADERPARM_BLUE ] = level;
		beam.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		// the view model is about a quarter of the world's scale: HL2's widths 1 .. 2-8 shrunk alike
		beam.shaderParms[ SHADERPARM_BEAM_WIDTH ] = 0.25f * ( 1.0f + ( hl2ZapEndWidth - 1.0f ) * f );
		beam.origin = start;
		beam.shaderParms[ SHADERPARM_BEAM_END_X ] = end.x;
		beam.shaderParms[ SHADERPARM_BEAM_END_Y ] = end.y;
		beam.shaderParms[ SHADERPARM_BEAM_END_Z ] = end.z;
		beam.bounds.Clear();
		beam.bounds.AddPoint( vec3_origin );
		beam.bounds.AddPoint( end - start );
		beam.bounds.ExpandSelf( 4.0f );
		if ( hl2ZapHandle[ j ] == -1 ) {
			hl2ZapHandle[ j ] = gameRenderWorld->AddEntityDef( &beam );
		} else {
			gameRenderWorld->UpdateEntityDef( hl2ZapHandle[ j ], &beam );
		}
		start = end;
	}
}

/*
================
idWeapon::GetHL2Laser
================
*/
bool idWeapon::GetHL2Laser( idVec3 &start, idVec3 &dot ) const {
	if ( !hl2LaserOn ) {
		return false;
	}
	start = hl2LaserStart;
	dot = hl2LaserDot;
	return true;
}

void idWeapon::SetHL2Missile( idEntity *missile ) {
	hl2Missile = missile;
}

void idWeapon::Event_HL2Laser( int on ) {
	hl2LaserOn = ( on != 0 );
	if ( hl2LaserOn ) {
		hl2LaserStart = playerViewOrigin;
		hl2LaserDot = playerViewOrigin + playerViewAxis[ 0 ] * 8192.0f;
	}
}

void idWeapon::Event_HL2PhysPrimary( void ) {
	int result = owner ? hl2Gravity.Primary( owner ) : 0;
	hl2Gravity.ClawsAfterPrimary( result );
	if ( result != idHL2GravityGun::PRIMARY_DRYFIRE ) {
		StartHL2Beam( hl2Gravity.EffectPos() );
	}
	idThread::ReturnInt( result );
}

/*
================
idWeapon::StartHL2Beam / UpdateHL2Beam

D3HL2: the gravity gun's shot (weapon_physcannon.cpp DoEffectLaunch): for 0.1 s a beam of sprites/orangelight1
from the muzzle to where the punt or throw went (CBeam width 6.4 -> 12.8: the middle, 9.6), and sparks there
(GaussExplosion). Weapon def keys "hl2_beam_material", "hl2_beam_width", "hl2_beam_spark" (a particle).
================
*/
void idWeapon::StartHL2Beam( const idVec3 &target ) {
	const char *mtr = weaponDef->dict.GetString( "hl2_beam_material" );
	if ( !*mtr ) {
		return;
	}
	hl2BeamTarget = target;
	hl2BeamStart = gameLocal.time;
	hl2BeamEnd = gameLocal.time + SEC2MS( weaponDef->dict.GetFloat( "hl2_beam_time", "0.1" ) );
	const char *spark = weaponDef->dict.GetString( "hl2_beam_spark" );
	if ( *spark ) {
		const idDeclParticle *prt = static_cast<const idDeclParticle *>( declManager->FindType( DECL_PARTICLE, spark ) );
		idVec3 dir = target - playerViewOrigin;
		dir.Normalize();
		gameLocal.smokeParticles->EmitSmoke( prt, gameLocal.time, gameLocal.random.RandomFloat(), target - dir * 4.0f, ( -dir ).ToMat3() );
	}
	UpdateHL2Beam();
}

void idWeapon::UpdateHL2Beam( void ) {
	if ( gameLocal.time >= hl2BeamEnd || !owner || barrelJointView == INVALID_JOINT ) {
		for ( int i = 0; i < HL2_BEAM_SEGMENTS; i++ ) {
			if ( hl2BeamHandle[ i ] != -1 ) {
				gameRenderWorld->FreeEntityDef( hl2BeamHandle[ i ] );
				hl2BeamHandle[ i ] = -1;
			}
		}
		if ( hl2BlastHandle != -1 ) {
			gameRenderWorld->FreeEntityDef( hl2BlastHandle );
			hl2BlastHandle = -1;
		}
		return;
	}
	idMat3 axis;
	idVec3 barrel;
	GetGlobalJointTransform( true, barrelJointView, barrel, axis );
	// the beam starts where the muzzle is on screen
	const idVec3 start = HL2ViewModelPoint( barrel );
	const float width = weaponDef->dict.GetFloat( "hl2_beam_width", "9.6" );
	const float life = idMath::ClampFloat( 0.0f, 1.0f, (float)( hl2BeamEnd - gameLocal.time ) / Max( hl2BeamEnd - hl2BeamStart, 1 ) );

	// CBeam SetNoise( 2 ): jagged, new every frame; SetWidth 6.4 at the target, SetEndWidth 12.8 at the muzzle
	idVec3 from = start;
	for ( int i = 0; i < HL2_BEAM_SEGMENTS; i++ ) {
		renderEntity_t &beam = hl2BeamEntity[ i ];
		if ( !beam.hModel ) {
			memset( &beam, 0, sizeof( beam ) );
			beam.hModel = renderModelManager->FindModel( "_BEAM" );
			beam.customShader = declManager->FindMaterial( weaponDef->dict.GetString( "hl2_beam_material" ) );
			beam.noShadow = true;
			beam.axis = mat3_identity;
		}
		const float f = (float)( i + 1 ) / HL2_BEAM_SEGMENTS;
		idVec3 to = start + ( hl2BeamTarget - start ) * f;
		if ( i < HL2_BEAM_SEGMENTS - 1 ) {
			const float noise = weaponDef->dict.GetFloat( "hl2_beam_noise", "2.5" );
			to += idVec3( gameLocal.random.CRandomFloat(), gameLocal.random.CRandomFloat(), gameLocal.random.CRandomFloat() ) * noise;
		}
		beam.shaderParms[ SHADERPARM_RED ] = life;
		beam.shaderParms[ SHADERPARM_GREEN ] = life;
		beam.shaderParms[ SHADERPARM_BLUE ] = life;
		beam.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		beam.shaderParms[ SHADERPARM_BEAM_WIDTH ] = width * ( 1.33f - 0.67f * f );
		beam.origin = from;
		beam.shaderParms[ SHADERPARM_BEAM_END_X ] = to.x;
		beam.shaderParms[ SHADERPARM_BEAM_END_Y ] = to.y;
		beam.shaderParms[ SHADERPARM_BEAM_END_Z ] = to.z;
		beam.bounds.Clear();
		beam.bounds.AddPoint( vec3_origin );
		beam.bounds.AddPoint( to - from );
		beam.bounds.ExpandSelf( 16.0f );
		if ( hl2BeamHandle[ i ] == -1 ) {
			hl2BeamHandle[ i ] = gameRenderWorld->AddEntityDef( &beam );
		} else {
			gameRenderWorld->UpdateEntityDef( hl2BeamHandle[ i ], &beam );
		}
		from = to;
	}

	// m_hBlastSprite: at the muzzle, SetScale( 2, 0.1 ), SetBrightness( 0, 0.1 )
	const char *blast = weaponDef->dict.GetString( "hl2_blast_material" );
	if ( *blast ) {
		if ( !hl2BlastEntity.hModel ) {
			memset( &hl2BlastEntity, 0, sizeof( hl2BlastEntity ) );
			hl2BlastEntity.hModel = renderModelManager->FindModel( "_SPRITE" );
			hl2BlastEntity.customShader = declManager->FindMaterial( blast );
			hl2BlastEntity.noShadow = true;
			hl2BlastEntity.axis = mat3_identity;
		}
		const float size = weaponDef->dict.GetFloat( "hl2_blast_size", "14" ) * ( 1.0f - 0.5f * life );
		hl2BlastEntity.origin = start;
		hl2BlastEntity.shaderParms[ SHADERPARM_RED ] = life;
		hl2BlastEntity.shaderParms[ SHADERPARM_GREEN ] = life;
		hl2BlastEntity.shaderParms[ SHADERPARM_BLUE ] = life;
		hl2BlastEntity.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		hl2BlastEntity.shaderParms[ SHADERPARM_SPRITE_WIDTH ] = size;
		hl2BlastEntity.shaderParms[ SHADERPARM_SPRITE_HEIGHT ] = size;
		hl2BlastEntity.bounds.Clear();
		hl2BlastEntity.bounds.AddPoint( idVec3( -size, -size, -size ) );
		hl2BlastEntity.bounds.AddPoint( idVec3( size, size, size ) );
		if ( hl2BlastHandle == -1 ) {
			hl2BlastHandle = gameRenderWorld->AddEntityDef( &hl2BlastEntity );
		} else {
			gameRenderWorld->UpdateEntityDef( hl2BlastHandle, &hl2BlastEntity );
		}
	}
}

/*
================
idWeapon::HL2ViewModelPoint

D3HL2: the view weapon is projected with r_weaponFov (renderer RB_EnterWeaponDepthHack): a point of it
appears where a world point at the same depth but tan( fov / 2 ) / tan( r_weaponFov / 2 ) farther off the
view centre would be. Returns that world point, where the joint is on screen (beam start, brass).
================
*/
float idWeapon::HL2ViewModelScale( void ) const {
	float weaponFov = cvarSystem->GetCVarFloat( "r_weaponFov" );
	if ( weaponFov <= 0.0f || !owner ) {
		return 1.0f;
	}
	return idMath::Tan( DEG2RAD( owner->CalcFov( true ) ) * 0.5f ) / idMath::Tan( DEG2RAD( weaponFov ) * 0.5f );
}

idVec3 idWeapon::HL2ViewModelPoint( const idVec3 &point ) const {
	idVec3 local = ( point - playerViewOrigin ) * playerViewAxis.Transpose();
	float weaponFov = cvarSystem->GetCVarFloat( "r_weaponFov" );
	if ( weaponFov > 0.0f && owner ) {
		float scale = idMath::Tan( DEG2RAD( owner->CalcFov( true ) ) * 0.5f ) / idMath::Tan( DEG2RAD( weaponFov ) * 0.5f );
		local.y *= scale;
		local.z *= scale;
	}
	return playerViewOrigin + local * playerViewAxis;
}

void idWeapon::Event_HL2PhysSecondary( void ) {
	int result = owner ? hl2Gravity.Secondary( owner ) : 0;
	hl2Gravity.ClawsAfterSecondary( result );
	idThread::ReturnInt( result );
}

void idWeapon::Event_HL2PhysHolding( void ) {
	idThread::ReturnInt( hl2Gravity.Holding() );
}

void idWeapon::Event_HL2PhysDrop( void ) {
	hl2Gravity.Drop();
}

/*
================
idWeapon::Event_HL2Lowered

D3HL2: the player looks at a GUI or talks to someone (Doom's LowerWeapon): HL2 weapons play their lowered
anims (CBaseHLCombatWeapon::Lower) instead of dropping out of view
================
*/
void idWeapon::Event_HL2Lowered( void ) {
	idThread::ReturnInt( hide );
}

void idWeapon::Event_HL2MissileAlive( void ) {
	idEntity *missile = hl2Missile.GetEntity();
	idThread::ReturnInt( missile != NULL && missile->IsType( idHL2Missile::Type ) && static_cast<idHL2Missile *>( missile )->IsFlying() );
}

/*
================
idWeapon::EnterCinematic
================
*/
void idWeapon::EnterCinematic( void ) {
	StopSound( SND_CHANNEL_ANY, false );

	if ( isLinked ) {
		SetState( "EnterCinematic", 0 );
		thread->Execute();

		WEAPON_ATTACK		= false;
		WEAPON_ATTACK2		= false;
		WEAPON_RELOAD		= false;
		WEAPON_NETRELOAD	= false;
		WEAPON_NETENDRELOAD	= false;
		WEAPON_NETFIRING	= false;
		WEAPON_RAISEWEAPON	= false;
		WEAPON_LOWERWEAPON	= false;
	}

	disabled = true;

	LowerWeapon();
}

/*
================
idWeapon::ExitCinematic
================
*/
void idWeapon::ExitCinematic( void ) {
	disabled = false;

	if ( isLinked ) {
		SetState( "ExitCinematic", 0 );
		thread->Execute();
	}

	RaiseWeapon();
}

/*
================
idWeapon::NetCatchup
================
*/
void idWeapon::NetCatchup( void ) {
	if ( isLinked ) {
		SetState( "NetCatchup", 0 );
		thread->Execute();
	}
}

/*
================
idWeapon::GetZoomFov
================
*/
int	idWeapon::GetZoomFov( void ) {
	return zoomFov;
}

/*
================
idWeapon::GetWeaponAngleOffsets
================
*/
void idWeapon::GetWeaponAngleOffsets( int *average, float *scale, float *max ) {
	*average = weaponAngleOffsetAverages;
	*scale = weaponAngleOffsetScale;
	*max = weaponAngleOffsetMax;
}

/*
================
idWeapon::GetWeaponTimeOffsets
================
*/
void idWeapon::GetWeaponTimeOffsets( float *time, float *scale ) {
	*time = weaponOffsetTime;
	*scale = weaponOffsetScale;
}


/***********************************************************************

	Ammo

***********************************************************************/

/*
================
idWeapon::GetAmmoNumForName
================
*/
ammo_t idWeapon::GetAmmoNumForName( const char *ammoname ) {
	int num;
	const idDict *ammoDict;

	assert( ammoname );

	ammoDict = gameLocal.FindEntityDefDict( "ammo_types", false );
	if ( !ammoDict ) {
		gameLocal.Error( "Could not find entity definition for 'ammo_types'\n" );
	}

	if ( !ammoname[ 0 ] ) {
		return 0;
	}

	if ( !ammoDict->GetInt( ammoname, "-1", num ) ) {
		gameLocal.Error( "Unknown ammo type '%s'", ammoname );
	}

	if ( ( num < 0 ) || ( num >= AMMO_NUMTYPES ) ) {
		gameLocal.Error( "Ammo type '%s' value out of range.  Maximum ammo types is %d.\n", ammoname, AMMO_NUMTYPES );
	}

	return ( ammo_t )num;
}

/*
================
idWeapon::GetAmmoNameForNum
================
*/
const char *idWeapon::GetAmmoNameForNum( ammo_t ammonum ) {
	int i;
	int num;
	const idDict *ammoDict;
	const idKeyValue *kv;
	char text[ 32 ];

	ammoDict = gameLocal.FindEntityDefDict( "ammo_types", false );
	if ( !ammoDict ) {
		gameLocal.Error( "Could not find entity definition for 'ammo_types'\n" );
	}

	sprintf( text, "%d", ammonum );

	num = ammoDict->GetNumKeyVals();
	for( i = 0; i < num; i++ ) {
		kv = ammoDict->GetKeyVal( i );
		if ( kv->GetValue() == text ) {
			return kv->GetKey();
		}
	}

	return NULL;
}

/*
================
idWeapon::GetAmmoPickupNameForNum
================
*/
const char *idWeapon::GetAmmoPickupNameForNum( ammo_t ammonum ) {
	int i;
	int num;
	const idDict *ammoDict;
	const idKeyValue *kv;

	ammoDict = gameLocal.FindEntityDefDict( "ammo_names", false );
	if ( !ammoDict ) {
		gameLocal.Error( "Could not find entity definition for 'ammo_names'\n" );
	}

	const char *name = GetAmmoNameForNum( ammonum );

	if ( name && *name ) {
		num = ammoDict->GetNumKeyVals();
		for( i = 0; i < num; i++ ) {
			kv = ammoDict->GetKeyVal( i );
			if ( idStr::Icmp( kv->GetKey(), name) == 0 ) {
				return kv->GetValue();
			}
		}
	}

	return "";
}

/*
================
idWeapon::AmmoAvailable
================
*/
int idWeapon::AmmoAvailable( void ) const {
	if ( owner ) {
		return owner->inventory.HasAmmo( ammoType, ammoRequired );
	} else {
		return 0;
	}
}

/*
================
idWeapon::AmmoInClip
================
*/
int idWeapon::AmmoInClip( void ) const {
	return ammoClip;
}

/*
================
idWeapon::ResetAmmoClip
================
*/
void idWeapon::ResetAmmoClip( void ) {
	ammoClip = -1;
}

/*
================
idWeapon::GetAmmoType
================
*/
ammo_t idWeapon::GetAmmoType( void ) const {
	return ammoType;
}

/*
================
idWeapon::ClipSize
================
*/
int	idWeapon::ClipSize( void ) const {
	return clipSize;
}

/*
================
idWeapon::LowAmmo
================
*/
int	idWeapon::LowAmmo() const {
	return lowAmmo;
}

/*
================
idWeapon::AmmoRequired
================
*/
int	idWeapon::AmmoRequired( void ) const {
	return ammoRequired;
}

/*
================
idWeapon::WriteToSnapshot
================
*/
void idWeapon::WriteToSnapshot( idBitMsgDelta &msg ) const {
	msg.WriteBits( ammoClip, ASYNC_PLAYER_INV_CLIP_BITS );
	msg.WriteBits( worldModel.GetSpawnId(), 32 );
	msg.WriteBits( lightOn, 1 );
	msg.WriteBits( isFiring ? 1 : 0, 1 );
}

/*
================
idWeapon::ReadFromSnapshot
================
*/
void idWeapon::ReadFromSnapshot( const idBitMsgDelta &msg ) {
	ammoClip = msg.ReadBits( ASYNC_PLAYER_INV_CLIP_BITS );
	worldModel.SetSpawnId( msg.ReadBits( 32 ) );
	bool snapLight = msg.ReadBits( 1 ) != 0;
	isFiring = msg.ReadBits( 1 ) != 0;

	// WEAPON_NETFIRING is only turned on for other clients we're predicting. not for local client
	if ( owner && gameLocal.localClientNum != owner->entityNumber && WEAPON_NETFIRING.IsLinked() ) {

		// immediately go to the firing state so we don't skip fire animations
		if ( !WEAPON_NETFIRING && isFiring ) {
			idealState = "Fire";
		}

		// immediately switch back to idle
		if ( WEAPON_NETFIRING && !isFiring ) {
			idealState = "Idle";
		}

		WEAPON_NETFIRING = isFiring;
	}

	if ( snapLight != lightOn ) {
		Reload();
	}
}

/*
================
idWeapon::ClientReceiveEvent
================
*/
bool idWeapon::ClientReceiveEvent( int event, int time, const idBitMsg &msg ) {

	switch( event ) {
		case EVENT_RELOAD: {
			if ( gameLocal.time - time < 1000 ) {
				if ( WEAPON_NETRELOAD.IsLinked() ) {
					WEAPON_NETRELOAD = true;
					WEAPON_NETENDRELOAD = false;
				}
			}
			return true;
		}
		case EVENT_ENDRELOAD: {
			if ( WEAPON_NETENDRELOAD.IsLinked() ) {
				WEAPON_NETENDRELOAD = true;
			}
			return true;
		}
		case EVENT_CHANGESKIN: {
			int index = gameLocal.ClientRemapDecl( DECL_SKIN, msg.ReadInt() );
			renderEntity.customSkin = ( index != -1 ) ? static_cast<const idDeclSkin *>( declManager->DeclByIndex( DECL_SKIN, index ) ) : NULL;
			UpdateVisuals();
			if ( worldModel.GetEntity() ) {
				worldModel.GetEntity()->SetSkin( renderEntity.customSkin );
			}
			return true;
		}
		default:
			break;
	}

	return idEntity::ClientReceiveEvent( event, time, msg );
}

/***********************************************************************

	Script events

***********************************************************************/

/*
===============
idWeapon::Event_Clear
===============
*/
void idWeapon::Event_Clear( void ) {
	Clear();
}

/*
===============
idWeapon::Event_GetOwner
===============
*/
void idWeapon::Event_GetOwner( void ) {
	idThread::ReturnEntity( owner );
}

/*
===============
idWeapon::Event_WeaponState
===============
*/
void idWeapon::Event_WeaponState( const char *statename, int blendFrames ) {
	const function_t *func;

	func = scriptObject.GetFunction( statename );
	if ( !func ) {
		assert( 0 );
		gameLocal.Error( "Can't find function '%s' in object '%s'", statename, scriptObject.GetTypeName() );
	}

	idealState = statename;

	if ( !idealState.Icmp( "Fire" ) ) {
		isFiring = true;
	} else {
		isFiring = false;
	}

	animBlendFrames = blendFrames;
	thread->DoneProcessing();
}

/*
===============
idWeapon::Event_WeaponReady
===============
*/
void idWeapon::Event_WeaponReady( void ) {
	status = WP_READY;
	if ( isLinked ) {
		WEAPON_RAISEWEAPON = false;
	}
	if ( sndHum ) {
		StartSoundShader( sndHum, SND_CHANNEL_BODY, 0, false, NULL );
	}

}

/*
===============
idWeapon::Event_WeaponOutOfAmmo
===============
*/
void idWeapon::Event_WeaponOutOfAmmo( void ) {
	status = WP_OUTOFAMMO;
	if ( isLinked ) {
		WEAPON_RAISEWEAPON = false;
	}
}

/*
===============
idWeapon::Event_WeaponReloading
===============
*/
void idWeapon::Event_WeaponReloading( void ) {
	status = WP_RELOAD;
}

/*
===============
idWeapon::Event_WeaponHolstered
===============
*/
void idWeapon::Event_WeaponHolstered( void ) {
	status = WP_HOLSTERED;
	if ( isLinked ) {
		WEAPON_LOWERWEAPON = false;
	}
}

/*
===============
idWeapon::Event_WeaponRising
===============
*/
void idWeapon::Event_WeaponRising( void ) {
	status = WP_RISING;
	if ( isLinked ) {
		WEAPON_LOWERWEAPON = false;
	}
	owner->WeaponRisingCallback();
}

/*
===============
idWeapon::Event_WeaponLowering
===============
*/
void idWeapon::Event_WeaponLowering( void ) {
	status = WP_LOWERING;
	if ( isLinked ) {
		WEAPON_RAISEWEAPON = false;
	}
	owner->WeaponLoweringCallback();
}

/*
===============
idWeapon::Event_UseAmmo
===============
*/
void idWeapon::Event_UseAmmo( int amount ) {
	if ( gameLocal.isClient ) {
		return;
	}

	owner->inventory.UseAmmo( ammoType, ( powerAmmo ) ? amount : ( amount * ammoRequired ) );
	if ( clipSize && ammoRequired ) {
		ammoClip -= powerAmmo ? amount : ( amount * ammoRequired );
		if ( ammoClip < 0 ) {
			ammoClip = 0;
		}
	}
}

/*
===============
idWeapon::Event_AddToClip
===============
*/
void idWeapon::Event_AddToClip( int amount ) {
	int ammoAvail;

	if ( gameLocal.isClient ) {
		return;
	}

	ammoClip += amount;
	if ( ammoClip > clipSize ) {
		ammoClip = clipSize;
	}

	ammoAvail = owner->inventory.HasAmmo( ammoType, ammoRequired );
	if ( ammoClip > ammoAvail ) {
		ammoClip = ammoAvail;
	}
}

/*
===============
idWeapon::Event_AmmoInClip
===============
*/
void idWeapon::Event_AmmoInClip( void ) {
	int ammo = AmmoInClip();
	idThread::ReturnFloat( ammo );
}

/*
===============
idWeapon::Event_AmmoAvailable
===============
*/
void idWeapon::Event_AmmoAvailable( void ) {
	int ammoAvail = owner->inventory.HasAmmo( ammoType, ammoRequired );
	idThread::ReturnFloat( ammoAvail );
}

/*
===============
idWeapon::Event_TotalAmmoCount
===============
*/
void idWeapon::Event_TotalAmmoCount( void ) {
	int ammoAvail = owner->inventory.HasAmmo( ammoType, 1 );
	idThread::ReturnFloat( ammoAvail );
}

/*
===============
idWeapon::Event_ClipSize
===============
*/
void idWeapon::Event_ClipSize( void ) {
	idThread::ReturnFloat( clipSize );
}

/*
===============
idWeapon::Event_AutoReload
===============
*/
void idWeapon::Event_AutoReload( void ) {
	assert( owner );
	if ( gameLocal.isClient ) {
		idThread::ReturnFloat( 0.0f );
		return;
	}
	idThread::ReturnFloat( gameLocal.userInfo[ owner->entityNumber ].GetBool( "ui_autoReload" ) );
}

/*
===============
idWeapon::Event_NetReload
===============
*/
void idWeapon::Event_NetReload( void ) {
	assert( owner );
	if ( gameLocal.isServer ) {
		ServerSendEvent( EVENT_RELOAD, NULL, false, -1 );
	}
}

/*
===============
idWeapon::Event_NetEndReload
===============
*/
void idWeapon::Event_NetEndReload( void ) {
	assert( owner );
	if ( gameLocal.isServer ) {
		ServerSendEvent( EVENT_ENDRELOAD, NULL, false, -1 );
	}
}

/*
===============
idWeapon::Event_PlayAnim
===============
*/
void idWeapon::Event_PlayAnim( int channel, const char *animname ) {
	int anim;

	anim = animator.GetAnim( animname );
	if ( !anim ) {
		gameLocal.Warning( "missing '%s' animation on '%s' (%s)", animname, name.c_str(), GetEntityDefName() );
		animator.Clear( channel, gameLocal.time, FRAME2MS( animBlendFrames ) );
		animDoneTime = 0;
	} else {
		if ( !( owner && owner->GetInfluenceLevel() ) ) {
			Show();
		}
		animator.PlayAnim( channel, anim, gameLocal.time, FRAME2MS( animBlendFrames ) );
		animDoneTime = animator.CurrentAnim( channel )->GetEndTime();
		if ( worldModel.GetEntity() ) {
			anim = worldModel.GetEntity()->GetAnimator()->GetAnim( animname );
			if ( anim ) {
				worldModel.GetEntity()->GetAnimator()->PlayAnim( channel, anim, gameLocal.time, FRAME2MS( animBlendFrames ) );
			}
		}
	}
	animBlendFrames = 0;
	idThread::ReturnInt( 0 );
}

/*
===============
idWeapon::Event_PlayCycle
===============
*/
void idWeapon::Event_PlayCycle( int channel, const char *animname ) {
	int anim;

	anim = animator.GetAnim( animname );
	if ( !anim ) {
		gameLocal.Warning( "missing '%s' animation on '%s' (%s)", animname, name.c_str(), GetEntityDefName() );
		animator.Clear( channel, gameLocal.time, FRAME2MS( animBlendFrames ) );
		animDoneTime = 0;
	} else {
		if ( !( owner && owner->GetInfluenceLevel() ) ) {
			Show();
		}
		animator.CycleAnim( channel, anim, gameLocal.time, FRAME2MS( animBlendFrames ) );
		animDoneTime = animator.CurrentAnim( channel )->GetEndTime();
		if ( worldModel.GetEntity() ) {
			anim = worldModel.GetEntity()->GetAnimator()->GetAnim( animname );
			worldModel.GetEntity()->GetAnimator()->CycleAnim( channel, anim, gameLocal.time, FRAME2MS( animBlendFrames ) );
		}
	}
	animBlendFrames = 0;
	idThread::ReturnInt( 0 );
}

/*
===============
idWeapon::Event_AnimDone
===============
*/
void idWeapon::Event_AnimDone( int channel, int blendFrames ) {
	if ( animDoneTime - FRAME2MS( blendFrames ) <= gameLocal.time ) {
		idThread::ReturnInt( true );
	} else {
		idThread::ReturnInt( false );
	}
}

/*
===============
idWeapon::Event_SetBlendFrames
===============
*/
void idWeapon::Event_SetBlendFrames( int channel, int blendFrames ) {
	animBlendFrames = blendFrames;
}

/*
===============
idWeapon::Event_GetBlendFrames
===============
*/
void idWeapon::Event_GetBlendFrames( int channel ) {
	idThread::ReturnInt( animBlendFrames );
}

/*
================
idWeapon::Event_Next
================
*/
void idWeapon::Event_Next( void ) {
	// change to another weapon if possible
	owner->NextBestWeapon();
}

/*
================
idWeapon::Event_SetSkin
================
*/
void idWeapon::Event_SetSkin( const char *skinname ) {
	const idDeclSkin *skinDecl;

	if ( !skinname || !skinname[ 0 ] ) {
		skinDecl = NULL;
	} else {
		skinDecl = declManager->FindSkin( skinname );
	}

	renderEntity.customSkin = skinDecl;
	UpdateVisuals();

	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->SetSkin( skinDecl );
	}

	if ( gameLocal.isServer ) {
		idBitMsg	msg;
		byte		msgBuf[MAX_EVENT_PARAM_SIZE];

		msg.Init( msgBuf, sizeof( msgBuf ) );
		msg.WriteInt( ( skinDecl != NULL ) ? gameLocal.ServerRemapDecl( -1, DECL_SKIN, skinDecl->Index() ) : -1 );
		ServerSendEvent( EVENT_CHANGESKIN, &msg, false, -1 );
	}
}

/*
================
idWeapon::Event_Flashlight
================
*/
void idWeapon::Event_Flashlight( int enable ) {
	if ( enable ) {
		lightOn = true;
		MuzzleFlashLight();
	} else {
		lightOn = false;
		muzzleFlashEnd = 0;
	}
}

/*
================
idWeapon::Event_GetLightParm
================
*/
void idWeapon::Event_GetLightParm( int parmnum ) {
	if ( ( parmnum < 0 ) || ( parmnum >= MAX_ENTITY_SHADER_PARMS ) ) {
		gameLocal.Error( "shader parm index (%d) out of range", parmnum );
	}

	idThread::ReturnFloat( muzzleFlash.shaderParms[ parmnum ] );
}

/*
================
idWeapon::Event_SetLightParm
================
*/
void idWeapon::Event_SetLightParm( int parmnum, float value ) {
	if ( ( parmnum < 0 ) || ( parmnum >= MAX_ENTITY_SHADER_PARMS ) ) {
		gameLocal.Error( "shader parm index (%d) out of range", parmnum );
	}

	muzzleFlash.shaderParms[ parmnum ]		= value;
	worldMuzzleFlash.shaderParms[ parmnum ]	= value;
	UpdateVisuals();
}

/*
================
idWeapon::Event_SetLightParms
================
*/
void idWeapon::Event_SetLightParms( float parm0, float parm1, float parm2, float parm3 ) {
	muzzleFlash.shaderParms[ SHADERPARM_RED ]			= parm0;
	muzzleFlash.shaderParms[ SHADERPARM_GREEN ]			= parm1;
	muzzleFlash.shaderParms[ SHADERPARM_BLUE ]			= parm2;
	muzzleFlash.shaderParms[ SHADERPARM_ALPHA ]			= parm3;

	worldMuzzleFlash.shaderParms[ SHADERPARM_RED ]		= parm0;
	worldMuzzleFlash.shaderParms[ SHADERPARM_GREEN ]	= parm1;
	worldMuzzleFlash.shaderParms[ SHADERPARM_BLUE ]		= parm2;
	worldMuzzleFlash.shaderParms[ SHADERPARM_ALPHA ]	= parm3;

	UpdateVisuals();
}

/*
================
idWeapon::Event_HL2AmmoCount

D3HL2: how much of an ammo type other than the weapon's own the owner carries (HL2 secondary ammo)
================
*/
void idWeapon::Event_HL2AmmoCount( const char *ammoName ) {
	ammo_t type = GetAmmoNumForName( ammoName );
	idThread::ReturnFloat( ( owner && type > 0 ) ? owner->inventory.ammo[ type ] : 0 );
}

/*
================
idWeapon::Event_HL2UseAmmo
================
*/
void idWeapon::Event_HL2UseAmmo( const char *ammoName, int amount ) {
	ammo_t type = GetAmmoNumForName( ammoName );
	if ( owner && type > 0 && !gameLocal.isClient ) {
		owner->inventory.ammo[ type ] = Max( 0, owner->inventory.ammo[ type ] - amount );
	}
}

/*
================
idWeapon::Event_LaunchHL2Projectile

D3HL2: launch one projectile of any entityDef from the player's view, no ammo spent (the script does that).
spread is the cone half angle in degrees; pitch turns the launch direction (negative = up), as HL2 throws
grenades above the aim. Returns the projectile.
================
*/
void idWeapon::Event_LaunchHL2Projectile( const char *defName, float spread, float pitch ) {
	const idDict *dict = gameLocal.FindEntityDefDict( defName, false );
	if ( !dict || gameLocal.isClient || !owner ) {
		if ( !dict ) {
			gameLocal.Warning( "launchHL2Projectile: unknown def '%s'", defName );
		}
		idThread::ReturnEntity( NULL );
		return;
	}
	if ( !silent_fire ) {
		gameLocal.AlertAI( owner );
	}

	idAngles angles = playerViewAxis.ToAngles();
	if ( dict->GetBool( "launch_level" ) ) {
		angles.pitch = 0.0f;		// rolled along the floor (CWeaponFrag::RollGrenade)
	}
	angles.pitch += pitch;
	idMat3 axis = angles.ToMat3();
	float spreadRad = DEG2RAD( spread );
	idVec3 dir = HL2SpreadDir( axis, spreadRad );
	dir.Normalize();

	idEntity *ent = NULL;
	gameLocal.SpawnEntityDef( *dict, &ent, false );
	if ( !ent || !ent->IsType( idProjectile::Type ) ) {
		gameLocal.Error( "launchHL2Projectile: '%s' is not an idProjectile", defName );
	}
	idProjectile *proj = static_cast<idProjectile *>( ent );
	proj->Create( owner, playerViewOrigin, dir );

	// start inside the owner's bounds, as Event_LaunchProjectiles
	trace_t tr;
	idVec3 muzzle = playerViewOrigin + playerViewAxis[ 0 ] * 2.0f;
	gameLocal.clip.Translation( tr, owner->GetPhysics()->GetAbsBounds().GetCenter(), muzzle, proj->GetPhysics()->GetClipModel(),
		proj->GetPhysics()->GetClipModel()->GetAxis(), MASK_SHOT_RENDERMODEL, owner );
	proj->Launch( tr.endpos, dir, pushVelocity, 0.0f, 1.0f, 1.0f );
	owner->AddProjectilesFired( 1 );

	// the projectile def may carry the launch feedback: recoilTime / recoilAngles (view kick) and
	// launch_flash "r g b a" + launch_flash_time (UTIL_ScreenFade of the AR2 energy ball)
	if ( dict->GetInt( "recoilTime" ) ) {
		owner->WeaponFireFeedback( dict );
	}
	idVec4 flash = dict->GetVec4( "launch_flash", "0 0 0 0" );
	if ( flash.w > 0.0f ) {
		owner->playerView.Flash( flash, dict->GetInt( "launch_flash_time", "100" ) );
	}

	if ( !lightOn ) {
		MuzzleFlashLight();
	}
	idThread::ReturnEntity( proj );
}

/*
================
idWeapon::Event_HL2OwnerCrouched

D3HL2: the frag grenade rolls instead of lobbing when the player crouches
================
*/
void idWeapon::Event_HL2OwnerCrouched( void ) {
	idThread::ReturnInt( owner && owner->AI_CROUCH );
}

/*
================
idWeapon::Event_HL2Zoom
================
*/
void idWeapon::Event_HL2Zoom( float fov, float seconds ) {
	if ( owner ) {
		owner->HL2Zoom( fov, seconds );
	}
}

/*
================
idWeapon::Event_CreateProjectile
================
*/
void idWeapon::Event_CreateProjectile( void ) {
	if ( !gameLocal.isClient ) {
		projectileEnt = NULL;
		gameLocal.SpawnEntityDef( projectileDict, &projectileEnt, false );
		if ( projectileEnt ) {
			projectileEnt->SetOrigin( GetPhysics()->GetOrigin() );
			projectileEnt->Bind( owner, false );
			projectileEnt->Hide();
		}
		idThread::ReturnEntity( projectileEnt );
	} else {
		idThread::ReturnEntity( NULL );
	}
}

/*
================
idWeapon::Event_LaunchProjectiles
================
*/
void idWeapon::Event_LaunchProjectiles( int num_projectiles, float spread, float fuseOffset, float launchPower, float dmgPower ) {
	idProjectile	*proj;
	idEntity		*ent;
	int				i;
	idVec3			dir;
	float			ang;
	float			spin;
	float			distance;
	trace_t			tr;
	idVec3			start;
	idVec3			muzzle_pos;
	idBounds		ownerBounds, projBounds;

	if ( IsHidden() ) {
		return;
	}

	if ( !projectileDict.GetNumKeyVals() ) {
		const char *classname = weaponDef->dict.GetString( "classname" );
		gameLocal.Warning( "No projectile defined on '%s'", classname );
		return;
	}

	// avoid all ammo considerations on an MP client
	if ( !gameLocal.isClient ) {

		// check if we're out of ammo or the clip is empty
		int ammoAvail = owner->inventory.HasAmmo( ammoType, ammoRequired );
		if ( !ammoAvail || ( ( clipSize != 0 ) && ( ammoClip <= 0 ) ) ) {
			return;
		}

		// if this is a power ammo weapon ( currently only the bfg ) then make sure
		// we only fire as much power as available in each clip
		if ( powerAmmo ) {
			// power comes in as a float from zero to max
			// if we use this on more than the bfg will need to define the max
			// in the .def as opposed to just in the script so proper calcs
			// can be done here.
			dmgPower = ( int )dmgPower + 1;
			if ( dmgPower > ammoClip ) {
				dmgPower = ammoClip;
			}
		}

		owner->inventory.UseAmmo( ammoType, ( powerAmmo ) ? dmgPower : ammoRequired );
		if ( clipSize && ammoRequired ) {
			ammoClip -= powerAmmo ? dmgPower : 1;
		}
		// D3HL2: HEV_AMO0 "ammo depleted" with the last round (CHLMachineGun::PrimaryAttack)
		if ( ammoRequired && owner->inventory.HasAmmo( ammoType, 1 ) == 0 ) {
			owner->HL2SuitUpdate( "hl2_hev_amo0", 0 );
		}

	}

	if ( !silent_fire ) {
		// wake up nearby monsters
		gameLocal.AlertAI( owner );
	}

	// set the shader parm to the time of last projectile firing,
	// which the gun material shaders can reference for single shot barrel glows, etc
	renderEntity.shaderParms[ SHADERPARM_DIVERSITY ]	= gameLocal.random.CRandomFloat();
	renderEntity.shaderParms[ SHADERPARM_TIMEOFFSET ]	= -MS2SEC( gameLocal.realClientTime );

	if ( worldModel.GetEntity() ) {
		worldModel.GetEntity()->SetShaderParm( SHADERPARM_DIVERSITY, renderEntity.shaderParms[ SHADERPARM_DIVERSITY ] );
		worldModel.GetEntity()->SetShaderParm( SHADERPARM_TIMEOFFSET, renderEntity.shaderParms[ SHADERPARM_TIMEOFFSET ] );
	}

	// calculate the muzzle position
	if ( barrelJointView != INVALID_JOINT && projectileDict.GetBool( "launchFromBarrel" ) ) {
		// there is an explicit joint for the muzzle
		GetGlobalJointTransform( true, barrelJointView, muzzleOrigin, muzzleAxis );
	} else {
		// go straight out of the view
		muzzleOrigin = playerViewOrigin;
		muzzleAxis = playerViewAxis;
	}

	// add some to the kick time, incrementally moving repeat firing weapons back
	if ( kick_endtime < gameLocal.realClientTime ) {
		kick_endtime = gameLocal.realClientTime;
	}
	kick_endtime += muzzle_kick_time;
	if ( kick_endtime > gameLocal.realClientTime + muzzle_kick_maxtime ) {
		kick_endtime = gameLocal.realClientTime + muzzle_kick_maxtime;
	}

	if ( gameLocal.isClient ) {

		// predict instant hit projectiles
		if ( projectileDict.GetBool( "net_instanthit" ) ) {
			float spreadRad = DEG2RAD( spread );
			muzzle_pos = muzzleOrigin + playerViewAxis[ 0 ] * 2.0f;
			for( i = 0; i < num_projectiles; i++ ) {
				dir = HL2SpreadDir( playerViewAxis, spreadRad );
				dir.Normalize();
				gameLocal.clip.Translation( tr, muzzle_pos, muzzle_pos + dir * 4096.0f, NULL, mat3_identity, MASK_SHOT_RENDERMODEL, owner );
				if ( tr.fraction < 1.0f ) {
					idProjectile::ClientPredictionCollide( this, projectileDict, tr, vec3_origin, true );
				}
			}
		}

	} else {

		ownerBounds = owner->GetPhysics()->GetAbsBounds();

		owner->AddProjectilesFired( num_projectiles );

		float spreadRad = DEG2RAD( spread );
		for( i = 0; i < num_projectiles; i++ ) {
			dir = HL2SpreadDir( playerViewAxis, spreadRad );
			dir.Normalize();

			if ( projectileEnt ) {
				ent = projectileEnt;
				ent->Show();
				ent->Unbind();
				projectileEnt = NULL;
			} else {
				gameLocal.SpawnEntityDef( projectileDict, &ent, false );
			}

			if ( !ent || !ent->IsType( idProjectile::Type ) ) {
				const char *projectileName = weaponDef->dict.GetString( "def_projectile" );
				gameLocal.Error( "'%s' is not an idProjectile", projectileName );
			}

			if ( projectileDict.GetBool( "net_instanthit" ) ) {
				// don't synchronize this on top of the already predicted effect
				ent->fl.networkSync = false;
			}

			proj = static_cast<idProjectile *>(ent);
			proj->Create( owner, muzzleOrigin, dir );

			projBounds = proj->GetPhysics()->GetBounds().Rotate( proj->GetPhysics()->GetAxis() );

			// make sure the projectile starts inside the bounding box of the owner
			if ( i == 0 ) {
				muzzle_pos = muzzleOrigin + playerViewAxis[ 0 ] * 2.0f;
				// DG: sometimes the assertion in idBounds::operator-(const idBounds&) triggers
				//     (would get bounding box with negative volume)
				//     => check that before doing ownerBounds - projBounds (equivalent to the check in the assertion)
				idVec3 obDiff = ownerBounds[1] - ownerBounds[0];
				idVec3 pbDiff = projBounds[1] - projBounds[0];
				bool boundsSubLegal =  obDiff.x > pbDiff.x && obDiff.y > pbDiff.y && obDiff.z > pbDiff.z;
				if ( boundsSubLegal && ( ownerBounds - projBounds ).RayIntersection( muzzle_pos, playerViewAxis[0], distance ) ) {
					start = muzzle_pos + distance * playerViewAxis[0];
				} else {
					start = ownerBounds.GetCenter();
				}
				gameLocal.clip.Translation( tr, start, muzzle_pos, proj->GetPhysics()->GetClipModel(), proj->GetPhysics()->GetClipModel()->GetAxis(), MASK_SHOT_RENDERMODEL, owner );
				muzzle_pos = tr.endpos;
			}

			proj->Launch( muzzle_pos, dir, pushVelocity, fuseOffset, launchPower, dmgPower );
		}

		// toss the brass
		PostEventMS( &EV_Weapon_EjectBrass, brassDelay );
	}

	// add the light for the muzzleflash
	if ( !lightOn ) {
		MuzzleFlashLight();
	}

	owner->WeaponFireFeedback( &weaponDef->dict );

	// D3HL2: "hl2_disorient" N moves the aim by a whole random -N..N degrees in pitch and yaw
	// (CWeapon357::PrimaryAttack: SnapEyeAngles with RandomInt( -1, 1 ))
	int disorient = weaponDef->dict.GetInt( "hl2_disorient" );
	if ( disorient > 0 ) {
		idAngles aim = owner->viewAngles;
		aim.pitch += gameLocal.random.RandomInt( 2 * disorient + 1 ) - disorient;
		aim.yaw += gameLocal.random.RandomInt( 2 * disorient + 1 ) - disorient;
		aim.roll = 0.0f;
		owner->UpdateDeltaViewAngles( aim );
		owner->SetViewAngles( aim );
	}

	// reset muzzle smoke
	weaponSmokeStartTime = gameLocal.realClientTime;
}

/*
=====================
idWeapon::Event_Melee
=====================
*/
void idWeapon::Event_Melee( void ) {
	idEntity	*ent;
	trace_t		tr;

	if ( !meleeDef ) {
		gameLocal.Error( "No meleeDef on '%s'", weaponDef->dict.GetString( "classname" ) );
	}

	if ( !gameLocal.isClient ) {
		idVec3 start = playerViewOrigin;
		idVec3 end = start + playerViewAxis[0] * ( meleeDistance * owner->PowerUpModifier( MELEE_DISTANCE ) );
		gameLocal.clip.TracePoint( tr, start, end, MASK_SHOT_RENDERMODEL, owner );
		if ( tr.fraction < 1.0f ) {
			ent = gameLocal.GetTraceEntity( tr );
		} else {
			ent = NULL;
		}

		if ( g_debugWeapon.GetBool() ) {
			gameRenderWorld->DebugLine( colorYellow, start, end, 100 );
			if ( ent ) {
				gameRenderWorld->DebugBounds( colorRed, ent->GetPhysics()->GetBounds(), ent->GetPhysics()->GetOrigin(), 100 );
			}
		}

		bool hit = false;
		const char *hitSound = meleeDef->dict.GetString( "snd_miss" );

		if ( ent ) {

			float push = meleeDef->dict.GetFloat( "push" );
			idVec3 impulse = -push * owner->PowerUpModifier( SPEED ) * tr.c.normal;

			if ( gameLocal.world->spawnArgs.GetBool( "no_Weapons" ) && ( ent->IsType( idActor::Type ) || ent->IsType( idAFAttachment::Type) ) ) {
				idThread::ReturnInt( 0 );
				return;
			}

			ent->ApplyImpulse( this, tr.c.id, tr.c.point, impulse );

			// weapon stealing - do this before damaging so weapons are not dropped twice
			if ( gameLocal.isMultiplayer
				&& weaponDef && weaponDef->dict.GetBool( "stealing" )
				&& ent->IsType( idPlayer::Type )
				&& !owner->PowerUpActive( BERSERK )
				&& ( gameLocal.gameType != GAME_TDM || gameLocal.serverInfo.GetBool( "si_teamDamage" ) || ( owner->team != static_cast< idPlayer * >( ent )->team ) )
				) {
				owner->StealWeapon( static_cast< idPlayer * >( ent ) );
			}

			if ( ent->fl.takedamage ) {
				idVec3 kickDir, globalKickDir;
				meleeDef->dict.GetVector( "kickDir", "0 0 0", kickDir );
				globalKickDir = muzzleAxis * kickDir;
				ent->Damage( owner, owner, globalKickDir, meleeDefName, owner->PowerUpModifier( MELEE_DAMAGE ), tr.c.id );
				hit = true;
			}

			if ( weaponDef->dict.GetBool( "impact_damage_effect" ) ) {

				if ( ent->spawnArgs.GetBool( "bleed" ) ) {

					hitSound = meleeDef->dict.GetString( owner->PowerUpActive( BERSERK ) ? "snd_hit_berserk" : "snd_hit" );

					ent->AddDamageEffect( tr, impulse, meleeDef->dict.GetString( "classname" ) );

				} else {

					int type = tr.c.material->GetSurfaceType();
					if ( type == SURFTYPE_NONE ) {
						type = GetDefaultSurfaceType();
					}

					const char *materialType = gameLocal.sufaceTypeNames[ type ];

					// start impact sound based on material type
					hitSound = meleeDef->dict.GetString( va( "snd_%s", materialType ) );
					if ( *hitSound == '\0' ) {
						hitSound = meleeDef->dict.GetString( "snd_metal" );
					}

					if ( gameLocal.time > nextStrikeFx ) {
						const char *decal;
						// project decal
						decal = weaponDef->dict.GetString( "mtr_strike" );
						if ( decal && *decal ) {
							gameLocal.ProjectDecal( tr.c.point, -tr.c.normal, 8.0f, true, 6.0, decal );
						}
						nextStrikeFx = gameLocal.time + 200;
					} else {
						hitSound = "";
					}

					strikeSmokeStartTime = gameLocal.time;
					strikePos = tr.c.point;
					strikeAxis = -tr.endAxis;
				}
			}
		}

		if ( *hitSound != '\0' ) {
			const idSoundShader *snd = declManager->FindSound( hitSound );
			StartSoundShader( snd, SND_CHANNEL_BODY2, 0, true, NULL );
		}

		idThread::ReturnInt( hit );
		owner->WeaponFireFeedback( &weaponDef->dict );
		return;
	}

	idThread::ReturnInt( 0 );
	owner->WeaponFireFeedback( &weaponDef->dict );
}

/*
=====================
idWeapon::Event_GetWorldModel
=====================
*/
void idWeapon::Event_GetWorldModel( void ) {
	idThread::ReturnEntity( worldModel.GetEntity() );
}

/*
=====================
idWeapon::Event_AllowDrop
=====================
*/
void idWeapon::Event_AllowDrop( int allow ) {
	if ( allow ) {
		allowDrop = true;
	} else {
		allowDrop = false;
	}
}

/*
================
idWeapon::Event_EjectBrass

Toss a shell model out from the breach if the bone is present
================
*/
void idWeapon::Event_EjectBrass( void ) {
	if ( !g_showBrass.GetBool() || !owner->CanShowWeaponViewmodel() ) {
		return;
	}

	if ( ejectJointView == INVALID_JOINT || !brassDict.GetNumKeyVals() ) {
		return;
	}

	if ( gameLocal.isClient ) {
		return;
	}

	idMat3 axis;
	idVec3 origin, linear_velocity, angular_velocity;
	idEntity *ent;

	if ( !GetGlobalJointTransform( true, ejectJointView, origin, axis ) ) {
		return;
	}

	gameLocal.SpawnEntityDef( brassDict, &ent, false );
	if ( !ent || !ent->IsType( idDebris::Type ) ) {
		gameLocal.Error( "'%s' is not an idDebris", weaponDef ? weaponDef->dict.GetString( "def_ejectBrass" ) : "def_ejectBrass" );
	}
	// D3HL2: from where the ejection port is on screen (the view weapon has its own fov), thrown like HL2's
	// shells (C_BaseCombatWeapon ShellEject: right 50..70, up 100..150, forward 25) on top of the player's
	// own motion, so they don't appear out of thin air or trail behind a running player
	origin = HL2ViewModelPoint( origin );
	idDebris *debris = static_cast<idDebris *>(ent);
	debris->Create( owner, origin, axis );
	debris->Launch();

	linear_velocity = playerViewAxis[1] * -gameLocal.random.RandomFloat() * 20.0f - playerViewAxis[1] * 50.0f
		+ playerViewAxis[2] * ( 100.0f + gameLocal.random.RandomFloat() * 50.0f ) + playerViewAxis[0] * 25.0f
		+ owner->GetPhysics()->GetLinearVelocity();
	angular_velocity.Set( 10 * gameLocal.random.CRandomFloat(), 10 * gameLocal.random.CRandomFloat(), 10 * gameLocal.random.CRandomFloat() );

	debris->GetPhysics()->SetLinearVelocity( linear_velocity );
	debris->GetPhysics()->SetAngularVelocity( angular_velocity );
}

/*
===============
idWeapon::Event_IsInvisible
===============
*/
void idWeapon::Event_IsInvisible( void ) {
	if ( !owner ) {
		idThread::ReturnFloat( 0 );
		return;
	}
	idThread::ReturnFloat( owner->PowerUpActive( INVISIBILITY ) ? 1 : 0 );
}

/*
===============
idWeapon::ClientPredictionThink
===============
*/
void idWeapon::ClientPredictionThink( void ) {
	UpdateAnimation();
}
