// D3HL2: Half-Life 2's weapon selection (client/hl2/hud_weaponselection.cpp and client/weapon_selection.cpp,
// hud_fastswitch 0 "buckets") on top of Doom 3's weapon indices.
//
// Each weapon entityDef names its HL2 place: "hl2_bucket" (slot 0-5, keys 1-6), "hl2_bucket_position" and
// "hl2_name". Keys 1-6 (impulses 0-5) open the menu on that slot and step down it; the mouse wheel
// (impulses 14/15) steps through every weapon that can be selected; attack or attack2 picks the highlighted
// weapon and that button press does not fire. 0.5 s without input the menu starts fading, at 1.25 s it closes
// without switching. The GUI (guis/hud.gui, tools/build_hud.py) reads the hl2sel_* states set here.

#include "sys/platform.h"
#include "gamesys/SysCvar.h"
#include "Player.h"
#include "WorldSpawn.h"
#include "Game_local.h"

static const int	HL2_SLOTS			= 6;		// MAX_WEAPON_SLOTS used by HL2's weapons
static const int	HL2_SEL_POSITIONS	= 3;		// large boxes in the GUI per slot
static const float	HL2_SEL_TIMEOUT		= 0.5f;		// SELECTION_TIMEOUT_THRESHOLD
static const float	HL2_SEL_FADEOUT		= 0.75f;	// SELECTION_FADEOUT_TIME
// hudlayout.res HudWeaponSelection, in 640x480 units around the centre (cstAnchor top centre)
static const float	HL2_SEL_SMALL		= 32.0f;
static const float	HL2_SEL_LARGE_WIDE	= 112.0f;
static const float	HL2_SEL_GAP			= 8.0f;

/*
===============
idPlayer::HL2WeaponBucket

slot of weapon index w, -1 when it is not in HL2's selection (soul cube, flashlight, PDA)
===============
*/
int idPlayer::HL2WeaponBucket( int w, int *pos ) const {
	if ( w < 0 || w >= MAX_WEAPONS ) {
		return -1;
	}
	const char *weap = spawnArgs.GetString( va( "def_weapon%d", w ) );
	if ( !weap[0] ) {
		return -1;
	}
	const idDict *dict = gameLocal.FindEntityDefDict( weap, false );
	if ( !dict ) {
		return -1;
	}
	if ( pos ) {
		*pos = dict->GetInt( "hl2_bucket_position", "0" );
	}
	return dict->GetInt( "hl2_bucket", "-1" );
}

bool idPlayer::HL2WeaponOwned( int w ) const {
	return w >= 0 && w < MAX_WEAPONS && ( inventory.weapons & ( 1 << w ) ) && HL2WeaponBucket( w, NULL ) >= 0;
}

// CBaseCombatWeapon::CanBeSelected: weapons without ammo use can always be picked, others need some ammo
bool idPlayer::HL2WeaponSelectable( int w ) {
	if ( !HL2WeaponOwned( w ) ) {
		return false;
	}
	const char *weap = spawnArgs.GetString( va( "def_weapon%d", w ) );
	return inventory.HasAmmo( weap ) != 0 || inventory.clip[ w ] > 0;
}

// the owned weapon in slot at the lowest position >= minPos (GetNextActivePos)
int idPlayer::HL2WeaponAt( int slot, int minPos ) const {
	int best = -1, bestPos = 0;
	for ( int w = 0; w < MAX_WEAPONS; w++ ) {
		int pos;
		if ( !HL2WeaponOwned( w ) || HL2WeaponBucket( w, &pos ) != slot || pos < minPos ) {
			continue;
		}
		if ( best < 0 || pos < bestPos ) {
			best = w;
			bestPos = pos;
		}
	}
	return best;
}

void idPlayer::HL2SelectionSound( const char *shader ) {
	StartSoundShader( declManager->FindSound( shader ), SND_CHANNEL_ANY, 0, false, NULL );
}

bool idPlayer::HL2SelectionAllowed( void ) const {
	return g_hl2WeaponSelect.GetBool() && !gameLocal.isMultiplayer && weaponEnabled && !spectating && !hiddenWeapon &&
		!gameLocal.inCinematic && health > 0 && !HL2NoWeapons();
}

/*
===============
idPlayer::HL2SelectSlot

CHudWeaponSelection::SelectWeaponSlot, HUDTYPE_BUCKETS
===============
*/
void idPlayer::HL2SelectSlot( int slot ) {
	// before the suit on a no_Weapons map (Mars City) there's nothing to choose: any weapon key raises or lowers the
	// fists, as Doom's SelectWeapon does there
	if ( HL2NoWeapons() && weaponEnabled && !spectating && !gameLocal.inCinematic && health > 0 ) {
		SelectWeapon( weapon_fists, false );
		return;
	}
	if ( !HL2SelectionAllowed() || slot < 0 || slot >= HL2_SLOTS ) {
		return;
	}
	hl2SelTime = gameLocal.time;

	int slotPos = 0;
	int selPos;
	// hud_fastswitch steps from the weapon in the hands, the menu from its own choice
	const int from = hud_fastswitch.GetBool() ? idealWeapon : ( hl2SelOpen ? hl2SelWeapon : -1 );
	if ( from >= 0 && HL2WeaponBucket( from, &selPos ) == slot ) {
		slotPos = selPos + 1;
	}
	int w = HL2WeaponAt( slot, slotPos );
	if ( w < 0 ) {
		w = HL2WeaponAt( slot, 0 );
	}
	if ( w >= 0 ) {
		hl2SelOpen = true;
		hl2SelWeapon = w;
		if ( hud_fastswitch.GetBool() ) {
			HL2SelectionConfirm();
			return;
		}
	}
	HL2SelectionSound( "hl2_player_weaponselectionmoveslot" );
}

/*
===============
idPlayer::HL2CycleWeapon

CHudWeaponSelection::CycleToNextWeapon / CycleToPrevWeapon: only weapons that can be selected
===============
*/
void idPlayer::HL2CycleWeapon( int dir ) {
	if ( !HL2SelectionAllowed() ) {
		return;
	}
	hl2SelTime = gameLocal.time;

	int from = hl2SelOpen ? hl2SelWeapon : ( hud_fastswitch.GetBool() ? idealWeapon : currentWeapon );
	int fromPos = 0;
	int fromSlot = HL2WeaponBucket( from, &fromPos );
	int fromKey = fromSlot >= 0 ? fromSlot * 100 + fromPos : ( dir > 0 ? -1 : 100000 );

	int next = -1, nextKey = 0, wrap = -1, wrapKey = 0;
	for ( int w = 0; w < MAX_WEAPONS; w++ ) {
		int pos;
		if ( !HL2WeaponSelectable( w ) ) {
			continue;
		}
		int key = HL2WeaponBucket( w, &pos ) * 100 + pos;
		if ( ( dir > 0 && key > fromKey ) || ( dir < 0 && key < fromKey ) ) {
			if ( next < 0 || ( dir > 0 ? key < nextKey : key > nextKey ) ) {
				next = w;
				nextKey = key;
			}
		}
		if ( wrap < 0 || ( dir > 0 ? key < wrapKey : key > wrapKey ) ) {
			wrap = w;
			wrapKey = key;
		}
	}
	if ( next < 0 ) {
		next = wrap;
	}
	if ( next >= 0 ) {
		hl2SelOpen = true;
		hl2SelWeapon = next;
		if ( hud_fastswitch.GetBool() ) {
			HL2SelectionConfirm();
			return;
		}
		HL2SelectionSound( "hl2_player_weaponselectionmoveslot" );
	}
}

/*
===============
idPlayer::HL2SelectionConfirm

CBaseHudWeaponSelection::SelectWeapon
===============
*/
void idPlayer::HL2SelectionConfirm( void ) {
	if ( !HL2WeaponSelectable( hl2SelWeapon ) ) {
		HL2SelectionSound( "hl2_player_denyweaponselection" );
		return;
	}
	hl2SelOpen = false;
	if ( hl2SelWeapon != idealWeapon ) {
		idealWeapon = hl2SelWeapon;
		UpdateHudWeapon();
	}
	HL2SelectionSound( "hl2_player_weaponselected" );
}

/*
===============
idPlayer::HL2SelectionButtons

attack / attack2 while the menu is open select the weapon; the press is masked until released
===============
*/
void idPlayer::HL2SelectionButtons( void ) {
	if ( !hl2SelOpen ) {
		return;
	}
	if ( !HL2SelectionAllowed() ) {
		hl2SelOpen = false;
		return;
	}
	const int buttons = BUTTON_ATTACK | BUTTON_5;
	if ( usercmd.buttons & buttons ) {
		HL2SelectionConfirm();
		buttonMask |= usercmd.buttons & buttons;
		usercmd.buttons &= ~buttons;
	}
}

/*
===============
idPlayer::UpdateHL2WeaponSelection

timeout and the GUI states of CHudWeaponSelection::Paint (buckets): small boxes for the other slots,
large boxes down the selected slot, the selected one with its glow icon and name
===============
*/
void idPlayer::UpdateHL2WeaponSelection( idUserInterface *_hud ) {
	float fade = 1.0f;
	if ( hl2SelOpen ) {
		float t = MS2SEC( gameLocal.time - hl2SelTime );
		if ( t > HL2_SEL_TIMEOUT + HL2_SEL_FADEOUT || !HL2SelectionAllowed() ) {
			hl2SelOpen = false;		// HideSelection: no switch
		} else if ( t > HL2_SEL_TIMEOUT + 0.5f ) {
			// FadeOutWeaponSelectionMenu: Alpha / FgColor ... to 0, Linear, 0.5 s after it starts, over 1 s
			fade = 1.0f - ( t - HL2_SEL_TIMEOUT - 0.5f );
		}
	}
	_hud->SetStateBool( "hl2sel_open", hl2SelOpen );
	if ( !hl2SelOpen ) {
		return;
	}

	const float alpha = 128.0f / 255.0f * fade;		// m_flAlphaOverride (OpenWeaponSelectionMenu: 128)
	const float selAlpha = fade;						// m_flSelectionAlphaOverride (255)
	const float boxBg = 140.0f / 255.0f;				// SelectionBoxBg 0 0 0 80; darker: on Doom's fires and flashes the boxes were lost
	int selPos = 0;
	const int active = HL2WeaponBucket( hl2SelWeapon, &selPos );

	float x = ( 640.0f - ( ( HL2_SLOTS - 1 ) * ( HL2_SEL_SMALL + HL2_SEL_GAP ) + HL2_SEL_LARGE_WIDE ) ) * 0.5f;
	for ( int s = 0; s < HL2_SLOTS; s++ ) {
		if ( s == active ) {
			_hud->SetStateFloat( "hl2sel_lx", x );
			_hud->SetStateBool( va( "hl2sel_sv%d", s ), false );
			x += HL2_SEL_LARGE_WIDE;
		} else {
			bool has = HL2WeaponAt( s, 0 ) >= 0;
			_hud->SetStateFloat( va( "hl2sel_sx%d", s ), x );
			_hud->SetStateBool( va( "hl2sel_sv%d", s ), true );
			_hud->SetStateFloat( va( "hl2sel_sa%d", s ), boxBg * alpha );
			_hud->SetStateFloat( va( "hl2sel_sn%d", s ), has ? alpha : 0.0f );
			x += HL2_SEL_SMALL;
		}
		x += HL2_SEL_GAP;
	}

	int lastPos = -1;
	for ( int w = 0; w < MAX_WEAPONS; w++ ) {
		int pos;
		if ( HL2WeaponOwned( w ) && HL2WeaponBucket( w, &pos ) == active ) {
			lastPos = Max( lastPos, pos );
		}
	}
	for ( int j = 0; j < HL2_SEL_POSITIONS; j++ ) {
		int w = -1;
		for ( int k = 0; k < MAX_WEAPONS; k++ ) {
			int pos;
			if ( HL2WeaponOwned( k ) && HL2WeaponBucket( k, &pos ) == active && pos == j ) {
				w = k;
			}
		}
		const bool selected = ( w >= 0 && w == hl2SelWeapon );
		const float boxAlpha = selected ? selAlpha : selAlpha * alpha;		// GetWeaponBoxAlpha
		_hud->SetStateBool( va( "hl2sel_lv%d", j ), j <= lastPos );
		_hud->SetStateFloat( va( "hl2sel_la%d", j ), boxBg * ( w >= 0 ? boxAlpha : alpha ) );
		_hud->SetStateFloat( va( "hl2sel_ln%d", j ), j == 0 ? ( w >= 0 ? boxAlpha : alpha ) : 0.0f );
		for ( int k = 0; k < MAX_WEAPONS; k++ ) {
			_hud->SetStateBool( va( "hl2sel_l%d_%d", j, k ), k == w );
		}
		// FgColor 255 220 0 100 scaled by the box alpha; the selected one at full alpha over its glow;
		// weapons that can't be selected in red
		_hud->SetStateFloat( va( "hl2sel_li%d", j ), selected ? selAlpha : 100.0f / 255.0f * fade * boxAlpha );
		_hud->SetStateFloat( va( "hl2sel_lg%d", j ), selected ? selAlpha : 0.0f );
		_hud->SetStateBool( va( "hl2sel_lr%d", j ), w >= 0 && !HL2WeaponSelectable( w ) );
		const idDict *dict = w >= 0 ? gameLocal.FindEntityDefDict( spawnArgs.GetString( va( "def_weapon%d", w ) ), false ) : NULL;
		idStr name = ( selected && dict ) ? dict->GetString( "hl2_name" ) : "";
		name.Replace( "\\n", "\n" );
		_hud->SetStateString( va( "hl2sel_lt%d", j ), name );
		_hud->SetStateFloat( va( "hl2sel_lta%d", j ), fade );
	}
	_hud->SetStateString( "hl2sel_num", va( "%d", active + 1 ) );
}
