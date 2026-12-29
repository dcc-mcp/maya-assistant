"""Run with Maya's bundled PySide6 in offscreen Qt; no artist window or scene."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maya_assistant import host  # noqa: E402
from maya_assistant.bundle import NotReady  # noqa: E402
from maya_assistant.context import SourceContext  # noqa: E402


@unittest.skipUnless(
    os.environ.get("QT_QPA_PLATFORM") == "offscreen",
    "requires an isolated offscreen Qt6 test process",
)
class TestNotice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import lazily: Shiboken installs an import hook. Test discovery must
        # not change the behavior of host-free suites using stand-in modules.
        global QtCore, QtTest, QtWidgets
        try:
            from PySide6 import QtCore, QtTest, QtWidgets
        except ImportError as exc:
            raise unittest.SkipTest("PySide6 not installed") from exc
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.owner = QtWidgets.QMainWindow()
        self.owner.resize(410, 500)
        self.owner.show()
        self.addCleanup(self.owner.close)
        replacement = patch.object(host, "_qt_owner", return_value=(QtCore, QtWidgets, self.owner))
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_details_are_keyboard_operable_and_not_a_connection_action(self):
        identity = "e10134ef-04ac-4602-98d2-351b4e50d2e5"
        with patch.object(
            host.surface, "packaged_entry", side_effect=NotReady("private path")
        ), patch.dict(os.environ, MAYA_UI_LANGUAGE="en_US"):
            with patch.object(
                host, "current_context", return_value=SourceContext(identity)
            ) as read:
                dock = host._show_new(None, lambda _: None)
                try:
                    self.app.processEvents()
                    labels = dock.widget().findChildren(QtWidgets.QLabel)
                    buttons = dock.widget().findChildren(QtWidgets.QAbstractButton)
                    self.assertEqual([b.text() for b in buttons], ["Connection details"])
                    self.assertEqual(
                        [label.text() for label in labels if label.isVisible()],
                        [
                            "Chat unavailable",
                            "DCC Buddy could not verify the web files. Check the installed kit.",
                        ],
                    )
                    read.assert_not_called()
                    button = buttons[0]
                    button.setFocus()
                    QtTest.QTest.keyClick(button, QtCore.Qt.Key_Space)
                    self.assertTrue(button.isChecked())
                    self.assertTrue(labels[-1].isVisible())
                    self.assertIn(identity, labels[-1].text())
                    self.assertIn("not connected", labels[-1].text())
                    QtTest.QTest.keyClick(button, QtCore.Qt.Key_Space)
                    self.assertFalse(button.isChecked())
                    self.assertFalse(labels[-1].isVisible())
                    self.assertEqual(labels[-1].text(), "")
                    read.assert_called_once_with()
                finally:
                    dock.close()

    def test_reopen_focus_float_redock_and_unload_one_qt_dock(self):
        from types import ModuleType
        from unittest.mock import Mock

        maya = ModuleType("maya")
        maya.cmds = Mock()
        maya.cmds.about.return_value = False
        with patch.dict(sys.modules, maya=maya), patch.object(host, "_dock", None):
            with patch.object(host.surface, "mount", side_effect=NotReady("Test package missing")):
                first = host.open_panel()
                self.assertIs(host.open_panel(), first)
                first.setFloating(True)
                self.app.processEvents()
                self.assertTrue(first.isFloating())
                first.setFloating(False)
                self.app.processEvents()
                self.assertFalse(first.isFloating())
                self.assertEqual(self.owner.dockWidgetArea(first), QtCore.Qt.RightDockWidgetArea)
                first.close()
                self.app.processEvents()
                self.assertIsNone(host._dock)
                second = host.open_panel()
                self.assertIsNot(second, first)
                self.assertEqual(
                    self.owner.findChildren(QtWidgets.QDockWidget, host.DOCK), [second]
                )
                host.uninstall_menu()
                self.assertIsNone(host._dock)

    def test_web_child_owns_its_chrome(self):
        def mount(parent, layout, *, timer_type, on_ready):
            self.assertIs(timer_type, QtCore.QTimer)
            self.assertTrue(callable(on_ready))

            class TestSurface(QtWidgets.QWidget):
                def host_shown(self):
                    self.shown = True

            child = TestSurface(parent)
            layout.addWidget(child)
            return child

        with patch.object(host.surface, "mount", side_effect=mount):
            dock = host._show_new(None, lambda _: None)
            try:
                self.assertIsNotNone(dock.view)
                self.assertTrue(dock.view.shown)
                self.assertEqual(dock.widget().findChildren(QtWidgets.QLabel), [])
                self.assertEqual(dock.widget().findChildren(QtWidgets.QAbstractButton), [])
            finally:
                dock.close()
