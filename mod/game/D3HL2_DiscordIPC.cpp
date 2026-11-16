/*
D3HL2: Discord's local IPC, the Rich Presence protocol: frames of a little-endian op code and length followed by
JSON, over the named pipe \\.\pipe\discord-ipc-N on Windows or the socket $XDG_RUNTIME_DIR/discord-ipc-N elsewhere
(N 0..9: the first one that answers). Op 0 is the handshake, op 1 a command; Discord replies to each, the replies are
read and dropped. Kept free of idlib so that the platform headers stay here.
*/

#include "D3HL2_DiscordIPC.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

static HANDLE hl2Pipe = INVALID_HANDLE_VALUE;

bool HL2DiscordIPC_Open( void ) {
	if ( hl2Pipe != INVALID_HANDLE_VALUE ) {
		return true;
	}
	for ( int i = 0; i < 10; i++ ) {
		char name[ 64 ];
		sprintf( name, "\\\\.\\pipe\\discord-ipc-%d", i );
		HANDLE h = CreateFileA( name, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL );
		if ( h != INVALID_HANDLE_VALUE ) {
			hl2Pipe = h;
			return true;
		}
	}
	return false;
}

bool HL2DiscordIPC_IsOpen( void ) {
	return hl2Pipe != INVALID_HANDLE_VALUE;
}

void HL2DiscordIPC_Close( void ) {
	if ( hl2Pipe != INVALID_HANDLE_VALUE ) {
		CloseHandle( hl2Pipe );
		hl2Pipe = INVALID_HANDLE_VALUE;
	}
}

static bool HL2DiscordIPC_Write( const void *data, int len ) {
	const char *p = (const char *)data;
	while ( len > 0 ) {
		DWORD written = 0;
		if ( !WriteFile( hl2Pipe, p, (DWORD)len, &written, NULL ) || written == 0 ) {
			return false;
		}
		p += written;
		len -= (int)written;
	}
	return true;
}

void HL2DiscordIPC_Drain( void ) {
	if ( hl2Pipe == INVALID_HANDLE_VALUE ) {
		return;
	}
	for ( ;; ) {
		DWORD avail = 0;
		if ( !PeekNamedPipe( hl2Pipe, NULL, 0, NULL, &avail, NULL ) ) {
			HL2DiscordIPC_Close();		// Discord quit
			return;
		}
		if ( !avail ) {
			return;
		}
		char buf[ 1024 ];
		DWORD got = 0;
		if ( !ReadFile( hl2Pipe, buf, avail < sizeof( buf ) ? avail : sizeof( buf ), &got, NULL ) || !got ) {
			HL2DiscordIPC_Close();
			return;
		}
	}
}

int HL2DiscordIPC_Pid( void ) {
	return (int)GetCurrentProcessId();
}

bool HL2DiscordIPC_WaitReply( int ms ) {
	const DWORD end = GetTickCount() + (DWORD)ms;
	while ( hl2Pipe != INVALID_HANDLE_VALUE ) {
		DWORD avail = 0;
		if ( !PeekNamedPipe( hl2Pipe, NULL, 0, NULL, &avail, NULL ) ) {
			HL2DiscordIPC_Close();
			return false;
		}
		if ( avail ) {
			Sleep( 20 );					// the rest of the frame
			HL2DiscordIPC_Drain();
			return HL2DiscordIPC_IsOpen();
		}
		if ( (int)( GetTickCount() - end ) >= 0 ) {
			return false;
		}
		Sleep( 10 );
	}
	return false;
}

int HL2DiscordIPC_Milliseconds( void ) {
	return (int)GetTickCount();
}

#else

#include <errno.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <time.h>
#include <poll.h>

static int hl2Socket = -1;

bool HL2DiscordIPC_Open( void ) {
	if ( hl2Socket >= 0 ) {
		return true;
	}
	const char *dir = getenv( "XDG_RUNTIME_DIR" );
	if ( !dir ) dir = getenv( "TMPDIR" );
	if ( !dir ) dir = getenv( "TMP" );
	if ( !dir ) dir = getenv( "TEMP" );
	if ( !dir ) dir = "/tmp";
	for ( int i = 0; i < 10; i++ ) {
		struct sockaddr_un addr;
		memset( &addr, 0, sizeof( addr ) );
		addr.sun_family = AF_UNIX;
		snprintf( addr.sun_path, sizeof( addr.sun_path ), "%s/discord-ipc-%d", dir, i );
		int s = socket( AF_UNIX, SOCK_STREAM, 0 );
		if ( s < 0 ) {
			return false;
		}
#ifdef SO_NOSIGPIPE
		int one = 1;
		setsockopt( s, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof( one ) );
#endif
		if ( connect( s, (struct sockaddr *)&addr, sizeof( addr ) ) == 0 ) {
			hl2Socket = s;
			return true;
		}
		close( s );
	}
	return false;
}

bool HL2DiscordIPC_IsOpen( void ) {
	return hl2Socket >= 0;
}

void HL2DiscordIPC_Close( void ) {
	if ( hl2Socket >= 0 ) {
		close( hl2Socket );
		hl2Socket = -1;
	}
}

static bool HL2DiscordIPC_Write( const void *data, int len ) {
	const char *p = (const char *)data;
	while ( len > 0 ) {
#ifdef MSG_NOSIGNAL
		ssize_t n = send( hl2Socket, p, len, MSG_NOSIGNAL );
#else
		ssize_t n = send( hl2Socket, p, len, 0 );
#endif
		if ( n <= 0 ) {
			return false;
		}
		p += n;
		len -= (int)n;
	}
	return true;
}

void HL2DiscordIPC_Drain( void ) {
	if ( hl2Socket < 0 ) {
		return;
	}
	for ( ;; ) {
		char buf[ 1024 ];
		ssize_t n = recv( hl2Socket, buf, sizeof( buf ), MSG_DONTWAIT );
		if ( n > 0 ) {
			continue;
		}
		if ( n < 0 && ( errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR ) ) {
			return;
		}
		HL2DiscordIPC_Close();		// 0: Discord closed the socket
		return;
	}
}

int HL2DiscordIPC_Pid( void ) {
	return (int)getpid();
}

bool HL2DiscordIPC_WaitReply( int ms ) {
	if ( hl2Socket < 0 ) {
		return false;
	}
	struct pollfd p;
	p.fd = hl2Socket;
	p.events = POLLIN;
	p.revents = 0;
	if ( poll( &p, 1, ms ) <= 0 ) {
		return false;
	}
	usleep( 20000 );
	HL2DiscordIPC_Drain();
	return HL2DiscordIPC_IsOpen();
}

int HL2DiscordIPC_Milliseconds( void ) {
	struct timespec ts;
	clock_gettime( CLOCK_MONOTONIC, &ts );
	return (int)( ts.tv_sec * 1000 + ts.tv_nsec / 1000000 );
}

#endif

bool HL2DiscordIPC_Send( int op, const char *json ) {
	if ( !HL2DiscordIPC_IsOpen() ) {
		return false;
	}
	const unsigned int len = (unsigned int)strlen( json );
	unsigned char header[ 8 ];
	for ( int i = 0; i < 4; i++ ) {
		header[ i ] = (unsigned char)( ( (unsigned int)op >> ( 8 * i ) ) & 0xff );
		header[ 4 + i ] = (unsigned char)( ( len >> ( 8 * i ) ) & 0xff );
	}
	if ( !HL2DiscordIPC_Write( header, 8 ) || !HL2DiscordIPC_Write( json, (int)len ) ) {
		HL2DiscordIPC_Close();
		return false;
	}
	return true;
}
