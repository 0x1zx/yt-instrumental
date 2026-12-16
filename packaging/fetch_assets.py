#!/usr/bin/env python3
"""Download yt-dlp, deno, ffmpeg, ffprobe and the UVR model into bin/ and models/.

    uv run build/fetch_assets.py            # fetch whatever is missing
    uv run build/fetch_assets.py --force    # re-download everything

Versions and URLs live in build/tools.toml. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
import shutil
import ssl
import stat
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = Path(__file__).with_name("tools.toml")
BIN = ROOT / "bin"
MODELS = ROOT / "models"
EXE = ".exe" if sys.platform == "win32" else ""


def current_platform() -> str:
    # sysconfig describes the Python build itself, so it stays correct for an
    # x64 Python running under emulation on a Windows ARM machine.
    tag = sysconfig.get_platform()
    if tag == "win-amd64":
        return "windows-x64"
    if sys.platform == "darwin":
        machine = platform.machine().lower()
        if machine == "arm64":
            return "macos-arm64"
        if machine in ("x86_64", "amd64"):
            return "macos-x64"

    sys.exit(
        f"Unsupported platform: {tag}. On Windows use an x64 Python "
        "(it also runs on ARM64 via emulation)."
    )


def pick(spec: dict, plat: str) -> dict | None:
    """Exact platform table first, then the OS family ("windows" / "macos")."""
    return spec.get(plat) or spec.get(plat.split("-")[0])


def ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def download(url: str, dest: Path) -> str:
    """Stream `url` to `dest`, return its sha256."""
    req = urllib.request.Request(url, headers={"User-Agent": "yt-instrumental-build"})
    digest = hashlib.sha256()
    part = dest.with_suffix(dest.suffix + ".part")
    with (
        urllib.request.urlopen(req, context=ssl_context(), timeout=60) as r,
        open(part, "wb") as f,
    ):
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                print(
                    f"\r  {done / 1e6:7.1f} / {total / 1e6:.1f} MB", end="", flush=True
                )
    print()
    part.replace(dest)
    return digest.hexdigest()


class Downloader:
    """Downloads each URL once per run (ffmpeg and ffprobe share one zip on Windows)."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.cache: dict[str, tuple[Path, str]] = {}

    def get(self, urls: list[str]) -> tuple[Path, str]:
        for url in urls:
            if url in self.cache:
                return self.cache[url]
            print(f"  downloading {url}")
            dest = self.tmp / f"dl_{len(self.cache)}"
            try:
                result = (dest, download(url, dest))
            except (urllib.error.URLError, OSError) as e:
                print(f"  failed ({e}); trying next source")
                continue
            self.cache[url] = result
            return result
        sys.exit("All download sources failed: " + ", ".join(urls))


def extract_member(archive: Path, name: str, dest: Path) -> None:
    """Copy the file called `name` out of a zip, wherever it sits inside it."""
    with zipfile.ZipFile(archive) as z:
        for entry in z.namelist():
            if Path(entry).name == name:
                with z.open(entry) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
                return
    sys.exit(f"{name} not found inside {archive.name}")


def install_tool(name: str, spec: dict, plat: str, dl: Downloader, force: bool) -> None:
    dest = BIN / (name + EXE)
    if dest.exists() and not force:
        print(f"[skip] {dest.relative_to(ROOT)} already exists")
        return
    entry = pick(spec, plat)
    if entry is None:
        print(f"[skip] {name}: not defined for {plat}")
        return

    print(f"{name} {spec.get('version', '')}")
    urls = [u.format(version=spec.get("version", "")) for u in entry["urls"]]
    path, digest = dl.get(urls)
    expected = entry.get("sha256")
    if expected and expected.lower() != digest:
        sys.exit(
            f"sha256 mismatch for {name}:\n  expected {expected}\n  got      {digest}"
        )
    if not expected:
        print(f'  sha256 = "{digest}"   # paste into tools.toml to pin')

    BIN.mkdir(exist_ok=True)
    if entry.get("archive") == "zip":
        extract_member(path, name + EXE, dest)
    else:
        shutil.copy2(path, dest)
    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def install_model(spec: dict, dl: Downloader, force: bool) -> None:
    dest = MODELS / spec["filename"]
    if dest.exists() and dest.stat().st_size > 0 and not force:
        print(f"[skip] {dest.relative_to(ROOT)} already exists")
        return
    print(f"model {spec['filename']}")
    path, digest = dl.get([spec["url"]])
    if spec.get("sha256") and spec["sha256"].lower() != digest:
        sys.exit(f"sha256 mismatch for {spec['filename']}")
    MODELS.mkdir(exist_ok=True)
    shutil.copy2(path, dest)


def verify(tools: dict) -> None:
    print("\n---- installed ----")
    for name, spec in tools.items():
        exe = BIN / (name + EXE)
        if not exe.exists():
            continue
        out = subprocess.run(
            [str(exe), *spec.get("verify", ["--version"])],
            capture_output=True,
            text=True,
            timeout=60,
        )
        first = (out.stdout or out.stderr).strip().splitlines()[:1]
        print(f"{name}: {first[0] if first else '(no output)'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="re-download everything")
    args = ap.parse_args()

    manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    plat = current_platform()
    print(f"Platform: {plat}\n")

    with tempfile.TemporaryDirectory() as tmp:
        dl = Downloader(Path(tmp))
        for name, spec in manifest["tools"].items():
            install_tool(name, spec, plat, dl, args.force)
        for spec in manifest["models"].values():
            install_model(spec, dl, args.force)

    if (
        sys.platform == "darwin"
    ):  # clear the quarantine flag in case of browser downloads
        subprocess.run(
            ["xattr", "-dr", "com.apple.quarantine", str(BIN)], capture_output=True
        )
    verify(manifest["tools"])


if __name__ == "__main__":
    main()
