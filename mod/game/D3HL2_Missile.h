// D3HL2: Half-Life 2 RPG missile (server/hl2/weapon_rpg.cpp CMissile)

#ifndef __GAME_D3HL2_MISSILE_H__
#define __GAME_D3HL2_MISSILE_H__

#include "Projectile.h"

/*
===============================================================================

  idHL2Missile

  Leaves slowly and falls ("launch_speed" forward + "launch_up", "launch_gravity"), silent and dark; ignites
  after "ignite_time" (IgniteThink: "model_ignite" with the flame, snd_ignite looping, "smoke_ignite", the
  def's light, "ignite_flash" on the shooter's screen, "speed" along the launch direction), then follows the owner's RPG laser dot
  while it is on (SeekThink: blend "homing" of the direction to the dot into the flight direction every
  server tick (0.015 s); close to the shooter it chases the laser line instead of the dot, ComputeActualDotPosition).

===============================================================================
*/

class idHL2Missile : public idProjectile {
public:
	CLASS_PROTOTYPE( idHL2Missile );

							idHL2Missile( void );

	void					Spawn( void );
	void					Save( idSaveGame *savefile ) const;
	void					Restore( idRestoreGame *savefile );

	virtual void			Think( void );
	// still in the air (an exploded projectile lingers a while for its smoke and sound)
	bool					IsFlying( void ) const { return state == CREATED || state == LAUNCHED; }
	virtual void			Launch( const idVec3 &start, const idVec3 &dir, const idVec3 &pushVelocity, const float timeSinceFire = 0.0f, const float launchPower = 1.0f, const float dmgPower = 1.0f );
	// Doom projectile models point along their z axis: the axis for a model flying along dir
	static idMat3			ModelAxis( const idVec3 &dir );

private:
	idVec3					launchDir;
	int						launchTime;
	bool					ignited;
	float					igniteTime;
	float					speed;
	float					homing;
	idVec3					igniteLightRadius;		// the def's light, off until ignition

	void					Ignite( void );
	bool					SeekPos( idVec3 &out ) const;
};

#endif /* !__GAME_D3HL2_MISSILE_H__ */
