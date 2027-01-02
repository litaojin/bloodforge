"""Offline integration checks for the Linux CI Blender installer."""

import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest


INSTALLER = Path(__file__).resolve().parents[1] / "install_blender_lts.sh"
VERSION = "4.5.18"
STEM = f"blender-{VERSION}-linux-x64"
ARCHIVE = f"{STEM}.tar.xz"
URL_PATH = f"release/Blender{VERSION.rsplit('.', 1)[0]}/{ARCHIVE}"
ORIGIN = f"https://download.blender.org/{URL_PATH}"
MIRROR = f"https://mirrors.ocf.berkeley.edu/blender/{URL_PATH}"

# Only the transport is faked. The installer runs its real digest and tar commands.
CURL_FIXTURE = """#!/usr/bin/env python3
import os
from pathlib import Path
import sys

args = sys.argv[1:]
url, = [arg for arg in args if arg.startswith('https://')]
with open(os.environ['CURL_LOG'], 'a') as log:
    log.write(url + '\\n')
out = Path(args[args.index('-o') + 1])
case = os.environ['CURL_CASE']
origin = url.startswith('https://download.blender.org/')
if not origin and out.exists():
    sys.exit('mirror must not inherit a partial archive')
if case.isdecimal():
    out.write_bytes(b'partial download')
    sys.exit(int(case) if origin else 22)
if case == 'offline' or (origin and case in ('mirror', 'bad-mirror')):
    out.write_bytes(b'partial download')
    print('curl: (22) The requested URL returned error: 403', file=sys.stderr)
    sys.exit(22)
if case in ('bad-origin', 'bad-mirror'):
    out.write_bytes(b'not the pinned archive')
    sys.exit(0)
out.write_bytes(Path(os.environ['CURL_FIXTURE']).read_bytes())
"""


class BlenderLTSFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / "cache"
        self.log = self.root / "curl.log"
        self.fixture = self.root / ARCHIVE
        blender = self.root / "blender"
        blender.write_text(f"#!/bin/sh\necho Blender {VERSION}\n")
        blender.chmod(0o755)
        with tarfile.open(self.fixture, "w:xz") as archive:
            archive.add(blender, arcname=f"{STEM}/blender")
        self.digest = hashlib.sha256(self.fixture.read_bytes()).hexdigest()
        curl = self.root / "curl"
        curl.write_text(CURL_FIXTURE)
        curl.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}",
                        RUNNER_TEMP=str(self.root), CURL_LOG=str(self.log),
                        CURL_FIXTURE=str(self.fixture))


class BlenderLTSDownload(BlenderLTSFixture):
    def install(self, case="ok"):
        # The override is only for replaying the historical workflow in RED.
        installer = os.environ.get("BLENDER_LTS_TEST_INSTALLER", str(INSTALLER))
        return subprocess.run(["bash", installer, VERSION, self.digest, str(self.cache)],
                              env=dict(self.env, CURL_CASE=case), text=True,
                              capture_output=True, timeout=10)

    def assertInstalled(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        binary = Path(result.stdout.strip())
        self.assertEqual(binary.name, "blender")
        self.assertEqual(subprocess.check_output([binary], text=True).strip(), f"Blender {VERSION}")
        return binary

    def test_verified_cold_install_can_be_restored_with_network_unavailable(self):
        first = self.assertInstalled(self.install())
        requests = self.log.read_text()
        self.assertEqual(requests.splitlines(), [ORIGIN])
        second = self.assertInstalled(self.install("offline"))
        self.assertNotEqual(first, second, "must unpack verified bytes into a fresh directory")
        self.assertEqual(self.log.read_text(), requests, "warm install must not call curl")

    def test_origin_403_uses_verified_mirror(self):
        self.assertInstalled(self.install("mirror"))
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN, MIRROR])
        self.assertEqual((self.cache / ARCHIVE).read_bytes(), self.fixture.read_bytes())

    def test_corrupt_restore_is_replaced_with_verified_bytes(self):
        self.cache.mkdir()
        cached = self.cache / ARCHIVE
        cached.write_bytes(b"corrupt restore")
        result = self.install()
        self.assertInstalled(result)
        self.assertIn("Discarding invalid Blender", result.stderr)
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN])
        self.assertEqual(cached.read_bytes(), self.fixture.read_bytes())

    def assertRefused(self, result):
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "", "must not export an executable path")
        self.assertEqual(list(self.cache.iterdir()), [], "must not leave partial or unverified bytes")
        self.assertEqual(list(self.root.glob("blender-lts.*")), [], "must not leave an installation")

    def test_origin_and_mirror_403_with_corrupt_restore_fail_closed(self):
        self.cache.mkdir()
        (self.cache / ARCHIVE).write_bytes(b"corrupt restore")
        result = self.install("offline")
        self.assertRefused(result)
        self.assertEqual(result.returncode, 22, result.stderr)
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN, MIRROR])

    def test_origin_digest_mismatch_does_not_fall_back(self):
        self.assertRefused(self.install("bad-origin"))
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN])

    def test_origin_local_write_error_preserves_status_without_mirror(self):
        result = self.install("23")
        self.assertRefused(result)
        self.assertEqual((result.returncode, self.log.read_text().splitlines()), (23, [ORIGIN]))

    def test_origin_tls_verification_error_preserves_status_without_mirror(self):
        result = self.install("60")
        self.assertRefused(result)
        self.assertEqual((result.returncode, self.log.read_text().splitlines()), (60, [ORIGIN]))

    def test_mirror_digest_mismatch_fails_closed(self):
        self.assertRefused(self.install("bad-mirror"))
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN, MIRROR])

    def test_verified_archive_without_blender_is_not_cached(self):
        with tarfile.open(self.fixture, "w:xz"):
            pass
        self.digest = hashlib.sha256(self.fixture.read_bytes()).hexdigest()
        self.assertRefused(self.install())
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN])


class BlenderLTSWorkflow(BlenderLTSFixture):
    # Replay the Linux job's literal run block, with GitHub's cache output injected.
    def run_install_step(self, hit, case):
        workflow = INSTALLER.parents[1] / ".github/workflows/ci.yml"
        step = workflow.read_text().split(
            "      - name: Install checksum-pinned Blender LTS fixture authors\n", 1
        )[1].split("\n      - name: ", 1)[0]
        script = "\n".join(line.removeprefix("          ") for line in
                           step.split("        run: |\n", 1)[1].splitlines())
        output = self.root / "github.env"
        output.touch()
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", script],
            cwd=workflow.parents[2], capture_output=True, text=True, timeout=10,
            env=dict(self.env, BLENDER_CACHE_HIT=hit, CURL_CASE=case,
                     GITHUB_ENV=str(output), BLENDER45_VERSION=VERSION,
                     BLENDER52_VERSION=VERSION, BLENDER45_SHA256=self.digest,
                     BLENDER52_SHA256=self.digest),
        )

    def test_non_exact_restore_is_discarded_even_if_archive_has_pinned_digest(self):
        cache = self.root / "blender-lts-archives"
        cache.mkdir()
        (cache / ARCHIVE).write_bytes(self.fixture.read_bytes())
        extra = cache / "unrelated"
        extra.write_bytes(b"not a verified member")
        result = self.run_install_step("false", "ok")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().splitlines() if self.log.exists() else [],
                         [ORIGIN], "non-exact restore must fetch fresh bytes")
        self.assertFalse(extra.exists())

    def test_exact_restore_reuses_verified_archive_without_network(self):
        cache = self.root / "blender-lts-archives"
        cache.mkdir()
        (cache / ARCHIVE).write_bytes(self.fixture.read_bytes())
        result = self.run_install_step("true", "offline")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.log.exists())

    def test_cache_miss_recreates_directory_without_following_symlink(self):
        outside = self.root / "untouched"
        outside.mkdir()
        (outside / ARCHIVE).write_bytes(b"do not read or replace")
        cache = self.root / "blender-lts-archives"
        cache.symlink_to(outside, target_is_directory=True)
        result = self.run_install_step("", "ok")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(cache.is_symlink())
        self.assertEqual((outside / ARCHIVE).read_bytes(), b"do not read or replace")
        self.assertEqual(self.log.read_text().splitlines(), [ORIGIN])

    def test_cache_save_excludes_unverified_members(self):
        workflow = (INSTALLER.parents[1] / ".github/workflows/ci.yml").read_text()
        save = workflow.split("      - name: Save verified Blender LTS archives\n", 1)[1]
        inputs = save.split("          path: ", 1)[1].split("\n          key: ", 1)[0]
        expected = {f"blender-{version}-linux-x64.tar.xz" for version in (VERSION, "5.2.6")}
        cache = self.root / "blender-lts-archives"
        cache.mkdir()
        for name in expected | {"unverified.txt"}:
            (cache / name).touch()
        selected = set()
        for path in inputs.removeprefix("|\n").splitlines():
            resolved = Path(path.strip().replace("${{ runner.temp }}", str(self.root))
                            .replace("${{ env.BLENDER45_VERSION }}", VERSION)
                            .replace("${{ env.BLENDER52_VERSION }}", "5.2.6"))
            if resolved.is_dir():
                selected.update(member.name for member in resolved.iterdir())
            elif resolved.is_file():
                selected.add(resolved.name)
        self.assertEqual(selected, expected)
        restore = workflow.split("      - name: Restore Blender LTS archives\n", 1)[1]
        self.assertEqual(restore.split("          path: ", 1)[1].split("\n          key: ", 1)[0],
                         inputs, "restore and save must use the same cache version")


if __name__ == "__main__":
    unittest.main()
