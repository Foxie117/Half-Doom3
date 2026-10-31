// D3HL2: Half-Life 2 AR2 energy ball (server/hl2/prop_combine_ball.cpp CPropCombineBall)

#ifndef __GAME_D3HL2_COMBINEBALL_H__
#define __GAME_D3HL2_COMBINEBALL_H__

#include "Projectile.h"

/*
===============================================================================

  idHL2CombineBall

  The player's ball (CreateCombineBall, weapon launched): flies at a fixed speed for its "fuse" and then
  explodes. A living monster it touches is dissolved (OnHitEntity -> DissolveEntity: killed outright; Doom
  burns the body away from the hit on, and the body floats on "dissolve_gravity"); bosses
  (monster_boss_*, or "hl2_ball_explode" on the monster) make it explode instead, as striders and hunters do.
  It bounces off everything without slowing (VPhysicsCollision), and a world bounce (at most every 0.25 s)
  steers it at an enemy (DeflectTowardEnemy): before its first kill one within 15 degrees of the new
  direction along 2048 units, after it the nearest in front within 512. The model's z axis follows the
  flight, so the motion blur halos of the sprite model trail behind it.

===============================================================================
*/

class idHL2CombineBall : public idProjectile {
public:
	CLASS_PROTOTYPE( idHL2CombineBall );

							idHL2CombineBall( void );

	void					Spawn( void );
	void					Save( idSaveGame *savefile ) const;
	void					Restore( idRestoreGame *savefile );

	virtual void			Think( void );
	virtual bool			Collide( const trace_t &collision, const idVec3 &velocity );

private:
	float					speed;
	bool					struckEntity;			// m_bStruckEntity: killed something
	int						lastBounceTime;
	bool					deflectPending;			// steer once the physics has bounced

	void					Dissolve( idActor *actor, const trace_t &collision, const idVec3 &dir );
	void					Deflect( void );
	bool					IsAttractiveTarget( idActor *actor ) const;
};

#endif /* !__GAME_D3HL2_COMBINEBALL_H__ */
