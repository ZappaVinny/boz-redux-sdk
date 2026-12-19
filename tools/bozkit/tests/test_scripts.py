"""Script setting declarations and stubs."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bozkit import scripts  # noqa: E402


class ScriptTests(unittest.TestCase):
    def test_properties(self):
        text = '\n'.join([
            '---@setting delay seconds 2 "Seconds before it opens"',
            '---@setting count int 3',
            '  ---@setting armed bool true "Starts armed"',
            '---@setting label text "Hello \\"there\\"" "What it says"',
            '---@setting opens object "" The prefab it opens',
            '-- @setting not_this int 1',
            'local x = 1',
        ])
        props = scripts.parse_properties(text)
        self.assertEqual([(p.name, p.type, p.default) for p in props],
                         [('delay', 'seconds', 2.0), ('count', 'int', 3), ('armed', 'bool', True),
                          ('label', 'text', 'Hello "there"'), ('opens', 'object', '')])
        self.assertEqual(props[0].description, 'Seconds before it opens')
        self.assertEqual(props[4].description, 'The prefab it opens')
        self.assertEqual(scripts.values(props, {'delay': '5', 'armed': 'false', 'gone': 1}),
                         {'delay': 5.0, 'count': 3, 'armed': False, 'label': 'Hello "there"',
                          'opens': ''})

    def test_bad_declarations(self):
        for text in ('---@setting x colour 1', '---@setting x int abc',
                     '---@setting x int 1\n---@setting x int 2', '---@property x int 1'):
            with self.assertRaises(scripts.ScriptError):
                scripts.parse_properties(text)

    def test_templates(self):
        self.assertEqual(scripts.stub('Bare', 'empty', 'Door'),
                         'local Bare = boz.Door:extend("Bare")\n\nreturn Bare\n')
        luac = shutil.which('luac')
        for class_name, _label, _hooks in scripts.OBJECT_CLASSES:
            with tempfile.TemporaryDirectory() as temp:
                relative = scripts.new_script(temp, 'Thing', 'object', class_name)
                text = (Path(temp) / relative).read_text(encoding='utf-8')
                self.assertIn(f'local Thing = boz.{class_name}:extend("Thing")', text)
                self.assertTrue(text.endswith('return Thing\n'))
                if luac:
                    self.assertEqual(subprocess.run([luac, '-p', str(Path(temp) / relative)]).returncode, 0)
        with self.assertRaises(scripts.ScriptError):
            scripts.stub('Thing', 'object', 'Nope')
        self.assertIn('boz.Debris.start(self)', scripts.stub('Rubble', 'object', 'Debris'))
        self.assertNotIn('.start(self)', scripts.stub('Vault', 'object', 'Door'))

    def test_new_script_keeps_a_file(self):
        with tempfile.TemporaryDirectory() as temp:
            relative = scripts.new_script(temp, 'Mine', 'empty')
            (Path(temp) / relative).write_text('-- mine\n', encoding='utf-8')
            scripts.new_script(temp, 'Mine', 'object', 'Door')
            self.assertEqual((Path(temp) / relative).read_text(encoding='utf-8'), '-- mine\n')

    def test_stub(self):
        with tempfile.TemporaryDirectory() as temp:
            relative = scripts.new_script(temp, 'vault')
            self.assertEqual(relative, 'prefabs/vault.lua')
            text = (Path(temp) / relative).read_text(encoding='utf-8')
            self.assertIn('local vault = boz.Prefab:extend("vault")', text)
            self.assertIn('return vault', text)
            self.assertEqual([p.name for p in scripts.parse_properties(text)], ['message'])
            self.assertEqual(scripts.list_scripts(temp), ['prefabs/vault.lua'])
            luac = shutil.which('luac')
            if luac:
                self.assertEqual(subprocess.run([luac, '-p', str(Path(temp) / relative)]).returncode, 0)
        with self.assertRaises(scripts.ScriptError):
            scripts.stub('two words')


if __name__ == '__main__':
    unittest.main()


def test_parent_class():
    # A door of yours: the editor gives a script extending boz.Debris a door's links (Opens zones).
    assert scripts.parent_class('local Gate = boz.Debris:extend("Gate")\nreturn Gate\n') == 'Debris'
    assert scripts.parent_class('local P = boz.Prefab : extend ( "P" )') == 'Prefab'
    assert scripts.parent_class('return {}') == ''
    from bozkit import links
    assert 'door' in links.kinds_of(role='prefab', extra=links.SCRIPT_KINDS['Debris'])
