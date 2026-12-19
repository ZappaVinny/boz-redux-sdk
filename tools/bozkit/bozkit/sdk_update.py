"""SDK updates from GitHub releases, like the client launcher's (no Qt: the SDK app runs it).

A release folder lists its own files in files.txt (tools/package_release.sh). An update unpacks
the new package, moves the files the old one listed out to update/old and the new ones in, and
puts everything back if a step fails. Files the release doesn't list (the user's blender/
folder, a .venv, anything added) are never touched. A Git checkout has no files.txt: it gets the
download page instead.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tomllib
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

REPOSITORY = 'ZappaVinny/boz-redux-sdk'
API = f'https://api.github.com/repos/{REPOSITORY}/releases'
PAGE = f'https://github.com/{REPOSITORY}/releases/latest'
FILES = 'files.txt'
SUMS = 'SHA256SUMS'
UPDATE = 'update'
# Folders an update never writes into, even when a package lists them.
PROTECTED = ('update/', 'blender/', '.venv/', '.git/')


class UpdateError(Exception):
    pass


@dataclass
class Asset:
    name: str
    url: str
    size: int = 0


@dataclass
class Release:
    tag: str
    version: str
    title: str = ''
    notes: str = ''
    page: str = ''
    prerelease: bool = False
    assets: list[Asset] = field(default_factory=list)

    def asset(self, name: str) -> Asset | None:
        return next((item for item in self.assets if item.name == name), None)


def api_url() -> str:
    """GitHub's release list; BOZ_SDK_UPDATE_API replaces it (tests)."""
    return os.environ.get('BOZ_SDK_UPDATE_API') or API


def parse_releases(data) -> list[Release]:
    releases = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict) or item.get('draft') or not item.get('tag_name'):
            continue
        tag = str(item['tag_name'])
        assets = [Asset(str(a.get('name', '')), str(a.get('browser_download_url', '')),
                        int(a.get('size') or 0))
                  for a in item.get('assets') or [] if isinstance(a, dict)]
        releases.append(Release(tag, tag.lstrip('vV'), str(item.get('name') or tag),
                                str(item.get('body') or ''), str(item.get('html_url') or PAGE),
                                bool(item.get('prerelease')), assets))
    return releases


def _split(version: str) -> tuple[list[int], str]:
    text = version.strip().lstrip('vV').split('+', 1)[0]
    text, _, pre = text.partition('-')
    numbers = [int(part) if part.isdigit() else 0 for part in text.split('.')]
    return (numbers + [0, 0, 0])[:max(3, len(numbers))], pre


def _compare_pre(a: str, b: str) -> int:
    left, right = a.split('.'), b.split('.')
    for x, y in zip(left, right):
        if x == y:
            continue
        if x.isdigit() and y.isdigit():
            return -1 if int(x) < int(y) else 1
        if x.isdigit() != y.isdigit():
            return -1 if x.isdigit() else 1
        return -1 if x < y else 1
    return (len(left) > len(right)) - (len(left) < len(right))


def compare_versions(a: str, b: str) -> int:
    """<0 when a is older than b; "0.4.0-dev" is older than "0.4.0"."""
    (na, pa), (nb, pb) = _split(a), _split(b)
    width = max(len(na), len(nb))
    na, nb = na + [0] * (width - len(na)), nb + [0] * (width - len(nb))
    if na != nb:
        return -1 if na < nb else 1
    if pa == pb:
        return 0
    if not pa or not pb:
        return 1 if not pa else -1
    return _compare_pre(pa, pb)


def newer_release(releases: list[Release], current: str, beta: bool = False) -> Release | None:
    """The newest release newer than *current* (pre-releases only with beta)."""
    best = None
    for release in releases:
        if release.prerelease and not beta:
            continue
        if compare_versions(release.version, current) > 0 and (
                best is None or compare_versions(release.version, best.version) > 0):
            best = release
    return best


def package_name(tag: str, windows: bool | None = None) -> str:
    """This SDK's package in a release: the Windows ZIP (with boz-sdk.exe) or the plain one."""
    if windows is None:
        windows = sys.platform == 'win32' and bool(getattr(sys, 'frozen', False))
    return f'BOZ-Redux-SDK-{tag}-windows.zip' if windows else f'BOZ-Redux-SDK-{tag}.zip'


def sha256_for(sums: str, name: str) -> str:
    """The hash a SHA256SUMS file gives for *name* ('' when it lists none)."""
    for line in sums.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1].lstrip('*') == name and re.fullmatch(r'[0-9a-fA-F]{64}', parts[0]):
            return parts[0].lower()
    return ''


def updatable(root: Path) -> bool:
    """Whether this SDK folder is an unpacked release (files.txt), which updates can replace."""
    return (Path(root) / FILES).is_file()


def read_list(path: Path) -> list[str]:
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    return [line.strip() for line in lines if line.strip() and not line.startswith('#')]


def write_list(folder: Path) -> list[str]:
    """Writes folder/files.txt: every file under folder (itself included), sorted."""
    folder = Path(folder)
    names = sorted({p.relative_to(folder).as_posix() for p in folder.rglob('*')
                    if p.is_file() or p.is_symlink()} | {FILES})
    (folder / FILES).write_text('\n'.join(names) + '\n', encoding='utf-8', newline='\n')
    return names


def safe_path(path: str) -> bool:
    if not path or path.startswith('/') or '\\' in path or ':' in path:
        return False
    parts = path.split('/')
    return '..' not in parts and '.' not in parts and '' not in parts


def protected(path: str) -> bool:
    return any(path.startswith(folder) for folder in PROTECTED)


def extract(archive: Path, folder: Path) -> Path:
    """Unpacks a release ZIP into folder, keeping the executable bits, and returns its SDK folder
    (the one holding files.txt)."""
    folder = Path(folder)
    with zipfile.ZipFile(archive) as package:
        for info in package.infolist():
            if not safe_path(info.filename.rstrip('/')):
                raise UpdateError(f'the update holds a bad path: {info.filename}')
            target = folder / info.filename
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(info) as source, open(target, 'wb') as out:
                shutil.copyfileobj(source, out)
            mode = info.external_attr >> 16
            if mode & 0o111 and os.name != 'nt':
                target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    found = [p.parent for p in folder.glob(f'*/{FILES}')] + ([folder] if (folder / FILES).is_file() else [])
    if len(found) != 1:
        raise UpdateError('the update is not an SDK package (no files.txt)')
    return found[0]


def dependencies(root: Path) -> list[str]:
    """The Python packages the SDK needs (pyproject.toml), to tell whether pip must run again."""
    try:
        project = tomllib.loads((Path(root) / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return []
    extras = project.get('optional-dependencies', {})
    return sorted(project.get('dependencies', []) + [d for v in extras.values() for d in v])


def apply_update(root: Path, package: Path) -> None:
    """Replaces the files of the SDK in *root* with the unpacked *package* (its files.txt) and
    removes those the new one no longer has. The old files go to root/update/old; a failure puts
    them back."""
    root, package = Path(root), Path(package)
    new = read_list(package / FILES)
    old = read_list(root / FILES)
    for name in new + old:
        if not safe_path(name):
            raise UpdateError(f'bad path in files.txt: {name}')
    new = [n for n in new if not protected(n)]
    old = [n for n in old if not protected(n)]
    for name in new:
        if not (package / name).is_file() and not (package / name).is_symlink():
            raise UpdateError(f'the update is missing {name}')
    backup = root / UPDATE / 'old'
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)
    moved: list[str] = []      # old files now in backup
    placed: list[str] = []     # new files now in root
    try:
        for name in sorted(set(old) | set(new)):
            target = root / name
            if target.is_file() or target.is_symlink():
                keep = backup / name
                keep.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, keep)
                moved.append(name)
        for name in new:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(package / name, target)
            placed.append(name)
    except OSError as exc:
        for name in placed:
            try:
                (root / name).unlink()
            except OSError:
                pass
        for name in moved:
            try:
                os.replace(backup / name, root / name)
            except OSError:
                pass
        raise UpdateError(f'the files could not be replaced ({exc}); the SDK is unchanged') from exc
    # Folders the old release had that are now empty.
    for name in sorted(set(old) - set(new), key=lambda n: -n.count('/')):
        parent = (root / name).parent
        while parent != root:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


def finish_update(root: Path) -> None:
    """After a restart: removes what an update left behind (root/update)."""
    shutil.rmtree(Path(root) / UPDATE, ignore_errors=True)


# Network


def _request(url: str, accept: str = '') -> urllib.request.Request:
    headers = {'User-Agent': 'boz-redux-sdk-updater'}
    if accept:
        headers['Accept'] = accept
    return urllib.request.Request(url, headers=headers)


def fetch_releases(timeout: float = 15) -> list[Release]:
    try:
        with urllib.request.urlopen(_request(api_url(), 'application/vnd.github+json'),
                                    timeout=timeout) as response:
            return parse_releases(json.loads(response.read().decode('utf-8')))
    except (OSError, ValueError) as exc:
        raise UpdateError(f'could not ask GitHub for releases ({exc})') from exc


def download(url: str, target: Path, size: int = 0, progress=None, stop=None,
             timeout: float = 30) -> str:
    """Downloads url to target and returns its SHA-256. progress(fraction) as it goes; stop()
    true cancels."""
    digest = hashlib.sha256()
    done = 0
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout) as response, \
                open(target, 'wb') as out:
            total = size or int(response.headers.get('Content-Length') or 0)
            while True:
                if stop and stop():
                    raise UpdateError('cancelled')
                block = response.read(1 << 16)
                if not block:
                    break
                out.write(block)
                digest.update(block)
                done += len(block)
                if progress and total:
                    progress(min(1.0, done / total))
    except OSError as exc:
        raise UpdateError(f'the download failed ({exc})') from exc
    return digest.hexdigest()


def install(release: Release, root: Path, progress=None, stop=None) -> str:
    """Downloads, checks and puts in place *release* for the SDK in *root*. Returns a note to
    show afterwards ('' or what the user still has to do)."""
    root = Path(root)
    if not updatable(root):
        raise UpdateError('this SDK is not an unpacked release; download the new one instead')
    name = package_name(release.tag)
    asset, sums_asset = release.asset(name), release.asset(SUMS)
    if asset is None:
        raise UpdateError(f'the release has no {name}')
    if sums_asset is None:
        raise UpdateError('the release has no checksums (SHA256SUMS)')
    work = root / UPDATE
    finish_update(root)
    work.mkdir(parents=True)
    try:
        download(sums_asset.url, work / SUMS, stop=stop)
        expected = sha256_for((work / SUMS).read_text(encoding='utf-8', errors='replace'), name)
        if not expected:
            raise UpdateError(f'SHA256SUMS has no line for {name}')
        got = download(asset.url, work / name, asset.size, progress, stop)
        if got != expected:
            raise UpdateError('the download is damaged (its checksum does not match)')
        before = dependencies(root)
        package = extract(work / name, work / 'new')
        apply_update(root, package)
    except UpdateError:
        # apply_update put the old files back; keep update/old only if some are still in it.
        if not any(p.is_file() for p in (work / 'old').rglob('*')):
            finish_update(root)
        raise
    for leftover in (work / name, work / 'new', work / SUMS):
        if leftover.is_dir():
            shutil.rmtree(leftover, ignore_errors=True)
        elif leftover.exists():
            leftover.unlink()
    if not getattr(sys, 'frozen', False) and dependencies(root) != before:
        return ("This version needs other Python packages. In the SDK folder, run: "
                "python3 -m pip install -e '.[desktop]'")
    return ''


def restart_command() -> list[str]:
    """How to start the SDK app again after an update."""
    if getattr(sys, 'frozen', False):
        return [sys.executable, *sys.argv[1:]]
    return [sys.executable, '-m', 'bozkit.desktop', *sys.argv[1:]]
