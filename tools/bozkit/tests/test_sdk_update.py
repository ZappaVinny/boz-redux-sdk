"""SDK updates (bozkit.sdk_update): versions, packages, swapping files, rolling back."""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from bozkit import sdk_update as up


def release_folder(base: Path, version: str, files: dict[str, str]) -> Path:
    folder = base / f'BOZ-Redux-SDK-v{version}'
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    (folder / 'pyproject.toml').write_text(
        f'[project]\nname = "boz-redux-sdk"\nversion = "{version}"\ndependencies = ["numpy"]\n',
        encoding='utf-8')
    up.write_list(folder)
    return folder


def zip_folder(folder: Path, target: Path, executable: tuple[str, ...] = ()) -> Path:
    with zipfile.ZipFile(target, 'w') as package:
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                name = f'{folder.name}/{path.relative_to(folder).as_posix()}'
                info = zipfile.ZipInfo(name)
                mode = 0o755 if path.relative_to(folder).as_posix() in executable else 0o644
                info.external_attr = (0o100000 | mode) << 16
                package.writestr(info, path.read_bytes())
    return target


class VersionTest(unittest.TestCase):
    def test_compare(self):
        self.assertLess(up.compare_versions('0.3.0', '0.4.0'), 0)
        self.assertGreater(up.compare_versions('v0.10.0', '0.9.9'), 0)
        self.assertEqual(up.compare_versions('0.4', '0.4.0'), 0)
        self.assertLess(up.compare_versions('0.4.0-dev', '0.4.0'), 0)
        self.assertLess(up.compare_versions('0.4.0-beta.2', '0.4.0-beta.10'), 0)

    def test_newer_release(self):
        releases = up.parse_releases([
            {'tag_name': 'v0.5.0-beta.1', 'prerelease': True},
            {'tag_name': 'v0.4.1'},
            {'tag_name': 'v0.4.0'},
            {'tag_name': 'v0.6.0', 'draft': True},
        ])
        self.assertEqual(up.newer_release(releases, '0.4.0').tag, 'v0.4.1')
        self.assertEqual(up.newer_release(releases, '0.4.0', beta=True).tag, 'v0.5.0-beta.1')
        self.assertIsNone(up.newer_release(releases, '0.4.1'))

    def test_package_and_sums(self):
        self.assertEqual(up.package_name('v0.5.0', windows=True), 'BOZ-Redux-SDK-v0.5.0-windows.zip')
        self.assertEqual(up.package_name('v0.5.0', windows=False), 'BOZ-Redux-SDK-v0.5.0.zip')
        sums = f'{"a" * 64}  BOZ-Redux-SDK-v0.5.0.zip\n{"b" * 64} *other.zip\n'
        self.assertEqual(up.sha256_for(sums, 'BOZ-Redux-SDK-v0.5.0.zip'), 'a' * 64)
        self.assertEqual(up.sha256_for(sums, 'other.zip'), 'b' * 64)
        self.assertEqual(up.sha256_for(sums, 'missing.zip'), '')

    def test_paths(self):
        for bad in ('../x', '/etc/x', 'a/../b', 'c:/x', 'a\\b', 'a//b', ''):
            self.assertFalse(up.safe_path(bad), bad)
        self.assertTrue(up.safe_path('tools/bozkit/x.py'))
        self.assertTrue(up.protected('blender/blender.exe'))
        self.assertFalse(up.protected('lib/boz/init.lua'))


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        old = release_folder(self.base / 'old', '0.4.0', {
            'lib/boz/init.lua': 'old', 'lib/boz/gone.lua': 'gone', 'gone/only.txt': 'x',
            'tools/navmesh/build/boz-navmesh': 'bin'})
        self.root = self.base / 'sdk'
        shutil.copytree(old, self.root)
        # The user's own files: never listed, never touched.
        (self.root / 'blender').mkdir()
        (self.root / 'blender' / 'blender').write_text('mine', encoding='utf-8')
        (self.root / 'notes.txt').write_text('mine', encoding='utf-8')
        self.new = release_folder(self.base / 'new', '0.5.0', {
            'lib/boz/init.lua': 'new', 'lib/boz/added.lua': 'added',
            'tools/navmesh/build/boz-navmesh': 'bin2'})

    def test_swaps_listed_files_only(self):
        up.apply_update(self.root, self.new)
        self.assertEqual((self.root / 'lib/boz/init.lua').read_text(encoding='utf-8'), 'new')
        self.assertTrue((self.root / 'lib/boz/added.lua').is_file())
        self.assertFalse((self.root / 'lib/boz/gone.lua').exists())
        self.assertFalse((self.root / 'gone').exists())     # emptied folder removed
        self.assertEqual((self.root / 'blender/blender').read_text(encoding='utf-8'), 'mine')
        self.assertEqual((self.root / 'notes.txt').read_text(encoding='utf-8'), 'mine')
        self.assertIn('lib/boz/added.lua', up.read_list(self.root / up.FILES))
        self.assertEqual((self.root / 'update/old/lib/boz/init.lua').read_text(encoding='utf-8'), 'old')
        up.finish_update(self.root)
        self.assertFalse((self.root / 'update').exists())

    def test_failure_puts_everything_back(self):
        real = os.replace
        calls = {'n': 0}

        def flaky(source, target):
            calls['n'] += 1
            if calls['n'] == 9:     # after the old files moved out, while new ones go in
                raise OSError('locked')
            return real(source, target)

        before = {p.relative_to(self.root).as_posix(): p.read_bytes()
                  for p in self.root.rglob('*') if p.is_file()}
        with mock.patch.object(up.os, 'replace', flaky):
            with self.assertRaises(up.UpdateError):
                up.apply_update(self.root, self.new)
        after = {p.relative_to(self.root).as_posix(): p.read_bytes()
                 for p in self.root.rglob('*') if p.is_file() and 'update/' not in
                 p.relative_to(self.root).as_posix()}
        self.assertEqual(after, before)

    def test_missing_file_changes_nothing(self):
        (self.new / 'lib/boz/added.lua').unlink()
        with self.assertRaises(up.UpdateError):
            up.apply_update(self.root, self.new)
        self.assertEqual((self.root / 'lib/boz/init.lua').read_text(encoding='utf-8'), 'old')


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.root = self.base / 'sdk'
        shutil.copytree(release_folder(self.base / 'old', '0.4.0', {'lib/boz/init.lua': 'old'}),
                        self.root)
        new = release_folder(self.base / 'new', '0.5.0', {
            'lib/boz/init.lua': 'new', 'tools/navmesh/build/boz-navmesh': 'bin'})
        self.name = up.package_name('v0.5.0')
        self.zip = zip_folder(new, self.base / self.name, ('tools/navmesh/build/boz-navmesh',))
        digest = hashlib.sha256(self.zip.read_bytes()).hexdigest()
        self.sums = self.base / 'SHA256SUMS'
        self.sums.write_text(f'{digest}  {self.name}\n', encoding='utf-8')

    def release(self, sums: Path | None = None) -> up.Release:
        return up.Release('v0.5.0', '0.5.0', assets=[
            up.Asset(self.name, self.zip.as_uri(), self.zip.stat().st_size),
            up.Asset('SHA256SUMS', (sums or self.sums).as_uri())])

    def test_install(self):
        seen = []
        note = up.install(self.release(), self.root, progress=seen.append)
        self.assertEqual((self.root / 'lib/boz/init.lua').read_text(encoding='utf-8'), 'new')
        self.assertEqual(note, '')
        self.assertTrue(seen and seen[-1] == 1.0)
        if os.name != 'nt':
            self.assertTrue(os.access(self.root / 'tools/navmesh/build/boz-navmesh', os.X_OK))
        self.assertFalse((self.root / 'update' / self.name).exists())

    def test_bad_checksum(self):
        bad = self.base / 'bad-sums'
        bad.write_text(f'{"0" * 64}  {self.name}\n', encoding='utf-8')
        with self.assertRaises(up.UpdateError):
            up.install(self.release(bad), self.root)
        self.assertEqual((self.root / 'lib/boz/init.lua').read_text(encoding='utf-8'), 'old')
        self.assertFalse((self.root / 'update').exists())

    def test_checkout_is_not_updatable(self):
        (self.root / up.FILES).unlink()
        with self.assertRaises(up.UpdateError):
            up.install(self.release(), self.root)


if __name__ == '__main__':
    unittest.main()
