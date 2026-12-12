"""The Maya plugin must use the same web release and verifier as the other hosts."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dcc_assistant_host import bundle as shared  # noqa: E402

from maya_assistant import bundle, surface  # noqa: E402


class SharedBundleTest(unittest.TestCase):
    def test_release_and_entry_are_owned_by_the_sdk(self):
        self.assertIs(bundle.PIN, shared.PIN)
        self.assertIs(bundle.Release, shared.Release)
        self.assertIs(bundle.NotReady, shared.NotReady)
        self.assertIs(bundle.packaged_entry, shared.packaged_entry)
        self.assertIs(surface.packaged_entry, shared.packaged_entry)
        self.assertTrue(shared.PIN)
