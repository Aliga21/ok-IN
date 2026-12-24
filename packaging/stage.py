"""Build an isolated Windows runtime from the pinned packages, never copy user data."""
import argparse
from importlib.metadata import distribution
from pathlib import Path
import re
import shutil
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"


def copy_package(spec, target):
    name, version = spec.split("==")
    dist = distribution(name)
    if dist.version != version or not dist.files:
        raise RuntimeError(f"Expected {spec}, found {dist.version}")
    for file in dist.files:
        if ".." in file.parts or file.is_absolute() or "__pycache__" in file.parts:
            continue
        source = Path(dist.locate_file(file))
        if source.suffix in {".pyc", ".pyo"} or source.name == "direct_url.json":
            continue
        dest = target / file
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)


def stage(output):
    if sys.version_info[:2] != (3, 12) or sys.platform != "win32" or sys.maxsize < 2**32:
        raise RuntimeError("Use Windows x64 Python 3.12")
    base = Path(sys.base_prefix)
    runtime = output / "runtime"
    runtime.mkdir()
    for pattern in ("python*.dll", "vcruntime*.dll", "pythonw.exe", "python.exe", "LICENSE.txt"):
        for file in base.glob(pattern):
            shutil.copy2(file, runtime)
    for folder in ("DLLs", "Lib"):
        shutil.copytree(base / folder, runtime / folder, ignore=shutil.ignore_patterns(
            "site-packages", "__pycache__", "*.pyc", "test", "tests", "idlelib", "turtledemo", "ensurepip"))
    # Isolate this copy from system Python, PYTHONPATH and user packages.
    (runtime / "python312._pth").write_text(
        ".\nLib\nDLLs\nLib/site-packages\n..\nimport site\n", encoding="ascii")
    site = runtime / "Lib/site-packages"
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        spec = line.partition("#")[0].strip()
        if spec:
            copy_package(spec, site)
    for folder in ("src", "assets", "icons", "i18n"):
        for path in (ROOT / folder).rglob("*"):
            if path.suffix.lower() in {".py", ".png", ".ico", ".mo", ".npz", ".json"}:
                dest = output / path.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
    shutil.copy2(ROOT / "main.py", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        parser.error("Expected a stable release number, e.g. 0.1.0")
    BUILD.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="stage-", dir=BUILD))
    stage(output)
    config = output / "src/config.py"
    text = config.read_text(encoding="utf-8")
    text, count = re.subn(r'^version = "[^"]+"', f'version = "{args.version}"', text, flags=re.M)
    if count != 1:
        raise RuntimeError("Missing application version")
    config.write_text(text, encoding="utf-8")
    print(output)
