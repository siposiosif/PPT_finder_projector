"""Verify launch combinations and Windows shell links without opening the app."""

import itertools
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from app.core import windows_app as desktop
from ppt_finder import parse_options


class LaunchTests(unittest.TestCase):
    def test_all_supported_launch_modes(self):
        definitions = list(desktop.launch_shortcuts())
        self.assertEqual(len(definitions), 23)
        self.assertEqual(len({name for name, _, _ in definitions}), len(definitions))
        normal, diagnostics, ports = set(), set(), set()
        for name, args, _ in definitions:
            options = parse_options(args.split())
            self.assertFalse(options.native_window and options.headless)
            self.assertFalse(options.server and options.com)
            self.assertFalse(options.register or options.unregister)
            if name.parent.name == 'Diagnostics':
                self.assertTrue(options.self_test)
                diagnostics.add(options.voice)
            elif name.parent.name == 'Ports':
                ports.add((options.ppt_port, options.voice_port))
            else:
                normal.add((options.native_window, options.headless, options.com, options.server, options.voice))
        states = [(False, False), (True, False), (False, True)]
        self.assertEqual(normal, {(*a, *b, c) for a, b, c in itertools.product(states, states, (False, True))})
        self.assertEqual(diagnostics, {False, True})
        self.assertEqual(ports, {(9000, 8765), (8080, 9001), (9000, 9001)})

    @unittest.skipUnless(sys.platform == 'win32', 'Requires the Windows Shell')
    def test_registration_and_removal_in_isolation(self):
        import winreg
        import win32api
        from win32com.propsys import propsys, pscon
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as work:
            root = Path(work).resolve()
            exe = root / 'Folder with spaces' / 'PPT_Finder.exe'
            exe.parent.mkdir()
            exe.touch()
            start = root / 'Start' / 'PPT Finder.lnk'
            folder_link = root / 'Start' / 'PPT Finder - Launch options.lnk'
            version = {'ProductVersionMS': 65538, 'ProductVersionLS': 196612}
            with (patch.object(desktop, 'start_link', return_value=start),
                  patch.object(win32api, 'GetFileVersionInfo', return_value=version),
                  patch.object(winreg, 'OpenKey', side_effect=FileNotFoundError),
                  patch.object(winreg, 'CreateKeyEx'), patch.object(winreg, 'SetValueEx') as write,
                  patch.object(winreg, 'DeleteKey') as delete):
                desktop.register_app(exe)
                desktop.register_app(exe)
                values = {call.args[1]: call.args[4] for call in write.call_args_list}
                self.assertEqual(values['UninstallString'], f'"{exe}" --unregister')
                self.assertEqual(values['DisplayVersion'], '1.2.3.4')
                self.assertEqual(desktop._shell_link(start).GetArguments(), '--native-window')
                shortcuts = exe.parent / 'Shortcuts'
                self.assertEqual(Path(desktop._shell_link(folder_link).GetPath(0)[0]), shortcuts)
                for name, args, _ in desktop.launch_shortcuts():
                    link = desktop._shell_link(shortcuts / name)
                    self.assertEqual(Path(link.GetPath(0)[0]), exe)
                    self.assertEqual(link.GetArguments(), args)
                    self.assertEqual(Path(link.GetWorkingDirectory()), exe.parent)
                    store = link.QueryInterface(propsys.IID_IPropertyStore)
                    self.assertEqual(store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue(), desktop.APP_ID)
                with self.assertRaises(FileExistsError):
                    desktop._write_link(start, root / 'different.exe', '', 'Other app')
                desktop.unregister_app(exe)
                delete.assert_called_once_with(winreg.HKEY_CURRENT_USER, desktop._UNINSTALL)
                self.assertFalse(start.exists())
                self.assertFalse(folder_link.exists())
                self.assertTrue(exe.exists())
                self.assertEqual(len(list(shortcuts.rglob('*.lnk'))), 23)

    @unittest.skipUnless(sys.platform == 'win32', 'Requires the Windows Shell')
    def test_setup_upgrades_only_app_owned_links_and_preserves_personal_files(self):
        import win32api
        import winreg
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as work:
            root = Path(work).resolve()
            old, new = root / 'old' / 'PPT_Finder.exe', root / 'installed' / 'PPT_Finder.exe'
            for exe in (old, new):
                exe.parent.mkdir()
                exe.touch()
            version = {'ProductVersionMS': 65538, 'ProductVersionLS': 196612}
            with (patch.object(desktop, 'start_link', return_value=root / 'Start' / 'PPT Finder.lnk'),
                  patch.object(win32api, 'GetFileVersionInfo', return_value=version),
                  patch.object(winreg, 'CreateKeyEx') as create, patch.object(winreg, 'DeleteKey') as delete):
                desktop.register_app(old, installer_managed=True)
                desktop.register_app(new, installer_managed=True)
                self.assertEqual(desktop._previous_app(desktop.start_link()), new)
                keep = new.parent / 'Shortcuts' / 'Desktop' / 'notes.txt'
                keep.touch()
                desktop.unregister_app(new, installer_managed=True)
                self.assertTrue(keep.exists())
                self.assertFalse(desktop.options_link().exists())
                self.assertFalse(desktop.start_link().exists())
                self.assertFalse(list((new.parent / 'Shortcuts').rglob('*.lnk')))
                self.assertEqual(len(list((old.parent / 'Shortcuts').rglob('*.lnk'))), 23)
                create.assert_not_called()
                delete.assert_not_called()
