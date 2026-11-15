// D3HL2: G-Man for the intro (docs/INTRO.md): HL2's face on Doom's renderer

#ifndef __GAME_D3HL2_GMAN_H__
#define __GAME_D3HL2_GMAN_H__

#include "Misc.h"

/*
===============================================================================

  idHL2GMan

  An idAnimated with Source's face: its flex controllers (lip sync from a line's phoneme track through
  expressions/phonemes.txt, blinks) run through the model's flex rules (<model>.flexrules, tools/hl2_flex.py) into
  flexdesc weights, which the renderer applies as vertex morphs (renderEntity_t::hl2FlexWeights, <model>.md5flex).
  Script event hl2Say( sound shader, phoneme file ) speaks a line. Not saved: the intro runs once.

  Choreo scenes (a VCD through tools/hl2_scene.py, script event hl2Scene( file )): lines, flex tracks (expressions
  and the head's head_rightleft / head_updown / head_tilt in degrees), look at the player, blinks and gestures, the
  last additive md5anims laid over the animation with JOINTMOD_LOCAL_POST (Source's delta * base).

===============================================================================
*/

class idHL2GMan : public idAnimated {
public:
	CLASS_PROTOTYPE( idHL2GMan );

							idHL2GMan();
							~idHL2GMan();

	void					Spawn( void );
	// not kept in saves: the intro's own, it isn't saved (a map-start autosave held him once and loading it crashed:
	// his face's rules and weights aren't written); Restore removes him
	void					Save( idSaveGame *savefile ) const;
	void					Restore( idRestoreGame *savefile );
	virtual void			Think( void );
	void					Say( const char *shader, const char *phonemeFile );
	bool					PlayScene( const char *file );
	void					SetIntroWorld( idRenderWorld *world );	// drawn there instead (the intro's void), NULL: back
	void					SetLookTarget( const idVec3 &point );	// the scene's "look at player" looks here

private:
	struct controller_t {
		idStr				name;
		float				min, max;
	};
	struct rule_t {
		int					flex;
		idList<int>			op;
		idList<float>		value;
	};
	struct phoneme_t {
		idStr				name;
		float				start, end, volume;
	};
	struct viseme_t {
		idStr				name;
		idList<float>		value;		// per $keys controller
		idList<float>		weight;
	};

	enum { SCENE_SPEAK, SCENE_GESTURE, SCENE_FLEX, SCENE_LOOKAT, SCENE_BLINK };
	struct sceneTrack_t {
		int					controller;			// the track's own, or for a combo the right_ one
		int					left;				// a combo's left_ controller, else -1
		float				min, max;
		idList<idVec2>		samples;			// ( time from the event's start, 0..1 )
		idList<idVec2>		balance;			// a combo's left / right balance
	};
	struct sceneEvent_t {
		int					type;
		float				start, end;
		idStr				a, b;				// speak: sound shader, phonemes
		int					anim;				// gesture: animator anim
		idList<idVec2>		ramp;
		idList<sceneTrack_t> tracks;
		bool				fired;
	};

	idList<controller_t>	controllers;
	idList<rule_t>			rules;
	idList<float>			controllerValues;	// raw, min..max
	idList<float>			flexWeights;		// per flexdesc, what the renderer reads
	idList<int>				visemeKeys;			// $keys -> controller index
	idList<viseme_t>		visemes;
	idList<phoneme_t>		speech;
	int						speechStart;		// game time of the line's start, 0 when silent
	int						blinkStart, nextBlink;

	idRenderWorld *			introWorld;
	qhandle_t				introDef;
	idVec3					lookTarget;
	bool					hasLookTarget;
	idList<sceneEvent_t>	scene;
	int						sceneStart;			// game time, 0 when no scene runs
	float					lookIntensity;
	idList<jointHandle_t>	gestureJoints;		// the joints the scene's gestures move
	jointHandle_t			headJoint, neckJoint;

	bool					LoadRules( const char *file );
	bool					LoadVisemes( const char *file );
	bool					LoadPhonemes( const char *file );
	int						Controller( const char *name ) const;
	void					SetController( int c, float normalized );
	void					UpdateFace( void );
	void					RunRules( void );
	bool					LoadScene( const char *file );
	static float			Curve( const idList<idVec2> &points, float t, float edge, float duration );
	static float			Ramp( const idList<idVec2> &points, float t, float duration );
	void					UpdateScene( void );
	void					UpdatePose( void );
	void					Event_Scene( const char *file );

	void					Event_Say( const char *shader, const char *phonemeFile );
};

#endif /* !__GAME_D3HL2_GMAN_H__ */
