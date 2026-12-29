"""Dependency failures at the native boundary, without creating a Qt application."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maya_assistant import diagnostics, host, surface  # noqa: E402
from maya_assistant.bundle import NotReady  # noqa: E402

PRIVATE = r"C:\private\profile\library.pyd"


def adapter_api():
    return SimpleNamespace(register_host_package=lambda: None, QtHostAdapterMixin=object)


class TestDiagnostics(unittest.TestCase):
    def setUp(self):
        self.api = adapter_api()
        self.frontend = Mock()
        self.maya = SimpleNamespace(create_frontend=self.frontend)
        self.core = SimpleNamespace(adapter=self.api)
        for replacement in (
            patch.dict(os.environ, MAYA_UI_LANGUAGE="en_US"),
            patch.dict(sys.modules, auroraview=self.core, auroraview_maya=self.maya),
            patch.object(surface, "packaged_entry", return_value=Path("index.html")),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

    def failure(self):
        layout = Mock()
        with self.assertRaises(NotReady) as caught:
            surface.mount(object(), layout)
        layout.addWidget.assert_not_called()
        error = caught.exception
        self.assertNotIn(PRIVATE, str(error))
        self.assertLessEqual(len(str(error)), 160)
        self.assertIsNone(error.__cause__)
        return error

    def test_missing_public_exports_prevent_view_creation_with_working_qt(self):
        for name in ("register_host_package", "QtHostAdapterMixin"):
            with self.subTest(name=name):
                self.core.adapter = adapter_api()
                delattr(self.core.adapter, name)
                error = self.failure()
                self.assertEqual(error.code, "core")
                self.assertIn("0.5.24", str(error))
                self.assertNotIn("QtPy", str(error))
                self.frontend.assert_not_called()

    def test_capabilities_win_over_version_and_a_partial_install_fails_closed(self):
        self.core.__version__ = "0.5.24"
        self.api.register_host_package = None
        self.assertEqual(self.failure().code, "core")
        self.frontend.assert_not_called()
        self.core.adapter = adapter_api()
        self.core.__version__ = "vendor-preview"
        self.assertIs(surface.mount(object(), Mock()), self.frontend.return_value)

    def test_import_errors_are_classified_by_module_or_cause_only(self):
        cases = (
            ("auroraview.adapter", "core"),
            ("auroraview.integration.qt.appearance", "core"),
            ("auroraview_maya", "adapter"),
            ("qtpy.QtCore", "qt"),
            ("PySide2", "qt"),
            ("PySide6.QtWidgets", "qt"),
            ("shiboken2", "qt"),
            ("unrelated.qtpy", "dependency"),
            (None, "dependency"),
        )
        for name, expected in cases:
            with self.subTest(name=name):
                self.frontend.side_effect = ImportError("QtPy " + PRIVATE, name=name)
                self.assertEqual(self.failure().code, expected)
        wrapped = ImportError(PRIVATE)
        wrapped.__cause__ = ModuleNotFoundError(PRIVATE, name="qtpy")
        self.frontend.side_effect = wrapped
        self.assertEqual(self.failure().code, "qt")

    def test_lazy_factory_import_and_native_loader_have_distinct_diagnostics(self):
        class LazyAdapter:
            @property
            def create_frontend(self):
                raise ModuleNotFoundError(PRIVATE, name="auroraview.adapter.packages")

        with patch.dict(sys.modules, auroraview_maya=LazyAdapter()):
            self.assertEqual(self.failure().code, "core")
        self.frontend.side_effect = OSError(PRIVATE)
        self.assertEqual(self.failure().code, "native")

    def test_qt_owner_does_not_mislabel_an_incompatible_core(self):
        cmds = Mock()
        cmds.about.side_effect = lambda **kw: "5.15.2" if kw.get("qtVersion") else "zh_CN"
        self.maya.get_qt_binding = Mock(return_value=("PySide2", 5))
        self.maya.get_maya_main_window = Mock(
            side_effect=ImportError(PRIVATE, name="auroraview.adapter")
        )
        with patch.dict(sys.modules, PySide2=Mock()), self.assertRaises(NotReady) as caught:
            host._qt_owner(cmds)
        self.assertEqual(caught.exception.code, "core")
        self.assertIn("适配器", str(caught.exception))
        self.assertNotIn(PRIVATE, str(caught.exception))

    def test_maya_language_and_safe_fallback(self):
        del self.api.QtHostAdapterMixin
        for language, phrase in (
            ("zh_CN", "适配器"),
            ("zh-CN", "适配器"),
            ("ja_JP", "アダプター"),
            ("xx_" + PRIVATE, "adapter"),
        ):
            with self.subTest(language=language), patch.dict(os.environ, MAYA_UI_LANGUAGE=language):
                self.assertIn(phrase, str(self.failure()))

    def test_native_errors_never_reach_the_fallback_text_or_log(self):
        for exception, code in (
            (RuntimeError(PRIVATE), "failed"),
            (SyntaxError(PRIVATE), "failed"),
            (ModuleNotFoundError(PRIVATE, name="auroraview._core"), "native"),
        ):
            with self.subTest(code=code):
                self.frontend.side_effect = exception
                error = self.failure()
                self.assertEqual(error.code, code)
                self.assertTrue(error.__suppress_context__)

        with patch.object(surface, "mount", side_effect=Exception(PRIVATE)), patch.object(
            host, "_add_unavailable_notice"
        ) as notice, self.assertLogs(host.LOG, level="ERROR") as log:
            self.assertIsNone(host._mount_or_notice(None, Mock(), Mock(), object(), Mock()))
        self.assertEqual(notice.call_args[0][-2:], ("failed", "en"))
        self.assertNotIn(PRIVATE, "".join(log.output))
        self.assertIsNone(log.records[0].exc_info)

    def test_notice_prefers_maya_locale_and_keeps_bundle_errors_distinct(self):
        cmds = Mock()
        cmds.about.return_value = "zh_CN"
        with patch.object(host, "_add_unavailable_notice") as notice:
            del self.api.register_host_package
            host._mount_or_notice(cmds, Mock(), Mock(), object(), Mock())
            self.assertEqual(notice.call_args[0][-2:], ("core", "zh"))
            cmds.about.side_effect = RuntimeError(PRIVATE)
            surface.packaged_entry.side_effect = NotReady(PRIVATE)
            host._mount_or_notice(cmds, Mock(), Mock(), object(), Mock())
            self.assertEqual(notice.call_args[0][-2:], ("bundle", "en"))
        self.frontend.assert_not_called()

    def test_all_notice_strings_are_bounded_plain_text(self):
        for key in diagnostics._MESSAGES:
            for lang in ("en", "zh", "ja"):
                with self.subTest(key=key, lang=lang):
                    message = diagnostics.text(key, lang)
                    self.assertTrue(message.strip())
                    self.assertLessEqual(len(message), 120)
                    self.assertFalse(set("<>\n\r") & set(message))
