"""Keep the Maya consumer aligned with the pinned auroraview-maya==0.1.1 contract."""

import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from maya_assistant import surface  # noqa: E402
from maya_assistant.diagnostics import PanelUnavailable  # noqa: E402


class SurfaceApiTests(unittest.TestCase):
    def _load_with(self, adapter, *, factory=None, has_factory=True):
        module = SimpleNamespace(create_frontend=factory) if has_factory else SimpleNamespace()
        core = ModuleType("auroraview")
        core.adapter = adapter
        return patch.dict(
            sys.modules,
            {"auroraview": core, "auroraview_maya": module, "auroraview.adapter": adapter},
        )

    def test_accepts_pinned_adapter_host_contract(self):
        factory = Mock()
        adapter = SimpleNamespace(
            register_host_package=Mock(),
            QtHostAdapterMixin=object,
        )
        with self._load_with(adapter, factory=factory):
            self.assertIs(surface._maya_frontend(), factory)

    def test_rejects_current_only_public_api_until_adapter_supports_it(self):
        adapter = SimpleNamespace(
            register_host_adapter=Mock(),
            HostAdapter=object,
        )
        with self._load_with(adapter, factory=Mock()):
            with self.assertRaises(PanelUnavailable) as error:
                surface._maya_frontend()
        self.assertEqual(error.exception.code, "core")

    def test_rejects_a_core_without_required_exports(self):
        cases = (
            SimpleNamespace(),
            SimpleNamespace(register_host_package=Mock()),
            SimpleNamespace(QtHostAdapterMixin=object),
            SimpleNamespace(register_host_package="not-callable", QtHostAdapterMixin=object),
            SimpleNamespace(register_host_package=Mock(), QtHostAdapterMixin="not-callable"),
        )
        for adapter in cases:
            with self.subTest(adapter=adapter):
                with self._load_with(adapter, factory=Mock()):
                    with self.assertRaises(PanelUnavailable) as error:
                        surface._maya_frontend()
                self.assertEqual(error.exception.code, "core")

    def test_rejects_missing_or_non_callable_adapter_factory(self):
        adapter = SimpleNamespace(
            register_host_package=Mock(),
            QtHostAdapterMixin=object,
        )
        for kwargs in ({"has_factory": False}, {"factory": None}, {"factory": "not-callable"}):
            with self.subTest(kwargs=kwargs):
                with self._load_with(adapter, **kwargs):
                    with self.assertRaises(PanelUnavailable) as error:
                        surface._maya_frontend()
                self.assertEqual(error.exception.code, "adapter")


if __name__ == "__main__":
    unittest.main()
