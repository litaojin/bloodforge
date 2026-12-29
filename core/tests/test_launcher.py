"""The checkout launcher exposes the same native CLI as the distributed binary."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_blend_inspect import BIN, ROOT


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        checkout = self.cwd / 'source tree'
        (checkout / 'bin').mkdir(parents=True)
        self.launcher = checkout / 'bloodforge'
        shutil.copy2(ROOT / 'bloodforge', self.launcher)
        self.binary = checkout / 'bin' / 'bloodforge'
        shutil.copy2(BIN, self.binary)

    def run_cli(self, command, *args):
        # Even with the obsolete environment knob set, the core must report its
        # own errors. No interpreters or helper tools are available on PATH.
        return subprocess.run(['/bin/sh', command, *args] if command == self.launcher else [command, *args],
                              cwd=self.cwd, env={'PATH': '/nonexistent', 'BLOODFORGE_LAUNCHER_BLEND_COMPAT': '1'},
                              capture_output=True, text=True, timeout=10)

    def test_geometry_script_matches_native_without_python(self):
        script = ROOT / 'examples' / 'beacon.bf'
        direct = self.run_cli(self.binary, script)
        result = self.run_cli(self.launcher, script)
        self.assertEqual(direct.returncode, 0, direct.stderr)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (direct.returncode, direct.stdout, direct.stderr))

    def test_still_at_nonzero_time_fails_with_native_diagnostic(self):
        scene = ROOT / 'core' / 'tests' / 'fixtures' / 'color.blend'
        for verb, opts in [('snapshot', ['--color']), ('beauty', [])]:
            with self.subTest(verb=verb):
                output = self.cwd / f'{verb}.png'
                for command in [self.binary, self.launcher]:
                    result = self.run_cli(command, 'stage', verb, scene, *opts, '--time', '1', '-o', output)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn('accepts only --time 0', result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertFalse(output.exists())

    def test_missing_binary_explains_how_to_build(self):
        self.binary.unlink()
        result = self.run_cli(self.launcher, ROOT / 'examples' / 'beacon.bf')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('run make', result.stderr)
        self.assertEqual(result.stdout, '')
