/*
D3HL2: Half-Life 2's pickup history (CHudHistoryResource, game/client/history_resource.cpp), instead of Doom's
pickup list. Rows fill from the bottom of the panel, each lives hud_drawhistory_time 5 s (denied ammo half of
that) and fades over its last 3.2 s. Ammo: the weapon's small icon, the ammo icon, the amount; weapon: its big
icon; battery and health kit: their icons; ammo at its maximum: the ammo icon and a red "FULL". Doom's keycards,
PDAs and the like have no HL2 icon: a line of text. The windows are in guis/hud.gui (tools/build_selector.py);
glyph names and widths in def/hl2_history.def.
*/

#include "sys/platform.h"

#include "idlib/LangDict.h"

#include "gamesys/SysCvar.h"
#include "Player.h"

#include "Game_local.h"

static const int HL2_HISTORY_TIME = 5000;		// hud_drawhistory_time
static const float HL2_HISTORY_ICON_RIGHT = 598.0f;	// 640 - 252 + 248 - icon_inset 38

// a glyph of the HalfLife2 font as an image of tools/build_selector.py: its name and width in 640x480 units
static void HL2HistoryGlyph( const idDict *def, const char *glyph, bool big, idStr &image, float &width ) {
	const int ch = (unsigned char)glyph[0];
	image = va( "guis/assets/hl2hud/hicon_%c_%02x", big ? 'b' : 's', ch );
	width = def->GetFloat( va( "w_%c_%02x", big ? 'b' : 's', ch ) );
}

/*
===============
idPlayer::HL2HistoryAdd

CHudHistoryResource::AddIconToHistory
===============
*/
void idPlayer::HL2HistoryAdd( int type, int id, int count, const char *text ) {
	if ( type == HL2HIST_DENIED ) {
		// a touch every frame: one row is enough, its time renewed as HL2 does (it stays lit while the player stands on
		// the ammo; left to run out it faded and came back over and over, user 2026-11-13)
		for ( int i = 0; i < HL2_HISTORY_SLOTS; i++ ) {
			if ( hl2History[ i ].type == HL2HIST_DENIED && hl2History[ i ].id == id ) {
				hl2History[ i ].until = gameLocal.time + HL2_HISTORY_TIME / 2;
				return;
			}
		}
	} else if ( type == HL2HIST_AMMO ) {
		// a pickup replaces the "full" row of the same ammo
		for ( int i = 0; i < HL2_HISTORY_SLOTS; i++ ) {
			if ( hl2History[ i ].type == HL2HIST_DENIED && hl2History[ i ].id == id ) {
				hl2History[ i ].type = HL2HIST_NONE;
				hl2HistorySlot = i;
				break;
			}
		}
	}
	if ( hl2HistorySlot >= HL2_HISTORY_SLOTS ) {
		hl2HistorySlot = 0;		// too high: start again from the bottom
	}
	hl2History_t &slot = hl2History[ hl2HistorySlot ];
	if ( type == HL2HIST_DENIED && slot.type != HL2HIST_NONE ) {
		return;					// a real pickup keeps its row
	}
	slot.type = type;
	slot.id = id;
	slot.count = count;
	slot.text = text ? text : "";
	slot.until = gameLocal.time + ( type == HL2HIST_DENIED ? HL2_HISTORY_TIME / 2 : HL2_HISTORY_TIME );
	hl2HistorySlot++;
}

/*
===============
idPlayer::HL2HistoryPickup

idPlayer::GiveItem: what the item really gave, from the inventory before it. Doom's pickup names of it are dropped.
===============
*/
void idPlayer::HL2HistoryPickup( idItem *item, const idDict &attr, bool gave, const int *ammoBefore, int weaponsBefore, int armorBefore, int healthBefore, int numPickup ) {
	if ( gameLocal.isMultiplayer ) {
		return;
	}
	inventory.pickupItemNames.SetNum( numPickup );

	bool shown = false;
	for ( int i = 0; i < MAX_WEAPONS; i++ ) {
		if ( ( inventory.weapons & ( 1 << i ) ) && !( weaponsBefore & ( 1 << i ) ) ) {
			shown = true;
			HL2HistoryAdd( HL2HIST_WEAPON, i, 0, NULL );
		}
	}
	for ( int i = 0; i < AMMO_NUMTYPES; i++ ) {
		if ( inventory.ammo[ i ] > ammoBefore[ i ] ) {
			shown = true;
			HL2HistoryAdd( HL2HIST_AMMO, i, inventory.ammo[ i ] - ammoBefore[ i ], NULL );
		}
	}
	if ( inventory.armor > armorBefore ) {
		shown = true;
		HL2HistoryAdd( HL2HIST_ITEM, 0, 0, "item_battery" );
	}
	if ( health > healthBefore ) {
		shown = true;
		HL2HistoryAdd( HL2HIST_ITEM, 0, 0, "item_healthkit" );
	}
	if ( gave && !shown ) {
		const char *name = item->spawnArgs.GetString( "inv_name" );
		if ( name[0] ) {
			idStr text = common->GetLanguageDict()->GetString( name );
			text.ToUpper();
			HL2HistoryAdd( HL2HIST_TEXT, 0, 0, text );
		}
	}
	if ( !gave ) {
		// HISTSLOT_AMMODENIED
		for ( int i = 0; i < attr.GetNumKeyVals(); i++ ) {
			const idKeyValue *kv = attr.GetKeyVal( i );
			if ( !idStr::Icmpn( kv->GetKey(), "ammo_", 5 ) ) {
				HL2HistoryAdd( HL2HIST_DENIED, inventory.AmmoIndexForAmmoClass( kv->GetKey() ), 0, NULL );
			}
		}
	}
}

/*
===============
idPlayer::UpdateHL2History

CHudHistoryResource::Paint, as gui states hl2hist_*N; names of items Doom gives without an idItem become text
===============
*/
void idPlayer::UpdateHL2History( idUserInterface *_hud ) {
	for ( int i = 0; i < inventory.pickupItemNames.Num(); i++ ) {
		idStr text = inventory.pickupItemNames[ i ].name;
		text.ToUpper();
		HL2HistoryAdd( HL2HIST_TEXT, 0, 0, text );
	}
	inventory.pickupItemNames.Clear();

	const idDict *def = gameLocal.FindEntityDefDict( "hl2_history", false );
	if ( !def ) {
		return;
	}

	bool any = false;
	for ( int i = 0; i < HL2_HISTORY_SLOTS; i++ ) {
		hl2History_t &slot = hl2History[ i ];
		if ( slot.type != HL2HIST_NONE && slot.until <= gameLocal.time ) {
			slot.type = HL2HIST_NONE;
		}
		float alpha = 0.0f;
		idStr image, image2, number, text;
		float width = 0.0f, width2 = 0.0f, height = 32.0f;
		bool red = false;

		if ( slot.type != HL2HIST_NONE ) {
			any = true;
			alpha = Min( MS2SEC( slot.until - gameLocal.time ) * 80.0f, 255.0f ) / 255.0f;
		}
		switch ( slot.type ) {
			case HL2HIST_AMMO:
			case HL2HIST_DENIED: {
				const idStr ammoName = idWeapon::GetAmmoNameForNum( slot.id );
				const char *ammoGlyph = def->GetString( ammoName + "_ammo" );
				const char *weaponGlyph = def->GetString( ammoName + "_weapon" );
				if ( slot.type == HL2HIST_DENIED || !weaponGlyph[0] ) {
					HL2HistoryGlyph( def, ammoGlyph, false, image, width );
				} else {
					HL2HistoryGlyph( def, weaponGlyph, false, image, width );
					HL2HistoryGlyph( def, ammoGlyph, false, image2, width2 );
				}
				if ( slot.type == HL2HIST_DENIED ) {
					red = true;
					text = "FULL";
				} else {
					number = va( "%d", slot.count );
				}
				break;
			}
			case HL2HIST_WEAPON: {
				const char *glyph = def->GetString( va( "weapon_%d", slot.id ) );
				if ( glyph[0] ) {
					HL2HistoryGlyph( def, glyph, true, image, width );
					height = 64.0f;
				}
				break;
			}
			case HL2HIST_ITEM:
				HL2HistoryGlyph( def, def->GetString( slot.text ), true, image, width );
				height = 64.0f;
				break;
			default:
				break;
		}

		const bool textOnly = slot.type == HL2HIST_TEXT;
		const float x = HL2_HISTORY_ICON_RIGHT - width;
		_hud->SetStateFloat( va( "hl2hist_a%d", i ), alpha );
		_hud->SetStateBool( va( "hl2hist_red%d", i ), red );
		_hud->SetStateString( va( "hl2hist_img%d", i ), image );
		_hud->SetStateFloat( va( "hl2hist_x%d", i ), x );
		_hud->SetStateFloat( va( "hl2hist_w%d", i ), width );
		_hud->SetStateFloat( va( "hl2hist_h%d", i ), height );
		_hud->SetStateFloat( va( "hl2hist_y%d", i ), height < 64.0f ? 16.0f : 0.0f );	// half-height icons
		_hud->SetStateBool( va( "hl2hist_icon%d", i ), !image.IsEmpty() );
		_hud->SetStateString( va( "hl2hist_img2%d", i ), image2 );
		_hud->SetStateFloat( va( "hl2hist_x2%d", i ), x - width2 * 1.25f );
		_hud->SetStateFloat( va( "hl2hist_w2%d", i ), width2 );
		_hud->SetStateBool( va( "hl2hist_icon2%d", i ), !image2.IsEmpty() );
		_hud->SetStateString( va( "hl2hist_n%d", i ), number );
		_hud->SetStateString( va( "hl2hist_t%d", i ), textOnly ? "" : text.c_str() );
		_hud->SetStateString( va( "hl2hist_line%d", i ), textOnly ? slot.text.c_str() : "" );
	}
	if ( !any ) {
		hl2HistorySlot = 0;		// CheckClearHistory
	}
}
