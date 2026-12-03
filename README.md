<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="installer/art/logo-dark.svg">
    <img src="installer/art/logo.svg" alt="Half-Doom 3" width="640">
  </picture>
</p>

Doom 3 played with Half-Life 2's weapons, HUD, suit, menus and game feel. An unofficial fan project.

No file of either game is in this repository or in the installer. The installer reads your own copies of the source
games and builds the mod on your computer. The one exception is Gordon Freeman's body, a community model shipped in
`thirdparty/freeman` with its authors' credits (see below).

> **This is giga vibe-code.** Nearly everything here was written by an AI (Claude) under the direction of one person.
> There is no guarantee of quality, no support, and it may never be developed further. Expect bugs. Back up your saves.

## What you need

| Game | Exact version |
|---|---|
| **Doom 3** | The original 2004 game, patch **1.3.1** (`base\pak000.pk4` to `pak008.pk4`). **DOOM 3: BFG Edition and DOOM 3 (2019) do not work.** |
| **Half-Life 2 Deathmatch** | Current Steam version (not `steam_legacy`). Required for third-person player animations and weapon mounts. |
| **Half-Life 2** | Current Steam version (normal/public branch). The older `steam_legacy` assets remain compatible. |

Version 1.0 supports normal Steam Half-Life 2; no beta branch is required.

Windows 10 or 11, 64-bit, and about 2.2 GB of disk space, plus temporary space during conversion. The install folder holds everything and can be moved. Saves and settings stay in `userdata` inside it.

## Install

1. Download `HalfDoom3-Setup.exe` from Releases.
2. Run it and check the Doom 3, Half-Life 2 and Half-Life 2 Deathmatch folders.
3. Choose an install folder and press **Install**. It takes about a minute.
4. Press **Play**, or start `HalfDoom3.exe` in that folder or the desktop shortcut.

All source games are only read. The install folder is complete: Doom 3's data is copied into it, so you can move it anywhere.
Saves, settings and logs are in the `userdata` folder inside it and move along with it. Keep it somewhere you can write to,
not `Program Files`. To uninstall, delete the install folder; this removes your saves too.

Windows SmartScreen may warn about the installer because it is not signed.

## Status

**Version 1.0.** See [Issues](../../issues) for known limitations and remaining checks.

- All HL2 weapons with their alternate fire, including the gravity gun, on HL2's models, sounds and numbers;
  the gravity gun pulls Doom's pickups in as physics objects and throws monster shots back; from Hell on it is
  supercharged, as in the Citadel
- HL2's muzzle flashes, crossbow charger, and the AR2 ball's electric dissolve
- HL2 HUD, weapon selector, crosshair, damage indicators, pickup history, console, main and pause menus
- HEV suit: aux power, sprint, flashlight, voice; HL2-style death and quick reload
- HL2's movement, with a setting to switch back to Doom's
- HL2's HEV arms as a model on Doom's fists, PDA and Soul Cube animations; Doom's arms and fists until the suit, crowbar with it
- Gordon Freeman instead of Doom's marine in the cutscenes and in mirrors: in a lab coat on Mars City before the
  suit, in the HEV after it, holding HL2's weapons; gameplay uses native HL2DM animations and mounts,
  while Doom campaign cinematic rigs and fist animations remain separate
- PDA redrawn in the look of the old Steam client
- Fullscreen, windowed and borderless window display modes
- Credits in the main menu
- Optional launcher (HalfDoom3Launcher.exe): graphics settings shared with the game's own Options
- Doom 3's pickups in the world keep their look but give HL2 items; health stations stay Doom's

Doom's monsters, levels and story are unchanged. Weapon damage is scaled for Doom's monsters;
this is not a full port of Source movement or a guarantee of identical HL2 behaviour.

Version 1.0 retains save format 5 from 0.8.5; saves from 0.8.4 are incompatible.
Saves don't carry over between versions that change the save format: older saves are listed in red and don't load.

## Build from source

Needs Visual Studio 2019, CMake, the [dhewm3 Windows libraries](https://github.com/dhewm/dhewm3-libs) and Python with
`pyinstaller`, `numpy`, `pillow` and `imageio-ffmpeg`.

```powershell
installer\build_setup.ps1 -Libs <dhewm3-libs>\x86_64-w64-mingw32
```

The result is `dist\HalfDoom3-Setup.exe`.

| Folder | Contents |
|---|---|
| `engine/` | Fork of [dhewm3](https://github.com/dhewm/dhewm3) 1.5.5 |
| `mod/` | Game code, based on the Doom 3 GPL source |
| `tools/` | Python converters that build the mod from your game files |
| `data/` | Scripts and definitions written for the mod |
| `installer/` | Setup program |
| `thirdparty/` | Others' work the mod is built with, each with its `CREDITS.txt` (Gordon's model) |

## Licence and credits

The code is under the **GNU GPL v3 with id Software's additional terms**: see [LICENSE](LICENSE) and
[engine/README.md](engine/README.md).

Doom 3 is a trademark of id Software / ZeniMax. Half-Life 2 is a trademark of Valve. This project is not affiliated with or
endorsed by id Software, ZeniMax, Bethesda or Valve. You must own the source games.

Gordon Freeman's model: [Enhanced Survivor Gordon Freeman](https://steamcommunity.com/sharedfiles/filedetails/?id=155216268)
by Sirgibsalot, with the addon's own credits: Valve and Taito (base model and textures), Gordon Freakman (rebuilt
head and glasses), Marphy Black (original release), Romka (HEV suit), Dark Interval Mod (HEV MK5 helmet), Crowbar
Collective (Black Mesa HEV and scientist bodies). These files are not under this project's licence; they belong to
their authors (`thirdparty/freeman/CREDITS.txt`).

Thanks to the [dhewm3](https://github.com/dhewm/dhewm3) developers. The installer includes [FFmpeg](https://ffmpeg.org)
(GPL), SDL2, OpenAL Soft and libcurl.
