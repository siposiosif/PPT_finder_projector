# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from pathlib import Path

# The app, installer and website manifest all use the same Git version.
version = Path('VERSION').read_text(encoding='ascii').strip()
parts = tuple(map(int, version.split('.')))
if len(parts) not in (3, 4) or not all(0 <= n <= 65535 for n in parts):
    raise ValueError('VERSION must contain three or four numbers between 0 and 65535')
# Windows fixed file metadata always has four fields, even for a three-part tag.
parts += (0,) * (4 - len(parts))
version_file = Path('.build/windows_version.txt')
version_file.parent.mkdir(exist_ok=True)
version_file.write_text(Path('windows_version.txt').read_text(encoding='utf-8')
                        .replace('{version_tuple}', repr(parts)).replace('{version}', version),
                        encoding='utf-8')

# Flask imports these packages before the lazy speech runtime is unpacked.
# Include their full module trees so later imports use the same package version.
shared = [module for name in ('jinja2', 'packaging', 'click', 'colorama', 'cffi', 'dotenv')
          for module in collect_submodules(name)]

a = Analysis(
    ['ppt_finder.py'],
    pathex=[],
    binaries=[],
    datas=[('VERSION', '.'), ('templates', 'templates'), ('static', 'static'),
           ('app/voice/*.py', 'app/voice'), ('app/voice/web', 'app/voice/web')],
    hiddenimports=['webview', 'win32com.client', 'pythoncom', 'win32timezone', *shared],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'transformers', 'numpy', 'scipy', 'uvicorn', 'fastapi'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    # PKG entries stay in the executable. Only the selected Bible and optional
    # speech runtime are read by the application, using app.core.resources.
    [('voice.zip', '.build/voice.zip', 'PKG'), ('bibles.zip', '.build/bibles.zip', 'PKG')],
    name='PPT_Finder',
    icon='static/ppt-finder.ico',
    version=str(version_file),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
