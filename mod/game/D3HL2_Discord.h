// D3HL2: Discord Rich Presence (user 2026-10-31, 2026-11-16): the map you play, its picture, a Get the mod button

#ifndef __GAME_D3HL2_DISCORD_H__
#define __GAME_D3HL2_DISCORD_H__

class idHL2Discord {
public:
							idHL2Discord( void );
	void					Init( void );			// the game DLL loaded: the menus
	void					Shutdown( void );
	void					Frame( void );			// each game frame: connects, sends what changed
	void					MenuTick( void );		// about once a second while no game frame runs (the engine's menus)
	void					MapShutdown( void );	// back to the menus

private:
	idStr					lastSent;
	int						nextConnect;
	int						nextSend;
	int						nonce;
	long long				startTime;				// the status' elapsed time: since the game started

	void					Update( bool force );
	bool					Connect( void );
	void					Clear( void );
	idStr					Activity( void ) const;
};

idHL2Discord &				HL2Discord( void );

#endif /* !__GAME_D3HL2_DISCORD_H__ */
