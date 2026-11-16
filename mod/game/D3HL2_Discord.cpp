/*
D3HL2: Discord Rich Presence (user 2026-10-31, 2026-11-16). The status shows the map's name (its mapDef's "name",
through the language dict, so it follows the game's language) and the map's picture (the application's art asset
"map_<map>", made from Doom's loading screens), the game's icon small ("icon"), the time since the game started (as
Discord shows for games: from launch to close) and a "Get the mod" button to the GitHub repository. In the menus:
"In the menus" with the icon. g_hl2DiscordRPC (Options > Game "Discord Rich Presence") turns it all off: the status
is cleared and the connection closed.

Discord takes commands only after its READY: the handshake waits for it (up to 1 s, once per connection). Its rate
limit: 5 updates in 20 s (the Game SDK's UpdateActivity), one in 15 s (the old discord-rpc library); the stricter one
here: an update goes only when the status changed, at most every 15 s, the latest status of a change in between going
when the 15 s are up. The ticks only look (nothing is sent without a change): game frames in a map, and in the menus
the engine's "hl2_discord_tick" about once a second (idSessionLocal::Frame). Without Discord running, a connection is
tried every 15 s.
*/

#include "sys/platform.h"
#include "idlib/LangDict.h"
#include "framework/DeclEntityDef.h"
#include "gamesys/SysCvar.h"
#include "Game_local.h"
#include "D3HL2_Discord.h"
#include "D3HL2_DiscordIPC.h"

#include <time.h>

static idCVar g_hl2DiscordRPC( "g_hl2DiscordRPC", "1", CVAR_GAME | CVAR_ARCHIVE | CVAR_BOOL,
	"D3HL2: Discord Rich Presence (the map you play in your Discord status)" );

static const char *HL2_DISCORD_APP_ID = "1566114672212451518";	// the "Half-Doom 3" application, its art assets
static const char *HL2_DISCORD_MOD_URL = "https://github.com/Foxie117/Half-Doom3";
static const char *HL2_DISCORD_NAME = "Half-Doom 3";
static const int HL2_DISCORD_SEND_MS = 15000;
static const int HL2_DISCORD_RETRY_MS = 15000;
static const int HL2_DISCORD_READY_MS = 1000;	// READY comes in milliseconds; a hung Discord costs one wait at most

static idHL2Discord hl2Discord;

idHL2Discord &HL2Discord( void ) {
	return hl2Discord;
}

// JSON string content: quotes, backslashes and control characters escaped
static idStr HL2JsonEscape( const char *s ) {
	idStr out;
	for ( ; *s; s++ ) {
		const unsigned char c = (unsigned char)*s;
		if ( c == '"' || c == '\\' ) {
			out += '\\';
			out += (char)c;
		} else if ( c < 0x20 ) {
			out += ' ';
		} else {
			out += (char)c;
		}
	}
	return out;
}

idHL2Discord::idHL2Discord( void ) {
	nextConnect = 0;
	nextSend = 0;
	nonce = 0;
	startTime = 0;
}

void idHL2Discord::Init( void ) {
	startTime = (long long)time( NULL );
	nextConnect = 0;
	Update( true );
}

void idHL2Discord::Shutdown( void ) {
	if ( HL2DiscordIPC_IsOpen() ) {
		Clear();
		HL2DiscordIPC_Close();		// Discord drops the status with the connection anyway
	}
	lastSent.Clear();
}

void idHL2Discord::MapShutdown( void ) {
	Update( true );
}

void idHL2Discord::Frame( void ) {
	Update( false );
}

void idHL2Discord::MenuTick( void ) {
	Update( true );
}

bool idHL2Discord::Connect( void ) {
	if ( HL2DiscordIPC_IsOpen() ) {
		return true;
	}
	const int now = HL2DiscordIPC_Milliseconds();
	if ( now - nextConnect < 0 ) {
		return false;
	}
	nextConnect = now + HL2_DISCORD_RETRY_MS;
	if ( !HL2DiscordIPC_Open() ) {
		return false;
	}
	if ( !HL2DiscordIPC_Send( 0, va( "{\"v\":1,\"client_id\":\"%s\"}", HL2_DISCORD_APP_ID ) ) ||
		!HL2DiscordIPC_WaitReply( HL2_DISCORD_READY_MS ) ) {
		HL2DiscordIPC_Close();
		return false;
	}
	lastSent.Clear();
	nextSend = 0;
	return true;
}

void idHL2Discord::Clear( void ) {
	HL2DiscordIPC_Send( 1, va( "{\"cmd\":\"SET_ACTIVITY\",\"args\":{\"pid\":%d,\"activity\":null},\"nonce\":\"%d\"}",
		HL2DiscordIPC_Pid(), ++nonce ) );
}

idStr idHL2Discord::Activity( void ) const {
	idStr details, state, image, imageText;
	image = "icon";
	imageText = HL2_DISCORD_NAME;
	if ( gameLocal.GameState() != GAMESTATE_ACTIVE ) {
		details = "In the menus";
	} else {
		idStr map = gameLocal.GetMapName();		// maps/game/alphalabs1.map
		map.StripFileExtension();
		idStr mapDefName = map;
		mapDefName.StripLeading( "maps/" );		// game/alphalabs1
		idStr shortName = map;
		shortName.StripPath();					// alphalabs1
		const idDeclEntityDef *mapDef = static_cast<const idDeclEntityDef *>( declManager->FindType( DECL_MAPDEF, mapDefName, false ) );
		idStr title = mapDef ? mapDef->dict.GetString( "name", shortName ) : shortName.c_str();
		if ( title.Icmpn( "#str_", 5 ) == 0 ) {
			title = common->GetLanguageDict()->GetString( title );
		}
		details = title;
		// the campaign's maps have pictures (the chapters, def/hl2_chapters.def)
		const idDeclEntityDef *chapters = static_cast<const idDeclEntityDef *>( declManager->FindType( DECL_ENTITYDEF, "hl2_chapters", false ) );
		if ( chapters ) {
			for ( const idKeyValue *kv = chapters->dict.MatchPrefix( "chapter" ); kv; kv = chapters->dict.MatchPrefix( "chapter", kv ) ) {
				if ( !kv->GetValue().Icmp( mapDefName ) ) {
					image = va( "map_%s", shortName.c_str() );
					imageText = title;
				}
			}
		}
		if ( cvarSystem->GetCVarBool( "g_hl2IntroRunning" ) ) {
			state = "Watching the intro";
		}
	}
	idStr json = va( "{\"details\":\"%s\"", HL2JsonEscape( details ).c_str() );
	if ( state.Length() ) {
		json += va( ",\"state\":\"%s\"", HL2JsonEscape( state ).c_str() );
	}
	json += va( ",\"timestamps\":{\"start\":%lld}", startTime );
	json += va( ",\"assets\":{\"large_image\":\"%s\",\"large_text\":\"%s\"", image.c_str(), HL2JsonEscape( imageText ).c_str() );
	if ( image.Icmp( "icon" ) ) {
		json += va( ",\"small_image\":\"icon\",\"small_text\":\"%s\"", HL2_DISCORD_NAME );
	}
	json += "}";
	json += va( ",\"buttons\":[{\"label\":\"Get the mod\",\"url\":\"%s\"}]", HL2_DISCORD_MOD_URL );
	json += "}";
	return json;
}

void idHL2Discord::Update( bool force ) {
	if ( gameLocal.isMultiplayer ) {
		return;
	}
	if ( !g_hl2DiscordRPC.GetBool() ) {
		if ( HL2DiscordIPC_IsOpen() ) {
			Clear();
			HL2DiscordIPC_Close();
		}
		lastSent.Clear();
		nextConnect = 0;		// turned on again: connect at once
		return;
	}
	if ( !Connect() ) {
		return;
	}
	HL2DiscordIPC_Drain();
	if ( !HL2DiscordIPC_IsOpen() ) {
		return;
	}
	const idStr activity = Activity();
	const int now = HL2DiscordIPC_Milliseconds();
	if ( activity == lastSent || now - nextSend < 0 ) {
		return;
	}
	if ( HL2DiscordIPC_Send( 1, va( "{\"cmd\":\"SET_ACTIVITY\",\"args\":{\"pid\":%d,\"activity\":%s},\"nonce\":\"%d\"}",
			HL2DiscordIPC_Pid(), activity.c_str(), ++nonce ) ) ) {
		lastSent = activity;
		nextSend = now + HL2_DISCORD_SEND_MS;
	}
}
