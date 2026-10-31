"""D3inHL2 installer: builds the mod from the player's own Doom 3 and Half-Life 2.

Window:   D3inHL2-Setup.exe
Scripted: D3inHL2-Setup.exe --doom <dir> --hl2 <dir> --out <dir>

Nothing of either game is shipped. The games are only read; everything goes into the install folder.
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
sys.path.insert(0, os.path.join(HERE, 'tools'))

STEAM_DOOM = r'C:\Program Files (x86)\Steam\steamapps\common\Doom 3'
STEAM_HL2 = r'C:\Program Files (x86)\Steam\steamapps\common\Half-Life 2'
TESTED_HL2_BUILD = '8491853'


def check_doom(path):
    if os.path.exists(os.path.join(path, 'base', 'pak000.pk4')) and os.path.exists(os.path.join(path, 'base', 'pak008.pk4')):
        return None
    if os.path.isdir(os.path.join(path, 'base', 'wads')):
        return 'This is DOOM 3: BFG Edition. D3inHL2 needs the original Doom 3 (2004).'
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


def link_base(doom, out):
    """the game data stays where it is: a junction, or a copy where that fails (another drive format)"""
    base = os.path.join(out, 'base')
    if os.path.lexists(base):
        return
    r = subprocess.run(['cmd', '/c', 'mklink', '/J', base, os.path.join(doom, 'base')], stdin=subprocess.DEVNULL,
                       capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode != 0:
        shutil.copytree(os.path.join(doom, 'base'), base)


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
        link_base(doom, out)
        with open(os.path.join(out, 'Play D3inHL2.bat'), 'w') as f:
            f.write('@echo off\r\ncd /d "%~dp0"\r\nstart "" dhewm3.exe +set fs_game d3hl2\r\n')
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log('Done. Start "Play D3inHL2.bat" in ' + out)


def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    root = tk.Tk()
    root.title('D3inHL2 Setup')
    root.geometry('640x420')
    fields = {}
    rows = (('doom', 'Doom 3 (original 2004, patch 1.3.1, not BFG Edition)', STEAM_DOOM),
            ('hl2', 'Half-Life 2 (Steam beta branch steam_legacy)', STEAM_HL2),
            ('out', 'Install to (needs about 300 MB)', os.path.join(os.path.expanduser('~'), 'Games', 'D3inHL2')))
    for i, (key, label, default) in enumerate(rows):
        tk.Label(root, text=label, anchor='w').grid(row=i * 2, column=0, columnspan=2, sticky='we', padx=10, pady=(8, 0))
        var = tk.StringVar(value=default)
        fields[key] = var
        tk.Entry(root, textvariable=var).grid(row=i * 2 + 1, column=0, sticky='we', padx=(10, 4))

        def browse(v=var):
            d = filedialog.askdirectory()
            if d:
                v.set(d.replace('/', '\\'))
        tk.Button(root, text='Browse...', command=browse).grid(row=i * 2 + 1, column=1, padx=(0, 10))
    root.columnconfigure(0, weight=1)
    root.rowconfigure(7, weight=1)
    box = scrolledtext.ScrolledText(root, height=10, state='disabled')
    box.grid(row=7, column=0, columnspan=2, sticky='nsew', padx=10, pady=8)

    def log(text):
        def add():
            box.configure(state='normal')
            box.insert('end', str(text) + '\n')
            box.see('end')
            box.configure(state='disabled')
        root.after(0, add)

    class Out:
        def write(self, s):
            if s.strip():
                log(s.rstrip())

        def flush(self):
            pass

    def run():
        button.configure(state='disabled')
        doom, hl2, out = (fields[k].get().strip() for k in ('doom', 'hl2', 'out'))
        err = check_doom(doom) or check_hl2(hl2)
        if err:
            messagebox.showerror('D3inHL2', err)
            button.configure(state='normal')
            return
        build = hl2_build(hl2)
        if build != TESTED_HL2_BUILD and not messagebox.askyesno(
                'D3inHL2', 'Half-Life 2 build %s is not the tested one.\nIn Steam choose the beta branch steam_legacy.\n\nContinue anyway?' % build):
            button.configure(state='normal')
            return

        def work():
            sys.stdout = Out()
            try:
                install(doom, hl2, out, log)
                root.after(0, lambda: messagebox.showinfo('D3inHL2', 'Installed. Start "Play D3inHL2.bat" in\n' + out))
            except Exception:
                log(traceback.format_exc())
                root.after(0, lambda: messagebox.showerror('D3inHL2', 'Installation failed, see the log.'))
            root.after(0, lambda: button.configure(state='normal'))
        threading.Thread(target=work, daemon=True).start()

    button = tk.Button(root, text='Install', command=run, width=16)
    button.grid(row=8, column=0, columnspan=2, pady=(0, 10))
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
