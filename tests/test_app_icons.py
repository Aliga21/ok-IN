from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pythoncom
from PIL import Image
from win32com.propsys import propsys, pscon
from win32com.shell import shell

from src import app_icons as icons


class AppIconsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_sizes_crop_orientation_and_persistence(self):
        source = self.folder / "我的图片.jpg"
        photo = Image.new("RGB", (800, 400), "red")
        photo.paste("green", (200, 0, 600, 400))
        photo.save(source)
        data = icons.make_icon(source)
        source.unlink()
        path = icons.save_icon(self.folder, data)
        self.assertEqual(icons.current_icon(self.folder), path)
        with Image.open(path) as saved:
            self.assertEqual(saved.ico.sizes(), {(s, s) for s in icons.SIZES})
            self.assertGreater(saved.getpixel((5, 100))[1], 100)
        path.write_bytes(b"corrupt")
        self.assertEqual(icons.current_icon(self.folder), icons.DEFAULT)
        icons.save_icon(self.folder, data)
        icons.save_icon(self.folder, None)
        self.assertEqual(icons.current_icon(self.folder), icons.DEFAULT)

    def test_invalid_images(self):
        with self.assertRaises(OSError):
            icons.make_icon(BytesIO(b"invalid"))
        empty = BytesIO()
        Image.new("RGBA", (128, 128)).save(empty, "PNG")
        with self.assertRaises(ValueError):
            icons.make_icon(empty)

    def make_link(self, target, args):
        path = self.folder / "ok-IN.lnk"
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                         shell.IID_IShellLink)
        link.SetPath(str(target))
        link.SetArguments(args)
        link.SetWorkingDirectory(str(icons.ROOT))
        link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), True)
        return path

    def test_source_and_installed_links(self):
        for exe, args in ((".venv/Scripts/pythonw.exe", f'"{icons.ROOT / "main.py"}"'),
                          ("ok-IN.exe", "")):
            path = self.make_link(icons.ROOT / exe, args)
            custom = icons.save_icon(self.folder, icons.make_icon(icons.ROOT / "icons/icon.png"))
            for icon in (custom, icons.DEFAULT):
                self.assertTrue(icons.update_link(path, icon))
                link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                                 shell.IID_IShellLink)
                link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
                self.assertEqual(link.GetIconLocation(), (str(icon), 0))
                self.assertEqual(link.GetArguments(), args)
                self.assertEqual(Path(link.GetPath(icons.SLGP_RAWPATH)[0]), icons.ROOT / exe)
                store = link.QueryInterface(propsys.IID_IPropertyStore)
                self.assertEqual(store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue(), icons.APP_ID)

    def test_unrelated_shortcut_untouched(self):
        path = self.make_link(icons.ROOT / ".venv/Scripts/pythonw.exe", "unrelated.py")
        before = path.read_bytes()
        self.assertFalse(icons.update_link(path, icons.DEFAULT))
        self.assertEqual(path.read_bytes(), before)
