// D3HL2: Half-Life 2 gravity gun (server/hl2/weapon_physcannon.cpp CWeaponPhysCannon + CGrabController)

#ifndef __GAME_D3HL2_GRAVITYGUN_H__
#define __GAME_D3HL2_GRAVITYGUN_H__

class idPlayer;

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

private:
	idEntityPtr<idEntity>	held;
	int						heldBody;		// clip model / AF body id
	float					holdDistance;
	idVec3					effectPos;
	idEntityPtr<idEntity>	pullItem;		// the pickup being pulled in (not saved: the pull ends with the button)
	int						pullTime;		// last frame it was pulled

	idEntity *				FindTarget( idPlayer *player, trace_t &tr, float range ) const;
	bool					CanPickup( idEntity *ent ) const;
	static bool				IsItem( idEntity *ent );
	static float			EntityMass( idEntity *ent );
};

#endif /* !__GAME_D3HL2_GRAVITYGUN_H__ */
