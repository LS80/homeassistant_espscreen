"""A screen's override and plugins files move from the top of the ESPHome folder into `tessera/` at startup
(Firmware._migrate_sidecars), and the app follows the file a screen's YAML includes (Firmware.sidecar)."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager/app'))
from firmware import Firmware  # noqa: E402

PROFILE = ('esphome:\n  name: kitchen\npackages:\n  display:\n    url: x\n'
           '  local_overrides: !include kitchen.local.yaml\n'
           '  tessera_plugins: !include kitchen.plugins.yaml\napi:\n')
PLUGINS = ('# Written by Tessera.\npackages:\n'
           '  plugin_bus: !include ../tessera-plugins/bus/plugin.yaml\n'
           '  plugin_clock: !include {file: ../tessera-plugins/clock/plugin.yaml, vars: {"A": "1"}}\n'
           '  plugin_git:\n    url: https://github.com/x/y\n    files:\n      - path: plugin.yaml\n'
           'external_components:\n  - source: {type: local, path: ../tessera-plugins/bus/components}\n')


class SidecarMove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'esphome'
        self.root.mkdir()
        self.data = Path(self.tmp.name) / 'data'

    def tearDown(self):
        self.tmp.cleanup()

    def start(self):
        return Firmware(self.root, self.data)

    def test_both_files_move_and_the_profile_includes_them_there(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('logger:\n  level: DEBUG\n')
        (self.root / 'kitchen.plugins.yaml').write_text(PLUGINS)
        f = self.start()
        self.assertFalse((self.root / 'kitchen.local.yaml').exists())
        self.assertFalse((self.root / 'kitchen.plugins.yaml').exists())
        self.assertEqual((self.root / 'tessera' / 'kitchen.local.yaml').read_text(), 'logger:\n  level: DEBUG\n')
        profile = (self.root / 'kitchen.yaml').read_text()
        self.assertIn('  local_overrides: !include tessera/kitchen.local.yaml\n', profile)
        self.assertIn('  tessera_plugins: !include tessera/kitchen.plugins.yaml\n', profile)
        self.assertTrue(f.override('kitchen.yaml')['attached'])
        self.assertTrue(f.plugins_file('kitchen.yaml')['attached'])
        self.assertEqual(f.profiles(), [{'file': 'kitchen.yaml'}])

    def test_the_plugins_file_counts_its_includes_from_its_new_place(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.plugins.yaml').write_text(PLUGINS)
        self.start()
        text = (self.root / 'tessera' / 'kitchen.plugins.yaml').read_text()
        self.assertIn('plugin_bus: !include ../../tessera-plugins/bus/plugin.yaml\n', text)
        self.assertIn('!include {file: ../../tessera-plugins/clock/plugin.yaml, vars:', text)
        # ESPHome reads a local component's path from the config folder, so it stays as it was; so does an address.
        self.assertIn('path: ../tessera-plugins/bus/components}', text)
        self.assertIn('url: https://github.com/x/y', text)

    def test_an_override_with_its_own_include_still_reaches_that_file(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('packages:\n  mine: !include my-extra.yaml\n'
                                                      '  abs: !include /config/abs.yaml\n')
        self.start()
        text = (self.root / 'tessera' / 'kitchen.local.yaml').read_text()
        self.assertIn('mine: !include ../my-extra.yaml\n', text)
        self.assertIn('abs: !include /config/abs.yaml\n', text)

    def test_a_yaml_of_the_users_own_with_another_name_gets_the_folder_too(self):
        own = 'esphome:\n  name: lounge\npackages:\n  tessera_plugins: !include lounge.plugins.yaml\n'
        (self.root / 'living-room-display.yaml').write_text(own)
        (self.root / 'lounge.plugins.yaml').write_text('{}\n')
        self.start()
        self.assertTrue((self.root / 'tessera' / 'lounge.plugins.yaml').is_file())
        self.assertEqual((self.root / 'living-room-display.yaml').read_text(),
                         own.replace('!include lounge.plugins.yaml', '!include tessera/lounge.plugins.yaml'))

    def test_a_similar_name_is_not_taken_for_the_file(self):
        mine = 'esphome:\n  name: big\npackages:\n  local_overrides: !include bigkitchen.local.yaml\n'
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'big.yaml').write_text(mine)
        (self.root / 'kitchen.local.yaml').write_text('{}\n')
        self.start()
        self.assertEqual((self.root / 'big.yaml').read_text(), mine)
        self.assertIn('!include tessera/kitchen.local.yaml', (self.root / 'kitchen.yaml').read_text())

    def test_a_taken_name_stays_and_the_app_keeps_using_the_old_file(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('logger:\n  level: DEBUG\n')
        (self.root / 'tessera').mkdir()
        (self.root / 'tessera' / 'kitchen.local.yaml').write_text('{}\n')
        f = self.start()
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), PROFILE)
        data = f.override('kitchen.yaml')
        self.assertEqual((data['override_file'], data['attached'], data['content']),
                         ('kitchen.local.yaml', True, 'logger:\n  level: DEBUG\n'))
        f.save_override('kitchen.yaml', 'logger:\n  level: INFO\n')
        self.assertEqual((self.root / 'kitchen.local.yaml').read_text(), 'logger:\n  level: INFO\n')
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), PROFILE)

    def test_a_plugins_file_left_at_the_top_is_written_with_its_includes_from_there(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.plugins.yaml').write_text('{}\n')
        (self.root / 'tessera').mkdir()
        (self.root / 'tessera' / 'kitchen.plugins.yaml').write_text('{}\n')
        f = self.start()
        f.save_plugins('kitchen.yaml', '# Written by Tessera.\npackages:\n'
                                       '  plugin_bus: !include ../../tessera-plugins/bus/plugin.yaml\n')
        self.assertIn('!include ../tessera-plugins/bus/plugin.yaml', (self.root / 'kitchen.plugins.yaml').read_text())
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), PROFILE)

    def test_a_form_it_cannot_rewrite_leaves_the_file_where_it_is(self):
        odd = PROFILE.replace('  local_overrides: !include kitchen.local.yaml\n',
                              '  local_overrides: !include kitchen.local.yaml\n# kitchen.local.yaml is mine\n')
        (self.root / 'kitchen.yaml').write_text(odd)
        (self.root / 'kitchen.local.yaml').write_text('{}\n')
        f = self.start()
        self.assertTrue((self.root / 'kitchen.local.yaml').is_file())
        self.assertFalse((self.root / 'tessera' / 'kitchen.local.yaml').exists())
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), odd)
        self.assertTrue(f.override('kitchen.yaml')['attached'])

    def test_a_failure_on_the_way_puts_everything_back(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('logger:\n  level: DEBUG\n')
        with patch.object(Path, 'unlink', side_effect=OSError('read-only')):
            self.start()
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), PROFILE)
        self.assertEqual((self.root / 'kitchen.local.yaml').read_text(), 'logger:\n  level: DEBUG\n')

    def test_a_folder_it_cannot_write_leaves_the_profile_alone(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('{}\n')
        (self.root / 'tessera').write_text('a file, not a folder')
        self.start()
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), PROFILE)
        self.assertTrue((self.root / 'kitchen.local.yaml').is_file())

    def test_a_symbolic_link_stays_where_it_is(self):
        elsewhere = Path(self.tmp.name) / 'elsewhere.yaml'
        elsewhere.write_text('{}\n')
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').symlink_to(elsewhere)
        self.start()
        self.assertTrue((self.root / 'kitchen.local.yaml').is_symlink())
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), PROFILE)

    def test_a_second_start_changes_nothing(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('{}\n')
        (self.root / 'kitchen.plugins.yaml').write_text(PLUGINS)
        self.start()
        profile = (self.root / 'kitchen.yaml').read_text()
        plugins = (self.root / 'tessera' / 'kitchen.plugins.yaml').read_text()
        self.start()
        self.assertEqual((self.root / 'kitchen.yaml').read_text(), profile)
        self.assertEqual((self.root / 'tessera' / 'kitchen.plugins.yaml').read_text(), plugins)

    def test_a_moved_file_gives_its_path_and_include_in_tessera(self):
        (self.root / 'kitchen.yaml').write_text(PROFILE)
        (self.root / 'kitchen.local.yaml').write_text('{}\n')
        (self.root / 'kitchen.plugins.yaml').write_text('{}\n')
        f = self.start()
        self.assertEqual(f.sidecar('kitchen', f.OVERRIDE_SUFFIX),
                         (f.root / 'tessera' / 'kitchen.local.yaml', 'tessera/kitchen.local.yaml'))


if __name__ == '__main__':
    unittest.main()
