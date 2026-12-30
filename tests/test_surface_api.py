"""Keep the Maya consumer aligned with AuroraView's public host contract."""

import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from maya_assistant import surface  # noqa: E402
from maya_assistant.diagnostics import PanelUnavailable  # noqa: E402


class SurfaceApiTests(unittest.TestCase):
    def test_accepts_current_public_host_registration_api(self):
        factory = Mock()
        adapter = SimpleNamespace(
            register_host_adapter=Mock(),
            HostAdapter=object,
        )
        module = SimpleNamespace(create_frontend=factory)
        core = ModuleType("auroraview")
        core.adapter = adapter
        with patch.dict(
            sys.modules,
            {"auroraview": core, "auroraview_maya": module, "auroraview.adapter": adapter},
        ):
            self.assertIs(surface._maya_frontend(), factory)

    def test_accepts_legacy_transitional_api_for_existing_kits(self):
        factory = Mock()
        adapter = SimpleNamespace(
            register_host_package=Mock(),
            QtHostAdapterMixin=object,
        )
        module = SimpleNamespace(create_frontend=factory)
        core = ModuleType("auroraview")
        core.adapter = adapter
        with patch.dict(
            sys.modules,
            {"auroraview": core, "auroraview_maya": module, "auroraview.adapter": adapter},
        ):
            self.assertIs(surface._maya_frontend(), factory)

    def test_rejects_a_core_without_either_public_contract(self):
        adapter = SimpleNamespace()
        module = SimpleNamespace(create_frontend=Mock())
        core = ModuleType("auroraview")
        core.adapter = adapter
        with patch.dict(
            sys.modules,
            {"auroraview": core, "auroraview_maya": module, "auroraview.adapter": adapter},
        ):
            with self.assertRaises(PanelUnavailable) as error:
                surface._maya_frontend()
        self.assertEqual(error.exception.code, "core")


if __name__ == "__main__":
    unittest.main()
