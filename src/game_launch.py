"""定位暖暖官方启动器。游戏窗口路径仅用于推断安装目录。"""
import os
from pathlib import Path
import winreg

import psutil
import win32api
import win32con
import win32file
import win32gui
import win32process


def launcher_window(path):
    """不要把标题相似的客户端、网页或其他游戏启动器当作暖暖启动器。"""
    try:
        hwnd = win32gui.FindWindow(None, "无限暖暖")
        if not hwnd:
            return None
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = Path(psutil.Process(pid).exe())
        if exe.name.lower() != "xstarter.exe" or not exe.is_relative_to(Path(path).parent):
            return None
        return hwnd
    except (psutil.Error, OSError, win32api.error):
        return None


def game_running():
    """窗口在启动动画结束前可能还没创建。"""
    return any((p.info.get("name") or "").casefold() == "x6game-win64-shipping.exe"
               for p in psutil.process_iter(["name"]))


def show_running_launcher(path):
    """启动器可能已在后台，再次运行 launcher.exe 不一定能唤起它。"""
    hwnd = launcher_window(path)
    if not hwnd:
        return False
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE if win32gui.IsIconic(hwnd) else win32con.SW_SHOW)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except (OSError, win32api.error):
            # Windows 可以拒绝切换前台窗口，已显示的启动器仍然可用。
            pass
        return bool(win32gui.IsWindowVisible(hwnd))
    except (psutil.Error, OSError, win32api.error):
        return False


def is_launcher(path):
    if not path:
        return False
    path = Path(path)
    try:
        if not path.is_absolute() or path.name.lower() != "launcher.exe" or not path.is_file():
            return False
        languages = win32api.GetFileVersionInfo(str(path), r"\VarFileInfo\Translation")
        for lang, code in languages:
            product = win32api.GetFileVersionInfo(
                str(path), fr"\StringFileInfo\{lang:04x}{code:04x}\ProductName") or ""
            if product.lower().replace(" ", "") in {"infinitynikkilauncher", "无限暖暖启动器"}:
                return True
    except (OSError, ValueError, win32api.error):
        pass
    return False


def registered_paths():
    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, uninstall, 0, winreg.KEY_READ | view) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        try:
                            with winreg.OpenKey(root, winreg.EnumKey(root, index)) as entry:
                                name = winreg.QueryValueEx(entry, "DisplayName")[0].lower().replace(" ", "")
                                if "infinitynikki" not in name and "无限暖暖" not in name:
                                    continue
                                for key in ("InstallLocation", "DisplayIcon", "UninstallString"):
                                    try:
                                        value = os.path.expandvars(winreg.QueryValueEx(entry, key)[0])
                                    except OSError:
                                        continue
                                    # 只取目录，绝不执行卸载命令或注册表中的参数。
                                    value = value.strip()
                                    if value.startswith('"'):
                                        value = value.split('"')[1]
                                    elif key != "InstallLocation":
                                        end = value.lower().find(".exe")
                                        if end < 0:
                                            continue
                                        value = value[:end + 4]
                                    if value:
                                        yield Path(value)
                        except (OSError, AttributeError, TypeError):
                            continue
            except OSError:
                continue


def common_paths():
    for drive in win32api.GetLogicalDriveStrings().split("\0"):
        if drive and win32file.GetDriveType(drive) == win32file.DRIVE_FIXED:
            for folder in ("", "Games", "Program Files", "Program Files (x86)"):
                yield Path(drive, folder, "InfinityNikki Launcher")


def find_launcher(previous=None, preferred=None):
    """依次尝试手选位置、上次运行目录、系统安装记录和常见目录。"""
    if is_launcher(preferred):
        return str(preferred)
    seen = set()
    for paths in ((previous,), registered_paths(), common_paths()):
        for source in paths:
            if not source:
                continue
            path = Path(source)
            if not path.is_absolute():
                continue
            folder = path.parent if path.suffix.lower() == ".exe" else path
            # .../InfinityNikki/X6Game/Binaries/Win64/X6Game-Win64-Shipping.exe
            for base in (folder, *folder.parents[:4]):
                if base == base.parent or base in seen:
                    continue
                seen.add(base)
                candidate = base / "launcher.exe"
                if is_launcher(candidate):
                    return str(candidate)
    return None


def preferences():
    from ok.util.config import Config
    return Config("game_launch", {"launcher": ""})


def game_executable(previous=None):
    return find_launcher(previous, preferences().get("launcher"))
