// D3HL2: Discord's local IPC for Rich Presence (no idlib here: the platform headers stay out of the game's code)

#ifndef __GAME_D3HL2_DISCORDIPC_H__
#define __GAME_D3HL2_DISCORDIPC_H__

bool	HL2DiscordIPC_Open( void );					// connect to a running Discord client; false when there is none
bool	HL2DiscordIPC_IsOpen( void );
void	HL2DiscordIPC_Close( void );
bool	HL2DiscordIPC_Send( int op, const char *json );	// one frame; false (and closed) when Discord went away
void	HL2DiscordIPC_Drain( void );				// read and drop Discord's replies, so the pipe never fills
bool	HL2DiscordIPC_WaitReply( int ms );			// wait up to ms for a reply (the handshake's READY), drop it
int		HL2DiscordIPC_Pid( void );
int		HL2DiscordIPC_Milliseconds( void );			// wall-clock milliseconds, for the retry and rate timers

#endif /* !__GAME_D3HL2_DISCORDIPC_H__ */
