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
#include "renderer/RenderWorld.h"

#include "gamesys/SysCvar.h"
#include "gamesys/SaveGame.h"
#include "GameBase.h"
#include "Player.h"
#include "D3HL2_Intro.h"

#include "PlayerView.h"

const int IMPULSE_DELAY = 150;
/*
==============
idPlayerView::idPlayerView
==============
*/
idPlayerView::idPlayerView() {
	memset( screenBlobs, 0, sizeof( screenBlobs ) );
	memset( &view, 0, sizeof( view ) );
	player = NULL;
	dvMaterial = declManager->FindMaterial( "_scratch" );
	tunnelMaterial = declManager->FindMaterial( "textures/decals/tunnel" );
	armorMaterial = declManager->FindMaterial( "armorViewEffect" );
	berserkMaterial = declManager->FindMaterial( "textures/decals/berserk" );
	irGogglesMaterial = declManager->FindMaterial( "textures/decals/irblend" );
	bloodSprayMaterial = declManager->FindMaterial( "textures/decals/bloodspray" );
	bfgMaterial = declManager->FindMaterial( "textures/decals/bfgvision" );
	lagoMaterial = declManager->FindMaterial( LAGO_MATERIAL, false );
	hl2DmgSideMaterial = declManager->FindMaterial( "hl2/damage_side" );
	hl2DmgHighMaterial = declManager->FindMaterial( "hl2/damage_high" );
	hl2DmgFullMaterial = declManager->FindMaterial( "hl2/damage_full" );
	memset( hl2DmgStart, 0, sizeof( hl2DmgStart ) );
	bfgVision = false;
	dvFinishTime = 0;
	kickFinishTime = 0;
	kickAngles.Zero();
	hl2Punch.Zero();
	hl2PunchVel.Zero();
	lastDamageTime = 0.0f;
	fadeTime = 0;
	fadeRate = 0.0;
	fadeFromColor.Zero();
	fadeToColor.Zero();
	fadeColor.Zero();
	shakeAng.Zero();

	ClearEffects();
}

/*
==============
idPlayerView::Save
==============
*/
void idPlayerView::Save( idSaveGame *savefile ) const {
	int i;
	const screenBlob_t *blob;

	blob = &screenBlobs[ 0 ];
	for( i = 0; i < MAX_SCREEN_BLOBS; i++, blob++ ) {
		savefile->WriteMaterial( blob->material );
		savefile->WriteFloat( blob->x );
		savefile->WriteFloat( blob->y );
		savefile->WriteFloat( blob->w );
		savefile->WriteFloat( blob->h );
		savefile->WriteFloat( blob->s1 );
		savefile->WriteFloat( blob->t1 );
		savefile->WriteFloat( blob->s2 );
		savefile->WriteFloat( blob->t2 );
		savefile->WriteInt( blob->finishTime );
		savefile->WriteInt( blob->startFadeTime );
		savefile->WriteFloat( blob->driftAmount );
	}

	savefile->WriteInt( dvFinishTime );
	savefile->WriteMaterial( dvMaterial );
	savefile->WriteInt( kickFinishTime );
	savefile->WriteAngles( kickAngles );
	savefile->WriteBool( bfgVision );

	savefile->WriteMaterial( tunnelMaterial );
	savefile->WriteMaterial( armorMaterial );
	savefile->WriteMaterial( berserkMaterial );
	savefile->WriteMaterial( irGogglesMaterial );
	savefile->WriteMaterial( bloodSprayMaterial );
	savefile->WriteMaterial( bfgMaterial );
	savefile->WriteFloat( lastDamageTime );

	savefile->WriteVec4( fadeColor );
	savefile->WriteVec4( fadeToColor );
	savefile->WriteVec4( fadeFromColor );
	savefile->WriteFloat( fadeRate );
	savefile->WriteInt( fadeTime );

	savefile->WriteAngles( shakeAng );

	savefile->WriteObject( player );
	savefile->WriteRenderView( view );
}

/*
==============
idPlayerView::Restore
==============
*/
void idPlayerView::Restore( idRestoreGame *savefile ) {
	int i;
	screenBlob_t *blob;

	blob = &screenBlobs[ 0 ];
	for( i = 0; i < MAX_SCREEN_BLOBS; i++, blob++ ) {
		savefile->ReadMaterial( blob->material );
		savefile->ReadFloat( blob->x );
		savefile->ReadFloat( blob->y );
		savefile->ReadFloat( blob->w );
		savefile->ReadFloat( blob->h );
		savefile->ReadFloat( blob->s1 );
		savefile->ReadFloat( blob->t1 );
		savefile->ReadFloat( blob->s2 );
		savefile->ReadFloat( blob->t2 );
		savefile->ReadInt( blob->finishTime );
		savefile->ReadInt( blob->startFadeTime );
		savefile->ReadFloat( blob->driftAmount );
	}

	savefile->ReadInt( dvFinishTime );
	savefile->ReadMaterial( dvMaterial );
	savefile->ReadInt( kickFinishTime );
	savefile->ReadAngles( kickAngles );
	savefile->ReadBool( bfgVision );

	savefile->ReadMaterial( tunnelMaterial );
	savefile->ReadMaterial( armorMaterial );
	savefile->ReadMaterial( berserkMaterial );
	savefile->ReadMaterial( irGogglesMaterial );
	savefile->ReadMaterial( bloodSprayMaterial );
	savefile->ReadMaterial( bfgMaterial );
	savefile->ReadFloat( lastDamageTime );

	savefile->ReadVec4( fadeColor );
	savefile->ReadVec4( fadeToColor );
	savefile->ReadVec4( fadeFromColor );
	savefile->ReadFloat( fadeRate );
	savefile->ReadInt( fadeTime );

	savefile->ReadAngles( shakeAng );

	savefile->ReadObject( reinterpret_cast<idClass *&>( player ) );
	savefile->ReadRenderView( view );
}

/*
==============
idPlayerView::SetPlayerEntity
==============
*/
void idPlayerView::SetPlayerEntity( idPlayer *playerEnt ) {
	player = playerEnt;
}

/*
==============
idPlayerView::ClearEffects
==============
*/
void idPlayerView::ClearEffects() {
	lastDamageTime = MS2SEC( gameLocal.time - 99999 );

	dvFinishTime = ( gameLocal.time - 99999 );
	kickFinishTime = ( gameLocal.time - 99999 );

	for ( int i = 0 ; i < MAX_SCREEN_BLOBS ; i++ ) {
		screenBlobs[i].finishTime = gameLocal.time;
	}

	fadeTime = 0;
	bfgVision = false;
	memset( hl2DmgStart, 0, sizeof( hl2DmgStart ) );
}

/*
==============
idPlayerView::GetScreenBlob
==============
*/
screenBlob_t *idPlayerView::GetScreenBlob() {
	screenBlob_t	*oldest = &screenBlobs[0];

	for ( int i = 1 ; i < MAX_SCREEN_BLOBS ; i++ ) {
		if ( screenBlobs[i].finishTime < oldest->finishTime ) {
			oldest = &screenBlobs[i];
		}
	}
	return oldest;
}

/*
==============
idPlayerView::DamageImpulse

LocalKickDir is the direction of force in the player's coordinate system,
which will determine the head kick direction
==============
*/
void idPlayerView::DamageImpulse( idVec3 localKickDir, const idDict *damageDef ) {
	//
	// double vision effect
	//
	if ( lastDamageTime > 0.0f && SEC2MS( lastDamageTime ) + IMPULSE_DELAY > gameLocal.time ) {
		// keep shotgun from obliterating the view
		return;
	}

	// D3HL2: HL2 has no double vision and no blood on the screen, only the view kick
	float	dvTime = g_hl2ViewEffects.GetBool() ? 0.0f : damageDef->GetFloat( "dv_time" );
	if ( dvTime ) {
		if ( dvFinishTime < gameLocal.time ) {
			dvFinishTime = gameLocal.time;
		}
		dvFinishTime += g_dvTime.GetFloat() * dvTime;
		// don't let it add up too much in god mode
		if ( dvFinishTime > gameLocal.time + 5000 ) {
			dvFinishTime = gameLocal.time + 5000;
		}
	}

	//
	// head angle kick
	//
	float	kickTime = damageDef->GetFloat( "kick_time" );
	if ( kickTime ) {
		kickFinishTime = gameLocal.time + g_kickTime.GetFloat() * kickTime;

		// forward / back kick will pitch view
		kickAngles[0] = localKickDir[0];

		// side kick will yaw view
		kickAngles[1] = localKickDir[1]*0.5f;

		// up / down kick will pitch view
		kickAngles[0] += localKickDir[2];

		// roll will come from  side
		kickAngles[2] = localKickDir[1];

		float kickAmplitude = damageDef->GetFloat( "kick_amplitude" );
		if ( kickAmplitude ) {
			kickAngles *= kickAmplitude;
		}
	}

	//
	// screen blob
	//
	float	blobTime = g_hl2ViewEffects.GetBool() ? 0.0f : damageDef->GetFloat( "blob_time" );
	if ( blobTime ) {
		screenBlob_t	*blob = GetScreenBlob();
		blob->startFadeTime = gameLocal.time;
		blob->finishTime = gameLocal.time + blobTime * g_blobTime.GetFloat();

		const char *materialName = damageDef->GetString( "mtr_blob" );
		blob->material = declManager->FindMaterial( materialName );
		blob->x = damageDef->GetFloat( "blob_x" );
		blob->x += ( gameLocal.random.RandomInt()&63 ) - 32;
		blob->y = damageDef->GetFloat( "blob_y" );
		blob->y += ( gameLocal.random.RandomInt()&63 ) - 32;

		float scale = ( 256 + ( ( gameLocal.random.RandomInt()&63 ) - 32 ) ) / 256.0f;
		blob->w = damageDef->GetFloat( "blob_width" ) * g_blobSize.GetFloat() * scale;
		blob->h = damageDef->GetFloat( "blob_height" ) * g_blobSize.GetFloat() * scale;
		blob->s1 = 0;
		blob->t1 = 0;
		blob->s2 = 1;
		blob->t2 = 1;
	}

	//
	// save lastDamageTime for tunnel vision accentuation
	//
	lastDamageTime = MS2SEC( gameLocal.time );

}

/*
==================
idPlayerView::AddBloodSpray

If we need a more generic way to add blobs then we can do that
but having it localized here lets the material be pre-looked up etc.
==================
*/
void idPlayerView::AddBloodSpray( float duration ) {
/*
	if ( duration <= 0 || bloodSprayMaterial == NULL || g_skipViewEffects.GetBool() ) {
		return;
	}
	// visit this for chainsaw
	screenBlob_t *blob = GetScreenBlob();
	blob->startFadeTime = gameLocal.time;
	blob->finishTime = gameLocal.time + ( duration * 1000 );
	blob->material = bloodSprayMaterial;
	blob->x = ( gameLocal.random.RandomInt() & 63 ) - 32;
	blob->y = ( gameLocal.random.RandomInt() & 63 ) - 32;
	blob->driftAmount = 0.5f + gameLocal.random.CRandomFloat() * 0.5;
	float scale = ( 256 + ( ( gameLocal.random.RandomInt()&63 ) - 32 ) ) / 256.0f;
	blob->w = 600 * g_blobSize.GetFloat() * scale;
	blob->h = 480 * g_blobSize.GetFloat() * scale;
	float s1 = 0.0f;
	float t1 = 0.0f;
	float s2 = 1.0f;
	float t2 = 1.0f;
	if ( blob->driftAmount < 0.6 ) {
		s1 = 1.0f;
		s2 = 0.0f;
	} else if ( blob->driftAmount < 0.75 ) {
		t1 = 1.0f;
		t2 = 0.0f;
	} else if ( blob->driftAmount < 0.85 ) {
		s1 = 1.0f;
		s2 = 0.0f;
		t1 = 1.0f;
		t2 = 0.0f;
	}
	blob->s1 = s1;
	blob->t1 = t1;
	blob->s2 = s2;
	blob->t2 = t2;
*/
}

/*
==============
idPlayerView::HL2DamageIndicator

D3HL2: CHudDamageIndicator::MsgFunc_Damage. toSource points from the player to what hurt him.
Front hits of 25 points or less show both side streaks (HL2 shows nothing for them).
==============
*/
void idPlayerView::HL2DamageIndicator( const idVec3 &toSource, int healthDamage, int armorDamage, bool drown ) {
	if ( healthDamage <= 0 && armorDamage <= 0 ) {
		return;
	}
	if ( player && player->health <= 0 ) {
		return;
	}
	// without the suit every hit is a high one
	const bool high = healthDamage > 25 || ( player && player->HL2SuitActive() && !player->HL2HasSuit() );
	float angle = 180.0f;		// drowning (no direction) plays as damage from behind
	if ( !drown ) {
		// GetDamagePosition: yaw of the source around the player, 0 = front, 90 = left, 180 = behind
		idVec3 forward = player->viewAngles.ToForward();
		forward.z = 0.0f;
		forward.Normalize();
		idVec3 left = idVec3( 0.0f, 0.0f, 1.0f ).Cross( forward );
		idVec3 delta = toSource;
		delta.Normalize();
		float front = delta * forward;
		float side = delta * left;
		angle = RAD2DEG( idMath::ATan( -side, -front ) ) + 180.0f;
	}
	// g_DamageAnimations, first match wins
	const int now = gameLocal.time;
	if ( high && angle >= 45.0f && angle <= 135.0f ) {
		hl2DmgStart[HL2DMG_HIGH_LEFT] = now;
	} else if ( high && angle >= 225.0f && angle <= 315.0f ) {
		hl2DmgStart[HL2DMG_HIGH_RIGHT] = now;
	} else if ( high ) {
		hl2DmgStart[HL2DMG_FULL] = now;
	} else if ( angle >= 45.0f && angle <= 135.0f ) {
		hl2DmgStart[HL2DMG_LEFT] = now;
	} else if ( angle >= 225.0f && angle <= 315.0f ) {
		hl2DmgStart[HL2DMG_RIGHT] = now;
	} else {
		// HL2 shows nothing for a small hit from the front; Doom's monsters mostly hit for less than 25, and testers
		// didn't see they were hurt: the front shows both streaks, as the back does
		hl2DmgStart[HL2DMG_LEFT] = now;
		hl2DmgStart[HL2DMG_RIGHT] = now;
	}
}

/*
==============
idPlayerView::HL2PlayerDeath

D3HL2: hudanimations.txt HudPlayerDeath, the screen goes red
==============
*/
void idPlayerView::HL2PlayerDeath( void ) {
	// MsgFunc_Damage runs only this at death: no direction streaks under the red
	memset( hl2DmgStart, 0, sizeof( hl2DmgStart ) );
	hl2DmgStart[HL2DMG_DEATH] = gameLocal.time;
}

/*
==============
HL2DmgColor

D3HL2: colour of one hudanimations.txt damage sequence t seconds after it started. Each "Animate" goes from
the previous value to its target; Deaccel is sqrt of the linear position (vgui AnimationController).
kind 0: side streak, 1: high damage half screen, 2: high damage full screen, 3: death
==============
*/
static idVec4 HL2DmgColor( int kind, float t ) {
	const idVec4 orange( 1.0f, 88.0f / 255.0f, 0.0f, 0.0f );
	const idVec4 red( 1.0f, 0.0f, 0.0f, 0.0f );
	idVec4 c;
	if ( kind == 0 ) {
		// HudTakeDamageLeft / Right: 255 88 0 200, to red over 0.3 s, out over 0.5 s
		if ( t < 0.3f ) {
			c.Lerp( orange, red, t / 0.3f );
			c.w = 200.0f;
		} else {
			c = red;
			c.w = 200.0f * ( 1.0f - idMath::Sqrt( idMath::ClampFloat( 0.0f, 1.0f, ( t - 0.3f ) / 0.5f ) ) );
		}
	} else if ( kind == 1 || kind == 2 ) {
		// HudTakeDamageHigh*: 255 88 0 255 (full screen 200), to 255 0 0 200 over 0.4 s, out over 2.4 s
		if ( t < 0.4f ) {
			c.Lerp( orange, red, t / 0.4f );
			float a0 = kind == 1 ? 255.0f : 200.0f;
			c.w = a0 + ( 200.0f - a0 ) * ( t / 0.4f );
		} else {
			c = red;
			c.w = 200.0f * ( 1.0f - idMath::Sqrt( idMath::ClampFloat( 0.0f, 1.0f, ( t - 0.4f ) / 2.4f ) ) );
		}
	} else {
		// HudPlayerDeath: red 96 over 0.1-0.3 s, then 255 over 4 s
		c = red;
		if ( t < 0.1f ) {
			c.w = 0.0f;
		} else if ( t < 0.3f ) {
			c.w = 96.0f * idMath::Sqrt( ( t - 0.1f ) / 0.2f );
		} else {
			c.w = 96.0f + 159.0f * idMath::Sqrt( idMath::ClampFloat( 0.0f, 1.0f, ( t - 0.3f ) / 4.0f ) );
		}
	}
	c.w /= 255.0f;
	return c;
}

/*
==============
idPlayerView::DrawHL2DamageIndicator

D3HL2: CHudDamageIndicator::Paint in 640x480. The side streaks use hudlayout.res dmg_xpos 30, dmg_ypos 100,
dmg_wide 36, dmg_tall1 240 (proportional units, scaled by height, measured from the screen edge); the
vertex alpha gradients are baked into the materials' images (tools/build_damage.py).
==============
*/
void idPlayerView::DrawHL2DamageIndicator( void ) {
	const int now = gameLocal.time;
	float w = renderSystem->GetScreenWidth();
	float h = renderSystem->GetScreenHeight();
	const float sx = ( w > 0.0f && h > 0.0f ) ? 640.0f * h / ( 480.0f * w ) : 1.0f;	// proportional unit -> 640 width

	for ( int i = 0; i < HL2DMG_NUM; i++ ) {
		if ( !hl2DmgStart[i] ) {
			continue;
		}
		const float t = MS2SEC( now - hl2DmgStart[i] );
		int kind = ( i == HL2DMG_LEFT || i == HL2DMG_RIGHT ) ? 0 : ( i == HL2DMG_FULL ? 2 : ( i == HL2DMG_DEATH ? 3 : 1 ) );
		if ( t < 0.0f || ( kind == 0 && t > 0.8f ) || ( ( kind == 1 || kind == 2 ) && t > 2.8f ) ) {
			hl2DmgStart[i] = 0;
			continue;
		}
		idVec4 c = HL2DmgColor( kind, t );
		renderSystem->SetColor4( c.x, c.y, c.z, c.w );
		switch ( i ) {
		case HL2DMG_LEFT:
			renderSystem->DrawStretchPic( 30.0f * sx, 100.0f, 36.0f * sx, 240.0f, 0.0f, 0.0f, 1.0f, 1.0f, hl2DmgSideMaterial );
			break;
		case HL2DMG_RIGHT:
			renderSystem->DrawStretchPic( 640.0f - 66.0f * sx, 100.0f, 36.0f * sx, 240.0f, 1.0f, 0.0f, 0.0f, 1.0f, hl2DmgSideMaterial );
			break;
		case HL2DMG_HIGH_LEFT:
			renderSystem->DrawStretchPic( 0.0f, 0.0f, 320.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, hl2DmgHighMaterial );
			break;
		case HL2DMG_HIGH_RIGHT:
			renderSystem->DrawStretchPic( 320.0f, 0.0f, 320.0f, 480.0f, 1.0f, 0.0f, 0.0f, 1.0f, hl2DmgHighMaterial );
			break;
		default:
			renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, hl2DmgFullMaterial );
			break;
		}
	}
	renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
}

/*
==================
idPlayerView::WeaponFireFeedback

Called when a weapon fires, generates head twitches, etc
==================
*/
void idPlayerView::WeaponFireFeedback( const idDict *weaponDef ) {
	int		recoilTime;

	recoilTime = weaponDef->GetInt( "recoilTime" );
	// don't shorten a damage kick in progress
	if ( recoilTime && kickFinishTime < gameLocal.time ) {
		idAngles angles;
		weaponDef->GetAngles( "recoilAngles", "5 0 0", angles );
		kickAngles = angles;
		int	finish = gameLocal.time + g_kickTime.GetFloat() * recoilTime;
		kickFinishTime = finish;
	}

}

/*
===================
idPlayerView::CalculateShake
===================
*/
void idPlayerView::CalculateShake() {
	idVec3	origin, matrix;

	float shakeVolume = gameSoundWorld->CurrentShakeAmplitudeForPosition( gameLocal.time, player->firstPersonViewOrigin );
	//
	// shakeVolume should somehow be molded into an angle here
	// it should be thought of as being in the range 0.0 -> 1.0, although
	// since CurrentShakeAmplitudeForPosition() returns all the shake sounds
	// the player can hear, it can go over 1.0 too.
	//
	shakeAng[0] = gameLocal.random.CRandomFloat() * shakeVolume;
	shakeAng[1] = gameLocal.random.CRandomFloat() * shakeVolume;
	shakeAng[2] = gameLocal.random.CRandomFloat() * shakeVolume;
}

/*
===================
idPlayerView::ShakeAxis
===================
*/
idMat3 idPlayerView::ShakeAxis() const {
	return shakeAng.ToMat3();
}

/*
===================
idPlayerView::AngleOffset

  kickVector, a world space direction that the attack should
===================
*/
idAngles idPlayerView::AngleOffset() const {
	idAngles	ang;

	ang.Zero();

	if ( gameLocal.time < kickFinishTime ) {
		float offset = kickFinishTime - gameLocal.time;

		ang = kickAngles * offset * offset * g_kickAmplitude.GetFloat();

		for ( int i = 0 ; i < 3 ; i++ ) {
			if ( ang[i] > 70.0f ) {
				ang[i] = 70.0f;
			} else if ( ang[i] < -70.0f ) {
				ang[i] = -70.0f;
			}
		}
	}
	return ang + hl2Punch;
}

/*
==============
idPlayerView::HL2ViewPunch

D3HL2: DoMachineGunKick: ViewPunchReset( 10 ), UTIL_ClipPunchAngleOffset, ViewPunch
==============
*/
void idPlayerView::HL2ViewPunch( const idAngles &kick, const idAngles &clip ) {
	float check = 0.0f;
	for ( int i = 0; i < 3; i++ ) {
		check += hl2Punch[ i ] * hl2Punch[ i ] + hl2PunchVel[ i ] * hl2PunchVel[ i ];
	}
	if ( check <= 100.0f ) {
		hl2Punch.Zero();
		hl2PunchVel.Zero();
	}
	idAngles k = kick;
	for ( int i = 0; i < 3; i++ ) {
		k[ i ] = idMath::ClampFloat( -clip[ i ], clip[ i ], hl2Punch[ i ] + k[ i ] ) - hl2Punch[ i ];
	}
	hl2PunchVel += k * 20.0f;
}

/*
==============
idPlayerView::HL2PunchThink

D3HL2: CGameMovement::DecayPunchAngle: PUNCH_DAMPING 9, PUNCH_SPRING_CONSTANT 65
==============
*/
void idPlayerView::HL2PunchThink( void ) {
	const float dt = MS2SEC( gameLocal.msec );
	hl2Punch += hl2PunchVel * dt;
	hl2PunchVel *= Max( 1.0f - 9.0f * dt, 0.0f );
	hl2PunchVel -= hl2Punch * idMath::ClampFloat( 0.0f, 2.0f, 65.0f * dt );
}

/*
==================
idPlayerView::SingleView
==================
*/
void idPlayerView::SingleView( idUserInterface *hud, const renderView_t *view ) {

	// normal rendering
	if ( !view ) {
		return;
	}

	// place the sound origin for the player
	gameSoundWorld->PlaceListener( view->vieworg, view->viewaxis, player->entityNumber + 1, gameLocal.time, hud ? hud->State().GetString( "location" ) : "Undefined" );

	// if the objective system is up, don't do normal drawing
	if ( player->objectiveSystemOpen ) {
		if ( g_hl2HideHud.GetBool() ) {
			// D3HL2: the PDA stays out from under the pause menu and the console; the world would show the
			// model's screen filling the view
			renderSystem->SetColor4( 0.0f, 0.0f, 0.0f, 1.0f );
			renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, declManager->FindMaterial( "_white" ) );
			renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
			return;
		}
		player->objectiveSystem->Redraw( gameLocal.time );
		return;
	}

	// hack the shake in at the very last moment, so it can't cause any consistency problems
	renderView_t	hackedView = *view;
	hackedView.viewaxis = hackedView.viewaxis * ShakeAxis();

	gameRenderWorld->RenderScene( &hackedView );

	if ( player->spectating ) {
		return;
	}

	// draw screen blobs
	if ( !pm_thirdPerson.GetBool() && !g_skipViewEffects.GetBool() ) {
		for ( int i = 0 ; i < MAX_SCREEN_BLOBS ; i++ ) {
			screenBlob_t	*blob = &screenBlobs[i];
			if ( blob->finishTime <= gameLocal.time ) {
				continue;
			}

			blob->y += blob->driftAmount;

			float	fade = (float)( blob->finishTime - gameLocal.time ) / ( blob->finishTime - blob->startFadeTime );
			if ( fade > 1.0f ) {
				fade = 1.0f;
			}
			if ( fade ) {
				renderSystem->SetColor4( 1,1,1,fade );
				renderSystem->DrawStretchPic( blob->x, blob->y, blob->w, blob->h,blob->s1, blob->t1, blob->s2, blob->t2, blob->material );
			}
		}
		// D3HL2: HL2's damage indicator under the HUD, instead of Doom's armor flash and tunnel vision
		if ( g_hl2ViewEffects.GetBool() ) {
			DrawHL2DamageIndicator();
		}
		player->DrawHUD( hud );

		// armor impulse feedback
		float	armorPulse = ( gameLocal.time - player->lastArmorPulse ) / 250.0f;

		if ( armorPulse > 0.0f && armorPulse < 1.0f && !g_hl2ViewEffects.GetBool() ) {
			renderSystem->SetColor4( 1, 1, 1, 1.0 - armorPulse );
			renderSystem->DrawStretchPic( 0, 0, 640, 480, 0, 0, 1, 1, armorMaterial );
		}


		// tunnel vision
		float	health = 0.0f;
		if ( g_testHealthVision.GetFloat() != 0.0f ) {
			health = g_testHealthVision.GetFloat();
		} else {
			health = player->health;
		}
		float alpha = health / 100.0f;
		if ( alpha < 0.0f ) {
			alpha = 0.0f;
		}
		if ( alpha > 1.0f ) {
			alpha = 1.0f;
		}

		if ( alpha < 1.0f && !g_hl2ViewEffects.GetBool() ) {
			renderSystem->SetColor4( ( player->health <= 0.0f ) ? MS2SEC( gameLocal.time ) : lastDamageTime, 1.0f, 1.0f, ( player->health <= 0.0f ) ? 0.0f : alpha );
			renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, tunnelMaterial );
		}

		if ( player->PowerUpActive(BERSERK) ) {
			int berserkTime = player->inventory.powerupEndTime[ BERSERK ] - gameLocal.time;
			if ( berserkTime > 0 ) {
				// start fading if within 10 seconds of going away
				alpha = (berserkTime < 10000) ? (float)berserkTime / 10000 : 1.0f;
				renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, alpha );
				renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, berserkMaterial );
			}
		}

		if ( bfgVision ) {
			renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
			renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, bfgMaterial );
		}

	}

	// test a single material drawn over everything
	if ( g_testPostProcess.GetString()[0] ) {
		const idMaterial *mtr = declManager->FindMaterial( g_testPostProcess.GetString(), false );
		if ( !mtr ) {
			common->Printf( "Material not found.\n" );
			g_testPostProcess.SetString( "" );
		} else {
			renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
			renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, mtr );
		}
	}
}

/*
===================
idPlayerView::DoubleVision
===================
*/
void idPlayerView::DoubleVision( idUserInterface *hud, const renderView_t *view, int offset ) {

	if ( !g_doubleVision.GetBool() ) {
		SingleView( hud, view );
		return;
	}

	float	scale = offset * g_dvAmplitude.GetFloat();
	if ( scale > 0.5f ) {
		scale = 0.5f;
	}
	float shift = scale * sin( sqrtf( offset ) * g_dvFrequency.GetFloat() );
	shift = fabs( shift );

	// if double vision, render to a texture
	renderSystem->CropRenderSize( 512, 256, true );
	SingleView( hud, view );
	renderSystem->CaptureRenderToImage( "_scratch" );
	renderSystem->UnCrop();

	// carry red tint if in berserk mode
	idVec4 color(1, 1, 1, 1);
	if ( gameLocal.time < player->inventory.powerupEndTime[ BERSERK ] ) {
		color.y = 0;
		color.z = 0;
	}

	renderSystem->SetColor4( color.x, color.y, color.z, 1.0f );
	renderSystem->DrawStretchPic( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, shift, 1, 1, 0, dvMaterial );
	renderSystem->SetColor4( color.x, color.y, color.z, 0.5f );
	renderSystem->DrawStretchPic( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 0, 1, 1-shift, 0, dvMaterial );
}

/*
===================
idPlayerView::BerserkVision
===================
*/
void idPlayerView::BerserkVision( idUserInterface *hud, const renderView_t *view ) {
	renderSystem->CropRenderSize( 512, 256, true );
	SingleView( hud, view );
	renderSystem->CaptureRenderToImage( "_scratch" );
	renderSystem->UnCrop();
	renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
	renderSystem->DrawStretchPic( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 0, 1, 1, 0, dvMaterial );
}


/*
=================
idPlayerView::Flash

flashes the player view with the given color
=================
*/
void idPlayerView::Flash(idVec4 color, int time ) {
	Fade(idVec4(0, 0, 0, 0), time);
	// D3HL2: the caller's colour and alpha (Doom passed colorWhite everywhere; HL2 UTIL_ScreenFade flashes are faint)
	fadeFromColor = color;
}

/*
=================
idPlayerView::Fade

used for level transition fades
assumes: color.w is 0 or 1
=================
*/
void idPlayerView::Fade( idVec4 color, int time ) {

	if ( !fadeTime ) {
		fadeFromColor.Set( 0.0f, 0.0f, 0.0f, 1.0f - color[ 3 ] );
	} else {
		fadeFromColor = fadeColor;
	}
	fadeToColor = color;

	if ( time <= 0 ) {
		fadeRate = 0;
		time = 0;
		fadeColor = fadeToColor;
	} else {
		fadeRate = 1.0f / ( float )time;
	}

	if ( gameLocal.realClientTime == 0 && time == 0 ) {
		fadeTime = 1;
	} else {
		fadeTime = gameLocal.realClientTime + time;
	}
}

/*
=================
idPlayerView::ScreenFade
=================
*/
void idPlayerView::ScreenFade() {
	int		msec;
	float	t;

	if ( !fadeTime ) {
		return;
	}

	msec = fadeTime - gameLocal.realClientTime;

	if ( msec <= 0 ) {
		fadeColor = fadeToColor;
		if ( fadeColor[ 3 ] == 0.0f ) {
			fadeTime = 0;
		}
	} else {
		t = ( float )msec * fadeRate;
		fadeColor = fadeFromColor * t + fadeToColor * ( 1.0f - t );
	}

	if ( fadeColor[ 3 ] != 0.0f ) {
		renderSystem->SetColor4( fadeColor[ 0 ], fadeColor[ 1 ], fadeColor[ 2 ], fadeColor[ 3 ] );
		renderSystem->DrawStretchPic( 0, 0, 640, 480, 0, 0, 1, 1, declManager->FindMaterial( "_white" ) );
	}
}

/*
===================
idPlayerView::InfluenceVision
===================
*/
void idPlayerView::InfluenceVision( idUserInterface *hud, const renderView_t *view ) {

	float distance = 0.0f;
	float pct = 1.0f;
	if ( player->GetInfluenceEntity() ) {
		distance = ( player->GetInfluenceEntity()->GetPhysics()->GetOrigin() - player->GetPhysics()->GetOrigin() ).Length();
		if ( player->GetInfluenceRadius() != 0.0f && distance < player->GetInfluenceRadius() ) {
			pct = distance / player->GetInfluenceRadius();
			pct = 1.0f - idMath::ClampFloat( 0.0f, 1.0f, pct );
		}
	}
	if ( player->GetInfluenceMaterial() ) {
		SingleView( hud, view );
		renderSystem->CaptureRenderToImage( "_currentRender" );
		renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, pct );
		renderSystem->DrawStretchPic( 0.0f, 0.0f, 640.0f, 480.0f, 0.0f, 0.0f, 1.0f, 1.0f, player->GetInfluenceMaterial() );
	} else if ( player->GetInfluenceEntity() == NULL ) {
		SingleView( hud, view );
		return;
	} else {
		int offset =  25 + sinf( gameLocal.time );
		DoubleVision( hud, view, pct * offset );
	}
}

/*
===================
idPlayerView::RenderPlayerView
===================
*/
void idPlayerView::RenderPlayerView( idUserInterface *hud ) {
	const renderView_t *view = player->GetRenderView();

	// D3HL2: HL2's intro draws the whole screen while it runs
	if ( HL2Intro().OwnsView() ) {
		HL2Intro().Draw( view );
		return;
	}

	if ( g_skipViewEffects.GetBool() ) {
		SingleView( hud, view );
	} else {
		if ( player->GetInfluenceMaterial() || player->GetInfluenceEntity() ) {
			InfluenceVision( hud, view );
		} else if ( gameLocal.time < dvFinishTime ) {
			DoubleVision( hud, view, dvFinishTime - gameLocal.time );
		} else if ( player->PowerUpActive( BERSERK ) ) {
			BerserkVision( hud, view );
		} else {
			SingleView( hud, view );
		}
		ScreenFade();
	}

	if ( net_clientLagOMeter.GetBool() && lagoMaterial && gameLocal.isClient ) {
		//#modified-fva; BEGIN
		float x = 10.0f;
		float y = 380.0f;
		float w = 64.0f;
		float h = 64.0f;
		if (cvarSystem->GetCVarBool("cst_hudAdjustAspect")) {
			// similar to CST_ANCHOR_BOTTOM_LEFT
			int glWidth, glHeight;
			renderSystem->GetGLSettings(glWidth, glHeight);
			if (glWidth > 0 && glHeight > 0) {
				float glAspectRatio = (float)glWidth / (float)glHeight;

				const float vidWidth = SCREEN_WIDTH;
				const float vidHeight = SCREEN_HEIGHT;
				const float vidAspectRatio = (float)SCREEN_WIDTH / (float)SCREEN_HEIGHT;

				float modWidth = vidWidth;
				float modHeight = vidHeight;
				if (glAspectRatio >= vidAspectRatio) {
					modWidth = modHeight * glAspectRatio;
				} else {
					modHeight = modWidth / glAspectRatio;
				}

				float xScale = vidWidth / modWidth;
				float yScale = vidHeight / modHeight;
				float xOffset = 0.0f;
				float yOffset = vidHeight * (1.0f - yScale);

				x = x * xScale + xOffset;
				y = y * yScale + yOffset;
				w *= xScale;
				h *= yScale;
			}
		}
		renderSystem->SetColor4(1.0f, 1.0f, 1.0f, 1.0f);
		renderSystem->DrawStretchPic(x, y, w, h, 0.0f, 0.0f, 1.0f, 1.0f, lagoMaterial);
		//#modified-fva; END
	}
}
