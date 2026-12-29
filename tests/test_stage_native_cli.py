import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class NativeCLITests(unittest.TestCase):
    def test_direct_blend_input_rejects_invalid_magic(self):
        if not (ROOT / '.native-venv/bin/python').exists():
            self.skipTest('run make native-setup to test direct .blend entrypoint')
        with tempfile.TemporaryDirectory() as directory:
            src = pathlib.Path(directory) / 'invalid.blend'
            src.write_bytes(b'NOT_A_BLEND_FILE')
            dest = src.with_suffix('.png')
            result = subprocess.run(['sh', str(ROOT/'bloodforge'), 'stage', 'snapshot', str(src), '-o', str(dest)], cwd='/', text=True, capture_output=True)
            self.assertFalse(dest.exists())
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(result.stderr.lower(), r'header|magic|not a blend|invalid blender|unsupported.*blend')
        self.assertNotIn('traceback', result.stderr.lower())

    def test_stage_export_does_not_claim_native_blend_can_be_rewritten(self):
        if not (ROOT / '.native-venv/bin/python').exists():
            self.skipTest('run make native-setup to test direct .blend entrypoint')
        result = subprocess.run(['sh', str(ROOT/'bloodforge'), 'stage', 'export', 'test.blend', '-o', 'copy.blend'], cwd='/', text=True, capture_output=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('read-only', result.stderr)
