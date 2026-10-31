"""Half Doom 3 installer: builds the mod from the player's own Doom 3 and Half-Life 2.

Window:   HalfDoom3-Setup.exe
Scripted: HalfDoom3-Setup.exe --doom <dir> --hl2 <dir> --out <dir>

Nothing of either game is shipped. The games are only read; everything goes into the install folder, which then runs from anywhere.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback

FROZEN = getattr(sys, 'frozen', False)
HERE = sys._MEIPASS if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(HERE, 'payload')
ART = os.path.join(HERE, 'art') if FROZEN else os.path.join(HERE, 'installer', 'art')
sys.path.insert(0, os.path.join(HERE, 'tools'))

STEAM_DOOM = r'C:\Program Files (x86)\Steam\steamapps\common\Doom 3'
STEAM_HL2 = r'C:\Program Files (x86)\Steam\steamapps\common\Half-Life 2'
TESTED_HL2_BUILD = '8491853'
GAME_EXE = 'HalfDoom3.exe'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

# the icon's colours
BG = '#232323'
FIELD = '#161616'
LINE = '#3a3a3a'
TEXT = '#f7f7f6'
DIM = '#a6a6a6'
ORANGE = '#ff6b26'
ORANGE_HOT = '#ff8a50'
RED = '#a90018'
BUILD_STEPS = 11        # the "== name" lines of build_all and copy_base


def check_doom(path):
    if os.path.exists(os.path.join(path, 'base', 'pak000.pk4')) and os.path.exists(os.path.join(path, 'base', 'pak008.pk4')):
        return None
    if os.path.isdir(os.path.join(path, 'base', 'wads')):
        return 'This is DOOM 3: BFG Edition. Half Doom 3 needs the original Doom 3 (2004).'
    return 'Doom 3 not found here: need base\\pak000.pk4 to base\\pak008.pk4 (original Doom 3, patch 1.3.1).'


def check_hl2(path):
    if not os.path.exists(os.path.join(path, 'hl2', 'hl2_pak_dir.vpk')) or not os.path.exists(os.path.join(path, 'hl2', 'resource', 'halflife2.ttf')):
        return 'Half-Life 2 not found here: need hl2\\hl2_pak_dir.vpk.'
    return None


def hl2_build(path):
    try:
        for line in open(os.path.join(path, 'hl2', 'steam.inf')):
            if line.startswith('PatchVersion='):
                return line.split('=')[1].strip()
    except OSError:
        pass
    return ''


def copy_base(doom, out):
    """Doom 3's data goes into the install, so the folder runs from anywhere with no link to the game"""
    print('== Doom 3 data', flush=True)
    base = os.path.join(out, 'base')
    if getattr(os.path, 'isjunction', lambda p: False)(base):
        os.rmdir(base)      # an older install's link: only the link goes
    os.makedirs(base, exist_ok=True)
    source = os.path.join(doom, 'base')
    for name in sorted(os.listdir(source)):
        if name.lower().startswith('pak') and name.lower().endswith('.pk4'):
            src, dst = os.path.join(source, name), os.path.join(base, name)
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
                print('Copying ' + name, flush=True)
                shutil.copyfile(src, dst)


def desktop_shortcut(out):
    exe = os.path.join(out, GAME_EXE).replace("'", "''")
    folder = out.replace("'", "''")
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\\Half Doom 3.lnk');"
              "$s.TargetPath = '%s'; $s.WorkingDirectory = '%s'; $s.Save()" % (exe, folder))
    subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], stdin=subprocess.DEVNULL,
                   capture_output=True, creationflags=NO_WINDOW)


def install(doom, hl2, out, log=print):
    for err in (check_doom(doom), check_hl2(hl2)):
        if err:
            raise RuntimeError(err)
    work = tempfile.mkdtemp(prefix='d3inhl2_')
    os.environ['D3HL2_WORK'] = work
    os.environ['D3HL2_DATA'] = os.path.join(HERE, 'data')
    os.environ['D3HL2_FFMPEG'] = os.path.join(PAYLOAD, 'ffmpeg.exe') if FROZEN else os.environ.get('D3HL2_FFMPEG', 'ffmpeg')
    os.makedirs(out, exist_ok=True)
    try:
        import build_all
        log('Converting the games, this takes a few minutes...')
        build_all.main(doom, hl2, os.path.join(out, 'd3hl2'))
        log('Copying the engine...')
        for f in os.listdir(os.path.join(PAYLOAD, 'game')):
            shutil.copy2(os.path.join(PAYLOAD, 'game', f), out)
        copy_base(doom, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log('Done.')


def gui():
    import tkinter as tk
    from tkinter import filedialog, font, messagebox, ttk

    root = tk.Tk()
    root.title('Half Doom 3 Setup')
    root.geometry('640x520')
    root.resizable(False, False)
    root.configure(bg=BG)
    root.iconbitmap(os.path.join(ART, 'icon.ico'))
    body = font.Font(family='Segoe UI', size=10)
    small = font.Font(family='Segoe UI', size=9)
    bold = font.Font(family='Segoe UI', size=11, weight='bold')
    mono = font.Font(family='Consolas', size=9)

    logo = tk.PhotoImage(file=os.path.join(ART, 'logo-header.png'))
    tk.Label(root, image=logo, bg=BG, bd=0).pack(pady=(22, 16))
    # the logo's split hexagon as a rule under the header
    rule = tk.Canvas(root, height=3, bg=BG, bd=0, highlightthickness=0)
    rule.pack(fill='x')
    rule.create_rectangle(0, 0, 316, 3, fill=ORANGE, width=0)
    rule.create_rectangle(324, 0, 640, 3, fill=RED, width=0)

    panel = tk.Frame(root, bg=BG)
    panel.pack(fill='both', expand=True, padx=24, pady=(14, 0))
    panel.columnconfigure(0, weight=1)

    def flat_button(parent, text, command, primary=False, f=None):
        b = tk.Button(parent, text=text, command=command, font=f or small, relief='flat', bd=0, cursor='hand2',
                      bg=ORANGE if primary else LINE, fg='#ffffff' if primary else TEXT, disabledforeground=DIM,
                      activebackground=ORANGE_HOT if primary else '#4a4a4a', activeforeground='#ffffff',
                      padx=14, pady=8 if primary else 4)
        return b

    fields = {}
    rows = (('doom', 'Doom 3', 'Original 2004 game, patch 1.3.1. Not BFG Edition.', STEAM_DOOM),
            ('hl2', 'Half-Life 2', 'Steam beta branch steam_legacy.', STEAM_HL2),
            ('out', 'Install to', 'Needs about 1.8 GB.', os.path.join(os.path.expanduser('~'), 'Games', 'Half Doom 3')))
    for i, (key, label, hint, default) in enumerate(rows):
        head = tk.Frame(panel, bg=BG)
        head.grid(row=i * 2, column=0, columnspan=2, sticky='we', pady=(8 if i else 0, 2))
        tk.Label(head, text=label, font=body, bg=BG, fg=TEXT).pack(side='left')
        tk.Label(head, text=hint, font=small, bg=BG, fg=DIM).pack(side='left', padx=(8, 0))
        var = tk.StringVar(value=default)
        fields[key] = var
        tk.Entry(panel, textvariable=var, font=body, relief='flat', bg=FIELD, fg=TEXT, insertbackground=TEXT,
                 highlightthickness=1, highlightbackground=LINE, highlightcolor=ORANGE).grid(
            row=i * 2 + 1, column=0, sticky='we', ipady=4, padx=(0, 6))

        def browse(v=var):
            d = filedialog.askdirectory()
            if d:
                v.set(d.replace('/', '\\'))
        flat_button(panel, 'Browse', browse).grid(row=i * 2 + 1, column=1, sticky='ns')

    shortcut = tk.BooleanVar(value=True)
    tk.Checkbutton(panel, text='Desktop shortcut', variable=shortcut, font=small, bg=BG, fg=TEXT, selectcolor=FIELD,
                   activebackground=BG, activeforeground=TEXT, bd=0, highlightthickness=0).grid(
        row=6, column=0, sticky='w', pady=(8, 0))

    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('HD3.Horizontal.TProgressbar', background=ORANGE, troughcolor=FIELD, bordercolor=FIELD,
                    lightcolor=ORANGE, darkcolor=ORANGE, thickness=8)
    bar = ttk.Progressbar(panel, style='HD3.Horizontal.TProgressbar', maximum=BUILD_STEPS + 1, value=0)
    bar.grid(row=7, column=0, columnspan=2, sticky='we', pady=(12, 4))
    status = tk.Label(panel, text='Ready.', font=mono, bg=BG, fg=DIM, anchor='w')
    status.grid(row=8, column=0, columnspan=2, sticky='we')

    foot = tk.Frame(root, bg=BG)
    foot.pack(fill='x', padx=24, pady=(6, 18))
    tk.Label(foot, text='Unofficial fan project. You need to own both games.', font=small, bg=BG, fg=DIM).pack(side='left')

    def say(text):
        root.after(0, lambda: status.configure(text=str(text)[:90]))

    class Out:
        steps = 0

        def write(self, s):
            line = s.strip()
            if line.startswith('== '):
                Out.steps += 1
                root.after(0, lambda n=Out.steps: bar.configure(value=n))
            if line:
                say(line)

        def flush(self):
            pass

    def play(out):
        subprocess.Popen([os.path.join(out, GAME_EXE)], cwd=out)
        root.destroy()

    def run():
        doom, hl2, out = (fields[k].get().strip() for k in ('doom', 'hl2', 'out'))
        err = check_doom(doom) or check_hl2(hl2)
        if err:
            messagebox.showerror('Half Doom 3', err)
            return
        build = hl2_build(hl2)
        if build != TESTED_HL2_BUILD and not messagebox.askyesno(
                'Half Doom 3', 'Half-Life 2 build %s is not the tested one.\nIn Steam choose the beta branch steam_legacy.\n\nContinue anyway?' % build):
            return
        button.configure(state='disabled', text='Installing...')
        Out.steps = 0

        def done():
            bar.configure(value=BUILD_STEPS + 1)
            status.configure(text='Installed to ' + out)
            button.configure(state='normal', text='Play', command=lambda: play(out))

        def failed(text):
            status.configure(text='Installation failed.')
            button.configure(state='normal', text='Install')
            messagebox.showerror('Half Doom 3', text)

        def work():
            sys.stdout = Out()
            try:
                install(doom, hl2, out, say)
                if shortcut.get():
                    desktop_shortcut(out)
                root.after(0, done)
            except Exception:
                text = traceback.format_exc()
                root.after(0, lambda: failed(text[-900:]))
        threading.Thread(target=work, daemon=True).start()

    button = flat_button(foot, 'Install', run, primary=True, f=bold)
    button.pack(side='right')
    root.mainloop()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--doom')
    p.add_argument('--hl2')
    p.add_argument('--out')
    a = p.parse_args()
    if a.doom and a.hl2 and a.out:
        # the windowed exe has no stderr: a failure goes to a file next to the install
        try:
            install(a.doom, a.hl2, a.out)
        except BaseException:
            with open(a.out.rstrip('\\/') + '-install.log', 'w') as f:
                f.write(traceback.format_exc())
            raise
    else:
        gui()


if __name__ == '__main__':
    main()
