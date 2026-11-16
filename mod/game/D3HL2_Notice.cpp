/*
D3HL2: the HUD's notice box (objectives, tips) grows with its text (user 2026-11-16: a long objective was cut at one
line). The gui can't measure text, so the game wraps it as idDeviceContext::DrawText does (word wrap at the text
rect's width, a line every MaxCharHeight + 5) with the HUD font's own glyph widths (fonts/<sys_lang>/hl2verdana at
textscale 0.1875, the small size), and hands the box height to the gui ("gui::hl2n_h"). Six lines at most: longer
text is cut there rather than covering the screen.
*/

#include "sys/platform.h"
#include "idlib/LangDict.h"
#include "renderer/RenderSystem.h"
#include "ui/UserInterface.h"
#include "Game_local.h"
#include "D3HL2_Notice.h"

static const float	HL2_NOTICE_SCALE = 0.1875f;		// TALL_TEXT 9 / 48, tools/build_hud.py
// the text rect is 300 wide; the window's insets wrap a little sooner (measured: a 6-line text counted 5 at 300), so
// lines are counted at less: a box a line too tall at worst, never cut
static const float	HL2_NOTICE_TEXT_W = 290.0f;
static const int	HL2_NOTICE_MIN_H = 52;			// the box of a one-line notice
static const int	HL2_NOTICE_MAX_LINES = 6;
static const int	HL2_NOTICE_BOTTOM = 9;			// below the last line's baseline: descenders and the box's edge

static fontInfoEx_t	hl2NoticeFont;
static bool			hl2NoticeFontLoaded = false;

static const fontInfo_t *HL2NoticeFont( float &useScale, float &lineSkip ) {
	if ( !hl2NoticeFontLoaded ) {
		memset( &hl2NoticeFont, 0, sizeof( hl2NoticeFont ) );
		hl2NoticeFontLoaded = renderSystem->RegisterFont( va( "fonts/%s/hl2verdana", cvarSystem->GetCVarString( "sys_lang" ) ), hl2NoticeFont ) ||
			renderSystem->RegisterFont( "fonts/english/hl2verdana", hl2NoticeFont );
		if ( !hl2NoticeFontLoaded ) {
			return NULL;
		}
	}
	// idDeviceContext::SetFontByScale: up to gui_smallFontLimit (0.30) the small font
	const fontInfo_t *font = &hl2NoticeFont.fontInfoSmall;
	int maxHeight = hl2NoticeFont.maxHeightSmall;
	if ( HL2_NOTICE_SCALE > cvarSystem->GetCVarFloat( "gui_smallFontLimit" ) ) {
		font = &hl2NoticeFont.fontInfoMedium;
		maxHeight = hl2NoticeFont.maxHeightMedium;
	}
	useScale = HL2_NOTICE_SCALE * font->glyphScale;
	lineSkip = (float)idMath::FtoiFast( maxHeight * useScale );
	return font;
}

static float HL2NoticeWidth( const fontInfo_t *font, float useScale, const char *s, int len ) {
	float w = 0.0f;
	for ( int i = 0; i < len; i++ ) {
		if ( idStr::IsColor( s + i ) ) {
			i++;
			continue;
		}
		w += font->glyphs[ (unsigned char)s[ i ] ].xSkip;
	}
	return w * useScale;
}

// lines as DrawText wraps them: a line breaks at its last space once the next character would pass the width
static int HL2NoticeLines( const char *text, const fontInfo_t *font, float useScale ) {
	int lines = 1;
	float lineW = 0.0f;
	const float spaceW = HL2NoticeWidth( font, useScale, " ", 1 );
	const char *p = text;
	while ( *p ) {
		if ( *p == '\n' ) {
			lines++;
			lineW = 0.0f;
			p++;
			continue;
		}
		if ( *p == ' ' || *p == '\t' || *p == '\r' ) {
			p++;
			continue;
		}
		const char *start = p;
		while ( *p && *p != ' ' && *p != '\t' && *p != '\n' && *p != '\r' ) {
			p++;
		}
		const float w = HL2NoticeWidth( font, useScale, start, (int)( p - start ) );
		if ( lineW > 0.0f && lineW + spaceW + w > HL2_NOTICE_TEXT_W ) {
			lines++;
			lineW = 0.0f;
		}
		lineW += ( lineW > 0.0f ? spaceW : 0.0f ) + w;
		while ( lineW > HL2_NOTICE_TEXT_W ) {		// a word longer than the line breaks inside
			lines++;
			lineW -= HL2_NOTICE_TEXT_W;
		}
	}
	return lines;
}

void HL2SetNoticeText( idUserInterface *hud, const char *var, const char *text, int textTop ) {
	if ( !hud ) {
		return;
	}
	if ( !text ) {
		text = "";
	}
	hud->SetStateString( var, text );
	idStr shown = common->GetLanguageDict()->GetString( text );	// "#str_" ids as the gui shows them
	float useScale = 1.0f, lineSkip = 12.0f;
	const fontInfo_t *font = HL2NoticeFont( useScale, lineSkip );
	int height = HL2_NOTICE_MIN_H;
	if ( font && shown.Length() ) {
		const int lines = Min( HL2NoticeLines( shown, font, useScale ), HL2_NOTICE_MAX_LINES );
		// the first baseline lineSkip under the text's top, then lineSkip + 5 a line (DrawText)
		height = Max( HL2_NOTICE_MIN_H, textTop + idMath::FtoiFast( lineSkip + ( lines - 1 ) * ( lineSkip + 5.0f ) ) + HL2_NOTICE_BOTTOM );
	}
	hud->SetStateInt( "hl2n_h", height );
}
