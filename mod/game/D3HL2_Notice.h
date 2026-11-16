// D3HL2: the HUD's notice box (hud.gui HL2Notice, tools/build_hud.py) sized to its text

#ifndef __GAME_D3HL2_NOTICE_H__
#define __GAME_D3HL2_NOTICE_H__

class idUserInterface;

// sets the gui state var to text and "hl2n_h" to the box height that shows all of it (up to HL2_NOTICE_MAX_LINES lines);
// textTop: where the text starts in the box (34 for an objective under its title, 22 for a tip)
void HL2SetNoticeText( idUserInterface *hud, const char *var, const char *text, int textTop );

#endif /* !__GAME_D3HL2_NOTICE_H__ */
