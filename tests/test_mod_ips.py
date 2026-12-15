"""Strict IPS/pchtxt production parsers and immutable complete-set validation."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ModPatchTests(unittest.TestCase):
    def test_patch_formats_and_complete_set(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'patch-tests'
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O1', str(ROOT / 'tests/test_mod_ips.c'), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
