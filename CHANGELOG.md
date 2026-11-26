# 0.8.5 beta

- Gordon's gameplay body uses native Half-Life 2 Deathmatch animation bones, weapon mounts,
  aim poses and available reload gestures. Doom fist animations and campaign cinematic rigs remain separate.
- Corrected cinematic neck/hand retargeting and HL2 weapon attachments; fixed Recycling's marine substitution
  and Delta 4's deformed body. Reviewed the reported scenes through control handoff.
- Fixed ladder attachment hidden by metal trim and feet catching while descending; checked both movement modes.
- Prevented demon-teleport FX from launching the local player.
- Fixed the clipped audio-log caption and added visible selector-box outlines.
- Guarded the disabled heartbeat sound emitter against a null pointer at low health.

The installer now additionally requires the **current Steam Half-Life 2 Deathmatch**.
Half-Life 2 itself still requires **steam_legacy**. Doom 3 remains the original 1.3.1 version.
Save format is now **5**; saves from 0.8.4 are incompatible.

The experimental HL2 health station is excluded from this release. Discord activity clearing was
verified at IPC level; its visual disappearance still needs confirmation. Complete Source movement,
translations and remaining gameplay work stay tracked in Issues.
