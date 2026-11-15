// D3HL2: G-Man for the intro (docs/INTRO.md)

#include "sys/platform.h"
#include "idlib/LangDict.h"
#include "gamesys/SysCvar.h"
#include "idlib/math/Quat.h"
#include "idlib/geometry/JointTransform.h"
#include "Game_local.h"
#include "Player.h"
#include "D3HL2_GMan.h"

#ifndef HL2GMAN_POSE
#define HL2GMAN_POSE	3		// the scene's gestures (1) and head turns (2)
#endif

const idEventDef EV_HL2GMan_Say( "hl2Say", "ss" );
const idEventDef EV_HL2GMan_Scene( "hl2Scene", "s" );

CLASS_DECLARATION( idAnimated, idHL2GMan )
	EVENT( EV_HL2GMan_Say,		idHL2GMan::Event_Say )
	EVENT( EV_HL2GMan_Scene,	idHL2GMan::Event_Scene )
END_CLASS

idHL2GMan::idHL2GMan() {
	speechStart = 0;
	blinkStart = 0;
	nextBlink = 0;
	sceneStart = 0;
	lookIntensity = 0.0f;
	headJoint = INVALID_JOINT;
	neckJoint = INVALID_JOINT;
	introWorld = NULL;
	introDef = -1;
	lookTarget.Zero();
	hasLookTarget = false;
}

void idHL2GMan::Save( idSaveGame *savefile ) const {
}

void idHL2GMan::Restore( idRestoreGame *savefile ) {
	renderEntity.hl2FlexWeights = NULL;
	renderEntity.hl2NumFlexWeights = 0;
	Hide();
	BecomeInactive( TH_THINK | TH_ANIMATE );
	PostEventMS( &EV_Remove, 0 );
}

idHL2GMan::~idHL2GMan() {
	SetIntroWorld( NULL );
}

void idHL2GMan::SetIntroWorld( idRenderWorld *world ) {
	if ( introWorld && introDef != -1 ) {
		introWorld->FreeEntityDef( introDef );
	}
	introDef = -1;
	introWorld = world;
}

void idHL2GMan::SetLookTarget( const idVec3 &point ) {
	lookTarget = point;
	hasLookTarget = true;
}

/*
================
idHL2GMan::Spawn

"flexrules" the model's .flexrules, "phonemes" expressions/phonemes.txt
================
*/
void idHL2GMan::Spawn( void ) {
	if ( !LoadRules( spawnArgs.GetString( "flexrules" ) ) ) {
		gameLocal.Warning( "%s: no flex rules", name.c_str() );
	}
	LoadVisemes( spawnArgs.GetString( "phonemes", "expressions/phonemes.txt" ) );
	nextBlink = gameLocal.time + 1000 + gameLocal.random.RandomInt( 3000 );
	renderEntity.hl2FlexWeights = flexWeights.Ptr();
	renderEntity.hl2NumFlexWeights = flexWeights.Num();
	headJoint = animator.GetJointHandle( "ValveBiped.Bip01_Head1" );
	neckJoint = animator.GetJointHandle( "ValveBiped.Bip01_Neck1" );
	BecomeActive( TH_THINK );
}

bool idHL2GMan::LoadRules( const char *file ) {
	idLexer src( LEXFL_ALLOWPATHNAMES | LEXFL_NOSTRINGESCAPECHARS | LEXFL_NOSTRINGCONCAT );
	if ( !*file || !src.LoadFile( file ) ) {
		return false;
	}
	idToken token;
	src.ExpectTokenString( "D3HL2FlexRules" );
	src.ParseInt();
	src.ExpectTokenString( "controllers" );
	controllers.SetNum( src.ParseInt() );
	for ( int i = 0; i < controllers.Num(); i++ ) {
		src.ReadToken( &token );
		controllers[ i ].name = token;
		controllers[ i ].min = src.ParseFloat();
		controllers[ i ].max = src.ParseFloat();
	}
	src.ExpectTokenString( "flexes" );
	flexWeights.SetNum( src.ParseInt() );
	for ( int i = 0; i < flexWeights.Num(); i++ ) {
		src.ReadToken( &token );
		flexWeights[ i ] = 0.0f;
	}
	src.ExpectTokenString( "rules" );
	rules.SetNum( src.ParseInt() );
	for ( int i = 0; i < rules.Num(); i++ ) {
		rules[ i ].flex = src.ParseInt();
		const int n = src.ParseInt();
		rules[ i ].op.SetNum( n );
		rules[ i ].value.SetNum( n );
		for ( int k = 0; k < n; k++ ) {
			rules[ i ].op[ k ] = src.ParseInt();
			rules[ i ].value[ k ] = src.ParseFloat();
		}
	}
	controllerValues.SetNum( controllers.Num() );
	for ( int i = 0; i < controllers.Num(); i++ ) {
		// rest: 0 inside the range, else its nearer end (eyes_updown -45..45 rests at 0)
		controllerValues[ i ] = idMath::ClampFloat( controllers[ i ].min, controllers[ i ].max, 0.0f );
	}
	return true;
}

// expressions/phonemes.txt: "$keys <controllers>", "$hasweighting", then per phoneme "name" "name" (value weight)* "comment"
bool idHL2GMan::LoadVisemes( const char *file ) {
	idLexer src( LEXFL_ALLOWPATHNAMES | LEXFL_NOSTRINGESCAPECHARS | LEXFL_NOSTRINGCONCAT );
	if ( !src.LoadFile( file ) ) {
		gameLocal.Warning( "%s: no %s", name.c_str(), file );
		return false;
	}
	idToken token;
	bool weighted = false;
	while ( src.ReadToken( &token ) ) {
		if ( token == "$" ) {
			src.ReadToken( &token );
			if ( token == "keys" ) {
				idToken key;
				while ( src.ReadTokenOnLine( &key ) ) {
					visemeKeys.Append( Controller( key ) );
				}
			} else if ( token == "hasweighting" ) {
				weighted = true;
			} else {
				src.SkipRestOfLine();
			}
			continue;
		}
		if ( token.type != TT_STRING ) {
			src.SkipRestOfLine();
			continue;
		}
		viseme_t v;
		v.name = token;
		src.ReadToken( &token );		// the name again
		for ( int k = 0; k < visemeKeys.Num(); k++ ) {
			v.value.Append( src.ParseFloat() );
			v.weight.Append( weighted ? src.ParseFloat() : 1.0f );
		}
		src.SkipRestOfLine();
		visemes.Append( v );
	}
	return visemes.Num() > 0;
}

// <line>.phonemes (tools/hl2_flex.py): "name start end volume" per phoneme
bool idHL2GMan::LoadPhonemes( const char *file ) {
	speech.Clear();
	idLexer src( LEXFL_ALLOWPATHNAMES | LEXFL_NOSTRINGESCAPECHARS | LEXFL_NOSTRINGCONCAT );
	if ( !src.LoadFile( file ) ) {
		gameLocal.Warning( "%s: no %s", name.c_str(), file );
		return false;
	}
	idToken token;
	while ( src.ReadToken( &token ) ) {
		phoneme_t p;
		p.name = token;
		p.start = src.ParseFloat();
		p.end = src.ParseFloat();
		p.volume = src.ParseFloat();
		speech.Append( p );
	}
	return true;
}

int idHL2GMan::Controller( const char *n ) const {
	for ( int i = 0; i < controllers.Num(); i++ ) {
		if ( !controllers[ i ].name.Icmp( n ) ) {
			return i;
		}
	}
	return -1;
}

// a 0..1 setting onto the controller's range
void idHL2GMan::SetController( int c, float normalized ) {
	if ( c >= 0 && c < controllers.Num() ) {
		controllerValues[ c ] = controllers[ c ].min + ( controllers[ c ].max - controllers[ c ].min ) * normalized;
	}
}

void idHL2GMan::Say( const char *shader, const char *phonemeFile ) {
	LoadPhonemes( phonemeFile );
	speechStart = gameLocal.time;
	StartSoundShader( declManager->FindSound( shader ), SND_CHANNEL_VOICE, 0, false, NULL );
}

void idHL2GMan::Event_Say( const char *shader, const char *phonemeFile ) {
	Say( shader, phonemeFile );
}

/*
================
idHL2GMan::UpdateFace

C_BaseFlex's lip sync: every phoneme around now weighs in with its viseme's settings, faded in and out over
PHONEME_FILTER (0.08 s) at its edges, scaled by its volume; then a blink every 2..6 s (0.2 s)
================
*/
void idHL2GMan::UpdateFace( void ) {
	static const float FILTER = 0.08f;
	idList<float> mouth;
	mouth.SetNum( visemeKeys.Num() );
	idList<float> total;
	total.SetNum( visemeKeys.Num() );
	for ( int k = 0; k < visemeKeys.Num(); k++ ) {
		mouth[ k ] = 0.0f;
		total[ k ] = 0.0f;
	}
	if ( speechStart ) {
		const float t = MS2SEC( gameLocal.time - speechStart );
		bool any = false;
		for ( int i = 0; i < speech.Num(); i++ ) {
			const phoneme_t &p = speech[ i ];
			if ( t < p.start - FILTER || t > p.end + FILTER ) {
				continue;
			}
			any = true;
			float w = 1.0f;
			if ( t < p.start ) {
				w = 1.0f - ( p.start - t ) / FILTER;
			} else if ( t > p.end ) {
				w = 1.0f - ( t - p.end ) / FILTER;
			}
			w *= p.volume;
			for ( int v = 0; v < visemes.Num(); v++ ) {
				if ( visemes[ v ].name.Icmp( p.name ) ) {
					continue;
				}
				for ( int k = 0; k < visemeKeys.Num(); k++ ) {
					mouth[ k ] += visemes[ v ].value[ k ] * visemes[ v ].weight[ k ] * w;
					total[ k ] += visemes[ v ].weight[ k ] * w;
				}
				break;
			}
		}
		if ( !any && t > ( speech.Num() ? speech[ speech.Num() - 1 ].end : 0.0f ) + FILTER ) {
			speechStart = 0;
		}
	}
	for ( int k = 0; k < visemeKeys.Num(); k++ ) {
		// over the scene's setting by the phonemes' weight (C_BaseFlex lays the visemes over the expression)
		const int c = visemeKeys[ k ];
		if ( c < 0 || total[ k ] <= 0.0f ) {
			continue;
		}
		const float w = Min( total[ k ], 1.0f );
		const float v = idMath::ClampFloat( 0.0f, 1.0f, mouth[ k ] / total[ k ] );
		const float raw = controllers[ c ].min + ( controllers[ c ].max - controllers[ c ].min ) * v;
		controllerValues[ c ] = controllerValues[ c ] * ( 1.0f - w ) + raw * w;
	}

	// blinks
	float blink = 0.0f;
	if ( gameLocal.time >= nextBlink ) {
		blinkStart = gameLocal.time;
		nextBlink = gameLocal.time + 2000 + gameLocal.random.RandomInt( 4000 );
	}
	if ( blinkStart && gameLocal.time - blinkStart < 200 ) {
		const float f = MS2SEC( gameLocal.time - blinkStart ) / 0.2f;
		blink = f < 0.5f ? f * 2.0f : ( 1.0f - f ) * 2.0f;
	}
	const int b = Controller( "blink" );
	if ( b >= 0 ) {
		controllerValues[ b ] = Max( controllerValues[ b ], blink );
	}
}

/*
================
idHL2GMan::RunRules

CStudioHdr::RunFlexRules: each rule's RPN ops over the controllers (raw values) and the flexes so far
================
*/
void idHL2GMan::RunRules( void ) {
	for ( int i = 0; i < flexWeights.Num(); i++ ) {
		flexWeights[ i ] = 0.0f;
	}
	for ( int i = 0; i < rules.Num(); i++ ) {
		const rule_t &r = rules[ i ];
		float stack[ 32 ];
		int k = 0;
		for ( int j = 0; j < r.op.Num() && k < 31; j++ ) {
			switch ( r.op[ j ] ) {
			case 1: stack[ k++ ] = r.value[ j ]; break;
			case 2: {
				const int c = (int)r.value[ j ];
				stack[ k++ ] = ( c >= 0 && c < controllerValues.Num() ) ? controllerValues[ c ] : 0.0f;
				break;
			}
			case 3: {
				const int f = (int)r.value[ j ];
				stack[ k++ ] = ( f >= 0 && f < flexWeights.Num() ) ? flexWeights[ f ] : 0.0f;
				break;
			}
			case 4: if ( k >= 2 ) { stack[ k - 2 ] += stack[ k - 1 ]; k--; } break;
			case 5: if ( k >= 2 ) { stack[ k - 2 ] -= stack[ k - 1 ]; k--; } break;
			case 6: if ( k >= 2 ) { stack[ k - 2 ] *= stack[ k - 1 ]; k--; } break;
			case 7: if ( k >= 2 ) { stack[ k - 2 ] = stack[ k - 1 ] > 0.0001f ? stack[ k - 2 ] / stack[ k - 1 ] : 0.0f; k--; } break;
			case 8: if ( k >= 1 ) { stack[ k - 1 ] = -stack[ k - 1 ]; } break;
			case 13: if ( k >= 2 ) { stack[ k - 2 ] = Max( stack[ k - 2 ], stack[ k - 1 ] ); k--; } break;
			case 14: if ( k >= 2 ) { stack[ k - 2 ] = Min( stack[ k - 2 ], stack[ k - 1 ] ); k--; } break;
			default: break;		// G-Man's rules use 1..7 only
			}
		}
		if ( k > 0 && r.flex >= 0 && r.flex < flexWeights.Num() ) {
			flexWeights[ r.flex ] = stack[ 0 ];
		}
	}
}

void idHL2GMan::Think( void ) {
	idAnimated::Think();
	if ( controllers.Num() ) {
		for ( int i = 0; i < controllers.Num(); i++ ) {
			controllerValues[ i ] = idMath::ClampFloat( controllers[ i ].min, controllers[ i ].max, 0.0f );
		}
		UpdateScene();
		UpdateFace();
		RunRules();
		renderEntity.hl2FlexWeights = flexWeights.Ptr();
		renderEntity.hl2NumFlexWeights = flexWeights.Num();
	}
	UpdatePose();
	UpdateVisuals();

	// the intro's void: the same renderEntity (its callback builds the frame from the animator) in that world
	if ( introWorld && renderEntity.hModel ) {
		renderEntity.origin = GetPhysics()->GetOrigin();
		renderEntity.axis = GetPhysics()->GetAxis();
		if ( !renderEntity.callback ) {
			renderEntity.callback = idEntity::ModelCallback;
		}
		if ( introDef == -1 ) {
			introDef = introWorld->AddEntityDef( &renderEntity );
		} else {
			introWorld->UpdateEntityDef( introDef, &renderEntity );
		}
	}
}

/*
================
idHL2GMan::LoadScene

<scene>.hl2scene (tools/hl2_scene.py)
================
*/
static void HL2ReadPoints( idLexer &src, idList<idVec2> &out ) {
	const int n = src.ParseInt();
	out.SetNum( n );
	for ( int i = 0; i < n; i++ ) {
		out[ i ].x = src.ParseFloat();
		out[ i ].y = src.ParseFloat();
	}
}

bool idHL2GMan::LoadScene( const char *file ) {
	idLexer src( LEXFL_ALLOWPATHNAMES | LEXFL_NOSTRINGESCAPECHARS | LEXFL_NOSTRINGCONCAT );
	if ( !src.LoadFile( file ) ) {
		gameLocal.Warning( "%s: no scene %s", name.c_str(), file );
		return false;
	}
	scene.Clear();
	gestureJoints.Clear();
	if ( !src.ExpectTokenString( "D3HL2Scene" ) ) {
		return false;
	}
	src.ParseInt();
	idToken token;
	while ( src.ReadToken( &token ) ) {
		sceneEvent_t e;
		e.fired = false;
		e.anim = 0;
		if ( token == "blink" ) {
			e.type = SCENE_BLINK;
			e.start = e.end = src.ParseFloat();
			scene.Append( e );
			continue;
		}
		e.start = src.ParseFloat();
		e.end = src.ParseFloat();
		if ( token == "speak" ) {
			e.type = SCENE_SPEAK;
			src.ReadToken( &token );
			e.a = token;
			src.ReadToken( &token );
			e.b = token;
		} else if ( token == "gesture" ) {
			e.type = SCENE_GESTURE;
			src.ReadToken( &token );
			e.a = token;
			e.anim = animator.GetAnim( token );
			if ( !e.anim ) {
				gameLocal.Warning( "%s: no gesture anim %s", name.c_str(), token.c_str() );
			}
			HL2ReadPoints( src, e.ramp );
		} else if ( token == "flex" ) {
			e.type = SCENE_FLEX;
			HL2ReadPoints( src, e.ramp );
			const int n = src.ParseInt();
			for ( int i = 0; i < n; i++ ) {
				sceneTrack_t t;
				src.ReadToken( &token );
				t.min = src.ParseFloat();
				t.max = src.ParseFloat();
				HL2ReadPoints( src, t.samples );
				HL2ReadPoints( src, t.balance );
				// a plain controller, else a combo of right_ / left_ (the stereo pair, balanced)
				t.controller = Controller( token );
				t.left = -1;
				if ( t.controller < 0 ) {
					t.controller = Controller( va( "right_%s", token.c_str() ) );
					t.left = Controller( va( "left_%s", token.c_str() ) );
				}
				if ( t.controller >= 0 || t.left >= 0 ) {
					e.tracks.Append( t );
				}
			}
		} else if ( token == "lookat" ) {
			e.type = SCENE_LOOKAT;
			HL2ReadPoints( src, e.ramp );
		} else {
			src.Warning( "unknown scene event '%s'", token.c_str() );
			return false;
		}
		scene.Append( e );
	}

	// the joints the gestures move: the ones off identity in any of their frames
	idList<bool> moved;
	moved.SetNum( animator.NumJoints() );
	for ( int i = 0; i < moved.Num(); i++ ) {
		moved[ i ] = false;
	}
	idList<int> index;
	idList<idJointQuat> joints;
	for ( int i = 0; i < scene.Num(); i++ ) {
		if ( scene[ i ].type != SCENE_GESTURE || !scene[ i ].anim ) {
			continue;
		}
		const idMD5Anim *md5 = animator.GetAnim( scene[ i ].anim )->MD5Anim( 0 );
		const int nj = Min( md5->NumJoints(), moved.Num() );
		index.SetNum( md5->NumJoints() );
		joints.SetNum( md5->NumJoints() );
		for ( int j = 0; j < index.Num(); j++ ) {
			index[ j ] = j;
		}
		for ( int f = 0; f < md5->NumFrames(); f++ ) {
			frameBlend_t fb;
			md5->GetFrameBlend( f + 1, fb );
			md5->GetInterpolatedFrame( fb, joints.Ptr(), index.Ptr(), index.Num() );
			for ( int j = 1; j < nj; j++ ) {
				if ( idMath::Fabs( joints[ j ].q.w ) < 0.99999f || joints[ j ].t.LengthSqr() > 1e-6f ) {
					moved[ j ] = true;
				}
			}
		}
	}
	for ( int i = 0; i < moved.Num(); i++ ) {
		if ( moved[ i ] ) {
			gestureJoints.Append( (jointHandle_t)i );
		}
	}
	return true;
}


bool idHL2GMan::PlayScene( const char *file ) {
	if ( !LoadScene( file ) ) {
		return false;
	}
	sceneStart = gameLocal.time;
	return true;
}

void idHL2GMan::Event_Scene( const char *file ) {
	PlayScene( file );
}

/*
================
idHL2GMan::Curve

a choreo curve: its samples, edged by `edge` at 0 and at the event's end (the zero value of an inactive edge),
through a Catmull-Rom (Hermite with finite-difference tangents over the uneven times)
================
*/
static idVec2 HL2CurvePoint( const idList<idVec2> &p, int i, float edge, float duration ) {
	if ( i <= 0 ) {
		return idVec2( 0.0f, edge );
	}
	if ( i > p.Num() ) {
		return idVec2( Max( duration, p.Num() ? p[ p.Num() - 1 ].x : 0.0f ), edge );
	}
	return p[ i - 1 ];
}

float idHL2GMan::Curve( const idList<idVec2> &p, float t, float edge, float duration ) {
	const int n = p.Num() + 2;		// with the two edges
	if ( t <= 0.0f ) {
		return edge;
	}
	int k = 0;
	while ( k < n - 2 && HL2CurvePoint( p, k + 1, edge, duration ).x <= t ) {
		k++;
	}
	const idVec2 p1 = HL2CurvePoint( p, k, edge, duration );
	const idVec2 p2 = HL2CurvePoint( p, k + 1, edge, duration );
	if ( t >= p2.x ) {
		return p2.y;
	}
	const idVec2 p0 = HL2CurvePoint( p, Max( k - 1, 0 ), edge, duration );
	const idVec2 p3 = HL2CurvePoint( p, Min( k + 2, n - 1 ), edge, duration );
	const float dt = p2.x - p1.x;
	if ( dt <= 0.0f ) {
		return p2.y;
	}
	const float s = ( t - p1.x ) / dt;
	const float m1 = ( p2.y - p0.y ) / Max( p2.x - p0.x, 0.0001f ) * dt;
	const float m2 = ( p3.y - p1.y ) / Max( p3.x - p1.x, 0.0001f ) * dt;
	const float s2 = s * s, s3 = s2 * s;
	return ( 2.0f * s3 - 3.0f * s2 + 1.0f ) * p1.y + ( s3 - 2.0f * s2 + s ) * m1
		+ ( -2.0f * s3 + 3.0f * s2 ) * p2.y + ( s3 - s2 ) * m2;
}

// an event's intensity: its ramp from 0 at its start to 0 at its end, 1 without one
float idHL2GMan::Ramp( const idList<idVec2> &p, float t, float duration ) {
	if ( !p.Num() ) {
		return 1.0f;
	}
	return idMath::ClampFloat( 0.0f, 1.0f, Curve( p, t, 0.0f, duration ) );
}

/*
================
idHL2GMan::UpdateScene

CBaseFlex::AddFlexAnimation: each track's value (its 0..1 curve onto min..max) over the controller's setting by the
event's intensity; a combo track's balance shares it between right_ and left_. Lines and blinks start on time.
================
*/
void idHL2GMan::UpdateScene( void ) {
	lookIntensity = 0.0f;
	if ( !sceneStart ) {
		return;
	}
	const float t = MS2SEC( gameLocal.time - sceneStart );
	bool running = false;
	for ( int i = 0; i < scene.Num(); i++ ) {
		sceneEvent_t &e = scene[ i ];
		if ( t < e.start ) {
			running = true;
			continue;
		}
		if ( t <= e.end ) {
			running = true;
		}
		const float lt = t - e.start;
		const float dur = e.end - e.start;
		switch ( e.type ) {
		case SCENE_SPEAK:
			if ( !e.fired ) {
				e.fired = true;
				Say( e.a, e.b );
			}
			break;
		case SCENE_BLINK:
			if ( !e.fired ) {
				e.fired = true;
				blinkStart = gameLocal.time;
				nextBlink = gameLocal.time + 2000 + gameLocal.random.RandomInt( 4000 );
			}
			break;
		case SCENE_FLEX: {
			if ( t > e.end ) {
				break;
			}
			const float scale = Ramp( e.ramp, lt, dur );
			for ( int k = 0; k < e.tracks.Num(); k++ ) {
				const sceneTrack_t &tr = e.tracks[ k ];
				const float zero = tr.max != tr.min ? idMath::ClampFloat( 0.0f, 1.0f, -tr.min / ( tr.max - tr.min ) ) : 0.0f;
				const float frac = idMath::ClampFloat( 0.0f, 1.0f, Curve( tr.samples, lt, zero, dur ) );
				const float value = tr.min + ( tr.max - tr.min ) * frac;
				float right = value, left = value;
				if ( tr.left >= 0 ) {
					const float bal = tr.balance.Num() ? idMath::ClampFloat( 0.0f, 1.0f, Curve( tr.balance, lt, 0.5f, dur ) ) : 0.5f;
					right = value * Min( 1.0f, 2.0f * ( 1.0f - bal ) );
					left = value * Min( 1.0f, 2.0f * bal );
				}
				if ( tr.controller >= 0 ) {
					float &c = controllerValues[ tr.controller ];
					c = c * ( 1.0f - scale ) + right * scale;
				}
				if ( tr.left >= 0 ) {
					float &c = controllerValues[ tr.left ];
					c = c * ( 1.0f - scale ) + left * scale;
				}
			}
			break;
		}
		case SCENE_LOOKAT:
			if ( t <= e.end ) {
				lookIntensity = Max( lookIntensity, Ramp( e.ramp, lt, dur ) );
			}
			break;
		default:
			break;
		}
	}
	if ( !running ) {
		sceneStart = 0;
	}
}

/*
================
idHL2GMan::UpdatePose

the scene's gestures (additive md5anims, each along its event, by its ramp and 0.2 s fades) and the head: the
head_rightleft / head_updown / head_tilt controllers (degrees) plus the look at the player by the lookat event's
intensity, 0.4 of it on the neck and 0.6 on the head, turned in model space; all as JOINTMOD_LOCAL_POST
================
*/
void idHL2GMan::UpdatePose( void ) {
	const int numJoints = animator.NumJoints();
	if ( !numJoints || ( !gestureJoints.Num() && headJoint == INVALID_JOINT ) ) {
		return;
	}
	idList<idMat3> axis;
	idList<idVec3> pos;
	idList<bool> used;
	axis.SetNum( numJoints );
	pos.SetNum( numJoints );
	used.SetNum( numJoints );
	for ( int j = 0; j < numJoints; j++ ) {
		axis[ j ].Identity();
		pos[ j ].Zero();
		used[ j ] = false;
	}
	for ( int i = 0; i < gestureJoints.Num(); i++ ) {
		used[ gestureJoints[ i ] ] = true;		// back to identity when no gesture plays
	}

	const float t = sceneStart ? MS2SEC( gameLocal.time - sceneStart ) : -1.0f;
	idList<int> index;
	idList<idJointQuat> joints;
	for ( int i = 0; i < scene.Num() && t >= 0.0f && ( HL2GMAN_POSE & 1 ); i++ ) {
		const sceneEvent_t &e = scene[ i ];
		if ( e.type != SCENE_GESTURE || !e.anim || t < e.start || t > e.end || e.end <= e.start ) {
			continue;
		}
		const float lt = t - e.start, dur = e.end - e.start;
		const float w = Ramp( e.ramp, lt, dur ) * idMath::ClampFloat( 0.0f, 1.0f, Min( lt, dur - lt ) / 0.2f );
		if ( w <= 0.0f ) {
			continue;
		}
		const idMD5Anim *md5 = animator.GetAnim( e.anim )->MD5Anim( 0 );
		const int nj = Min( md5->NumJoints(), numJoints );
		index.SetNum( md5->NumJoints() );
		joints.SetNum( md5->NumJoints() );
		for ( int j = 0; j < index.Num(); j++ ) {
			index[ j ] = j;
		}
		frameBlend_t fb;
		md5->ConvertTimeToFrame( (int)( lt / dur * md5->Length() ), 1, fb );
		md5->GetInterpolatedFrame( fb, joints.Ptr(), index.Ptr(), index.Num() );
		const idQuat ident( 0.0f, 0.0f, 0.0f, 1.0f );
		for ( int k = 0; k < gestureJoints.Num(); k++ ) {
			const int j = gestureJoints[ k ];
			if ( j >= nj ) {
				continue;
			}
			idQuat q;
			q.Slerp( ident, joints[ j ].q, w );
			axis[ j ] = axis[ j ] * q.ToMat3();		// Doom's row matrices: the earlier gesture first
			pos[ j ] += joints[ j ].t * w;
		}
	}

	// the head
	float yaw = 0.0f, pitch = 0.0f, roll = 0.0f;
	const int crl = Controller( "head_rightleft" ), cud = Controller( "head_updown" ), ctl = Controller( "head_tilt" );
	if ( crl >= 0 ) {
		yaw += controllerValues[ crl ];
	}
	if ( cud >= 0 ) {
		pitch += controllerValues[ cud ];
	}
	if ( ctl >= 0 ) {
		roll += controllerValues[ ctl ];
	}
	idPlayer *player = gameLocal.GetLocalPlayer();
	if ( lookIntensity > 0.0f && ( player || hasLookTarget ) && headJoint != INVALID_JOINT ) {
		idVec3 org;
		idMat3 ax;
		animator.GetJointTransform( headJoint, gameLocal.time, org, ax );
		const idVec3 head = GetPhysics()->GetOrigin() + org * GetPhysics()->GetAxis();
		const idVec3 target = hasLookTarget ? lookTarget : player->GetEyePosition();
		const idAngles look = ( ( target - head ) * GetPhysics()->GetAxis().Transpose() ).ToAngles();
		yaw += idMath::ClampFloat( -70.0f, 70.0f, idMath::AngleNormalize180( look.yaw ) ) * lookIntensity;
		pitch += idMath::ClampFloat( -35.0f, 35.0f, idMath::AngleNormalize180( look.pitch ) ) * lookIntensity;
	}
	const int *parents = animator.ModelDef() ? animator.ModelDef()->JointParents() : NULL;
	if ( !( HL2GMAN_POSE & 2 ) ) {
		yaw = pitch = roll = 0.0f;
	}
	const jointHandle_t turned[ 2 ] = { neckJoint, headJoint };
	const float share[ 2 ] = { 0.4f, 0.6f };
	for ( int k = 0; k < 2; k++ ) {
		const jointHandle_t j = turned[ k ];
		if ( j == INVALID_JOINT || !parents || parents[ j ] < 0 ) {
			continue;
		}
		// final = local * mod * parent must be local * gesture * parent * turn: mod = gesture * parent * turn * parent^T
		idVec3 o;
		idMat3 p;
		animator.GetJointTransform( (jointHandle_t)parents[ j ], gameLocal.time, o, p );
		const idMat3 turn = idAngles( pitch * share[ k ], yaw * share[ k ], roll * share[ k ] ).ToMat3();
		axis[ j ] = axis[ j ] * ( p * turn * p.Transpose() );
		used[ j ] = true;
	}

	for ( int j = 0; j < numJoints; j++ ) {
		if ( used[ j ] ) {
			animator.SetJointAxis( (jointHandle_t)j, JOINTMOD_LOCAL_POST, axis[ j ] );
			animator.SetJointPos( (jointHandle_t)j, JOINTMOD_LOCAL_POST, pos[ j ] );
		}
	}
}
