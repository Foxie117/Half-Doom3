// D3HL2: Half-Life 2 gravity gun (server/hl2/weapon_physcannon.cpp CWeaponPhysCannon + CGrabController)

#ifndef __GAME_D3HL2_GRAVITYGUN_H__
#define __GAME_D3HL2_GRAVITYGUN_H__

#include "idlib/math/Quat.h"

class idPlayer;
class idWeapon;

/*
===============================================================================

  idHL2GravityGun

  Owned by idWeapon, driven by the weapon script (weapon_hl2_physcannon.script).
  Primary: throw the held object (LaunchObject) or punt the one in front (PuntVPhysics / PuntNonVPhysics).
  Secondary: pick up within 250 units, pull from up to 1000 (FindObject), or drop what is held.
  The held object is driven toward a point in front of the eyes every frame (the grab controller), and
  dropped if it gets stuck far from it.

===============================================================================
*/

class idHL2GravityGun {
public:
	enum {
		PRIMARY_DRYFIRE = 0,
		PRIMARY_PUNTED,
		PRIMARY_LAUNCHED
	};
	enum {
		SECONDARY_NOTHING = 0,
		SECONDARY_PULLING,
		SECONDARY_PICKED_UP,
		SECONDARY_DROPPED,
		SECONDARY_TOO_HEAVY,
		SECONDARY_ITEM_PULLING,		// D3HL2: a Doom pickup flying in (the hold loop plays)
		SECONDARY_ITEM_TAKEN,		// it reached the player and was taken
		SECONDARY_ITEM_LEFT			// unused
	};

							idHL2GravityGun( void );

	void					Save( idSaveGame *savefile ) const;
	void					Restore( idRestoreGame *savefile );

	int						Primary( idPlayer *player );
	int						Secondary( idPlayer *player );
	void					Drop( void );
	bool					Holding( void ) const { return held.GetEntity() != NULL; }
	// where the last punt or launch went (DoEffectLaunch's end point)
	const idVec3 &			EffectPos( void ) const { return effectPos; }
	void					Update( idPlayer *player );
	void					UpdateClaws( idPlayer *player, idWeapon *weapon );
	void					ClawsAfterPrimary( int result );
	void					ClawsAfterSecondary( int result );
	void					SetMega( bool on ) { mega = on; }		// weapon_hl2_superphyscannon ("hl2_mega")
	void					UpdateBoogie( void );

private:
	idEntityPtr<idEntity>	held;
	int						heldBody;		// clip model / AF body id
	float					holdDistance;
	idMat3					heldAxisPlayer;	// m_attachedAnglesPlayerSpace: the object's axis relative to the player's yaw
	bool					heldAxisValid;	// not saved: taken again from the object after a load
	idVec3					effectPos;
	bool					mega;			// IsMegaPhysCannon (not saved: set by the weapon every frame)
	idEntityPtr<idEntity>	pullItem;		// the pickup being pulled in (not saved: the pull ends with the button)
	int						pullTime;		// last frame it was pulled
	// a map ragdoll (Doom's env_ragdoll bodies: no monster, so not idAI::HL2Boogie) shaken after a supercharged punt
	// or throw; not saved, it lasts 3 s
	idEntityPtr<idEntity>	boogieEnt;
	int						boogieStart;
	int						boogieEnd;
	int						boogieNext;
	void					Boogie( idEntity *ent );

	// the claws (OpenElements / CloseElements, the "active" pose parameter); not saved, they settle in a moment
	enum { CLAWS_NONE, CLAWS_OPEN, CLAWS_CLOSED };
	static const int		MAX_CLAW_JOINTS = 8;
	float					clawPos;		// m_flElementPosition: 0 shut .. 1 open
	float					clawDest;
	bool					clawsOpen;
	int						clawChange;		// m_nChangeState, applied at clawDebounce
	int						clawDebounce;
	int						clawSuppress;	// m_flCheckSuppressTime
	bool					wasHolding;
	const void *			clawModel;		// the model the joint poses below were read from
	int						numClawJoints;
	jointHandle_t			clawJoints[ MAX_CLAW_JOINTS ];
	idQuat					clawShutQ[ MAX_CLAW_JOINTS ];
	idVec3					clawShutT[ MAX_CLAW_JOINTS ];
	idQuat					clawOpenQ[ MAX_CLAW_JOINTS ];
	idVec3					clawOpenT[ MAX_CLAW_JOINTS ];

	void					OpenClaws( idWeapon *weapon );
	void					CloseClaws( idWeapon *weapon );
	bool					ReadClawPoses( idWeapon *weapon );

	idEntity *				FindTarget( idPlayer *player, trace_t &tr, float range ) const;
	float					Range( void ) const;
	bool					MegaTakes( idEntity *ent ) const;
	idEntity *				MegaKill( idPlayer *player, idEntity *ent, const idVec3 &dir );
	void					PuntRagdoll( idEntity *ent, idVec3 forward );
	bool					CanPickup( idEntity *ent ) const;
	static bool				IsFlesh( idEntity *ent );
	static bool				IsItem( idEntity *ent );
	static float			EntityMass( idEntity *ent );
};

#endif /* !__GAME_D3HL2_GRAVITYGUN_H__ */
