// D3HL2: Half-Life 2's intro (docs/INTRO.md)

#ifndef __GAME_D3HL2_INTRO_H__
#define __GAME_D3HL2_INTRO_H__

/*
===============================================================================

  idHL2Intro

  d1_trainstation_01's opening as its entities run it: G-Man (idHL2GMan) in a void of his own (a render world with
  nothing but him and his lights), cameras about 20 units before his face aiming at his eye, mouth or cheek with the
  point_viewcontrol's lag, the close-ups made by the field of view (env_zoom, HL2's 5 degrees at least), the
  starfield's streaks; a second view, Doom's own opening cinematic in mars_city1 (the shuttle over Mars City and its
  docking: the player's view while the cinematic runs), blended with his by script_intro's modes
  (IntroScreenSpaceEffect, materials hl2/intro_mode<n>), fades over it all, the title, the music and the white
  flash's sound. The timeline is HL2's, to the tenth of a second. At its end the rest of Doom's cinematic is skipped
  and the player stands where Doom puts him.

  Starts by itself on a new game in mars_city1 (g_hl2Intro); runs from idPlayer::Think;
  idPlayerView::RenderPlayerView hands it the screen while it runs. Not saved.

===============================================================================
*/

class idHL2GMan;


class idHL2Intro {
public:
							idHL2Intro();

	void					MapStart( const char *mapName );	// a new map (not a save): the intro wanted?
	void					Start( void );
	void					Shutdown( void );		// frees the world, removes G-Man (the music plays on)
	void					StopMusic( void );
	bool					Active( void ) const { return startTime != 0; }
	bool					OwnsView( void ) const;		// the intro draws the screen (else the player's view as usual)
	bool					LocksPlayer( void ) const;	// no moving, looking or shooting
	void					Think( void );
	void					Draw( const renderView_t *playerView );

private:
	enum { CAM_NONE, CAM_EYE, CAM_CHEEK, CAM_MOUTH, CAM_FINAL };
	enum { MAX_STREAKS = 64 };

	typedef struct {
		idVec3				origin;				// where it started, world (G-Man's world)
		idVec3				velocity;
		float				born;				// seconds
		float				width, length;		// units, seconds of travel the trail shows
	} streak_t;

	bool					pending;				// start on the player's first think
	int						startTime;				// game time, 0 when off
	int						skipped;				// ms the game ran without us (Doom's cinematic skipped)
	int						nextEvent;
	idRenderWorld *			world;
	idEntityPtr<idHL2GMan>	gman;
	qhandle_t				lightDefs[ 3 ];			// light_start, light_tracktrain, light_tracktrain2
	renderLight_t			lights[ 3 ];
	bool					lightOn[ 3 ];
	float					trainDist[ 2 ];			// the tracktrains' way along their loop, units
	float					trainSpeed;
	int						lastThink;

	int						camera;
	bool					camSnap;				// point_viewcontrol Enable: snap to the goal, then follow slowly
	idAngles				camAngles;
	float					fovFrom, fovTo, fovStart, fovRate;	// env_zoom: HL2's 4:3 horizontal fov, seconds
	float					dollyStart;				// viewcontrol_final on its tracktrain: seconds, 0 before

	bool					sceneView;				// the second view: Doom's cinematic camera
	float					sceneFov, sceneFovFrom, sceneFovTo, sceneFovStart, sceneFovEnd;	// script_intro SetFOV..., 0 = the camera's own

	bool					starsOn;
	streak_t				streaks[ MAX_STREAKS ];
	int						numStreaks;
	float					starAccum;

	int						mode, nextMode;			// script_intro's blend modes
	float					blendStart, blendEnd;	// seconds; nextMode takes over between them
	idVec3					fadeColor;
	float					fadeFrom, fadeTo, fadeStart, fadeLength;

	idSoundEmitter *		musicEmitter;			// the music on an emitter of its own (see EV_MUSIC), past the intro too
	int						musicEnd;
	bool					muted;					// Doom's sounds (class 0) faded out under ours (class 1)
	bool					ended;					// past HL2's 61.1 s: the player's own view, still blended

	float					Seconds( void ) const;
	float					Fov( float t ) const;
	float					SceneFov( float t ) const;
	float					Fade( float t ) const;
	void					Event( int i );
	void					DoomStep( int step );
	void					SetFade( float to, float length );
	void					SetZoom( float fov, float rate );
	void					SetLights( int on );
	void					UpdateLights( float dt );
	void					UpdateCamera( float dt );
	void					UpdateStars( float t, float dt );
	void					DrawStars( const renderView_t &view, float t );
	bool					SceneShot( renderView_t &view, float t, const renderView_t *playerView ) const;
	bool					CamGoal( idVec3 &origin, idAngles &goal, float t ) const;
	bool					GManView( renderView_t &view, float t );
	void					Mute( bool on );
	void					FullScreen( const idMaterial *material, float r, float g, float b, float a );
};

idHL2Intro &				HL2Intro( void );

#endif /* !__GAME_D3HL2_INTRO_H__ */
