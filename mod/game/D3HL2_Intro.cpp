// D3HL2: Half-Life 2's intro (docs/INTRO.md)

#include "sys/platform.h"
#include "idlib/LangDict.h"
#include "gamesys/SysCvar.h"
#include "renderer/RenderSystem.h"
#include "sound/sound.h"
#include "framework/FileSystem.h"
#include "framework/File.h"
#include "Game_local.h"
#include "Player.h"
#include "D3HL2_GMan.h"
#include "D3HL2_Intro.h"

static idCVar g_hl2IntroRunning( "g_hl2IntroRunning", "0", CVAR_GAME | CVAR_BOOL | CVAR_ROM, "D3HL2: the intro is running: no saving (idSessionLocal::SaveGame reads it)" );
static idCVar g_hl2Intro( "g_hl2Intro", "1", CVAR_GAME | CVAR_BOOL | CVAR_ARCHIVE, "D3HL2: HL2's intro (G-Man) over Doom's opening on a new game in mars_city1" );

/*
===============================================================================

  The timeline: d1_trainstation_01's outputs from logic_auto through its relays, seconds from the start

===============================================================================
*/

enum {
	HL2IE_FADE,		// a = alpha, b = seconds (script_intro FadeTo)
	HL2IE_WHITE,		// fade colour white (SetFadeColor 255 255 255)
	HL2IE_MUSIC,		// Trainride.intro
	HL2IE_FLASH,		// Intro.fadebuzz
	HL2IE_SCENE,		// G-Man's VCD
	HL2IE_CAMERA,		// a = camera (point_viewcontrol Enable)
	HL2IE_ZOOM,		// a = fov, b = seconds (env_zoom)
	HL2IE_MODE,		// a = blend mode (SetBlendMode)
	HL2IE_NEXTMODE,	// a = mode, b = seconds (SetNextBlendMode, SetNextBlendTime)
	HL2IE_LIGHTS,		// light_start off, light_tracktrain on (light_tracktrain2 is on from the start)
	HL2IE_TRAINS,		// a = speed: the lights' tracktrains move (SetSpeed 0.2 of 100)
	HL2IE_STARS,		// a = on (env_starfield)
	HL2IE_SECOND,		// a = the second view on (SetCameraViewEntity): Doom's cinematic camera
	HL2IE_SCENEFOV,	// a = the second view's fov (SetFOV)
	HL2IE_SCENEBLEND,	// a = fov, b = seconds (SetNextFOV, SetFOVBlendTime): linear
	HL2IE_DOLLY,		// viewcontrol_final parented to its moving tracktrain
	HL2IE_DOOM,		// a = a step of Doom's opening as its cameras would trigger it (hl2DoomSteps); none is skipped
	HL2IE_END,			// the intro's view ends: the player's own, still blended; Doom's cinematic skipped
	HL2IE_OFF			// script_intro off
};

typedef struct {
	float		time;
	int			type;
	float		a, b;
} hl2IntroEvent_t;

static const int CAM_EYE_ = 1, CAM_CHEEK_ = 2, CAM_MOUTH_ = 3, CAM_FINAL_ = 4;

static const hl2IntroEvent_t hl2IntroEvents[] = {
	{ 0.0f,		HL2IE_FADE,		1.0f,	0.01f },
	{ 6.0f,		HL2IE_MUSIC,		0,		0 },
	{ 6.0f,		HL2IE_STARS,		1,		0 },
	{ 6.0f,		HL2IE_ZOOM,		1.0f,	0.1f },
	{ 6.1f,		HL2IE_CAMERA,		CAM_EYE_,	0 },
	{ 9.0f,		HL2IE_SCENE,		0,		0 },
	{ 10.0f,	HL2IE_FADE,		0.0f,	3.0f },
	{ 11.0f,	HL2IE_ZOOM,		40.0f,	12.0f },
	{ 14.0f,	HL2IE_FADE,		1.0f,	0.3f },
	{ 14.0f,	HL2IE_DOOM,		0,		0 },
	{ 14.4f,	HL2IE_FLASH,		0,		0 },
	{ 14.4f,	HL2IE_MODE,		1,		0 },
	{ 14.4f,	HL2IE_LIGHTS,		1,		0 },
	{ 14.5f,	HL2IE_FADE,		0.0f,	0.3f },
	{ 16.2f,	HL2IE_FADE,		1.0f,	0.3f },
	{ 16.6f,	HL2IE_MODE,		0,		0 },
	{ 16.6f,	HL2IE_CAMERA,		CAM_CHEEK_,	0 },
	{ 16.7f,	HL2IE_FADE,		0.0f,	0.3f },
	{ 22.0f,	HL2IE_FADE,		1.0f,	0.3f },
	{ 22.4f,	HL2IE_MODE,		6,		0 },
	{ 22.4f,	HL2IE_SECOND,		1,		0 },
	{ 22.4f,	HL2IE_SCENEFOV,	75.0f,	0 },
	{ 22.4f,	HL2IE_CAMERA,		CAM_MOUTH_,	0 },
	{ 22.4f,	HL2IE_ZOOM,		10.0f,	0.1f },
	{ 22.4f,	HL2IE_TRAINS,		20.0f,	0 },
	{ 22.7f,	HL2IE_ZOOM,		45.0f,	15.0f },
	{ 23.0f,	HL2IE_FADE,		0.0f,	4.0f },
	{ 29.1f,	HL2IE_NEXTMODE,	3,		4.0f },
	{ 35.5f,	HL2IE_FADE,		1.0f,	1.0f },
	{ 36.0f,	HL2IE_DOOM,		1,		0 },
	{ 36.6f,	HL2IE_MODE,		3,		0 },
	{ 36.6f,	HL2IE_CAMERA,		CAM_CHEEK_,	0 },
	{ 36.6f,	HL2IE_ZOOM,		30.0f,	10.0f },
	{ 36.8f,	HL2IE_FADE,		0.0f,	1.0f },
	{ 38.96f,	HL2IE_DOOM,		2,		0 },
	{ 41.9f,	HL2IE_NEXTMODE,	6,		4.0f },
	{ 43.13f,	HL2IE_DOOM,		3,		0 },
	{ 45.92f,	HL2IE_DOOM,		4,		0 },
	{ 48.5f,	HL2IE_FADE,		1.0f,	2.0f },
	{ 50.4f,	HL2IE_DOOM,		6,		0 },
	{ 50.5f,	HL2IE_MODE,		3,		0 },
	{ 50.5f,	HL2IE_SCENEFOV,	110.0f,	0 },	// HL2's 170 is a wild zoom on the player's view
	{ 50.5f,	HL2IE_CAMERA,		CAM_FINAL_,	0 },
	{ 50.5f,	HL2IE_ZOOM,		42.0f,	0.0f },
	{ 51.0f,	HL2IE_DOOM,		5,		0 },
	{ 51.11f,	HL2IE_SCENEBLEND,	75.0f,	8.2f },
	{ 51.5f,	HL2IE_FADE,		0.0f,	4.0f },
	{ 52.5f,	HL2IE_ZOOM,		75.0f,	14.0f },
	{ 53.01f,	HL2IE_NEXTMODE,	6,		4.0f },
	{ 55.5f,	HL2IE_DOLLY,		0,		0 },
	{ 59.11f,	HL2IE_NEXTMODE,	5,		1.8f },
	{ 60.5f,	HL2IE_STARS,		0,		0 },
	{ 60.9f,	HL2IE_WHITE,		0,		0 },
	{ 60.91f,	HL2IE_FADE,		1.0f,	0.2f },
	{ 61.1f,	HL2IE_END,			0,		0 },
	{ 61.1f,	HL2IE_DOOM,		7,		0 },
	{ 61.1f,	HL2IE_SECOND,		0,		0 },	// the player's view at once (HL2's mode 1 here turned the dark hangar into a grey negative)
	{ 61.13f,	HL2IE_MODE,		6,		0 },
	{ 61.52f,	HL2IE_FADE,		0.0f,	0.3f },
	{ 66.12f,	HL2IE_OFF,			0,		0 }
};
static const int NUM_HL2_INTRO_EVENTS = sizeof( hl2IntroEvents ) / sizeof( hl2IntroEvents[0] );

/*
  Places, in G-Man's own frame (forward, left, up from his origin): HL2's map has him at -14576 -13860 -1277 facing
  272 degrees; these are its entities' offsets from him turned into that frame.
*/
static const idVec3 HL2_CAM_EYE( 19.99f, -0.70f, 65.0f );		// viewcontrol_left_eye, aims at cameraeye
static const idVec3 HL2_CAM_MOUTH( 19.95f, -1.70f, 65.0f );		// viewcontrol_mouth, at mouth_left
static const idVec3 HL2_CAM_CHEEK( 20.02f, 0.30f, 66.0f );		// viewcontrol_left_cheek, at cheekbone_left
static const idVec3 HL2_CAM_FINAL( 21.99f, -0.77f, 67.0f );		// viewcontrol_final, angles 0 90 0, no target ...
static const idVec3 HL2_CAM_FINAL_END( 109.93f, -3.84f, 67.0f );	// ... its tracktrain's track ends here (6 units a second)
static const idVec3 HL2_CAM_FINAL_DIR( -0.999f, 0.035f, 0.0f );
static const float HL2_FINAL_TRAIN_START = 52.5f;					// tracktrain_finalview_move StartForward
static const idVec3 HL2_HEAD( 0.0f, 0.0f, 65.0f );				// gman_head: the lights aim here
static const idVec3 HL2_PLAYER_EYE( 347.79f, -12.15f, 41.0f );	// the player's eye at info_player_start: "look at !player"
// light_start; light_end is never lit (the VCD has no trigger 3 for scene4_end)
static const idVec3 HL2_LIGHT_START( 28.07f, -53.01f, 61.0f );
// dynamic_light_path .. path6, the loop both light trains run (orientation fixed), and the lights on them
static const idVec3 HL2_LIGHT_PATH[ 8 ] = {
	idVec3( 37.98f, -1.33f, 93.0f ), idVec3( 27.08f, -26.96f, 93.0f ), idVec3( -1.33f, -37.98f, 93.0f ),
	idVec3( -28.89f, -25.01f, 93.0f ), idVec3( -38.40f, -10.67f, 93.0f ), idVec3( -27.08f, 26.96f, 93.0f ),
	idVec3( 21.31f, 37.28f, 77.0f ), idVec3( 28.89f, 25.01f, 93.0f )
};
static const int HL2_TRAIN_START[ 2 ] = { 6, 4 };					// dynamic_light_tracktrain at path5, ...2 at path3
static const idVec3 HL2_TRAIN_LIGHT[ 2 ] = { idVec3( 15.89f, -0.55f, -14.0f ), idVec3( 5.44f, -16.2f, -14.0f ) };
// light_dynamic: distance 120, _cone 45 (the outer half angle), brightness 0 / 1 (times 2)
static const float HL2_LIGHT_DISTANCE = 120.0f;
static const float HL2_LIGHT_RADIUS = 220.0f;			// our point lights: his head (40-60 units off) near their bright middle
static const float HL2_LIGHT_SCALE = 0.5f;						// Doom's light to Source's, by eye against HL2's frames

/*
===============================================================================

  The second views, the intro's own cameras in mars_city1 over Doom's opening as its entities play it: the shuttle
  past the reception's window (marscity_ship_1, triggered as startcamera1 would), then its docking in the hangar (the
  hangar's chain started as marscity_cinematic_cam_2 would at its end: its cameras run but aren't shown), the rest of
  that opening skipped at 50.4 s; then the player's own view where Doom leaves him, as HL2's camera_train is the seat
  he wakes on. Each shot from its second until the next: a camera from one place to another, looking from one point
  to another, eased; script_intro's SetFOV over it as HL2's.

===============================================================================
*/

typedef struct {
	float		time;
	const char *path;			// hl2intro/<path>.campath, a flight through points placed in noclip (hl2_intro point)
	bool		player;			// the player's view
	idVec3		from, to;		// the camera's way
	idVec3		lookFrom, lookTo;	// the point it looks at
} hl2IntroShot_t;

static const hl2IntroShot_t hl2IntroShots[] = {
	// for HL2's hl1room: the reception's window on Mars City, the shuttle going by (window_camera's place)
	{ 22.4f,	"window",	false,	idVec3( -3597, -3626, 247 ),	idVec3( -3590, -3618, 249 ),
						idVec3( -2817, -3136, 637 ),	idVec3( -2717, -3436, 597 ) },
	// for the ride to the Citadel: the hangar's floor, looking up the shaft at the shuttle coming down
	{ 36.6f,	"hangar",	false,	idVec3( 1250, -1404, 42 ),		idVec3( 1240, -1380, 60 ),
						idVec3( 890, -444, 1437 ),		idVec3( 930, -600, 800 ) },	// hangar_cam_b's way up the shaft
	// camera_train: where the player stands
	{ 50.5f,	NULL,		true,	vec3_origin, vec3_origin, vec3_origin, vec3_origin }
};
static const int NUM_HL2_INTRO_SHOTS = sizeof( hl2IntroShots ) / sizeof( hl2IntroShots[0] );
static const float HL2_SHOT_FOV = 75.0f;	// HL2's SetFOV 75 for hl1room and the train ride


/*
  Flights from points: in noclip "hl2_intro point <name>" adds where the view is and where it looks (the shot's
  hl2intro/<name>.campath under the save path: "D3HL2CamPath 2", the count, "x y z pitch yaw roll fov" a point);
  "hl2_intro point <name> undo" takes the last back, "... clear" starts again, "... check" prints the flight again.
  The intro flies through them on its own:
  - the way: a centripetal Catmull-Rom spline through the points (no loops or overshoot between close ones), the
    ends extended straight on; the look: the points' pitch and yaw splined the same way (no jolt at a point)
  - the speed: even along the way's length, fitted to the shot, with a constant acceleration over its first and last
    quarter (from and to a stop at the first and last points: no flying into a wall at either end)
  - checked: a 32 unit box swept along the way against the map; where it touches, the console says between which
    points, so they can be moved off the wall.
  The mod's own copies ship in d3hl2/hl2intro.
*/
typedef struct {
	float		t;					// units along the way
	idVec3		origin;
	idAngles	angles;
	float		fov;
} hl2CamSample_t;

typedef struct {
	idStr					name;
	idList<hl2CamSample_t>	points;		// as placed
	idList<hl2CamSample_t>	samples;	// the way, densely
} hl2CamPath_t;

static idList<hl2CamPath_t *> hl2CamPaths;
static const float HL2_PATH_CLEARANCE = 16.0f;		// half the swept box
static const float HL2_PATH_ACCEL = 0.25f;			// the share of the shot spent speeding up, as much slowing down
static const float HL2_PATH_TURN = 2.0f;			// a degree of turn counts as this many units of way

// Barry and Goldman's pyramid, centripetal (alpha 0.5): the point between p1 and p2 at u in 0..1
static idVec3 HL2Centripetal( const idVec3 &p0, const idVec3 &p1, const idVec3 &p2, const idVec3 &p3, float u ) {
	const float t0 = 0.0f;
	const float t1 = t0 + Max( idMath::Sqrt( ( p1 - p0 ).Length() ), 0.01f );
	const float t2 = t1 + Max( idMath::Sqrt( ( p2 - p1 ).Length() ), 0.01f );
	const float t3 = t2 + Max( idMath::Sqrt( ( p3 - p2 ).Length() ), 0.01f );
	const float t = t1 + ( t2 - t1 ) * u;
	const idVec3 a1 = p0 * ( ( t1 - t ) / ( t1 - t0 ) ) + p1 * ( ( t - t0 ) / ( t1 - t0 ) );
	const idVec3 a2 = p1 * ( ( t2 - t ) / ( t2 - t1 ) ) + p2 * ( ( t - t1 ) / ( t2 - t1 ) );
	const idVec3 a3 = p2 * ( ( t3 - t ) / ( t3 - t2 ) ) + p3 * ( ( t - t2 ) / ( t3 - t2 ) );
	const idVec3 b1 = a1 * ( ( t2 - t ) / ( t2 - t0 ) ) + a2 * ( ( t - t0 ) / ( t2 - t0 ) );
	const idVec3 b2 = a2 * ( ( t3 - t ) / ( t3 - t1 ) ) + a3 * ( ( t - t1 ) / ( t3 - t1 ) );
	return b1 * ( ( t2 - t ) / ( t2 - t1 ) ) + b2 * ( ( t - t1 ) / ( t2 - t1 ) );
}

static float HL2CatmullRom( float p0, float p1, float p2, float p3, float u ) {
	const float u2 = u * u, u3 = u2 * u;
	return 0.5f * ( 2.0f * p1 + ( p2 - p0 ) * u + ( 2.0f * p0 - 5.0f * p1 + 4.0f * p2 - p3 ) * u2 + ( 3.0f * p1 - p0 - 3.0f * p2 + p3 ) * u3 );
}

// the points to the dense way: positions, looks (yaw unwrapped from point to point), units along it
static void HL2CamPathBuild( hl2CamPath_t *path ) {
	path->samples.Clear();
	const idList<hl2CamSample_t> &pt = path->points;
	const int n = pt.Num();
	if ( n == 1 ) {
		path->samples.Append( pt[ 0 ] );
		path->samples[ 0 ].t = 0.0f;
	}
	if ( n < 2 ) {
		return;
	}
	idList<idVec3> pos;
	idList<idVec2> look;		// pitch, yaw
	pos.Append( pt[ 0 ].origin * 2.0f - pt[ 1 ].origin );
	for ( int i = 0; i < n; i++ ) {
		pos.Append( pt[ i ].origin );
	}
	pos.Append( pt[ n - 1 ].origin * 2.0f - pt[ n - 2 ].origin );
	float yaw = pt[ 0 ].angles.yaw;
	for ( int i = 0; i < n; i++ ) {
		if ( i > 0 ) {
			yaw += idMath::AngleNormalize180( pt[ i ].angles.yaw - pt[ i - 1 ].angles.yaw );
		}
		look.Append( idVec2( pt[ i ].angles.pitch, yaw ) );
	}
	look.Insert( look[ 0 ] * 2.0f - look[ 1 ], 0 );
	look.Append( look[ n ] * 2.0f - look[ n - 1 ] );
	const int steps = 32;
	float along = 0.0f;
	for ( int i = 0; i < n - 1; i++ ) {
		for ( int k = ( i == 0 ? 0 : 1 ); k <= steps; k++ ) {
			const float u = (float)k / steps;
			hl2CamSample_t c;
			c.origin = HL2Centripetal( pos[ i ], pos[ i + 1 ], pos[ i + 2 ], pos[ i + 3 ], u );
			c.angles.pitch = HL2CatmullRom( look[ i ].x, look[ i + 1 ].x, look[ i + 2 ].x, look[ i + 3 ].x, u );
			c.angles.yaw = HL2CatmullRom( look[ i ].y, look[ i + 1 ].y, look[ i + 2 ].y, look[ i + 3 ].y, u );
			c.angles.roll = 0.0f;
			c.fov = pt[ i ].fov + ( pt[ i + 1 ].fov - pt[ i ].fov ) * u;
			if ( path->samples.Num() ) {
				// the pace is the way and the turn together (2 units a degree): points in one place turning the
				// view (a pan) are a flight too, turned evenly
				const hl2CamSample_t &prev = path->samples[ path->samples.Num() - 1 ];
				along += ( c.origin - prev.origin ).Length() + HL2_PATH_TURN * ( idMath::Fabs( c.angles.pitch - prev.angles.pitch ) + idMath::Fabs( c.angles.yaw - prev.angles.yaw ) );
			}
			c.t = along;
			path->samples.Append( c );
		}
	}
}


static bool HL2CamPathRead( hl2CamPath_t *path ) {
	idLexer src( LEXFL_NOSTRINGCONCAT | LEXFL_NOERRORS );
	if ( !src.LoadFile( va( "hl2intro/%s.campath", path->name.c_str() ) ) || !src.ExpectTokenString( "D3HL2CamPath" ) ) {
		return false;
	}
	if ( src.ParseInt() != 2 ) {
		return false;
	}
	const int n = src.ParseInt();
	for ( int i = 0; i < n && !src.HadError(); i++ ) {
		hl2CamSample_t c;
		c.t = 0.0f;
		c.origin.x = src.ParseFloat();
		c.origin.y = src.ParseFloat();
		c.origin.z = src.ParseFloat();
		c.angles.pitch = src.ParseFloat();
		c.angles.yaw = src.ParseFloat();
		c.angles.roll = src.ParseFloat();
		c.fov = src.ParseFloat();
		path->points.Append( c );
	}
	return !src.HadError();
}

static hl2CamPath_t *HL2CamPathFind( const char *name ) {
	for ( int i = 0; i < hl2CamPaths.Num(); i++ ) {
		if ( !hl2CamPaths[ i ]->name.Icmp( name ) ) {
			return hl2CamPaths[ i ];
		}
	}
	hl2CamPath_t *path = new hl2CamPath_t;
	path->name = name;
	hl2CamPaths.Append( path );
	if ( HL2CamPathRead( path ) ) {
		HL2CamPathBuild( path );
	} else {
		path->points.Clear();
	}
	return path;
}

// a shot's flight (two points at least), or a place (one), or NULL
static const hl2CamPath_t *HL2CamPath( const char *name ) {
	const hl2CamPath_t *path = HL2CamPathFind( name );
	return path->samples.Num() ? path : NULL;
}

// the flight at a share f of its shot: the distance along by the speed's profile, the view there
static void HL2CamPathView( const hl2CamPath_t *path, float f, renderView_t &view ) {
	const idList<hl2CamSample_t> &c = path->samples;
	f = idMath::ClampFloat( 0.0f, 1.0f, f );
	const float a = HL2_PATH_ACCEL, vmax = 1.0f / ( 1.0f - a );
	float s;
	if ( f < a ) {
		s = vmax * f * f / ( 2.0f * a );
	} else if ( f > 1.0f - a ) {
		s = 1.0f - vmax * ( 1.0f - f ) * ( 1.0f - f ) / ( 2.0f * a );
	} else {
		s = vmax * ( f - a * 0.5f );
	}
	const float t = s * c[ c.Num() - 1 ].t;
	int lo = 0, hi = c.Num() - 1;
	while ( hi - lo > 1 ) {
		const int mid = ( lo + hi ) / 2;
		if ( c[ mid ].t <= t ) {
			lo = mid;
		} else {
			hi = mid;
		}
	}
	const float u = idMath::ClampFloat( 0.0f, 1.0f, ( t - c[ lo ].t ) / Max( c[ hi ].t - c[ lo ].t, 0.001f ) );
	view.vieworg = c[ lo ].origin + ( c[ hi ].origin - c[ lo ].origin ) * u;
	idAngles ang;
	ang.pitch = c[ lo ].angles.pitch + ( c[ hi ].angles.pitch - c[ lo ].angles.pitch ) * u;
	ang.yaw = c[ lo ].angles.yaw + ( c[ hi ].angles.yaw - c[ lo ].angles.yaw ) * u;
	ang.roll = 0.0f;
	view.viewaxis = ang.ToMat3();
	gameLocal.CalcFov( c[ lo ].fov + ( c[ hi ].fov - c[ lo ].fov ) * u, view.fov_x, view.fov_y );
}


static idHL2Intro hl2Intro;

idHL2Intro &HL2Intro( void ) {
	return hl2Intro;
}

idHL2Intro::idHL2Intro() {
	pending = false;
	startTime = 0;
	skipped = 0;
	nextEvent = 0;
	world = NULL;
	for ( int i = 0; i < 3; i++ ) {
		lightDefs[ i ] = -1;
		lightOn[ i ] = false;
		memset( &lights[ i ], 0, sizeof( lights[ i ] ) );
	}
	trainDist[ 0 ] = trainDist[ 1 ] = trainSpeed = 0.0f;
	lastThink = 0;
	camera = CAM_NONE;
	camSnap = false;
	camAngles.Zero();
	fovFrom = fovTo = 75.0f;
	fovStart = fovRate = 0.0f;
	dollyStart = 0.0f;
	sceneView = false;
	sceneFov = sceneFovFrom = sceneFovTo = sceneFovStart = sceneFovEnd = 0.0f;
	starsOn = false;
	numStreaks = 0;
	starAccum = 0.0f;
	mode = 0;
	nextMode = -1;
	blendStart = blendEnd = 0.0f;
	fadeColor.Zero();
	fadeFrom = fadeTo = 1.0f;
	fadeStart = fadeLength = 0.0f;
	ended = false;
	muted = false;
	musicEmitter = NULL;
	musicEnd = 0;
}

float idHL2Intro::Seconds( void ) const {
	return startTime ? MS2SEC( gameLocal.time - startTime - skipped ) : 0.0f;
}

/*
================
idHL2Intro::MapStart

a new map, not a save: on a new game in mars_city1 the intro runs over Doom's opening (its first think)
================
*/
void idHL2Intro::MapStart( const char *mapName ) {
	idStr name = mapName;
	name.StripFileExtension();
	name.BackSlashesToSlashes();
	name.StripLeading( "maps/" );
	pending = g_hl2Intro.GetBool() && !gameLocal.isMultiplayer && name.Icmp( "game/mars_city1" ) == 0;
}

/*
================
idHL2Intro::Start
================
*/
void idHL2Intro::Start( void ) {
	Shutdown();
	pending = false;
	idPlayer *player = gameLocal.GetLocalPlayer();
	if ( !player ) {
		return;
	}

	// G-Man in the game's world, hidden there: he thinks (in Doom's cinematic too), animates and speaks from it; he is
	// drawn in his void
	idDict args;
	args.Set( "classname", "hl2_gman" );
	args.SetVector( "origin", player->GetPhysics()->GetOrigin() );
	args.SetFloat( "angle", 0.0f );
	// not "hide": idAnimated wouldn't start his anim (the md5 bind pose is turned 90 degrees); hidden below instead
	args.Set( "neverdormant", "1" );
	args.Set( "noclipmodel", "1" );
	args.Set( "cinematic", "1" );
	idEntity *ent = NULL;
	if ( !gameLocal.SpawnEntityDef( args, &ent ) || !ent || !ent->IsType( idHL2GMan::Type ) ) {
		gameLocal.Warning( "hl2 intro: no G-Man (def hl2_gman)" );
		if ( ent ) {
			ent->PostEventMS( &EV_Remove, 0 );
		}
		return;
	}
	world = renderSystem->AllocRenderWorld();
	world->InitFromMap( NULL );
	gman = static_cast<idHL2GMan *>( ent );
	ent->Hide();
	gman.GetEntity()->SetIntroWorld( world );

	startTime = gameLocal.time ? gameLocal.time : 1;
	skipped = 0;
	nextEvent = 0;
	lastThink = gameLocal.time;
	camera = CAM_NONE;
	camSnap = false;
	fovFrom = fovTo = 75.0f;
	fovStart = fovRate = 0.0f;
	dollyStart = 0.0f;
	sceneView = false;
	sceneFov = sceneFovFrom = sceneFovTo = sceneFovStart = sceneFovEnd = 0.0f;
	starsOn = false;
	numStreaks = 0;
	starAccum = 0.0f;
	mode = 0;
	nextMode = -1;
	fadeColor.Zero();
	fadeFrom = fadeTo = 1.0f;
	fadeStart = fadeLength = 0.0f;
	ended = false;
	trainDist[ 0 ] = trainDist[ 1 ] = trainSpeed = 0.0f;
	SetLights( 0 );
	Mute( true );
	g_hl2IntroRunning.SetBool( true );
	// Doom's opening starts from startcamera1 (1.5 s in): the intro starts its parts itself (HL2IE_DOOM)
	idEntity *opening = gameLocal.FindEntity( "startcamera1" );
	if ( opening ) {
		opening->PostEventMS( &EV_Remove, 0 );
	}
}

void idHL2Intro::Shutdown( void ) {
	if ( world ) {
		for ( int i = 0; i < 3; i++ ) {
			if ( lightDefs[ i ] != -1 ) {
				world->FreeLightDef( lightDefs[ i ] );
				lightDefs[ i ] = -1;
			}
		}
	}
	if ( gman.GetEntity() ) {
		gman.GetEntity()->SetIntroWorld( NULL );
		if ( gameLocal.GameState() != GAMESTATE_SHUTDOWN ) {
			gman.GetEntity()->PostEventMS( &EV_Remove, 0 );
		}
	}
	gman = NULL;
	if ( world ) {
		renderSystem->FreeRenderWorld( world );
		world = NULL;
	}
	if ( gameLocal.GameState() != GAMESTATE_SHUTDOWN ) {
		Mute( false );
	}
	muted = false;
	startTime = 0;
	g_hl2IntroRunning.SetBool( false );
}

// Doom's sounds (class 0: its cinematic's engines and radio) faded out under the intro's (class 1)
void idHL2Intro::Mute( bool on ) {
	if ( on == muted || !gameSoundWorld ) {
		return;
	}
	muted = on;
	gameSoundWorld->FadeSoundClasses( 0, on ? -60.0f : 0.0f, on ? 0.1f : 1.0f );
}

bool idHL2Intro::OwnsView( void ) const {
	return startTime != 0 && world != NULL;
}


/*
================
idHL2Intro::SceneShot

the second view now (hl2IntroShots), script_intro's fov over it
================
*/
bool idHL2Intro::SceneShot( renderView_t &view, float t, const renderView_t *playerView ) const {
	int shot = -1;
	for ( int i = 0; i < NUM_HL2_INTRO_SHOTS && t >= hl2IntroShots[ i ].time; i++ ) {
		shot = i;
	}
	if ( shot < 0 || !playerView ) {
		return false;
	}
	view = *playerView;
	const hl2IntroShot_t &s = hl2IntroShots[ shot ];
	const hl2CamPath_t *path = s.path ? HL2CamPath( s.path ) : NULL;
	if ( path && path->samples.Num() > 1 ) {
		const float end = shot + 1 < NUM_HL2_INTRO_SHOTS ? hl2IntroShots[ shot + 1 ].time : s.time + 10.0f;
		HL2CamPathView( path, ( t - s.time ) / ( end - s.time ), view );
	} else if ( !s.player ) {
		const float end = shot + 1 < NUM_HL2_INTRO_SHOTS ? hl2IntroShots[ shot + 1 ].time : s.time + 10.0f;
		float f = idMath::ClampFloat( 0.0f, 1.0f, ( t - s.time ) / ( end - s.time ) );
		f = f * f * ( 3.0f - 2.0f * f );
		view.vieworg = s.from + ( s.to - s.from ) * f;
		idVec3 dir = s.lookFrom + ( s.lookTo - s.lookFrom ) * f - view.vieworg;
		dir.Normalize();
		view.viewaxis = dir.ToMat3();
		gameLocal.CalcFov( HL2_SHOT_FOV, view.fov_x, view.fov_y );
	}
	const float fov = SceneFov( t );
	if ( fov > 0.0f ) {
		gameLocal.CalcFov( fov, view.fov_x, view.fov_y );
	}
	return true;
}

bool idHL2Intro::LocksPlayer( void ) const {
	return startTime != 0 && !ended;
}

/*
================
idHL2Intro::Event
================
*/
void idHL2Intro::Event( int i ) {
	const hl2IntroEvent_t &e = hl2IntroEvents[ i ];
	const float t = Seconds();
	switch ( e.type ) {
	case HL2IE_FADE:
		SetFade( e.a, e.b );
		break;
	case HL2IE_WHITE:
		fadeColor.Set( 1.0f, 1.0f, 1.0f );
		break;
	case HL2IE_MUSIC:
		// as the suit's song (idPlayer::HL2GiveSuit): when OpenAL's 256 sources run out the engine takes the oldest
		// one-shot sound's and stops it, a long track first, but leaves looping ones alone; so the music loops on an
		// emitter of its own and Think stops it at the track's end (84.8 s, music/HL2_intro.mp3)
		StopMusic();
		musicEmitter = gameSoundWorld->AllocSoundEmitter();
		if ( musicEmitter ) {
			musicEmitter->StartSound( declManager->FindSound( "hl2_intro_music" ), SND_CHANNEL_ANY, 0.0f, SSF_GLOBAL | SSF_LOOPING );
			musicEnd = gameLocal.time + 84700;
		}
		break;
	case HL2IE_FLASH:
		gameSoundWorld->PlayShaderDirectly( "hl2_intro_whiteflash" );
		break;
	case HL2IE_SCENE:
		if ( gman.GetEntity() ) {
			gman.GetEntity()->PlayScene( "scenes/gman_intro.hl2scene" );
		}
		break;
	case HL2IE_CAMERA:
		camera = (int)e.a;
		camSnap = true;
		break;
	case HL2IE_ZOOM:
		SetZoom( e.a, e.b );
		break;
	case HL2IE_MODE:
		mode = (int)e.a;
		nextMode = -1;
		break;
	case HL2IE_NEXTMODE:
		nextMode = (int)e.a;
		blendStart = t;
		blendEnd = t + e.b;
		break;
	case HL2IE_LIGHTS:
		SetLights( 1 );
		break;
	case HL2IE_TRAINS:
		trainSpeed = e.a;
		break;
	case HL2IE_STARS:
		starsOn = e.a != 0.0f;
		if ( !starsOn ) {
			numStreaks = 0;
		}
		break;
	case HL2IE_SECOND:
		sceneView = e.a != 0.0f;
		break;
	case HL2IE_SCENEFOV:
		sceneFov = e.a;
		sceneFovEnd = 0.0f;
		break;
	case HL2IE_SCENEBLEND:
		sceneFovFrom = SceneFov( t );
		sceneFovTo = e.a;
		sceneFovStart = t;
		sceneFovEnd = t + e.b;
		break;
	case HL2IE_DOLLY:
		dollyStart = t;
		break;
	case HL2IE_DOOM:
		DoomStep( (int)e.a );
		break;
	case HL2IE_END:
		ended = true;
		camera = CAM_NONE;
		if ( gman.GetEntity() ) {
			gman.GetEntity()->SetIntroWorld( NULL );
		}
		Mute( false );
		break;
	case HL2IE_OFF:
		Shutdown();
		// the level's autosave again, now past the intro: dying reloads here, not the intro (the map-start one)
		if ( gameLocal.GetLocalPlayer() && gameLocal.GetLocalPlayer()->health > 0 ) {
			// as idSessionLocal::MoveToNewMap names it: "Autosave_" + game/<map> (the slash scrubbed)
			idStr map = gameLocal.GetMapName();
			map.StripFileExtension();
			map.BackSlashesToSlashes();
			map.StripLeading( "maps/" );
			cmdSystem->BufferCommandText( CMD_EXEC_APPEND, va( "saveGame \"Autosave_%s\"\n", map.c_str() ) );
		}
		break;
	}
}

/*
================
idHL2Intro::DoomStep

Doom's opening in mars_city1 without its cameras: what startcamera1 and the hangar's cameras (marscity_cinematic_cam_*)
trigger, when the intro wants it (the cameras' lengths apart, so the shuttle's anims follow on as they did). Nobody
talks: the window's people, Swann and Campbell are never started, only removed.
	0 the shuttle by the reception's window (startcamera1 -> marscity_ship_1)
	1 the hangar opens, the shuttle comes down (fredrelay2: marscity_hangar_1, space_ship_2's hangar_a; func_remove_1)
	2, 3, 4 its hangar_b, _c, _d (marscity_cinematic_cam_1, _4, _6 ending; _6 also the dust and two lights)
	5 the docked ship (marscity_cinematic_cam_7 ending: marscity_ship2_1, its doors open)
	6 the end (marscity_cinematic_cam_5 ending: the hangar's statics, the player to info_player_teleport_1;
	  removeguys)
	7 the player takes over (61.1 s) as Doom gives him the hangar: the docked ship as it is when Doom's cameras end
	  (frame 877 of its hangarend: its bots out, gone up), what its anim triggers on the way there
	  (marscity_ship3: shipbot1..6 at frame 775, shipinnerlight again at 782; its doors and light at 120..154 have
	  run by then). Doom's opening was 36.5 s of cameras after the docking; ours hands over 10 s after it, so the
	  ship stood in the way (user: "I see the ship and can't go on").
================
*/
void idHL2Intro::DoomStep( int step ) {
	static const char *targets[ 8 ][ 5 ] = {
		{ "marscity_ship_1", NULL },
		{ "marscity_hangar_1", "space_ship_2", "func_remove_1", NULL },
		{ "space_ship_2", NULL },
		{ "space_ship_2", "func_emitter_28", "light_5254", "light_5342", NULL },
		{ "space_ship_2", NULL },
		{ "marscity_ship2_1", NULL },
		{ "removeguys", NULL },
		{ "shipbot1", "shipbot2", "shipbot3", "shipbot4", NULL }
	};
	if ( step < 0 || step > 7 ) {
		return;
	}
	idPlayer *player = gameLocal.GetLocalPlayer();
	for ( int i = 0; i < 5 && targets[ step ][ i ]; i++ ) {
		idEntity *ent = gameLocal.FindEntity( targets[ step ][ i ] );
		if ( ent ) {
			ent->fl.neverDormant = true;		// far from the player: it must animate for the intro's cameras
			ent->BecomeActive( TH_THINK );
			ent->PostEventMS( &EV_Activate, 0, player );
		}
	}
	if ( step == 6 ) {
		idEntity *cam = gameLocal.FindEntity( "marscity_cinematic_cam_5" );
		if ( cam ) {
			cam->ActivateTargets( player );
		}
	}
	if ( step == 7 ) {
		static const char *more[] = { "shipbot5", "shipbot6", "shipinnerlight" };
		for ( int i = 0; i < 3; i++ ) {
			idEntity *ent = gameLocal.FindEntity( more[ i ] );
			if ( ent ) {
				ent->PostEventMS( &EV_Activate, 0, player );
			}
		}
		idEntity *ship = gameLocal.FindEntity( "marscity_ship2_1" );
		if ( ship && ship->IsType( idAnimatedEntity::Type ) ) {
			idAnimator *animator = static_cast<idAnimatedEntity *>( ship )->GetAnimator();
			const int anim = animator->GetAnim( "hangarend" );
			if ( anim ) {
				animator->PlayAnim( ANIMCHANNEL_ALL, anim, gameLocal.time - SEC2MS( 877.0f / 24.0f ), 0 );
			}
		}
	}
}

void idHL2Intro::SetFade( float to, float length ) {
	fadeFrom = Fade( Seconds() );
	fadeTo = to;
	fadeStart = Seconds();
	fadeLength = length;
}

float idHL2Intro::Fade( float t ) const {
	if ( fadeLength <= 0.0f || t >= fadeStart + fadeLength ) {
		return fadeTo;
	}
	return fadeFrom + ( fadeTo - fadeFrom ) * idMath::ClampFloat( 0.0f, 1.0f, ( t - fadeStart ) / fadeLength );
}

// env_zoom: CBasePlayer::SetFOV from the fov now (unclamped) to the new one over rate seconds, SimpleSpline
void idHL2Intro::SetZoom( float fov, float rate ) {
	const float t = Seconds();
	float now = fovTo;
	if ( fovRate > 0.0f && t < fovStart + fovRate ) {
		const float s = ( t - fovStart ) / fovRate;
		now = fovFrom + ( fovTo - fovFrom ) * s * s * ( 3.0f - 2.0f * s );
	}
	fovFrom = now;
	fovTo = fov;
	fovStart = t;
	fovRate = rate;
}

// what's drawn: C_BaseHLPlayer::GetFOV keeps it at 5 degrees at least in single player (the eye shot's 1 is 5)
float idHL2Intro::Fov( float t ) const {
	float fov = fovTo;
	if ( fovRate > 0.0f && t < fovStart + fovRate ) {
		const float s = idMath::ClampFloat( 0.0f, 1.0f, ( t - fovStart ) / fovRate );
		fov = fovFrom + ( fovTo - fovFrom ) * s * s * ( 3.0f - 2.0f * s );
	}
	return Max( fov, 5.0f );
}

// the second view's: script_intro SetFOV, SetNextFOV over SetFOVBlendTime (linear); 0: the camera's own
float idHL2Intro::SceneFov( float t ) const {
	if ( sceneFovEnd > 0.0f ) {
		if ( t >= sceneFovEnd ) {
			return sceneFovTo;
		}
		return sceneFovFrom + ( sceneFovTo - sceneFovFrom ) * idMath::ClampFloat( 0.0f, 1.0f, ( t - sceneFovStart ) / ( sceneFovEnd - sceneFovStart ) );
	}
	return sceneFov;
}

/*
================
idHL2Intro::SetLights

0: light_start (teal, before him on his right, brightness 0) and light_tracktrain2 (teal, behind him on his right,
brightness 1); 1: light_start off, light_tracktrain (warm, before him on his left) on. Spots aimed at his head.
================
*/
void idHL2Intro::SetLights( int on ) {
	static const idVec3 color[ 3 ] = { idVec3( 79, 232, 198 ), idVec3( 243, 225, 171 ), idVec3( 79, 232, 198 ) };
	static const float brightness[ 3 ] = { 1.0f, 2.0f, 2.0f };
	lightOn[ 0 ] = ( on == 0 );
	lightOn[ 1 ] = ( on == 1 );
	lightOn[ 2 ] = true;
	for ( int i = 0; i < 3; i++ ) {
		renderLight_t &l = lights[ i ];
		memset( &l, 0, sizeof( l ) );
		l.pointLight = true;
		l.shader = declManager->FindMaterial( "lights/defaultPointLight" );
		const float k = brightness[ i ] * HL2_LIGHT_SCALE / 255.0f;
		l.shaderParms[ SHADERPARM_RED ] = color[ i ].x * k;
		l.shaderParms[ SHADERPARM_GREEN ] = color[ i ].y * k;
		l.shaderParms[ SHADERPARM_BLUE ] = color[ i ].z * k;
		l.shaderParms[ SHADERPARM_ALPHA ] = 1.0f;
		l.axis.Identity();
		l.noShadows = true;
	}
}

// a point trainDist units along the lights' loop from path point first
static idVec3 HL2LightPath( int first, float dist ) {
	int i = first;
	for ( int n = 0; n < 64; n++ ) {
		const idVec3 &a = HL2_LIGHT_PATH[ i ];
		const idVec3 &b = HL2_LIGHT_PATH[ ( i + 1 ) % 8 ];
		const float len = ( b - a ).Length();
		if ( dist <= len ) {
			return a + ( b - a ) * ( dist / len );
		}
		dist -= len;
		i = ( i + 1 ) % 8;
	}
	return HL2_LIGHT_PATH[ first ];
}

void idHL2Intro::UpdateLights( float dt ) {
	idHL2GMan *g = gman.GetEntity();
	if ( !world || !g ) {
		return;
	}
	trainDist[ 0 ] += trainSpeed * dt;
	trainDist[ 1 ] += trainSpeed * dt;
	const idVec3 org = g->GetPhysics()->GetOrigin();
	const idMat3 axis = g->GetPhysics()->GetAxis();
	const idVec3 head = org + HL2_HEAD * axis;
	for ( int i = 0; i < 3; i++ ) {
		if ( !lightOn[ i ] ) {
			if ( lightDefs[ i ] != -1 ) {
				world->FreeLightDef( lightDefs[ i ] );
				lightDefs[ i ] = -1;
			}
			continue;
		}
		const idVec3 local = i == 0 ? HL2_LIGHT_START : HL2LightPath( HL2_TRAIN_START[ i - 1 ], trainDist[ i - 1 ] ) + HL2_TRAIN_LIGHT[ i - 1 ];
		renderLight_t &l = lights[ i ];
		l.origin = org + local * axis;
		// HL2's spots (45 degrees each way, full inside 30) hold his whole head in their full part; Doom's projected
		// spot darkens toward its round edge, so as the lights went round his face slid in and out of the dark rim
		// (user: "a darkening filter, on and off"). A point light reaching well past him instead: the same places and
		// colours, nothing else in the void to spill on
		l.pointLight = true;
		l.lightRadius.Set( HL2_LIGHT_RADIUS, HL2_LIGHT_RADIUS, HL2_LIGHT_RADIUS );
		( void )head;
		if ( lightDefs[ i ] == -1 ) {
			lightDefs[ i ] = world->AddLightDef( &l );
		} else {
			world->UpdateLightDef( lightDefs[ i ], &l );
		}
	}
}

/*
================
idHL2Intro::CamGoal

the active point_viewcontrol: its place before his face and the angles at its attachment (FollowTarget's goal);
viewcontrol_final has no target: its own angles, and it rides its tracktrain from 55.5 s
================
*/
bool idHL2Intro::CamGoal( idVec3 &origin, idAngles &goal, float t ) const {
	idHL2GMan *g = gman.GetEntity();
	if ( !g || camera == CAM_NONE ) {
		return false;
	}
	const idVec3 org = g->GetPhysics()->GetOrigin();
	const idMat3 axis = g->GetPhysics()->GetAxis();
	idVec3 local;
	const char *aim = NULL;
	switch ( camera ) {
	case CAM_EYE:	local = HL2_CAM_EYE;	aim = "att_cameraeye";		break;
	case CAM_MOUTH:	local = HL2_CAM_MOUTH;	aim = "att_mouth_left";		break;
	case CAM_CHEEK:	local = HL2_CAM_CHEEK;	aim = "att_cheekbone_left";	break;
	default: {
		idVec3 d = HL2_CAM_FINAL_END - HL2_CAM_FINAL;
		const float len = d.Normalize();
		float moved = 0.0f;
		if ( dollyStart > 0.0f ) {
			// the train started 3 s before the camera rode it and stops at its track's end
			const float stop = HL2_FINAL_TRAIN_START + len / 6.0f;
			moved = ( Min( t, stop ) - dollyStart ) * 6.0f;
			moved = idMath::ClampFloat( 0.0f, len, moved );
		}
		local = HL2_CAM_FINAL + d * moved;
		break;
	}
	}
	origin = org + local * axis;
	idVec3 dir = HL2_CAM_FINAL_DIR * axis;
	if ( aim ) {
		const jointHandle_t j = g->GetAnimator()->GetJointHandle( aim );
		idVec3 jo;
		idMat3 ja;
		if ( j != INVALID_JOINT && g->GetAnimator()->GetJointTransform( j, gameLocal.time, jo, ja ) ) {
			dir = org + jo * axis - origin;
		}
	}
	goal = dir.ToAngles();
	goal.roll = 0.0f;
	return true;
}

/*
================
idHL2Intro::UpdateCamera

CTriggerCamera::FollowTarget: snapped to the goal when enabled, then turned at 40 * frametime times the difference a
second (each 15 ms tick): it follows his moving eye with a lag of about 1.7 s
================
*/
void idHL2Intro::UpdateCamera( float dt ) {
	idVec3 origin;
	idAngles goal;
	if ( !CamGoal( origin, goal, Seconds() ) ) {
		return;
	}
	if ( camSnap || camera == CAM_FINAL ) {
		camAngles = goal;
		camSnap = false;
		return;
	}
	const float k = Min( 1.0f, 40.0f * 0.015f * dt );
	camAngles.pitch += idMath::AngleNormalize180( goal.pitch - camAngles.pitch ) * k;
	camAngles.yaw += idMath::AngleNormalize180( goal.yaw - camAngles.yaw ) * k;
	camAngles.roll = 0.0f;
}

bool idHL2Intro::GManView( renderView_t &view, float t ) {
	idVec3 origin;
	idAngles goal;
	if ( !CamGoal( origin, goal, t ) ) {
		return false;
	}
	memset( &view, 0, sizeof( view ) );
	view.vieworg = origin;
	view.viewaxis = camAngles.ToMat3();
	gameLocal.CalcFov( Fov( t ), view.fov_x, view.fov_y );
	view.x = 0;
	view.y = 0;
	view.width = SCREEN_WIDTH;
	view.height = SCREEN_HEIGHT;
	view.time = gameLocal.time;
	return true;
}

/*
================
idHL2Intro::UpdateStars

C_EnvStarfield: each client frame density (0.15, its ramp never enabled) new streaks, about 9 a second at 60 frames;
each from 256 units ahead of the view toward a point within 128 of its eye, starting 10-30% along, the whole way in
2 s; width 1-3 units, the trail 0.05-0.4 s of its travel long
================
*/
void idHL2Intro::UpdateStars( float t, float dt ) {
	// the dead go
	int n = 0;
	for ( int i = 0; i < numStreaks; i++ ) {
		if ( t - streaks[ i ].born < 2.0f ) {
			streaks[ n++ ] = streaks[ i ];
		}
	}
	numStreaks = n;
	renderView_t view;
	if ( !starsOn || !GManView( view, t ) ) {
		return;
	}
	starAccum += 0.15f * 60.0f * dt;
	while ( starAccum >= 1.0f ) {
		starAccum -= 1.0f;
		if ( numStreaks >= MAX_STREAKS ) {
			continue;
		}
		const idVec3 start = view.vieworg + view.viewaxis[ 0 ] * 256.0f;
		const idVec3 end = view.vieworg - view.viewaxis[ 1 ] * gameLocal.random.CRandomFloat() * 128.0f + view.viewaxis[ 2 ] * gameLocal.random.CRandomFloat() * 128.0f;
		idVec3 dir = end - start;
		const float dist = dir.Normalize();
		streak_t &s = streaks[ numStreaks++ ];
		s.origin = start + dir * ( ( 0.1f + 0.2f * gameLocal.random.RandomFloat() ) * dist );
		s.velocity = dir * ( dist / 2.0f );
		s.born = t;
		s.width = 0.5f + gameLocal.random.RandomFloat();	// HL2's 1..3, halved: our quads drew them thicker than its trails
		s.length = 0.05f + 0.35f * gameLocal.random.RandomFloat();
	}
}

// drawn over his view without depth (spark_noz), added: head bright, the tail fading
void idHL2Intro::DrawStars( const renderView_t &view, float t ) {
	const idMaterial *mat = declManager->FindMaterial( "hl2/intro_streak" );
	const float tx = idMath::Tan( DEG2RAD( view.fov_x * 0.5f ) ), ty = idMath::Tan( DEG2RAD( view.fov_y * 0.5f ) );
	for ( int i = 0; i < numStreaks; i++ ) {
		const streak_t &s = streaks[ i ];
		const float age = t - s.born;
		const idVec3 head = s.origin + s.velocity * age;
		const idVec3 tail = head - s.velocity * s.length;
		idVec2 p[ 2 ];
		float w = 0.0f;
		bool ok = true;
		const idVec3 pts[ 2 ] = { tail, head };
		for ( int k = 0; k < 2; k++ ) {
			const idVec3 d = pts[ k ] - view.vieworg;
			const float x = d * view.viewaxis[ 0 ];
			if ( x < 1.0f ) {
				ok = false;
				break;
			}
			p[ k ].x = 320.0f - ( d * view.viewaxis[ 1 ] ) / ( x * tx ) * 320.0f;
			p[ k ].y = 240.0f - ( d * view.viewaxis[ 2 ] ) / ( x * ty ) * 240.0f;
			if ( k == 1 ) {
				w = s.width / ( x * tx ) * 320.0f;
			}
		}
		if ( !ok ) {
			continue;
		}
		// fades in over the first quarter, out over the rest (PARTICLE_TRAIL_FADE_IN, _FADE)
		const float f = age / 2.0f;
		const float a = f < 0.25f ? f / 0.25f : 1.0f - ( f - 0.25f ) / 0.75f;
		idVec2 along = p[ 1 ] - p[ 0 ];
		if ( along.LengthSqr() < 0.0001f ) {
			continue;
		}
		along.Normalize();
		// at least 2 pixels at 720p: thinner, the soft edge across them stepped along the line (user: "crooked")
		const idVec2 side( -along.y * Max( w, 1.0f ) * 0.5f, along.x * Max( w, 1.0f ) * 0.5f );
		renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, idMath::ClampFloat( 0.0f, 1.0f, a ) );
		renderSystem->DrawStretchTri( p[ 0 ] - side, p[ 1 ] - side, p[ 1 ] + side, idVec2( 0, 0 ), idVec2( 1, 0 ), idVec2( 1, 1 ), mat );
		renderSystem->DrawStretchTri( p[ 0 ] - side, p[ 1 ] + side, p[ 0 ] + side, idVec2( 0, 0 ), idVec2( 1, 1 ), idVec2( 0, 1 ), mat );
	}
	renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
}

/*
================
idHL2Intro::Think
================
*/
void idHL2Intro::StopMusic( void ) {
	if ( musicEmitter ) {
		musicEmitter->StopSound( SND_CHANNEL_ANY );
		musicEmitter->Free( true );
		musicEmitter = NULL;
	}
}

void idHL2Intro::Think( void ) {
	// after the map's settling frames and its autosave (idSessionLocal::MoveToNewMap): the start's save holds no
	// intro, and Doom's opening only starts at 1.5 s
	if ( pending && gameLocal.GetLocalPlayer() && gameLocal.time >= 400 ) {
		Start();
	}
	// the game ran on without us (Doom's cinematic skipped at once): our clock and the music's end don't
	if ( startTime && lastThink && gameLocal.time - lastThink > 250 ) {
		const int jump = gameLocal.time - lastThink - gameLocal.msec;
		skipped += jump;
		musicEnd += jump;
	}
	if ( musicEmitter && gameLocal.time >= musicEnd ) {
		StopMusic();
	}
	if ( !startTime ) {
		lastThink = gameLocal.time;
		return;
	}
	const float t = Seconds();
	const float dt = MS2SEC( Min( gameLocal.time - lastThink, 250 ) );
	lastThink = gameLocal.time;
	while ( startTime && nextEvent < NUM_HL2_INTRO_EVENTS && t >= hl2IntroEvents[ nextEvent ].time ) {
		Event( nextEvent++ );
	}
	if ( !startTime ) {
		return;
	}
	if ( nextMode >= 0 && t >= blendEnd ) {
		mode = nextMode;
		nextMode = -1;
	}
	UpdateLights( dt );
	UpdateCamera( dt );
	UpdateStars( t, dt );
	// "look at player": at the camera (user: looking at HL2's player spot, 348 units before him, his eyes went past
	// the lens; HL2's own frames show him looking at us)
	idHL2GMan *g = gman.GetEntity();
	renderView_t look;
	if ( g && GManView( look, t ) ) {
		g->SetLookTarget( look.vieworg );
	}
}


void idHL2Intro::FullScreen( const idMaterial *material, float r, float g, float b, float a ) {
	renderSystem->SetColor4( r, g, b, a );
	renderSystem->DrawStretchPic( 0.0f, 0.0f, SCREEN_WIDTH, SCREEN_HEIGHT, 0.0f, 0.0f, 1.0f, 1.0f, material );
}

/*
================
idHL2Intro::Draw

ViewDrawScene_Intro: the second view and G-Man's each captured, then a full-screen pass per blend mode (two while
blending to the next), added, the fade over it and HL2's title in the first seconds
================
*/
void idHL2Intro::Draw( const renderView_t *playerView ) {
	const float t = Seconds();
	const idMaterial *white = declManager->FindMaterial( "_white" );

	if ( !startTime || !world ) {
		if ( playerView ) {
			gameRenderWorld->RenderScene( playerView );
		}
		return;
	}

	// the second view ("scene"): the intro's own cameras or the player's view (SceneShot)
	FullScreen( white, 0.0f, 0.0f, 0.0f, 1.0f );
	renderView_t scene;
	if ( sceneView && SceneShot( scene, t, playerView ) ) {
		gameRenderWorld->RenderScene( &scene );
	}
	renderSystem->CaptureRenderToImage( "_hl2introScene" );

	// G-Man's view and the starfield, or after the intro's end the player's own
	FullScreen( white, 0.0f, 0.0f, 0.0f, 1.0f );
	renderView_t view;
	if ( ended ) {
		if ( playerView ) {
			gameRenderWorld->RenderScene( playerView );
		}
	} else if ( world && GManView( view, t ) ) {
		// the streaks first: he is drawn over them (user: they went across his face). The world's view clears no
		// colour, the black quad above did
		DrawStars( view, t );
		world->RenderScene( &view );
	}
	renderSystem->CaptureRenderToImage( "_hl2introGMan" );

	// the passes: the captures sit in the low corner of power-of-two images
	FullScreen( white, 0.0f, 0.0f, 0.0f, 1.0f );
	const int w = renderSystem->GetScreenWidth(), h = renderSystem->GetScreenHeight();
	int pw = 1, ph = 1;
	while ( pw < w ) {
		pw <<= 1;
	}
	while ( ph < h ) {
		ph <<= 1;
	}
	const float s2 = (float)w / pw, t1 = (float)h / ph;
	int passMode[ 2 ] = { mode, nextMode };
	float passAlpha[ 2 ] = { 1.0f, 0.0f };
	if ( nextMode >= 0 && blendEnd > blendStart ) {
		const float p = idMath::ClampFloat( 0.0f, 1.0f, ( t - blendStart ) / ( blendEnd - blendStart ) );
		passAlpha[ 0 ] = 1.0f - p;
		passAlpha[ 1 ] = p;
	}
	for ( int i = 0; i < 2; i++ ) {
		if ( passMode[ i ] < 0 || passAlpha[ i ] <= 0.0f ) {
			continue;
		}
		renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, passAlpha[ i ] );
		renderSystem->DrawStretchPic( 0.0f, 0.0f, SCREEN_WIDTH, SCREEN_HEIGHT, 0.0f, t1, s2, 0.0f,
			declManager->FindMaterial( va( "hl2/intro_mode%d", passMode[ i ] ) ) );
	}

	// the fade
	const float fade = Fade( t );
	if ( fade > 0.0f ) {
		FullScreen( white, fadeColor.x, fadeColor.y, fadeColor.z, fade );
	}

	// HL2's title (env_credits ShowLogo, CHudCredits::DrawLogo: alpha from -128 to 255 over 5 s, held 5 s, out over
	// 2 s) in the middle, over the eye's fade in as HL2's
	if ( t < 12.0f ) {
		float a;
		if ( t < 5.0f ) {
			a = Max( 0.0f, ( -128.0f + 383.0f * t / 5.0f ) / 255.0f );
		} else if ( t < 10.0f ) {
			a = 1.0f;
		} else {
			a = ( 12.0f - t ) / 2.0f;
		}
		if ( a > 0.0f ) {
			// the menu's title (280 x 30 px at 720p, tools/build_menu.py LOGO_W / LOGO_H) as tall as HL2's logo
			const float aspect = h > 0 ? (float)w / h : 4.0f / 3.0f;
			const float th = SCREEN_HEIGHT * 0.07f;
			const float tw = th * ( 162.33f / 21.67f ) * ( 4.0f / 3.0f ) / aspect;
			renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, a );
			renderSystem->DrawStretchPic( ( SCREEN_WIDTH - tw ) * 0.5f, ( SCREEN_HEIGHT - th ) * 0.5f, tw, th, 0.0f, 0.0f,
				1.0f, 1.0f, declManager->FindMaterial( "guis/assets/hl2menu/title" ) );
		}
	}
	renderSystem->SetColor4( 1.0f, 1.0f, 1.0f, 1.0f );
}
