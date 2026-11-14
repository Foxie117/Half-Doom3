"""Half Doom 3 launcher: graphics settings before the game starts, update check and updater.

Optional: HalfDoom3.exe still runs on its own. The settings are the game's own config (userdata/d3hl2/dhewm.cfg), read
and written here only while the game is closed, so Options in the game and this window always show the same values.

Window:   HalfDoom3Launcher.exe                (next to HalfDoom3.exe)
Testing:  launcher.py --dir <game folder>      (HD3_RELEASES_URL overrides the GitHub releases address)
"""
import argparse
import configparser
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from ctypes import wintypes

import hd3version

FROZEN = getattr(sys, 'frozen', False)
ART = os.path.join(sys._MEIPASS, 'art') if FROZEN else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'art')
GAME_EXES = ('HalfDoom3.exe', 'dhewm3.exe')        # the install, the developer's folder
RELEASES = 'https://api.github.com/repos/%s/releases?per_page=10' % hd3version.REPO

# the installer's colours
BG = '#232323'
FIELD = '#161616'
LINE = '#3a3a3a'
TEXT = '#f7f7f6'
DIM = '#a6a6a6'
ORANGE = '#ff6b26'
ORANGE_HOT = '#ff8a50'
RED = '#a90018'

# Options, Video in the game (tools/build_menu.py): same modes, same values
MODES = [('640 x 480', 3), ('800 x 600', 4), ('1024 x 768', 5), ('1280 x 1024', 7), ('1600 x 1200', 8),
         ('1280 x 720', 9), ('1366 x 768', 10), ('1440 x 900', 11), ('1600 x 900', 13), ('1680 x 1050', 14),
         ('1920 x 1080', 15), ('1920 x 1200', 16), ('2560 x 1440', 23), ('3840 x 2160', 20),
         ('2560 x 1080', 26), ('3440 x 1440', 27)]
CHOICES = {
    'r_fullscreen': [('Run in a window', '0'), ('Fullscreen', '1'), ('Run in a window (no border)', '2')],
    'r_swapInterval': [('Disabled', '0'), ('Enabled', '1')],
    'com_machineSpec': [('Low', '0'), ('Medium', '1'), ('High', '2'), ('Ultra', '3')],
    'r_shadows': [('Off', '0'), ('On', '1')],
    'r_skipSpecular': [('On', '0'), ('Off', '1')],
    'r_skipBump': [('On', '0'), ('Off', '1')],
    'r_multiSamples': [('None', '0'), ('2x MSAA', '2'), ('4x MSAA', '4'), ('8x MSAA', '8')],
}
# the engine's defaults, for a config the game has not written yet
DEFAULTS = {'r_mode': '-2', 'r_fullscreen': '0', 'r_swapInterval': '1', 'com_machineSpec': '3', 'r_shadows': '1',
            'r_skipSpecular': '0', 'r_skipBump': '0', 'r_multiSamples': '0', 'r_brightness': '1', 'r_gamma': '1',
            'g_fov': '90'}

# Com_ExecMachineSpec_f (framework/Common.cpp) without r_mode and r_multiSamples, which have their own fields here
_IMAGE = {
    3: dict(image_lodbias=0, image_forceDownSize=0, image_roundDown=1, image_preload=1, image_useAllFormats=1,
            image_downSizeSpecular=0, image_downSizeBump=0, image_downSizeSpecularLimit=64, image_downSizeBumpLimit=256,
            image_usePrecompressedTextures=0, image_downSize=0, image_filter='GL_LINEAR_MIPMAP_LINEAR',
            image_anisotropy=8, image_useCompression=0, image_ignoreHighQuality=0, s_maxSoundsPerShader=0,
            image_useNormalCompression=0, r_useSoftParticles=1),
    2: dict(image_filter='GL_LINEAR_MIPMAP_LINEAR', image_lodbias=0, image_forceDownSize=0, image_roundDown=1,
            image_preload=1, image_useAllFormats=1, image_downSizeSpecular=0, image_downSizeBump=0,
            image_downSizeSpecularLimit=64, image_downSizeBumpLimit=256, image_usePrecompressedTextures=1,
            image_downSize=0, image_anisotropy=8, image_useCompression=1, image_ignoreHighQuality=0,
            s_maxSoundsPerShader=0, image_useNormalCompression=0, r_useSoftParticles=0),
    1: dict(image_filter='GL_LINEAR_MIPMAP_LINEAR', image_anisotropy=1, image_lodbias=0, image_downSize=0,
            image_forceDownSize=0, image_roundDown=1, image_preload=1, image_useCompression=1, image_useAllFormats=1,
            image_usePrecompressedTextures=1, image_downSizeSpecular=0, image_downSizeBump=0,
            image_downSizeSpecularLimit=64, image_downSizeBumpLimit=256, image_useNormalCompression=2,
            r_useSoftParticles=0),
    0: dict(image_filter='GL_LINEAR_MIPMAP_LINEAR', image_lodbias=0, image_roundDown=1, image_preload=1,
            image_useAllFormats=1, image_usePrecompressedTextures=1, image_downSize=1, image_anisotropy=0,
            image_useCompression=1, image_ignoreHighQuality=1, s_maxSoundsPerShader=1, image_downSizeSpecular=1,
            image_downSizeBump=1, image_downSizeSpecularLimit=64, image_downSizeBumpLimit=256,
            image_useNormalCompression=2, r_useSoftParticles=0),
}
# blood and double vision have their own fields in the game's Options: the preset keeps them (Session_menu.cpp)
_ALWAYS = dict(com_purgeAll=0, r_forceLoadImages=0, g_projectileLights=1, g_muzzleFlash=1)


def machine_spec(level):
    values = dict(_IMAGE.get(level, _IMAGE[3]))
    values.update(_ALWAYS)
    return {k: str(v) for k, v in values.items()}


# ---------------------------------------------------------------- the game's config

def parse_seta(line):
    """'seta r_mode "15"' -> ('r_mode', '15'), anything else -> None"""
    parts = line.strip().split(None, 2)
    if len(parts) < 3 or parts[0].lower() != 'seta':
        return None
    value = parts[2].strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        value = value[1:-1]
    return parts[1], value


def read_config(path):
    """{lowercase name: value} of the seta lines; empty when the game has not written one yet"""
    values = {}
    try:
        with open(path, encoding='latin-1') as f:
            for line in f:
                kv = parse_seta(line)
                if kv:
                    values[kv[0].lower()] = kv[1]
    except OSError:
        pass
    return values


def write_config(path, updates):
    """sets the given cvars in the config and keeps every other line; the game rewrites the whole file on exit"""
    lines = []
    try:
        with open(path, encoding='latin-1') as f:
            lines = f.read().splitlines()
    except OSError:
        lines = ['// generated by the Half Doom 3 launcher; the game rewrites this file when it closes']
    pending = {k.lower(): (k, str(v)) for k, v in updates.items()}
    for i, line in enumerate(lines):
        kv = parse_seta(line)
        if kv and kv[0].lower() in pending:
            name, value = pending.pop(kv[0].lower())
            lines[i] = 'seta %s "%s"' % (kv[0], value)
    for name, value in pending.values():
        lines.append('seta %s "%s"' % (name, value))
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    # with no config.spec the game's first start detects the hardware and resets the quality and resolution
    spec = os.path.join(folder, 'config.spec')
    if not os.path.exists(spec):
        open(spec, 'w').close()
    tmp = path + '.launcher'
    with open(tmp, 'w', encoding='latin-1', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    os.replace(tmp, path)


# ---------------------------------------------------------------- the game's process

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD), ('szExeFile', ctypes.c_wchar * 260)]


def _process_path(pid):
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        k32.CloseHandle(h)


def game_running(exe):
    """True while this folder's game runs (a copy of the game in another folder does not count)"""
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)      # TH32CS_SNAPPROCESS
    if snap in (None, wintypes.HANDLE(-1).value):
        return False
    name = os.path.basename(exe).lower()
    target = os.path.normcase(os.path.abspath(exe))
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == name:
                path = _process_path(entry.th32ProcessID)
                if path is None or os.path.normcase(path) == target:
                    return True
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return False


def start(cmd, cwd):
    """a program started from the one-file exe would inherit its DLL folder and PyInstaller's variables: the game would
    load DLLs from the unpacked temp folder, and the launcher could not delete that folder and would hang on exit"""
    if FROZEN:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('_MEI', '_PYI'))}
    if FROZEN:
        meipass = os.path.normcase(sys._MEIPASS)
        env['PATH'] = os.pathsep.join(p for p in env.get('PATH', '').split(os.pathsep)
                                      if p and not os.path.normcase(p).startswith(meipass))
    subprocess.Popen(cmd, cwd=cwd, env=env, close_fds=True)


# ---------------------------------------------------------------- updates

def installed_version(folder):
    ini = configparser.ConfigParser()
    ini.read(os.path.join(folder, 'install.ini'), encoding='utf-8')
    return ini.get('install', 'version', fallback=hd3version.VERSION)


def latest_release():
    """(tag, setup download url, size) of the newest published release; raises on no network or no access"""
    url = os.environ.get('HD3_RELEASES_URL', RELEASES)
    req = urllib.request.Request(url, headers={'User-Agent': 'HalfDoom3-Launcher', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=10) as r:
        releases = json.load(r)
    for rel in releases:
        if rel.get('draft'):
            continue
        for asset in rel.get('assets', []):
            if asset.get('name') == hd3version.SETUP_ASSET:
                return rel['tag_name'], asset['browser_download_url'], asset.get('size', 0)
    return None


def download(url, dest, progress):
    req = urllib.request.Request(url, headers={'User-Agent': 'HalfDoom3-Launcher'})
    with urllib.request.urlopen(req, timeout=30) as r, open(dest + '.part', 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            progress(done, total)
    os.replace(dest + '.part', dest)


# ---------------------------------------------------------------- window

def gui(folder):
    import tkinter as tk
    from tkinter import font, messagebox, ttk

    exe = next((os.path.join(folder, e) for e in GAME_EXES if os.path.exists(os.path.join(folder, e))), None)
    cfg = os.path.join(folder, 'userdata', 'd3hl2', 'dhewm.cfg')
    version = installed_version(folder)

    root = tk.Tk()
    root.title('Half Doom 3')
    root.geometry('640x600')
    root.resizable(False, False)
    root.configure(bg=BG)
    try:
        root.iconbitmap(os.path.join(ART, 'icon.ico'))
    except tk.TclError:
        pass
    body = font.Font(family='Segoe UI', size=10)
    small = font.Font(family='Segoe UI', size=9)
    bold = font.Font(family='Segoe UI', size=11, weight='bold')
    head = font.Font(family='Segoe UI', size=9, weight='bold')

    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('HD3.TCombobox', fieldbackground=FIELD, background=LINE, foreground=TEXT, arrowcolor=TEXT,
                    bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD, selectbackground=FIELD,
                    selectforeground=TEXT, padding=4)
    style.map('HD3.TCombobox', fieldbackground=[('readonly', FIELD), ('disabled', BG)],
              foreground=[('disabled', DIM)], bordercolor=[('focus', ORANGE)], arrowcolor=[('disabled', DIM)],
              background=[('active', '#4a4a4a')])
    style.configure('HD3.Horizontal.TProgressbar', background=ORANGE, troughcolor=FIELD, bordercolor=FIELD,
                    lightcolor=ORANGE, darkcolor=ORANGE, thickness=6)
    root.option_add('*TCombobox*Listbox.background', FIELD)
    root.option_add('*TCombobox*Listbox.foreground', TEXT)
    root.option_add('*TCombobox*Listbox.selectBackground', ORANGE)
    root.option_add('*TCombobox*Listbox.selectForeground', '#ffffff')
    root.option_add('*TCombobox*Listbox.font', body)

    logo = tk.PhotoImage(file=os.path.join(ART, 'logo-header.png'))
    tk.Label(root, image=logo, bg=BG, bd=0).pack(pady=(22, 16))
    rule = tk.Canvas(root, height=3, bg=BG, bd=0, highlightthickness=0)
    rule.pack(fill='x')
    rule.create_rectangle(0, 0, 316, 3, fill=ORANGE, width=0)
    rule.create_rectangle(324, 0, 640, 3, fill=RED, width=0)

    def flat_button(parent, text, command, primary=False, f=None):
        return tk.Button(parent, text=text, command=command, font=f or small, relief='flat', bd=0, cursor='hand2',
                         bg=ORANGE if primary else LINE, fg='#ffffff' if primary else TEXT, disabledforeground=DIM,
                         activebackground=ORANGE_HOT if primary else '#4a4a4a', activeforeground='#ffffff',
                         padx=14, pady=8 if primary else 4)

    # version and updates
    upd = tk.Frame(root, bg=BG)
    upd.pack(fill='x', padx=24, pady=(12, 0))
    tk.Label(upd, text='Version ' + hd3version.pretty(version), font=body, bg=BG, fg=TEXT).pack(side='left')
    upd_text = tk.Label(upd, text='Checking for updates...', font=small, bg=BG, fg=DIM)
    upd_text.pack(side='left', padx=(10, 0))
    upd_button = flat_button(upd, 'Update', None)
    upd_bar = ttk.Progressbar(root, style='HD3.Horizontal.TProgressbar', maximum=1000, value=0)

    # settings
    panel = tk.Frame(root, bg=BG)
    panel.pack(fill='both', expand=True, padx=24, pady=(10, 0))
    panel.columnconfigure(0, weight=1, uniform='c')
    panel.columnconfigure(1, weight=1, uniform='c')
    left = tk.Frame(panel, bg=BG)
    left.grid(row=0, column=0, sticky='nwe', padx=(0, 12))
    right = tk.Frame(panel, bg=BG)
    right.grid(row=0, column=1, sticky='nwe', padx=(12, 0))

    widgets = []            # everything that locks while the game runs
    fields = {}             # cvar -> (get, set)
    state = {'loading': False, 'running': False, 'mtime': None, 'timer': None}

    def section(parent, title):
        tk.Label(parent, text=title.upper(), font=head, bg=BG, fg=ORANGE, anchor='w').pack(fill='x', pady=(8, 2))

    def label(parent, text):
        tk.Label(parent, text=text, font=small, bg=BG, fg=DIM, anchor='w').pack(fill='x', pady=(4, 1))

    def combo(parent, text, cvar, options):
        """options: [(label, value)]; a value from the config that is not listed shows as its own entry"""
        label(parent, text)
        var = tk.StringVar()
        box = ttk.Combobox(parent, textvariable=var, state='readonly', style='HD3.TCombobox', font=body,
                           values=[o[0] for o in options])
        box.pack(fill='x')
        opts = list(options)

        def get():
            for lab, val in opts:
                if lab == var.get():
                    return val
            return None

        def put(value):
            for lab, val in opts:
                if val == value:
                    var.set(lab)
                    return
            extra = extra_label(cvar, value)
            opts.append((extra, value))
            box.configure(values=[o[0] for o in opts])
            var.set(extra)
        box.bind('<<ComboboxSelected>>', lambda e: changed(cvar))
        fields[cvar] = (get, put)
        widgets.append(box)

    def slider(parent, text, cvar, low, high, step, digits):
        label(parent, text)
        row = tk.Frame(parent, bg=BG)
        row.pack(fill='x')
        var = tk.DoubleVar()
        shown = tk.Label(row, width=5, font=body, bg=BG, fg=TEXT, anchor='e')
        shown.pack(side='right')

        def show(*_):
            shown.configure(text=('%.' + str(digits) + 'f') % var.get())
        scale = tk.Scale(row, variable=var, from_=low, to=high, resolution=step, orient='horizontal', showvalue=False,
                         bg=LINE, troughcolor=FIELD, activebackground=ORANGE, highlightthickness=0, bd=0,
                         sliderrelief='flat', sliderlength=18, width=12, command=lambda v: (show(), changed(cvar)))
        scale.pack(side='left', fill='x', expand=True, pady=4)

        def get():
            return ('%.' + str(digits) + 'f') % var.get()

        def put(value):
            try:
                var.set(min(max(float(value), low), high))
            except ValueError:
                var.set(float(DEFAULTS[cvar]))
            show()
        fields[cvar] = (get, put)
        widgets.append(scale)

    def extra_label(cvar, value):
        if cvar == 'r_mode':
            if value == '-2':
                return 'Fit the desktop'
            if value == '-1':
                cur = read_config(cfg)
                return 'Custom %s x %s' % (cur.get('r_customwidth', '?'), cur.get('r_customheight', '?'))
            return 'Mode ' + value
        if cvar == 'com_machineSpec':
            return 'Not set'
        return value

    section(left, 'Display')
    combo(left, 'Resolution', 'r_mode', [(m, str(v)) for m, v in MODES])
    combo(left, 'Display mode', 'r_fullscreen', CHOICES['r_fullscreen'])
    combo(left, 'Wait for vertical sync', 'r_swapInterval', CHOICES['r_swapInterval'])
    section(left, 'Picture')
    slider(left, 'Brightness', 'r_brightness', 0.5, 2.0, 0.1, 1)
    slider(left, 'Gamma', 'r_gamma', 0.5, 3.0, 0.1, 1)
    slider(left, 'Field of view', 'g_fov', 75, 110, 1, 0)

    section(right, 'Quality')
    combo(right, 'Quality preset', 'com_machineSpec', CHOICES['com_machineSpec'])
    combo(right, 'Shadows', 'r_shadows', CHOICES['r_shadows'])
    combo(right, 'Specular lighting', 'r_skipSpecular', CHOICES['r_skipSpecular'])
    combo(right, 'Bump mapping', 'r_skipBump', CHOICES['r_skipBump'])
    combo(right, 'Antialiasing mode', 'r_multiSamples', CHOICES['r_multiSamples'])

    # footer
    foot = tk.Frame(root, bg=BG)
    foot.pack(fill='x', padx=24, pady=(6, 18))
    note = tk.Label(foot, text='', font=small, bg=BG, fg=DIM, anchor='w', justify='left', wraplength=400)
    note.pack(side='left', fill='x', expand=True)
    play_button = flat_button(foot, 'Play', None, primary=True, f=bold)
    play_button.pack(side='right')

    def load():
        values = read_config(cfg)
        state['loading'] = True
        for cvar, (get, put) in fields.items():
            put(values.get(cvar.lower(), DEFAULTS[cvar]))
            loaded[cvar] = get()
        state['loading'] = False
        state['mtime'] = mtime()

    def mtime():
        try:
            return os.path.getmtime(cfg)
        except OSError:
            return None

    def save(cvars):
        if not os.path.exists(cfg):
            cvars = set(fields)         # the first config: the whole page, preset included, as the game's first start would
        values = {c: fields[c][0]() for c in cvars if fields[c][0]() is not None}
        if 'com_machineSpec' in values:
            values.update(machine_spec(int(values['com_machineSpec'])))
        loaded.update(values)
        try:
            write_config(cfg, values)
        except OSError as e:
            messagebox.showerror('Half Doom 3', 'Could not save the settings:\n%s' % e)
        state['mtime'] = mtime()

    pending = set()
    loaded = {}             # what the config holds: a slider's late callback with the same value writes nothing

    def flush():
        state['timer'] = None
        if pending and not state['running']:
            save(set(pending))
        pending.clear()

    def changed(cvar):
        if state['loading'] or state['running'] or fields[cvar][0]() == loaded.get(cvar):
            return
        pending.add(cvar)
        if state['timer']:
            root.after_cancel(state['timer'])
        state['timer'] = root.after(300, flush)       # a slider being dragged writes once at the end

    def lock(running):
        state['running'] = running
        for w in widgets:
            if isinstance(w, ttk.Combobox):
                w.configure(state='disabled' if running else 'readonly')
            else:
                w.configure(state='disabled' if running else 'normal', troughcolor=FIELD, bg='#2c2c2c' if running else LINE)
        if exe is None:
            note.configure(text='The game is not in this folder: put the launcher next to HalfDoom3.exe.', fg=ORANGE)
            play_button.configure(state='disabled')
        elif running:
            note.configure(text='The game is running. Settings unlock when it closes.', fg=ORANGE)
            play_button.configure(state='disabled', text='Running')
        else:
            note.configure(text='The same settings as Options in the game: a change here shows there and the other '
                                'way round. Saved as you change them.', fg=DIM)
            play_button.configure(state='normal', text='Play')
        if upd_button.winfo_ismapped():
            upd_button.configure(state='disabled' if running else 'normal')

    def tick():
        running = exe is not None and game_running(exe)
        if running != state['running']:
            if running:
                flush()
            lock(running)
            if not running:
                load()          # the game wrote its config on exit
        elif not running and not pending and mtime() != state['mtime']:
            load()
        root.after(1500, tick)

    def play():
        flush()
        if exe is None or game_running(exe):
            return
        start([exe], folder)
        root.destroy()

    play_button.configure(command=play)

    # ---------------- updates
    def check():
        try:
            rel = latest_release()
        except urllib.error.HTTPError as e:
            msg = ('Update check: no public release found.' if e.code == 404 else 'Update check failed (HTTP %d).' % e.code)
            root.after(0, lambda: upd_text.configure(text=msg))
            return
        except Exception:
            root.after(0, lambda: upd_text.configure(text='Could not check for updates (offline?).'))
            return
        if not rel:
            root.after(0, lambda: upd_text.configure(text='No release to check against.'))
        elif hd3version.newer(rel[0], version):
            root.after(0, lambda: offer(rel))
        else:
            root.after(0, lambda: upd_text.configure(text='Up to date.'))

    def offer(rel):
        tag, url, size = rel
        upd_text.configure(text='Version %s is out.' % hd3version.pretty(tag), fg=ORANGE)
        upd_button.configure(command=lambda: update(tag, url, size),
                             state='disabled' if state['running'] else 'normal')
        upd_button.pack(side='right')

    def update(tag, url, size):
        if game_running(exe or ''):
            messagebox.showinfo('Half Doom 3', 'Close the game first.')
            return
        mb = ' (%d MB)' % (size // 1000000) if size else ''
        if not messagebox.askyesno('Half Doom 3', 'Download Half Doom 3 %s%s and update this folder?\n\n'
                                   'The setup builds the new version from your Doom 3 and Half-Life 2 again. '
                                   'Settings and saves stay.' % (hd3version.pretty(tag), mb)):
            return
        flush()
        upd_button.configure(state='disabled', text='Downloading...')
        play_button.configure(state='disabled')
        upd_bar.pack(fill='x', padx=24, pady=(6, 0), after=upd)
        dest = os.path.join(tempfile.gettempdir(), 'HalfDoom3-Setup-%s.exe' % tag.lstrip('vV'))

        def progress(done, total):
            if total:
                root.after(0, lambda: upd_bar.configure(value=done * 1000 // total))
                root.after(0, lambda: upd_text.configure(text='%d / %d MB' % (done // 1000000, total // 1000000)))

        def work():
            try:
                download(url, dest, progress)
            except Exception as e:
                def failed(err=e):
                    upd_bar.pack_forget()
                    upd_button.configure(state='normal', text='Update')
                    play_button.configure(state='normal')
                    upd_text.configure(text='Download failed.')
                    messagebox.showerror('Half Doom 3', 'The download failed:\n%s' % err)
                root.after(0, failed)
                return

            def run_setup():
                start([dest, '--update', folder], os.path.dirname(dest))
                root.destroy()
            root.after(0, run_setup)
        threading.Thread(target=work, daemon=True).start()

    def close():
        flush()
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    load()
    lock(exe is not None and game_running(exe))
    threading.Thread(target=check, daemon=True).start()
    root.after(1500, tick)
    root.mainloop()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--dir', help='game folder (default: the launcher\'s own)')
    a = p.parse_args()
    folder = a.dir or os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
    gui(os.path.abspath(folder))


if __name__ == '__main__':
    main()
