#!/usr/bin/env python3
"""Architecture regression using two candidate archives and two verified Ubuntu Base tarballs."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('x86_archive', 'arm_archive', 'x86_base', 'arm_base'):
        parser.add_argument(arg, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    host = os.uname()
    if (host.sysname, host.machine) != ('Linux', 'x86_64'):
        parser.error('this regression must run on Linux x86-64')
    verifier = Path(__file__).with_name('verify-candidate-linux.py')
    cases = (
        (args.arm_archive, args.arm_base, 'root aarch64, candidate aarch64'),
        (args.arm_archive, args.x86_base, 'root x86_64, candidate aarch64'),
        (args.x86_archive, args.arm_base, 'root aarch64, candidate x86_64'),
    )
    for archive, base, expected in cases:
        with tempfile.TemporaryDirectory(prefix='bf-architecture-') as tmp:
            root = Path(tmp) / 'root'
            root.mkdir()
            sp.run(['tar', '--no-same-owner', '--exclude=./dev/*', '-xzf', base, '-C', root], check=True)
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            unused = Path(tmp) / 'unused'
            result = sp.run([sys.executable, verifier, archive, root, unused, unused, unused, digest],
                            capture_output=True, text=True, timeout=30)
            diagnostic = f'native architecture mismatch: host x86_64, {expected}; --qemu is required for emulation'
            if (result.returncode != 1 or result.stderr.strip() != diagnostic or 'PASS' in result.stdout
                    or (root / 'product/bloodforge').exists() or any((root / 'out').glob('*'))):
                raise AssertionError(f'expected pre-execution refusal: {diagnostic}\n'
                                     f'got exit {result.returncode}: {result.stdout}{result.stderr}')
            print('PASS: rejected', expected)


if __name__ == '__main__':
    main()
