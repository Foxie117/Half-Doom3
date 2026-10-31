// D3HL2: Half-Life 2 crossbow bolt (server/hl2/weapon_crossbow.cpp CCrossbowBolt, client/c_stickybolt.cpp)

#ifndef __GAME_D3HL2_CROSSBOWBOLT_H__
#define __GAME_D3HL2_CROSSBOWBOLT_H__

#include "Projectile.h"

/*
===============================================================================

  idHL2CrossbowBolt

  BoltTouch: on the world the bolt glances off at a shallow angle (hitDot < 0.5: 3/4 speed, full gravity) and
  otherwise stays in the wall for "stuck_time". In a body it does its damage and goes; a wall within 128 units
  behind the hit gets the bolt ("pin_time"), and a body it killed is drawn to it (BoltImpact, StickRagdollNow).

===============================================================================
*/

class idHL2CrossbowBolt : public idProjectile {
public:
	CLASS_PROTOTYPE( idHL2CrossbowBolt );

							idHL2CrossbowBolt( void );

	void					Save( idSaveGame *savefile ) const;
	void					Restore( idRestoreGame *savefile );

	virtual void			Think( void );
	virtual bool			Collide( const trace_t &collision, const idVec3 &velocity );

private:
	bool					reflectPending;			// the new velocity waits for the physics to end its bounce
	idVec3					reflectVelocity;

	void					Stick( const idVec3 &wall, const idVec3 &dir, float seconds );
	void					Pin( idActor *actor, const idVec3 &point, const idVec3 &dir );
};

#endif /* !__GAME_D3HL2_CROSSBOWBOLT_H__ */
