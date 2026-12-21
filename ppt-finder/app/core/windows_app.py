"""Windows desktop identity, launch shortcuts and per-user registration."""

from pathlib import Path
import logging
import sys

APP_ID = 'PPTFinder.Desktop'
APP_NAME = 'PPT Finder'
_UNINSTALL = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\PPTFinder.Desktop'


def launch_shortcuts():
    """Each distinct combination has one shortcut, without redundant flags."""
    for mode, window in (('Desktop', '--native-window'), ('Browser', ''), ('Background', '--headless')):
        for label, access in (('Local', ''), ('PowerPoint', '--com'), ('LAN Remote + PowerPoint', '--server')):
            for preload in (False, True):
                name = label + (' + Voice' if preload else '')
                args = ' '.join(filter(None, (access, window, '--voice' if preload else '')))
                yield Path(mode, name + '.lnk'), args, f'{APP_NAME} - {mode} - {name}'
    for name, args in (
        ('PPT 9000', '--ppt-port 9000'),
        ('Voice 9001', '--voice-port 9001'),
        ('PPT 9000 + Voice 9001', '--ppt-port 9000 --voice-port 9001'),
    ):
        yield Path('Ports', name + '.lnk'), args, f'{APP_NAME} - Local browser - {name}'
    for name, args in (('App', '--self-test'), ('App + Voice', '--self-test --voice')):
        yield Path('Diagnostics', name + '.lnk'), args, 'Check ' + name + r' and write results to .cache\ppt-finder.log'


def set_desktop_identity():
    if sys.platform == 'win32':
        from win32com.shell import shell
        shell.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def _shell_link(path=None):
    import pythoncom
    from win32com.shell import shell
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                      shell.IID_IShellLink)
    if path:
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    return link


def _check_destination(path, exe, previous=None):
    if path.exists():
        target = Path(_shell_link(path).GetPath(0)[0])
        if target != exe and target != previous:
            raise FileExistsError(f'Another application uses {path}')


def _write_link(path, exe, args, description, *, folder=None, previous=None):
    import pythoncom
    from win32com.propsys import propsys, pscon
    target = folder or exe
    _check_destination(path, target, previous)
    link = _shell_link()
    link.SetPath(str(target))
    link.SetWorkingDirectory(str(exe.parent))
    link.SetArguments(args)
    link.SetDescription(description)
    link.SetIconLocation(str(exe), 0)
    if not folder:
        store = link.QueryInterface(propsys.IID_IPropertyStore)
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR))
        store.Commit()
    path.parent.mkdir(parents=True, exist_ok=True)
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 1)


def create_shortcuts(exe):
    exe = Path(exe).resolve(strict=True)
    folder = exe.parent / 'Shortcuts'
    for relative, arguments, description in launch_shortcuts():
        _write_link(folder / relative, exe, arguments, description)
    return folder


def start_link():
    from win32com.shell import shell, shellcon
    programs = shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, None, 0)
    return Path(programs, APP_NAME + '.lnk')


def options_link():
    return start_link().with_name(APP_NAME + ' - Launch options.lnk')


def _check_registration(exe):
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _UNINSTALL)
    except FileNotFoundError:
        return
    with key:
        try:
            if winreg.QueryValueEx(key, 'ManagedBy')[0] == 'PPTFinder.Setup':
                raise FileExistsError('Manage this installation through Windows Settings.')
        except FileNotFoundError:
            pass
        location = winreg.QueryValueEx(key, 'InstallLocation')[0]
        if Path(location) != exe.parent:
            raise FileExistsError(f'{APP_NAME} is already registered at {location}')


def _previous_app(path):
    """Only take over Start links identified as this app during an installation."""
    from win32com.propsys import propsys, pscon
    if not path.exists():
        return None
    link = _shell_link(path)
    target = Path(link.GetPath(0)[0])
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    if (target.name.lower() == 'ppt_finder.exe'
            and store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == APP_ID):
        return target
    return None


def register_app(exe, *, installer_managed=False):
    """Make this portable copy discoverable in Start and Installed apps."""
    import winreg
    import win32api
    from win32com.shell import shell, shellcon
    exe = Path(exe).resolve(strict=True)
    if not installer_managed:
        _check_registration(exe)
    version = win32api.GetFileVersionInfo(str(exe), '\\')
    ms, ls = version['ProductVersionMS'], version['ProductVersionLS']
    path = start_link()
    options = options_link()
    previous = _previous_app(path) if installer_managed else None
    old_folder = previous.parent / 'Shortcuts' if previous else None
    _check_destination(path, exe, previous)
    _check_destination(options, exe.parent / 'Shortcuts', old_folder)
    folder = create_shortcuts(exe)
    _write_link(path, exe, '--native-window', 'Open PPT Finder on this computer', previous=previous)
    _write_link(options, exe, '', 'Choose a PPT Finder launch mode', folder=folder, previous=old_folder)
    shell.SHChangeNotify(shellcon.SHCNE_UPDATEITEM, shellcon.SHCNF_PATHW, str(path), None)
    shell.SHChangeNotify(shellcon.SHCNE_UPDATEITEM, shellcon.SHCNF_PATHW, str(options), None)
    if installer_managed:
        return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _UNINSTALL, 0, winreg.KEY_SET_VALUE) as key:
        for name, value in {
            'DisplayName': APP_NAME,
            'DisplayIcon': f'"{exe}",0',
            'DisplayVersion': f'{ms >> 16}.{ms & 65535}.{ls >> 16}' + (f'.{ls & 65535}' if ls & 65535 else ''),
            'InstallLocation': str(exe.parent),
            'UninstallString': f'"{exe}" --unregister',
            'NoModify': 1, 'NoRepair': 1,
        }.items():
            kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
            winreg.SetValueEx(key, name, 0, kind, value)


def unregister_app(exe, *, installer_managed=False):
    """Only remove Windows integration owned by this copy. Keep the portable app."""
    import winreg
    from win32com.shell import shell, shellcon
    exe = Path(exe).resolve(strict=True)
    if not installer_managed:
        _check_registration(exe)
    for path, target in ((start_link(), exe), (options_link(), exe.parent / 'Shortcuts')):
        if path.exists() and Path(_shell_link(path).GetPath(0)[0]) == target:
            path.unlink()
            shell.SHChangeNotify(shellcon.SHCNE_DELETE, shellcon.SHCNF_PATHW, str(path), None)
    if installer_managed:
        folder = exe.parent / 'Shortcuts'
        if folder.is_symlink() or folder.is_junction():
            return
        for rel, args, _ in launch_shortcuts():
            path = folder / rel
            if path.parent.is_symlink() or path.parent.is_junction() or not path.is_file():
                continue
            link = _shell_link(path)
            if Path(link.GetPath(0)[0]) == exe and link.GetArguments() == args:
                path.unlink()
                if not any(path.parent.iterdir()):
                    path.parent.rmdir()
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
        return
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _UNINSTALL)
    except FileNotFoundError:
        pass


def manage_app(remove=False, quiet=False, installer_managed=False):
    import ctypes
    try:
        if not getattr(sys, 'frozen', False):
            raise RuntimeError('Run this command with PPT_Finder.exe.')
        if remove:
            unregister_app(sys.executable, installer_managed=installer_managed)
            message = 'Windows registration removed. Your portable app, songs and settings were kept.'
        else:
            register_app(sys.executable, installer_managed=installer_managed)
            message = 'Open PPT Finder or PPT Finder - Launch options from the Windows Start menu.'
    except Exception as error:
        logging.exception('PPT Finder registration failed')
        if not quiet:
            ctypes.windll.user32.MessageBoxW(None, str(error), APP_NAME, 0x10)
        return 1
    if not quiet:
        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x40)
    return 0
