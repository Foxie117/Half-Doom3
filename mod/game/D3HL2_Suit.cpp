// D3HL2: Half-Life 2's HEV suit on the Doom 3 player (cvar g_hl2Suit)
//
// Aux power (server/hl2/hl2_player.cpp SuitPower_*): 100 units, recharges 12.5/s while no device is on;
// devices drain it: sprint 12.5/s while moving (SuitDeviceSprint), flashlight 2.222/s (SuitDeviceFlashlight),
// breather 6.7/s (SuitDeviceBreather). At 0 every device goes off; the flashlight goes off below 4.8.
// Sprint: Doom's run button; starts only with 10 or more (StartSprinting, HL2Player.SprintNoPower otherwise),
// speeds hl2_normspeed 190 / hl2_sprintspeed 320.
// Oxygen: Doom's airless areas are HL2's underwater (CBasePlayer::WaterMove, HL2_DLL): the breather keeps the
// player breathing while there is aux power, then AIRTIME 7 s, then DROWNING_DAMAGE 10 a second (armor does
// not help); back in air the drowning damage comes back, 10 every 2 s for up to 5 ticks (itbd_DrownRecover).
// Flashlight: the suit's (F, Doom's impulse 11), r_flashlightfov 45 (60 here), r_flashlightfar 750.
// The suit itself (IsSuitEquipped): Doom 3 opens in Mars City in a T-shirt, so the player is given the HEV
// with the security armory's armor and pistol (GiveItem -> HL2GiveSuit, item_suit's HEV_AAx bell; user 2026-11-15:
// not with the first PDA); every other map starts with it.
// It carries over level changes ("hl2_suit" in the persistent player info) and savegames. Without it, as in
// HL2: no status HUD (gui::hl2_suit), walking pace 150 (StartWalking), no sprint, flashlight, breather, suit
// voice or armor pickups, and every hit shows the high damage indicator.
// Voice (CBasePlayer::SetSuitUpdate / CheckSuitUpdate): sentences queue up (4 at most) and play 3.5 s apart;
// each has a no-repeat time. Damage sentences follow CBasePlayer::OnTakeDamage with Doom damage sorted into
// HL2 types (D3HL2_SuitDamageType). Sound shaders: sound/hl2_hev.sndshd (tools/build_hev.py), hl2_suit.sndshd.

#include "sys/platform.h"
#include "gamesys/SysCvar.h"
#include "ai/AI.h"
#include "Player.h"
#include "Projectile.h"
#include "Game_local.h"

static const float	SUITPOWER_CHARGE_RATE	= 12.5f;
static const float	SUIT_DRAIN_SPRINT		= 12.5f;
static const float	SUIT_DRAIN_FLASHLIGHT	= 2.222f;
static const float	SUIT_DRAIN_BREATHER		= 6.7f;
static const float	HL2_WALK_SPEED			= 150.0f;
static const float	HL2_NORM_SPEED			= 190.0f;
static const float	HL2_SPRINT_SPEED		= 320.0f;
static const int	HL2_AIRTIME				= 7000;
static const int	DROWNING_DAMAGE			= 10;
static const int	SUITUPDATETIME			= 3500;
static const int	SUIT_NEXT_IN_30SEC		= 30;
static const int	SUIT_NEXT_IN_1MIN		= 60;
static const int	SUIT_NEXT_IN_5MIN		= 300;
static const int	SUIT_NEXT_IN_10MIN		= 600;
static const int	SUIT_NEXT_IN_30MIN		= 1800;

bool idPlayer::HL2SuitActive( void ) const {
	return g_hl2Suit.GetBool() && !gameLocal.isMultiplayer;
}

bool idPlayer::HL2HasSuit( void ) const {
	return HL2SuitActive() && hl2HasSuit;
}

// The player's body (mirrors, his shadow) holds both Gordons on one head (tools/build_freeman_body.py); the skin shows
// the one of the suit. Multiplayer keeps Doom's marine skins
const idDeclSkin *idPlayer::HL2BodySkin( void ) const {
	if ( gameLocal.isMultiplayer ) {
		return NULL;
	}
	return declManager->FindSkin( hl2HasSuit || !HL2SuitActive() ? "skins/hl2/freeman_hev" : "skins/hl2/freeman_scientist", false );
}

static const int HL2_SUIT_SONG_MS = 34600;		// the length of music/hl1_song11

// CItemSuit::MyTouch
void idPlayer::HL2SongThink( void ) {
	// hl2SongEnd: the ms of the track still to play, counted down by the frames that really ran. A skipped cutscene
	// runs the game's clock on by tens of seconds in one frame while the music plays on: by the clock the song had
	// ended and was stopped (user 2026-11-15: "the suit's music vanished after a while")
	if ( hl2SongEmitter ) {
		hl2SongEnd -= gameLocal.msec;
	}
	if ( hl2SongEmitter && hl2SongEnd <= 0 ) {
		hl2SongEmitter->StopSound( SND_CHANNEL_ANY );
		hl2SongEmitter->Free( true );
		hl2SongEmitter = NULL;
	}
}

void idPlayer::HL2GiveSuit( void ) {
	if ( hl2HasSuit ) {
		return;
	}
	hl2HasSuit = true;
	hl2AuxPower = 100.0f;
	if ( HL2SuitActive() ) {
		HL2SuitSay( "hl2_hev_aax" );
		// the short theme of HL2's suit-up, and the weapons a no_Weapons map held back
		// When the 256 OpenAL sources run out (Mars City's ambience) the engine takes the oldest one-shot sound's source
		// and stops that sound, but leaves audible looping ones alone: so the song is "looping" on an emitter of its
		// own, and HL2SongThink stops it at the end of the track
		hl2SongEmitter = gameSoundWorld->AllocSoundEmitter();
		if ( hl2SongEmitter ) {
			hl2SongEmitter->StartSound( declManager->FindSound( "hl2_suit_song" ), SND_CHANNEL_ANY, 0.0f, SSF_GLOBAL | SSF_LOOPING );
			hl2SongEnd = HL2_SUIT_SONG_MS;
		}
		hiddenWeapon = false;
		hl2AdmirePending = true;	// Gordon looks at his gloves (HL2AdmireThink, after the pickup's switch)
	}
}

/*
===============
idPlayer::HL2MegaInit

HL2 supercharges the gravity gun in the Citadel's confiscation field (weapon_physcannon.cpp, PlayerHasMegaPhysCannon);
here Hell is that place: from hell1 on the gravity gun (Doom's chainsaw slot) is the supercharged one,
weapon_hl2_superphyscannon (idWeapon::GetWeaponDef). hell1 gives the gun to a player who never found it
===============
*/
void idPlayer::HL2MegaInit( bool give ) {
	static const char *maps[] = { "hell1", "delta5", "cpu", "cpuboss", "site3", "caverns1", "caverns2", "hellhole" };
	idStr map = gameLocal.GetMapName();
	map.StripPath();
	map.StripFileExtension();
	// upgrade_physcannon sets "hl2_mega" for good (spawnArgs: saved, and carried over level changes)
	hl2MegaPhysCannon = spawnArgs.GetBool( "hl2_mega" );
	for ( int i = 0; i < (int)( sizeof( maps ) / sizeof( maps[0] ) ); i++ ) {
		if ( !map.Icmp( maps[i] ) ) {
			hl2MegaPhysCannon = true;
		}
	}
	if ( give && hl2MegaPhysCannon && !map.Icmp( "hell1" ) ) {
		for ( int i = 0; i < MAX_WEAPONS; i++ ) {
			if ( !idStr::Icmp( spawnArgs.GetString( va( "def_weapon%d", i ) ), "weapon_chainsaw" ) ) {
				inventory.weapons |= 1 << i;
			}
		}
	}
}

/*
===============
idPlayer::HL2UpgradePhysCannon

upgrade_physcannon: the gravity gun supercharged from now on, as in the Citadel's field; given if missing, and the
one in the hands is swapped at once
===============
*/
void idPlayer::HL2UpgradePhysCannon( void ) {
	spawnArgs.SetBool( "hl2_mega", true );
	HL2MegaInit( false );
	const int slot = SlotForWeapon( "weapon_chainsaw" );
	if ( slot < 0 ) {
		return;
	}
	inventory.weapons |= 1 << slot;
	idWeapon *w = weapon.GetEntity();
	if ( currentWeapon == slot && w && !w->IsHolstered() ) {
		w->GetWeaponDef( "weapon_chainsaw", inventory.clip[ slot ] );
		w->Raise();
	} else {
		idealWeapon = slot;
	}
}

void idPlayer::HL2SuitInit( void ) {
	// persistent info from the last level, else: only Mars City's opening is without the suit
	idStr map = gameLocal.GetMapName();
	hl2HasSuit = spawnArgs.GetBool( "hl2_suit", ( map.Find( "mars_city1", false ) == -1 ) ? "1" : "0" );
	HL2MegaInit( true );
	hl2AuxPower = 100.0f;
	hl2Sprinting = false;
	hl2SprintDenied = false;
	hl2Breather = false;
	hl2FlashlightOn = false;
	memset( &hl2FlashlightLight, 0, sizeof( hl2FlashlightLight ) );
	hl2FlashlightHandle = -1;
	hl2AirFinished = gameLocal.time + HL2_AIRTIME;
	hl2NextDrown = 0;
	hl2Drowned = false;
	hl2DrownOwed = 0;
	hl2DrownRestoreNext = 0;
	hl2DrownRestoreTicks = 0;
	hl2SuitQueueLen = 0;
	hl2SuitNextPlay = 0;
	hl2SuitNoRepeat.Clear();
}

/*
===============
idPlayer::HL2SuitUpdate

SetSuitUpdate: queue a sentence ("hl2_hev_dmg4") unless it played less than noRepeat seconds ago
===============
*/
void idPlayer::HL2SuitUpdate( const char *sentence, int noRepeat ) {
	if ( !HL2HasSuit() ) {
		return;
	}
	if ( !HL2SuitActive() || health <= 0 ) {
		return;
	}
	int until = hl2SuitNoRepeat.GetInt( sentence, "0" );
	if ( until > gameLocal.time ) {
		return;
	}
	if ( noRepeat ) {
		hl2SuitNoRepeat.SetInt( sentence, gameLocal.time + SEC2MS( noRepeat ) );
	}
	if ( hl2SuitQueueLen < HL2_SUIT_QUEUE ) {
		hl2SuitQueue[ hl2SuitQueueLen++ ] = sentence;
	} else {
		hl2SuitQueue[ HL2_SUIT_QUEUE - 1 ] = sentence;		// "overwrite last spot"
	}
	if ( hl2SuitNextPlay < gameLocal.time ) {
		hl2SuitNextPlay = gameLocal.time + 100;			// SUITFIRSTUPDATETIME
	}
}

void idPlayer::HL2SuitSay( const char *sentence ) {
	StartSoundShader( declManager->FindSound( sentence ), SND_CHANNEL_VOICE2, 0, false, NULL );
}

/*
===============
D3HL2_SuitDamageType

Doom damage has no types: guess HL2's from the def and who did it
===============
*/
enum { HL2DMG_GENERIC, HL2DMG_BULLET, HL2DMG_SLASH, HL2DMG_CLUB, HL2DMG_FALL, HL2DMG_BLAST, HL2DMG_BURN, HL2DMG_DROWN, HL2DMG_RADIATION };

static int D3HL2_SuitDamageType( const idDict &def, idEntity *inflictor, idEntity *attacker ) {
	idStr name = def.GetString( "classname" );
	name.ToLower();
	if ( def.GetBool( "no_air" ) ) {
		return HL2DMG_DROWN;
	}
	if ( name.Find( "fall" ) >= 0 ) {
		return HL2DMG_FALL;
	}
	if ( def.GetBool( "burn" ) || name.Find( "fire" ) >= 0 || name.Find( "burn" ) >= 0 ) {
		return HL2DMG_BURN;
	}
	if ( name.Find( "radiation" ) >= 0 || name.Find( "toxic" ) >= 0 ) {
		return HL2DMG_RADIATION;
	}
	if ( def.GetFloat( "radius" ) > 0.0f || name.Find( "splash" ) >= 0 || name.Find( "explo" ) >= 0 ) {
		return HL2DMG_BLAST;
	}
	if ( name.Find( "bullet" ) >= 0 || name.Find( "shotgun" ) >= 0 || name.Find( "buckshot" ) >= 0 ) {
		return HL2DMG_BULLET;
	}
	if ( inflictor && inflictor == attacker && attacker->IsType( idAI::Type ) ) {
		// a monster's own hit: claws, bites, fists
		if ( name.Find( "punch" ) >= 0 || name.Find( "fist" ) >= 0 || name.Find( "hit" ) >= 0 ) {
			return HL2DMG_CLUB;
		}
		return HL2DMG_SLASH;
	}
	if ( inflictor && inflictor->IsType( idProjectile::Type ) ) {
		return HL2DMG_BULLET;
	}
	return HL2DMG_GENERIC;
}

/*
===============
idPlayer::HL2SuitDamage

CBasePlayer::OnTakeDamage's suit sentences, after the damage is applied
===============
*/
void idPlayer::HL2SuitDamage( const idDict &def, idEntity *inflictor, idEntity *attacker, int damage, int healthPrev ) {
	if ( !HL2SuitActive() || health <= 0 || damage <= 0 ) {
		return;
	}
	const int type = D3HL2_SuitDamageType( def, inflictor, attacker );
	const bool trivial = ( health > 75 || damage < 5 );
	const bool major = ( damage > 25 );
	const bool critical = ( health < 30 );

	if ( !trivial ) {
		switch ( type ) {
		case HL2DMG_CLUB:
			if ( major ) {
				HL2SuitUpdate( "hl2_hev_dmg4", SUIT_NEXT_IN_30SEC );	// minor fracture
			}
			break;
		case HL2DMG_FALL:
			HL2SuitUpdate( major ? "hl2_hev_dmg5" : "hl2_hev_dmg4", SUIT_NEXT_IN_30SEC );	// major / minor fracture
			break;
		case HL2DMG_BULLET:
			if ( damage > 5 ) {
				HL2SuitUpdate( "hl2_hev_dmg6", SUIT_NEXT_IN_30SEC );	// blood loss detected
			}
			break;
		case HL2DMG_SLASH:
			HL2SuitUpdate( major ? "hl2_hev_dmg1" : "hl2_hev_dmg0", SUIT_NEXT_IN_30SEC );	// major / minor laceration
			break;
		case HL2DMG_RADIATION:
			HL2SuitUpdate( "hl2_hev_det2", SUIT_NEXT_IN_1MIN );		// radiation detected
			break;
		}
	}

	if ( !trivial && major && healthPrev >= 75 ) {
		HL2SuitUpdate( "hl2_hev_med1", SUIT_NEXT_IN_30MIN );		// automedic on
		HL2SuitUpdate( "hl2_hev_heal7", SUIT_NEXT_IN_30MIN );		// morphine shot
	}
	if ( !trivial && critical && healthPrev < 75 ) {
		if ( health < 6 ) {
			HL2SuitUpdate( "hl2_hev_hlth3", SUIT_NEXT_IN_10MIN );	// near death
		} else if ( health < 20 ) {
			HL2SuitUpdate( "hl2_hev_hlth2", SUIT_NEXT_IN_10MIN );	// health critical
		}
		if ( gameLocal.random.RandomInt( 4 ) == 0 && healthPrev < 50 ) {
			HL2SuitUpdate( "hl2_hev_dmg7", SUIT_NEXT_IN_5MIN );		// seek medical attention
		}
	}
	// time based damage in HL2; Doom's closest is suffocation
	if ( type == HL2DMG_DROWN && healthPrev < 75 ) {
		if ( healthPrev < 50 ) {
			if ( gameLocal.random.RandomInt( 4 ) == 0 ) {
				HL2SuitUpdate( "hl2_hev_dmg7", SUIT_NEXT_IN_5MIN );
			}
		} else {
			HL2SuitUpdate( "hl2_hev_hlth1", SUIT_NEXT_IN_10MIN );	// health dropping
		}
	}
}

/*
===============
idPlayer::HL2Sprint

from AdjustSpeed: HL2's walk / sprint speeds instead of Doom's run and stamina
===============
*/
float idPlayer::HL2Sprint( void ) {
	if ( !HL2HasSuit() ) {
		hl2Sprinting = false;
		bobFrac = 0.0f;
		stamina = pm_stamina.GetFloat();
		return HL2_WALK_SPEED;
	}
	const bool wants = ( usercmd.buttons & BUTTON_RUN ) && !physicsObj.OnLadder() && !physicsObj.IsCrouching();
	if ( wants && !hl2Sprinting ) {
		if ( hl2AuxPower < 10.0f ) {
			if ( !hl2SprintDenied ) {
				StartSoundShader( declManager->FindSound( "hl2_hl2player_sprintnopower" ), SND_CHANNEL_ANY, 0, false, NULL );
				hl2SprintDenied = true;
			}
		} else {
			StartSoundShader( declManager->FindSound( "hl2_hl2player_sprintstart" ), SND_CHANNEL_ANY, 0, false, NULL );
			hl2Sprinting = true;
		}
	} else if ( !wants ) {
		hl2Sprinting = false;
		hl2SprintDenied = false;
	}
	bobFrac = ( hl2Sprinting && ( usercmd.forwardmove || usercmd.rightmove ) ) ? 1.0f : 0.0f;
	stamina = pm_stamina.GetFloat();
	if ( hl2Sprinting ) {
		return HL2_SPRINT_SPEED;
	}
	// +walk (_button6, ALT as in HL2): CHL2_Player::StartWalking, hl2_walkspeed
	return ( usercmd.buttons & BUTTON_6 ) ? HL2_WALK_SPEED : HL2_NORM_SPEED;
}

/*
===============
idPlayer::HL2GiveAir

Doom's air canister ("inv_air" percent): with the suit it fills aux power, which does the breathing; without it, a
breath in the vacuum. Left lying when it can't help, as Doom leaves it with a full air meter
===============
*/
bool idPlayer::HL2GiveAir( int percent ) {
	if ( HL2HasSuit() ) {
		if ( hl2AuxPower >= 100.0f ) {
			return false;
		}
		hl2AuxPower = Min( 100.0f, hl2AuxPower + percent );
	} else if ( !airless ) {
		return false;
	}
	hl2AirFinished = gameLocal.time + HL2_AIRTIME;
	return true;
}

/*
===============
idPlayer::HL2Air

from UpdateAir: the breather and drowning, newAirless = Doom's vacuum test
===============
*/
void idPlayer::HL2Air( bool newAirless ) {
	if ( newAirless != airless ) {
		StartSound( newAirless ? "snd_decompress" : "snd_recompress", SND_CHANNEL_ANY, SSF_GLOBAL, false, NULL );
	}
	airless = newAirless;
	airTics = pm_airTics.GetInteger();		// Doom's air meter stays full: the suit does the breathing
	hl2Breather = airless && HL2HasSuit();

	if ( airless ) {
		hl2DrownRestoreTicks = 0;
		if ( hl2Breather && hl2AuxPower > 0.0f ) {
			hl2AirFinished = gameLocal.time + HL2_AIRTIME;	// CanBreatheUnderwater
		} else if ( gameLocal.time > hl2AirFinished && gameLocal.time >= hl2NextDrown && !( godmode ) ) {
			StartSoundShader( declManager->FindSound( hl2Drowned ? "hl2_player_drowncontinue" : "hl2_player_drownstart" ), SND_CHANNEL_ANY, 0, false, NULL );
			hl2Drowned = true;
			int before = health;
			Damage( NULL, NULL, vec3_origin, "damage_hl2_drown", DROWNING_DAMAGE, INVALID_JOINT );
			hl2DrownOwed += Max( 0, before - health );
			hl2NextDrown = gameLocal.time + 1000;
		}
	} else {
		if ( gameLocal.time > hl2AirFinished && hl2Drowned ) {
			StartSoundShader( declManager->FindSound( "hl2_player_drownstart" ), SND_CHANNEL_ANY, 0, false, NULL );	// up for air
		}
		hl2Drowned = false;
		hl2AirFinished = gameLocal.time + HL2_AIRTIME;
		// itbd_DrownRecover: 10 every 2 s, 5 times at most
		if ( hl2DrownOwed > 0 && health > 0 ) {
			if ( hl2DrownRestoreTicks == 0 ) {
				hl2DrownRestoreTicks = 5;
				hl2DrownRestoreNext = gameLocal.time + 2000;
			} else if ( gameLocal.time >= hl2DrownRestoreNext ) {
				int give = Min( hl2DrownOwed, 10 );
				health = Min( health + give, inventory.maxHealth );
				hl2DrownOwed -= give;
				hl2DrownRestoreNext = gameLocal.time + 2000;
				if ( --hl2DrownRestoreTicks <= 0 ) {
					hl2DrownOwed = 0;
				}
			}
		}
	}
}

/*
===============
idPlayer::HL2FlashlightToggle
===============
*/
void idPlayer::HL2FlashlightToggle( void ) {
	if ( health <= 0 || ( !HL2HasSuit() && !hl2FlashlightOn ) ) {
		return;
	}
	hl2FlashlightOn = !hl2FlashlightOn;
	StartSoundShader( declManager->FindSound( hl2FlashlightOn ? "hl2_hl2player_flashlighton" : "hl2_hl2player_flashlightoff" ), SND_CHANNEL_ANY, 0, false, NULL );
}

void idPlayer::HL2UpdateFlashlight( void ) {
	// the light stays switched on but out of a cutscene, it would shine from where the player stands
	if ( !hl2FlashlightOn || health <= 0 || gameLocal.inCinematic || gameLocal.GetCamera() ) {
		if ( hl2FlashlightHandle != -1 ) {
			gameRenderWorld->FreeLightDef( hl2FlashlightHandle );
			hl2FlashlightHandle = -1;
		}
		return;
	}
	if ( !hl2FlashlightLight.shader ) {
		// projected light along the view, 750 units. HL2's fov is 45; Doom's flashlight5 image falls off well inside
		// its frame and Doom's maps are darker, testers found it too narrow: 60
		const float range = 750.0f;
		const float half = range * idMath::Tan( DEG2RAD( 60.0f * 0.5f ) );
		hl2FlashlightLight.shader = declManager->FindMaterial( "lights/hl2_flashlight" );	// materials/hl2_flashlight.mtr: zeroClamp
		hl2FlashlightLight.pointLight = false;
		hl2FlashlightLight.target.Set( range, 0.0f, 0.0f );
		hl2FlashlightLight.right.Set( 0.0f, -half, 0.0f );
		hl2FlashlightLight.up.Set( 0.0f, 0.0f, half );
		hl2FlashlightLight.start.Zero();
		hl2FlashlightLight.end = hl2FlashlightLight.target;
		// 1.5: Doom's flashlight5 image is dimmer than HL2's effects/flashlight001 (user, 2026-10-24)
		hl2FlashlightLight.shaderParms[ SHADERPARM_RED ] = 1.5f;
		hl2FlashlightLight.shaderParms[ SHADERPARM_GREEN ] = 1.5f;
		hl2FlashlightLight.shaderParms[ SHADERPARM_BLUE ] = 1.5f;
		hl2FlashlightLight.shaderParms[ SHADERPARM_TIMESCALE ] = 1.0f;
		hl2FlashlightLight.lightId = LIGHTID_VIEW_MUZZLE_FLASH + 100 + entityNumber;
	}
	hl2FlashlightLight.origin = firstPersonViewOrigin;
	hl2FlashlightLight.axis = firstPersonViewAxis;
	if ( hl2FlashlightHandle == -1 ) {
		hl2FlashlightHandle = gameRenderWorld->AddLightDef( &hl2FlashlightLight );
	} else {
		gameRenderWorld->UpdateLightDef( hl2FlashlightHandle, &hl2FlashlightLight );
	}
}

/*
===============
idPlayer::UpdateHL2Suit

every frame: aux power, devices, flashlight, the voice queue, the HUD
===============
*/
void idPlayer::UpdateHL2Suit( void ) {
	if ( hud ) {
		hud->SetStateBool( "hl2_suit", !HL2SuitActive() || hl2HasSuit );
	}
	if ( !HL2SuitActive() ) {
		return;
	}
	if ( !hl2HasSuit ) {
		if ( hl2FlashlightOn ) {
			HL2FlashlightToggle();
		}
		HL2UpdateFlashlight();
		hl2SuitQueueLen = 0;
		return;
	}
	const float dt = MS2SEC( gameLocal.msec );

	// SuitPower_Update
	const idVec3 &vel = physicsObj.GetLinearVelocity();
	const bool moving = vel.x != 0.0f || vel.y != 0.0f;
	const bool devices = hl2Sprinting || hl2FlashlightOn || hl2Breather;
	if ( !devices ) {
		hl2AuxPower = Min( 100.0f, hl2AuxPower + SUITPOWER_CHARGE_RATE * dt );
	} else {
		float load = 0.0f;
		if ( hl2Sprinting && moving ) {
			load += SUIT_DRAIN_SPRINT;
		}
		if ( hl2FlashlightOn ) {
			load += SUIT_DRAIN_FLASHLIGHT;
		}
		if ( hl2Breather ) {
			load += SUIT_DRAIN_BREATHER;
		}
		hl2AuxPower -= load * dt;
		if ( hl2AuxPower <= 0.0f ) {
			hl2AuxPower = 0.0f;
			hl2Sprinting = false;
			if ( hl2FlashlightOn ) {
				HL2FlashlightToggle();
			}
		}
		if ( hl2FlashlightOn && hl2AuxPower < 4.8f ) {
			HL2FlashlightToggle();
		}
	}
	HL2UpdateFlashlight();

	// CheckSuitUpdate
	if ( hl2SuitQueueLen > 0 && gameLocal.time >= hl2SuitNextPlay ) {
		HL2SuitSay( hl2SuitQueue[ 0 ] );
		for ( int i = 1; i < hl2SuitQueueLen; i++ ) {
			hl2SuitQueue[ i - 1 ] = hl2SuitQueue[ i ];
		}
		hl2SuitQueueLen--;
		hl2SuitNextPlay = gameLocal.time + SUITUPDATETIME;
	}

	// HudSuitPower: 10 chunks, red at a quarter, a line per active device
	if ( hud ) {
		hud->SetStateBool( "hl2_aux_visible", hl2AuxPower < 100.0f );
		int chunks = (int)( 10.0f * hl2AuxPower / 100.0f + 0.5f );
		hud->SetStateInt( "hl2_aux_chunks", chunks );
		hud->SetStateBool( "hl2_aux_low", chunks <= 2 );
		int n = 0;
		const char *lines[ 3 ];
		if ( hl2Breather ) {
			lines[ n++ ] = "OXYGEN";
		}
		if ( hl2FlashlightOn ) {
			lines[ n++ ] = "FLASHLIGHT";
		}
		if ( hl2Sprinting ) {
			lines[ n++ ] = "SPRINT";
		}
		hud->SetStateInt( "hl2_aux_devices", n );
		for ( int i = 0; i < 3; i++ ) {
			hud->SetStateString( va( "hl2_aux_dev%d", i ), i < n ? lines[ i ] : "" );
		}
	}
}

