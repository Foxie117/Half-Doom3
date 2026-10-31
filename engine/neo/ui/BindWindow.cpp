/*
===========================================================================

Doom 3 GPL Source Code
Copyright (C) 1999-2011 id Software LLC, a ZeniMax Media company.

This file is part of the Doom 3 GPL Source Code ("Doom 3 Source Code").

Doom 3 Source Code is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

Doom 3 Source Code is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Doom 3 Source Code.  If not, see <http://www.gnu.org/licenses/>.

In addition, the Doom 3 Source Code is also subject to certain additional terms. You should have received a copy of these additional terms immediately following the terms and conditions of the GNU General Public License which accompanied the Doom 3 Source Code.  If not, please request a copy in writing from id Software at the address below.

If you have questions concerning this license or the applicable additional terms, you may contact in writing id Software LLC, c/o ZeniMax Media Inc., Suite 120, Rockville, Maryland 20850 USA.

===========================================================================
*/

#include "sys/platform.h"
#include "idlib/LangDict.h"
#include "framework/KeyInput.h"
#include "ui/DeviceContext.h"
#include "ui/Window.h"
#include "ui/UserInterfaceLocal.h"

#include "ui/BindWindow.h"

void idBindWindow::CommonInit() {
	bindName = "";
	waitingOnKey = false;
	hl2Row = -1;
	hl2LastClick = 0;
}

bool idBindWindow::ParseInternalVar(const char *_name, idParser *src) {
	if (idStr::Icmp(_name, "hl2Row") == 0) {
		hl2Row = src->ParseInt();
		return true;
	}
	return idWindow::ParseInternalVar(_name, src);
}

// D3HL2: 1 = take the next key, 2 = clear
void idBindWindow::HL2Command(int cmd) {
	if (cmd == 1) {
		waitingOnKey = true;
		gui->SetBindHandler(this);
	} else if (cmd == 2) {
		idKeyInput::UnbindBinding(bindName.GetName());
		gui->SetKeyBindingNames();
	}
}

idBindWindow::idBindWindow(idDeviceContext *d, idUserInterfaceLocal *g) : idWindow(d, g) {
	dc = d;
	gui = g;
	CommonInit();
}

idBindWindow::idBindWindow(idUserInterfaceLocal *g) : idWindow(g) {
	gui = g;
	CommonInit();
}

idBindWindow::~idBindWindow() {

}


const char *idBindWindow::HandleEvent(const sysEvent_t *event, bool *updateVisuals) {
	static char ret[ 256 ];

	if (!(event->evType == SE_KEY && event->evValue2)) {
		return "";
	}

	int key = event->evValue;

	if (waitingOnKey) {
		waitingOnKey = false;
		if (hl2Row >= 0) {
			// D3HL2: as HL2, Esc cancels and an action has one key
			if (key == K_ESCAPE) {
				return "";
			}
			idKeyInput::UnbindBinding(bindName.GetName());
			idStr::snPrintf( ret, sizeof( ret ), "bind %i \"%s\"", key, bindName.GetName());
			return ret;
		}
		if (key == K_ESCAPE) {
			idStr::snPrintf( ret, sizeof( ret ), "clearbind \"%s\"", bindName.GetName());
		} else {
			idStr::snPrintf( ret, sizeof( ret ), "bind %i \"%s\"", key, bindName.GetName());
		}
		return ret;
	} else if (hl2Row >= 0) {
		bool selected = gui->State().GetInt("kb_sel", "-1") == hl2Row;
		if (key == K_MOUSE1) {
			int now = Sys_Milliseconds();
			gui->GetStateDict()->SetInt("kb_sel", hl2Row);
			if (selected && now - hl2LastClick < 400) {
				HL2Command(1);
				now = 0;
			}
			hl2LastClick = now;
		} else if (selected && (key == K_ENTER || key == K_KP_ENTER)) {
			HL2Command(1);
		} else if (selected && (key == K_BACKSPACE || key == K_DEL)) {
			HL2Command(2);
		}
	} else {
		if (key == K_MOUSE1) {
			waitingOnKey = true;
			gui->SetBindHandler(this);
			return "";
		}
	}

	return "";
}

idWinVar *idBindWindow::GetWinVarByName(const char *_name, bool fixup, drawWin_t** owner) {

	if (idStr::Icmp(_name, "bind") == 0) {
		return &bindName;
	}

	return idWindow::GetWinVarByName(_name, fixup,owner);
}

void idBindWindow::PostParse() {
	idWindow::PostParse();
	bindName.SetGuiInfo( gui->GetStateDict(), bindName );
	bindName.Update();
	//bindName = state.GetString("bind");
	flags |= (WIN_HOLDCAPTURE | WIN_CANFOCUS);
}

void idBindWindow::Draw(int time, float x, float y) {
	idVec4 color = foreColor;

	// D3HL2: the Set Key / Clear Key buttons of the HL2 key list
	if ( hl2Row >= 0 ) {
		int cmd = gui->State().GetInt( "kb_cmd" );
		if ( cmd && gui->State().GetInt( "kb_sel", "-1" ) == hl2Row ) {
			gui->GetStateDict()->SetInt( "kb_cmd", 0 );
			HL2Command( cmd );
		}
	}

	idStr str;
	if ( waitingOnKey ) {
		str = common->GetLanguageDict()->GetString( "#str_07000" );
	} else if ( bindName.Length() ) {
		str = bindName.c_str();
		if ( hl2Row >= 0 ) {
			str.ToUpper();		// HL2 shows W, not w
			str.Replace( " OR ", ", " );
		}
	} else {
		str = common->GetLanguageDict()->GetString( "#str_07001" );
	}

	if ( waitingOnKey || ( hover && !noEvents && Contains(gui->CursorX(), gui->CursorY()) ) ) {
		color = hoverColor;
	} else {
		hover = false;
	}

	dc->DrawText(str, textScale, textAlign, color, textRect, false, -1);
}

void idBindWindow::Activate( bool activate, idStr &act ) {
	idWindow::Activate( activate, act );
	bindName.Update();
}
