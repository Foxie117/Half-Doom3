"""Build the HL2-style intro's assets (docs/INTRO.md).

Usage: build_intro.py <hl2 game dir> <mod dir>

Writes
  sound/hl2/music/hl2_intro.ogg            Trainride.intro (music/HL2_intro.mp3), stereo Vorbis
  sound/hl2/ambient/energy/whiteflash.wav  Intro.fadebuzz, the white flash
  sound/hl2_intro.sndshd                   their shaders and G-Man's lines, all global (not placed in the world)
  glprogs/hl2_intro_mode<0..6>.vfp         IntroScreenSpaceEffect's blend modes: texture 0 the second view ("scene"),
                                           texture 1 G-Man's ("gman"), the pass's alpha the vertex colour's
  materials/hl2_intro.mtr                  hl2/intro_mode<n>: a full-screen pass of the mode, added (src alpha, one),
                                           over the captures _hl2introScene / _hl2introGMan (idHL2Intro::Draw)
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import port_sounds  # noqa: E402
import port_viewmodels  # noqa: E402

LINES = ['riseshine', '02', '03', '04']

# the pass's colour and alpha from renderSystem->SetColor through the material's vertexParm 0 (parm0..3): the GUI's
# DrawStretchPic leaves its vertex colours unset (idGuiModel), so vertex.color was stack garbage, the passes as dark
# as it happened to be ("a darkening filter that comes and goes", user 2026-11-14)
VP = """!!ARBvp1.0
OPTION ARB_position_invariant;
MOV result.texcoord[0], vertex.texcoord[0];
MOV result.color, program.local[0];
END
"""

# lum = mean of r g b; S scene, G gman, R the result (xyz); built by tools/build_intro.py
MODES = {
    0: """# 0: ( 1 - lum( scene ) ) * gman
DP3 L.x, S, THIRD;
SUB L.x, 1.0, L.x;
MUL R.xyz, G, L.x;
""",
    1: """# 1: lum( gman ) < 0.3 ? 1 - gman : ( 1 - gman ) * scene
DP3 L.x, G, THIRD;
SUB T.xyz, 1.0, G;
MUL R.xyz, T, S;
SUB L.y, L.x, 0.3;
CMP R.xyz, L.y, T, R;
""",
    2: """# 2: min( lum( gman ), scene )
DP3 L.x, G, THIRD;
MIN R.xyz, L.x, S;
""",
    3: """# 3: blend = min( lum / 0.4, ( 1 - lum ) / 0.3, 1 ) of gman; grey gman * ( 1 - blend ) + scene * blend; the scene
# brightened (SCENE_GAIN): HL2's are pale (the Citadel's fog), Doom's dark, so his middle tones went dark
MUL_SAT S.xyz, S, SCENE_GAIN;
DP3 L.x, G, THIRD;
MUL L.y, L.x, 2.5;
SUB L.z, 1.0, L.x;
MUL L.z, L.z, 3.3333333;
MIN L.y, L.y, L.z;
MIN_SAT L.y, L.y, 1.0;
LRP R.xyz, L.y, S, L.x;
""",
    4: """# 4: as 3 with gman in colour
MUL_SAT S.xyz, S, SCENE_GAIN;
DP3 L.x, G, THIRD;
MUL L.y, L.x, 2.5;
SUB L.z, 1.0, L.x;
MUL L.z, L.z, 3.3333333;
MIN L.y, L.y, L.z;
MIN_SAT L.y, L.y, 1.0;
LRP R.xyz, L.y, S, G;
""",
    5: """# 5: scene.r > 0 ? scene : gman with contrast (HSV v *= 1 + b, s *= 1 - b, b = v - 0.5; per channel
# c' = v' ( 1 - ( 1 - b ) ( 1 - c / v ) ), the same without the HSV round trip)
MAX L.x, G.x, G.y;
MAX L.x, L.x, G.z;
MAX L.w, L.x, 0.0001;
RCP L.y, L.w;
SUB L.z, L.x, 0.5;
MAD T.xyz, -G, L.y, 1.0;
SUB L.w, 1.0, L.z;
MAD T.xyz, -T, L.w, 1.0;
MAD L.w, L.x, L.z, L.x;
MUL T.xyz, T, L.w;
MOV_SAT T.xyz, T;
CMP R.xyz, -S.x, S, T;
""",
    6: """# 6: scene + gman
ADD R.xyz, S, G;
""",
}

FP = """!!ARBfp1.0
# nodhewm3gammahack: the captures are already gamma corrected
OPTION ARB_precision_hint_fastest;
PARAM THIRD = { 0.3333333, 0.3333333, 0.3333333, 0 };
PARAM SCENE_GAIN = { 1.8, 1.8, 1.8, 1 };
TEMP S, G, R, L, T;
TEX S, fragment.texcoord[0], texture[0], 2D;
TEX G, fragment.texcoord[0], texture[1], 2D;
%s
MOV_SAT result.color.xyz, R;
MOV result.color.w, fragment.color.w;
END
"""


def streak(path):
    from PIL import Image
    w, h = 64, 16
    im = Image.new('RGBA', (w, h))
    for x in range(w):
        along = (x / (w - 1)) ** 1.5                      # s 0 the tail, 1 the head
        for y in range(h):
            across = 1.0 - abs((y + 0.5) / h * 2.0 - 1.0)
            a = along * min(1.0, across * 1.6) ** 1.5
            im.putpixel((x, y), (255, 255, 255, int(round(255 * a))))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='\n') as f:
        f.write(text)


def main(game_dir, mod):
    vpks = port_viewmodels.Vpks(game_dir)
    ffmpeg = os.environ.get('D3HL2_FFMPEG', 'ffmpeg')

    music = os.path.join(mod, 'sound', 'hl2', 'music', 'hl2_intro.ogg')
    os.makedirs(os.path.dirname(music), exist_ok=True)
    subprocess.run([ffmpeg, '-y', '-v', 'error', '-i', vpks.get('sound/music/hl2_intro.mp3'), '-ac', '2', '-ar',
                    '44100', '-c:a', 'libvorbis', '-q:a', '6', music], stdin=subprocess.DEVNULL, check=True,
                   creationflags=port_sounds.NO_WINDOW)
    port_sounds.convert(vpks.get('sound/ambient/energy/whiteflash.wav'),
                        os.path.join(mod, 'sound', 'hl2', 'ambient', 'energy', 'whiteflash.wav'))

    shd = ['// D3HL2: the intro (docs/INTRO.md, tools/build_intro.py): global sounds, heard as they are wherever the '
           'player is\n']
    # sound class 1: idHL2Intro fades Doom's class 0 out under them while Doom's opening cinematic runs beneath
    shd.append('hl2_intro_music {\n\tglobal\n\tsoundClass\t1\n\tvolume\t\t-1.9\n\tsound/hl2/music/hl2_intro.ogg\n}\n')
    shd.append('hl2_intro_whiteflash {\n\tglobal\n\tsoundClass\t1\n\tvolume\t\t-1.9\n'
               '\tsound/hl2/ambient/energy/whiteflash.wav\n}\n')
    for n in LINES:
        shd.append('hl2_gman_%s {\n\tglobal\n\tsoundClass\t1\n\tvolume\t\t0\n\tsound/hl2/vo/gman_misc/gman_%s.wav\n}\n'
                   % (n, n))
    write(os.path.join(mod, 'sound', 'hl2_intro.sndshd'), '\n'.join(shd))

    mtr = ['// D3HL2: the intro\'s blend modes (docs/INTRO.md), built by tools/build_intro.py\n']
    for mode, body in MODES.items():
        write(os.path.join(mod, 'glprogs', 'hl2_intro_mode%d.vfp' % mode), VP + '\n' + FP % body)
        mtr.append('hl2/intro_mode%d\n{\n\tsort\tpostProcess\n\t{\n\t\tblend\tGL_SRC_ALPHA, GL_ONE\n'
                   '\t\tprogram\thl2_intro_mode%d.vfp\n\t\tvertexParm\t0\tparm0, parm1, parm2, parm3\n'
                   '\t\tfragmentMap\t0\t_hl2introScene\n'
                   '\t\tfragmentMap\t1\t_hl2introGMan\n\t}\n}\n' % (mode, mode))
    # env_starfield's streaks (effects/spark_noz on trail particles): a bright head fading to the tail, soft edges
    streak(os.path.join(mod, 'textures', 'hl2', 'intro_streak.tga'))
    # twoSided: the streaks' triangles (DrawStretchTri) come either way round
    mtr.append('hl2/intro_streak\n{\n\tnoshadows\n\ttwoSided\n\t{\n\t\tblend\tGL_SRC_ALPHA, GL_ONE\n'
               '\t\tmap\ttextures/hl2/intro_streak.tga\n\t\tclamp\n\t\tcolored\n\t}\n}\n')    # parm0..3, not vertex colours
    write(os.path.join(mod, 'materials', 'hl2_intro.mtr'), '\n'.join(mtr))
    print('intro: music, white flash, %d blend modes' % len(MODES))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
