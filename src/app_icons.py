"""Local icon storage and Windows shell integration for ok-IN."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from subprocess import list2cmdline
from tempfile import NamedTemporaryFile

import pythoncom
from win32com import storagecon
from PIL import Image, ImageOps
from win32com.propsys import propsys, pscon
from win32com.shell import shell, shellcon


ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "icons/icon.ico"
APP_ID = "Aliga21.ok-IN"
SLGP_RAWPATH = 0x4
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def make_icon(source):
    """Prepare one self-contained Windows icon without retaining the original image."""
    with Image.open(source, formats=("JPEG", "PNG", "WEBP", "ICO", "BMP")) as image:
        if image.width * image.height > 50_000_000:
            raise ValueError("图片尺寸过大")
        image.draft("RGB", (512, 512))
        square = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGBA"), (256, 256),
                              method=Image.Resampling.LANCZOS)
    if square.getbbox() is None:
        raise ValueError("图片完全透明")
    data = BytesIO()
    square.info.clear()
    square.save(data, "ICO", sizes=[(s, s) for s in SIZES])
    return data.getvalue()


def current_icon(folder):
    folder = Path(folder) / "appearance"
    try:
        digest = (folder / "current.txt").read_text("ascii")
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
            path = folder / f"{digest}.ico"
            if path.stat().st_size <= 1024 * 1024 and sha256(path.read_bytes()).hexdigest() == digest:
                with Image.open(path, formats=("ICO",)) as icon:
                    icon.load()
                return path
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        pass
    return DEFAULT


def _replace(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save_icon(folder, data):
    folder = Path(folder) / "appearance"
    marker = folder / "current.txt"
    if data is None:
        marker.unlink(missing_ok=True)
        return DEFAULT
    folder.mkdir(parents=True, exist_ok=True)
    # The shell caches icon files by name. Give each image a distinct path.
    digest = sha256(data).hexdigest()
    path = folder / f"{digest}.ico"
    _replace(path, data)
    _replace(marker, digest.encode("ascii"))
    return path


def set_taskbar_icon(hwnd, icon):
    launcher = ROOT / "ok-IN.exe"
    command = [launcher] if launcher.is_file() else [ROOT / ".venv/Scripts/pythonw.exe", ROOT / "main.py"]
    store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
    for key, value in (
        (pscon.PKEY_AppUserModel_RelaunchCommand, list2cmdline(command)),
        (pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, "ok-IN"),
        (pscon.PKEY_AppUserModel_RelaunchIconResource, f"{icon},0"),
        (pscon.PKEY_AppUserModel_ID, APP_ID),
    ):
        store.SetValue(key, propsys.PROPVARIANTType(value))
    store.Commit()


def _is_ours(link):
    target = Path(link.GetPath(SLGP_RAWPATH)[0])
    if target == ROOT / "ok-IN.exe":
        return True
    if target not in (ROOT / ".venv/Scripts/pythonw.exe", ROOT / "runtime/pythonw.exe"):
        return False
    script = Path(link.GetArguments().strip().removeprefix("-s ").strip('"'))
    return Path(link.GetWorkingDirectory()) / script == ROOT / "main.py"


def update_link(path, icon):
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                     shell.IID_IShellLink)
    file = link.QueryInterface(pythoncom.IID_IPersistFile)
    file.Load(str(path))
    if not _is_ours(link):
        return False
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    if (link.GetIconLocation() == (str(icon), 0)
            and store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == APP_ID):
        return True
    file.Load(str(path), storagecon.STGM_READWRITE)
    if not _is_ours(link):
        return False
    link.SetIconLocation(str(icon), 0)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID))
    store.Commit()
    file.Save(str(path), True)
    shell.SHChangeNotify(shellcon.SHCNE_UPDATEITEM, shellcon.SHCNF_PATHW, str(path), None)
    return True


def shortcut_paths():
    def folder(key):
        return Path(shell.SHGetFolderPath(0, key, 0, 0))

    for key in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_COMMON_DESKTOPDIRECTORY):
        for name in ("ok-IN.lnk", "AutoNikki.lnk"):
            yield folder(key) / name
    for key in (shellcon.CSIDL_PROGRAMS, shellcon.CSIDL_COMMON_PROGRAMS):
        yield folder(key) / "ok-IN/ok-IN.lnk"
    pinned = folder(shellcon.CSIDL_APPDATA) / "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar"
    yield from pinned.glob("*.lnk")


def sync_shortcuts(icon):
    failed = []
    for path in shortcut_paths():
        try:
            if path.is_file():
                update_link(path, icon)
        except (OSError, pythoncom.com_error):
            failed.append(path)
    return failed
