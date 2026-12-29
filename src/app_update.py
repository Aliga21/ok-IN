"""Download only ok-IN Windows releases and hand off to the installer."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile
from time import time
from urllib.parse import urlparse

import psutil
import requests


ROOT = Path(__file__).resolve().parents[1]
RELEASES = "https://github.com/Aliga21/ok-IN/releases"
VERSION = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}"
MAX_BYTES = 1024 ** 3
CHUNK_BYTES = 256 * 1024


class UpdateError(Exception):
    pass


def latest_version():
    with requests.get(f"{RELEASES}/latest", params={"check": int(time() // 300)},
                      allow_redirects=False, timeout=(4, 6)) as response:
        match = re.fullmatch(re.escape(RELEASES) + rf"/tag/v({VERSION})",
                             response.headers.get("Location", ""))
        return match.group(1) if response.is_redirect and match else None


def version_number(version):
    if not isinstance(version, str) or not re.fullmatch(VERSION, version):
        raise UpdateError("版本号无效，请重新检查更新。")
    return tuple(int(part) for part in version.split("."))


def installed():
    return (ROOT / "ok-IN.exe").is_file() and (ROOT / "runtime/pythonw.exe").is_file() and not (ROOT / ".git").exists()


def _asset(url):
    response = requests.get(url, stream=True, allow_redirects=False, timeout=(10, 35))
    try:
        if response.is_redirect:
            location = response.headers["Location"]
            response.close()
            parsed = urlparse(location)
            if parsed.scheme != "https" or parsed.netloc not in (
                    "release-assets.githubusercontent.com", "objects.githubusercontent.com"):
                raise UpdateError("下载地址异常，已取消更新。")
            response = requests.get(location, stream=True, allow_redirects=False, timeout=(10, 35))
        if response.status_code != 200:
            raise UpdateError("暂时无法获取安装包，请稍后重试。")
        return response
    except Exception:
        response.close()
        raise


def _checksum(base, name):
    with _asset(f"{base}/SHA256SUMS.txt") as response:
        data = response.raw.read(4097, decode_content=True)
    if len(data) <= 4096:
        pattern = re.compile(rb"([0-9a-fA-F]{64}) +\*?(?:\./)?" + re.escape(name.encode()))
        matches = {m[1].decode().lower() for line in data.splitlines() if (m := pattern.fullmatch(line))}
        if len(matches) == 1:
            return matches.pop()
    raise UpdateError("未找到对应的校验信息，已取消安装。")


def installer_path(version):
    version_number(version)
    return ROOT / "updates" / f"ok-IN-{version}-windows-x64-setup.exe"


def clear_installed_download(version):
    if installed():
        try:
            installer_path(version).unlink(missing_ok=True)
        except (OSError, UpdateError):
            pass  # Setup might still be releasing the installer.


def download_release(current, version, progress, cancel):
    if version_number(version) <= version_number(current):
        raise UpdateError("请重新检查更新。")
    if cancel.is_set():
        return None
    dest = installer_path(version)
    base = f"{RELEASES}/download/v{version}"
    expected = _checksum(base, dest.name)
    if cancel.is_set():
        return None
    dest.parent.mkdir(exist_ok=True)
    if dest.is_file() and not dest.is_symlink() and 0 < dest.stat().st_size <= MAX_BYTES:
        with dest.open("rb") as previous:
            digest = hashlib.sha256()
            while chunk := previous.read(CHUNK_BYTES):
                if cancel.is_set():
                    return None
                digest.update(chunk)
            if cancel.is_set():
                return None
            if digest.hexdigest() == expected:
                return dest
    temp = None
    try:
        with _asset(f"{base}/{dest.name}") as response:
            if cancel.is_set():
                return None
            header = response.headers.get("Content-Length")
            if header is not None and (not re.fullmatch(r"[0-9]{1,10}", header) or not 0 < int(header) <= MAX_BYTES):
                raise UpdateError("安装包大小异常，已停止下载。")
            size = int(header) if header else 0
            digest = hashlib.sha256()
            received = 0
            with NamedTemporaryFile(dir=dest.parent, prefix="ok-IN-", suffix=".part", delete=False) as file:
                temp = Path(file.name)
                for chunk in response.iter_content(CHUNK_BYTES):
                    if cancel.is_set():
                        return None
                    if not chunk:
                        continue
                    received += len(chunk)
                    if received > (size or MAX_BYTES):
                        raise UpdateError("安装包大小异常，已停止下载。")
                    file.write(chunk)
                    digest.update(chunk)
                    progress(received, size)
                    if cancel.is_set():
                        return None
        if cancel.is_set():
            return None
        if not received or (size and size != received) or digest.hexdigest() != expected:
            raise UpdateError("安装包校验失败，请重试。")
        temp.replace(dest)
        temp = None
        return dest
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def start_installer(version, *, verified=None):
    path = installer_path(version)
    if not path.is_file() or path.is_symlink():
        raise UpdateError("安装包已移走，请重新下载。")
    current = path.stat()
    if not 0 < current.st_size <= MAX_BYTES or (verified is not None and (
            not os.path.samestat(current, verified) or current.st_size != verified.st_size
            or current.st_mtime_ns != verified.st_mtime_ns)):
        raise UpdateError("安装包已变化，请重新下载。")
    pid = os.getpid()
    args = [str(path), "/SP-", "/SILENT", "/NORESTART", "/NOCLOSEAPPLICATIONS",
            "/NORESTARTAPPLICATIONS"]
    if installed():
        args.append(f"/DIR={ROOT}")
        # The Windows launcher waits for its Python child before releasing ok-IN.exe.
        try:
            parent = psutil.Process(os.getppid())
            if Path(parent.exe()) == ROOT / "ok-IN.exe":
                pid = parent.pid
        except psutil.Error:
            pass
    args.append(f"/OKINUPDATE={pid}")
    subprocess.Popen(args, cwd=path.parent, close_fds=True)
