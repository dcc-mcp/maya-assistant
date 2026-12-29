"""Exercise the real dock lifecycle with no Maya, Qt application or native windows."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maya_assistant import host  # noqa: E402

QT = SimpleNamespace(
    LeftDockWidgetArea=1,
    RightDockWidgetArea=2,
    TopDockWidgetArea=4,
    BottomDockWidgetArea=8,
    Horizontal="width",
    Vertical="height",
    WA_DeleteOnClose=55,
)


class FakeDock:
    def __init__(self, title, owner):
        self.area = QT.RightDockWidgetArea
        self.w, self.h = 320, 480
        self.floating = self.visible = False
        self.setAllowedAreas = Mock()
        self.setAttribute = Mock()
        self.setWidget = Mock()
        self.raise_ = Mock()
        self.move = Mock()
        self.restoreGeometry = Mock()

    def setObjectName(self, name):
        self.name = name

    def objectName(self):
        return self.name

    def width(self):
        return self.w

    def height(self):
        return self.h

    def logicalDpiX(self):
        return 96

    def isFloating(self):
        return self.floating

    def setFloating(self, floating):
        self.floating = floating

    def isVisible(self):
        return self.visible

    def show(self):
        self.visible = True

    def resize(self, width, height):
        self.w, self.h = width, height

    def size(self):
        return self.w, self.h

    def saveGeometry(self):
        return b"floating geometry"

    def closeEvent(self, event):
        pass

    def close(self):
        self.closeEvent(SimpleNamespace(isAccepted=lambda: True))
        self.visible = False


class TestDockLayout(unittest.TestCase):
    def setUp(self):
        self.cmds = Mock()
        self.cmds.about.return_value = False
        self.owner = Mock()
        self.owner.findChild.return_value = None
        self.owner.isMinimized.return_value = False
        self.owner.width.return_value = 1500
        self.owner.height.return_value = 1000
        self.owner.restoreDockWidget.return_value = False
        self.owner.dockWidgetArea.side_effect = lambda dock: dock.area
        self.owner.addDockWidget.side_effect = lambda area, dock: setattr(dock, "area", area)
        self.owner.resizeDocks.side_effect = self.resize
        self.core = SimpleNamespace(Qt=QT, QTimer=Mock())
        widgets = Mock(QDockWidget=FakeDock)
        self.mount = Mock(return_value=Mock())
        for replacement in (
            patch.dict(sys.modules, maya=SimpleNamespace(cmds=self.cmds)),
            patch.object(host, "_dock", None),
            patch.object(host, "_last_layout", None),
            patch.object(host, "_qt_owner", return_value=(self.core, widgets, self.owner)),
            patch.object(host, "_mount_or_notice", self.mount),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

    @staticmethod
    def resize(docks, sizes, axis):
        dock = docks[0]
        if axis == QT.Horizontal:
            dock.w = sizes[0]
        else:
            dock.h = sizes[0]

    def settle(self):
        """Drain at most two queued passes, including a deferred resize confirmation."""
        timer = self.core.QTimer.return_value
        for _ in range(2):
            if not timer.start.called:
                break
            timer.start.reset_mock()
            timer.timeout.connect.call_args[0][0]()
        timer.start.assert_not_called()

    def test_first_show_repairs_late_top_strip_including_notice(self):
        self.mount.return_value = None
        dock = host.open_panel()
        dock.area, dock.h = QT.TopDockWidgetArea, 17
        self.settle()
        dock.setAllowedAreas.assert_called_with(QT.LeftDockWidgetArea | QT.RightDockWidgetArea)
        self.assertEqual(dock.area, QT.RightDockWidgetArea)
        self.assertGreaterEqual(dock.h, 260)
        self.assertEqual(dock.w, 320)
        self.assertFalse(dock.floating)

    def test_reopen_repairs_only_the_collapsed_axis_without_remounting(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.reset_mock()
        self.owner.addDockWidget.reset_mock()
        dock.area, dock.w, dock.h = QT.LeftDockWidgetArea, 405, 17
        self.assertIs(host.open_panel(), dock)
        self.settle()
        self.assertEqual(dock.w, 405)
        self.assertGreaterEqual(dock.h, 260)
        self.assertEqual(self.owner.resizeDocks.call_args[0][2], QT.Vertical)
        dock.w, dock.h = 17, 410
        host.open_panel()
        self.settle()
        self.assertGreaterEqual(dock.w, 260)
        self.assertEqual(dock.h, 410)
        self.assertEqual(self.owner.resizeDocks.call_args[0][2], QT.Horizontal)
        self.assertEqual(self.owner.resizeDocks.call_count, 2)
        self.owner.addDockWidget.assert_not_called()
        self.mount.assert_called_once()
        self.mount.return_value.host_shown.assert_called_once()

    def test_restored_narrow_left_dock_and_healthy_floating_window_are_untouched(self):
        def restore(dock):
            dock.area, dock.w, dock.h = QT.LeftDockWidgetArea, 210, 194
            return True

        self.owner.restoreDockWidget.side_effect = restore
        dock = host.open_panel()
        self.settle()
        self.assertEqual((dock.area, dock.w, dock.h), (QT.LeftDockWidgetArea, 210, 194))
        dock.setFloating(True)
        dock.resize(242, 328)
        host.open_panel()
        self.settle()
        self.assertTrue(dock.floating)
        self.assertEqual((dock.w, dock.h), (242, 328))
        dock.move.assert_not_called()
        self.owner.addDockWidget.assert_not_called()
        self.owner.resizeDocks.assert_not_called()
        dock.raise_.assert_called_once()

    def test_floating_strip_stays_floating_and_retains_healthy_width(self):
        dock = host.open_panel()
        dock.setFloating(True)
        dock.resize(437, 17)
        host.open_panel()
        self.settle()
        self.assertTrue(dock.floating)
        self.assertEqual(dock.w, 437)
        self.assertGreaterEqual(dock.h, 260)
        self.owner.resizeDocks.assert_not_called()

    def test_stuck_dock_floats_only_after_a_side_resize_failed(self):
        dock = host.open_panel()
        dock.area, dock.w, dock.h = QT.BottomDockWidgetArea, 17, 17
        self.owner.resizeDocks.side_effect = None
        screen = self.owner.screen.return_value.availableGeometry.return_value
        screen.width.return_value, screen.height.return_value = 1920, 1080
        screen.left.return_value, screen.top.return_value = -1920, 0
        screen.right.return_value, screen.bottom.return_value = -1, 1079
        frame = self.owner.frameGeometry.return_value
        frame.right.return_value, frame.top.return_value = 0, 0
        self.settle()
        self.assertEqual(
            self.owner.resizeDocks.call_args_list,
            [call([dock], [380], QT.Horizontal), call([dock], [500], QT.Vertical)],
        )
        self.assertTrue(dock.floating)
        self.assertEqual((dock.w, dock.h), (360, 520))
        self.assertLess(dock.move.call_args[0][0], 0)

    def test_closed_dock_does_not_repair_a_replacement(self):
        dock = host.open_panel()
        timer = self.core.QTimer.return_value
        timer.setSingleShot.assert_called_once_with(True)
        queued = timer.timeout.connect.call_args[0][0]
        dock.h = 17
        dock.close()
        timer.stop.assert_called_once()
        self.assertIsNone(host._dock)
        self.core.QTimer.return_value = Mock()
        other = host.open_panel()
        self.assertIsNot(other, dock)
        queued()
        self.settle()
        self.owner.resizeDocks.assert_not_called()
        self.assertEqual(other.h, 480)

    def test_a_disappearing_owner_cannot_block_view_disposal(self):
        dock = host.open_panel()
        self.owner.dockWidgetArea.side_effect = RuntimeError("native owner deleted")
        dock.close()
        self.mount.return_value.close.assert_called_once_with()
        self.assertIsNone(host._dock)
        self.assertEqual(dock.objectName(), "")

    def test_repeated_menu_requests_coalesce_and_never_reclaim_a_healthy_dock(self):
        dock = host.open_panel()
        dock.resize(192, 144)
        dock.area = 0  # NoDockWidgetArea during a host layout transition.
        for _ in range(3):
            self.assertIs(host.open_panel(), dock)
        self.core.QTimer.assert_called_once_with(dock)
        self.settle()
        self.owner.addDockWidget.assert_called_once_with(QT.RightDockWidgetArea, dock)
        self.owner.resizeDocks.assert_not_called()
        self.mount.assert_called_once()
        self.assertEqual(dock.size(), (192, 144))
        self.owner.dockWidgetArea.assert_not_called()

    def test_redocking_can_resolve_a_strip_without_resizing_siblings(self):
        dock = host.open_panel()
        dock.area, dock.h = QT.TopDockWidgetArea, 17

        def redock(area, panel):
            panel.area = area
            panel.resize(284, 310)

        self.owner.addDockWidget.side_effect = redock
        self.settle()
        self.assertEqual(dock.area, QT.RightDockWidgetArea)
        self.assertEqual(dock.size(), (284, 310))
        self.owner.resizeDocks.assert_not_called()
        self.assertFalse(dock.floating)

    def test_never_adopts_a_foreign_dock_with_the_same_name(self):
        self.owner.findChild.return_value = Mock()
        with self.assertRaisesRegex(RuntimeError, "unowned"):
            host.open_panel()
        self.owner.restoreDockWidget.assert_not_called()
        self.owner.addDockWidget.assert_not_called()
        self.core.QTimer.assert_not_called()
        self.mount.assert_not_called()

    def test_recreate_prefers_host_layout_then_in_memory_size_and_side(self):
        first = host.open_panel()
        first.area = QT.LeftDockWidgetArea
        first.resize(212, 408)
        first.close()
        second = host.open_panel()
        self.assertEqual(second.area, QT.LeftDockWidgetArea)
        self.assertEqual(second.sizeHint(), (212, 408))
        second.close()

        def restore(dock):
            dock.area = QT.RightDockWidgetArea
            dock.resize(277, 378)
            return True

        self.owner.restoreDockWidget.side_effect = restore
        third = host.open_panel()
        self.settle()
        self.assertEqual((third.area, third.w, third.h), (QT.RightDockWidgetArea, 277, 378))
        self.owner.resizeDocks.assert_not_called()

    def test_recreate_floating_geometry_is_local_to_the_plugin_lifetime(self):
        first = host.open_panel()
        first.setFloating(True)
        first.close()
        second = host.open_panel()
        self.assertTrue(second.floating)
        second.restoreGeometry.assert_called_once_with(b"floating geometry")
        host.uninstall_menu()
        third = host.open_panel()
        self.assertFalse(third.floating)
        self.assertEqual(third.area, QT.RightDockWidgetArea)
        self.owner.saveState.assert_not_called()
        self.owner.restoreState.assert_not_called()

    def test_delayed_host_or_user_resize_wins_before_floating_fallback(self):
        dock = host.open_panel()
        dock.h = 17
        self.owner.resizeDocks.side_effect = None
        timer = self.core.QTimer.return_value
        check = timer.timeout.connect.call_args[0][0]
        check()
        self.assertFalse(dock.floating)
        dock.resize(220, 150)
        self.settle()
        self.assertFalse(dock.floating)
        self.assertEqual(dock.size(), (220, 150))
        self.owner.resizeDocks.assert_called_once_with([dock], [500], QT.Vertical)

    def test_no_layout_writes_while_hidden_or_minimized(self):
        dock = host.open_panel()
        dock.h = 17
        dock.visible = False
        self.settle()
        self.owner.isMinimized.return_value = True
        host.open_panel()
        self.settle()
        self.owner.resizeDocks.assert_not_called()
        self.assertFalse(dock.floating)

    def test_dpi_scales_recovery_but_does_not_impose_a_reading_width(self):
        dock = host.open_panel()
        dock.logicalDpiX = lambda: 192
        dock.resize(34, 780)
        self.settle()
        self.assertEqual(dock.size(), (520, 780))
        dock.resize(280, 365)
        host.open_panel()
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [520], QT.Horizontal)
        self.assertFalse(dock.floating)
