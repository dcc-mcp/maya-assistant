"""Exercise the real dock lifecycle with no Maya, Qt application or native windows."""

import sys
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dcc_assistant_host import desktop_ui, qt_assistant_panel  # noqa: E402
from dcc_assistant_host import surface as shared  # noqa: E402

from maya_assistant import host  # noqa: E402
from maya_assistant.context import SourceContext  # noqa: E402

QT = SimpleNamespace(
    LeftDockWidgetArea=1,
    RightDockWidgetArea=2,
    TopDockWidgetArea=4,
    BottomDockWidgetArea=8,
    Horizontal="width",
    Vertical="height",
    LeftButton=1,
    WA_DeleteOnClose=55,
)


class FakeDock:
    def __init__(self, title, owner):
        self.area = QT.RightDockWidgetArea
        self.w, self.h = 320, 480
        self.floating = self.visible = False
        self.topLevelChanged = Mock()
        self.dockLocationChanged = Mock()
        self.visibilityChanged = Mock()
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

    def resizeEvent(self, event):
        pass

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
        self.screen = self.owner.screen.return_value
        self.screen.availableGeometry.return_value.width.return_value = 1920
        self.screen.logicalDotsPerInchX.return_value = 96
        self.screen.devicePixelRatio.return_value = 1
        self.owner.restoreDockWidget.return_value = False
        self.owner.dockWidgetArea.side_effect = lambda dock: dock.area
        self.owner.addDockWidget.side_effect = lambda area, dock: setattr(dock, "area", area)
        self.owner.resizeDocks.side_effect = self.resize
        self.core = SimpleNamespace(Qt=QT, QTimer=Mock())
        self.widgets = Mock(QDockWidget=FakeDock)
        self.widgets.QApplication.mouseButtons.return_value = 0
        self.real_mount = qt_assistant_panel.linked_panel
        pending = Mock(spec=["on_first_ready", "loading", "host_shown", "close"], loading=False)
        self.mount = Mock(return_value=pending)
        for replacement in (
            patch.dict(sys.modules, maya=SimpleNamespace(cmds=self.cmds)),
            patch.object(host, "_dock", None),
            patch.object(host, "_last_layout", None),
            patch.object(host, "_qt_owner", return_value=(self.core, self.widgets, self.owner)),
            patch.object(qt_assistant_panel, "linked_panel", self.mount),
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

    def configure_display(self, width, dpi, ratio=1):
        self.owner.width.return_value = width
        self.owner.height.return_value = round(width * 9 / 16)
        self.screen.availableGeometry.return_value.width.return_value = width
        self.screen.logicalDotsPerInchX.return_value = dpi
        self.screen.devicePixelRatio.return_value = ratio

    @property
    def ready_callback(self):
        return self.mount.return_value.on_first_ready.call_args[0][0]

    def test_fresh_dock_prefers_readable_width_in_qt_coordinates(self):
        for width, dpi, ratio, expected in (
            (3840, 240, 1, 950),  # Unscaled Qt 5 widgets on a 250% screen.
            (1536, 96, 2.5, 380),  # Qt has already converted physical pixels.
            (1920, 144, 1, 570),
            (960, 96, 1, 320),
            (720, 96, 1, 260),
        ):
            with self.subTest(width=width, dpi=dpi, ratio=ratio):
                self.configure_display(width, dpi, ratio)
                dock = host.open_panel()
                dock.logicalDpiX = lambda: dpi
                dock.resize(212, 600)
                self.settle()
                self.assertEqual(dock.size(), (expected, 600))
                self.owner.resizeDocks.assert_called_once_with([dock], [expected], QT.Horizontal)
                self.assertFalse(dock.isFloating())
                host.uninstall_menu()
                self.owner.resizeDocks.reset_mock()
                self.core.QTimer.return_value = Mock()

    def test_default_is_requested_even_when_the_placeholder_is_above_minimum(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [380], QT.Horizontal)
        self.assertEqual(dock.width(), 380)
        dock.resize(210, 500)
        host.open_panel()
        self.settle()
        self.assertEqual(dock.width(), 210)
        self.owner.resizeDocks.assert_called_once()

    def test_qt5_window_screen_limits_a_spanning_owner_and_supplies_child_dpi(self):
        self.configure_display(2400, 240)
        self.owner.width.return_value = 3840
        self.owner.windowHandle.return_value.screen.return_value = self.screen
        del self.owner.screen
        dock = host.open_panel()
        # The child still reports its placeholder DPI until it gets a native handle.
        self.assertEqual(dock.logicalDpiX(), 96)
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [800], QT.Horizontal)

    def test_screen_change_during_readback_does_not_float_a_now_readable_dock(self):
        self.configure_display(3840, 240)
        self.owner.resizeDocks.side_effect = None
        self.mount.return_value.loading = False
        dock = host.open_panel()
        dock.resize(212, 800)
        check = self.core.QTimer.return_value.timeout.connect.call_args[0][0]
        check()
        self.configure_display(1536, 96, 2.5)
        dock.resize(300, 600)
        with patch.object(host, "fit_tool_window") as fit:
            self.settle()
            fit.assert_not_called()
        self.assertFalse(dock.isFloating())
        self.owner.resizeDocks.assert_called_once_with([dock], [950], QT.Horizontal)

    def test_warm_page_coalesces_with_initial_sizing_and_accepts_the_minimum(self):
        self.configure_display(3840, 240)
        dock = host.open_panel()
        dock.logicalDpiX = lambda: 240
        self.ready_callback()
        self.owner.resizeDocks.side_effect = lambda *_: dock.resize(650, 800)
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [950], QT.Horizontal)
        self.assertEqual(dock.width(), 650)
        self.assertFalse(dock.isFloating())

    def test_ready_recheck_survives_an_immediate_menu_click(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.reset_mock()
        dock.resize(202, 800)
        self.ready_callback()
        self.assertIs(host.open_panel(), dock)
        self.mount.return_value.on_first_ready.assert_called_once_with(dock.web_ready)
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [380], QT.Horizontal)
        self.mount.assert_called_once()

    def test_ready_while_hidden_defers_one_repair_until_the_panel_is_visible(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.reset_mock()
        dock.visible = False
        dock.resize(212, 700)
        self.ready_callback()
        self.settle()
        self.owner.resizeDocks.assert_not_called()
        visible = dock.visibilityChanged.connect.call_args[0][0]
        dock.visible = True
        visible(True)
        self.settle()
        self.assertEqual(dock.width(), 380)
        dock.resize(210, 700)
        visible(True)
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [380], QT.Horizontal)
        self.assertEqual(dock.width(), 210)

    def test_close_during_cold_start_cannot_rearm_the_dock_from_a_late_ready(self):
        dock = host.open_panel()
        ready = self.ready_callback
        timer = self.core.QTimer.return_value
        self.settle()
        self.owner.resizeDocks.reset_mock()
        dock.close()
        ready()
        dock.visibilityChanged.connect.call_args[0][0](True)
        timer.start.assert_not_called()
        self.owner.resizeDocks.assert_not_called()
        self.mount.return_value.close.assert_called_once_with()

    def test_web_ready_after_a_long_cold_start_repairs_only_once(self):
        self.configure_display(3840, 240)
        self.mount.return_value.loading = True
        dock = host.open_panel()
        dock.logicalDpiX = lambda: 240
        dock.resize(212, 1600)
        self.settle()
        self.assertEqual(dock.width(), 950)
        ready = self.ready_callback
        self.assertEqual(
            self.mount.return_value.method_calls,
            [call.on_first_ready(dock.web_ready), call.host_shown()],
        )
        # Seven seconds later the feedback row disappears and Maya renegotiates.
        self.mount.return_value.loading = False
        ready()
        dock.resize(212, 1600)
        self.settle()
        self.assertEqual(dock.size(), (950, 1600))
        self.assertEqual(
            self.owner.resizeDocks.call_args_list, [call([dock], [950], QT.Horizontal)] * 2
        )
        dock.resize(190, 1600)
        ready()
        self.settle()
        self.assertEqual(dock.width(), 190)
        self.assertEqual(self.owner.resizeDocks.call_count, 2)
        self.mount.assert_called_once()
        self.mount.return_value.host_shown.assert_called_once_with()

    def test_legacy_linked_panel_finishes_the_first_pass_without_a_ready_hook(self):
        self.configure_display(3840, 240)
        pending = SimpleNamespace(loading=True, host_shown=Mock(), close=Mock())
        self.mount.return_value = pending
        dock = host.open_panel()
        dock.resize(212, 1500)
        self.settle()
        self.assertEqual(dock.width(), 950)
        self.assertFalse(dock._awaiting_ready)
        pending.host_shown.assert_called_once_with()
        dock.resize(212, 1500)
        dock.web_ready()
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([dock], [950], QT.Horizontal)
        dock.close()
        pending.close.assert_called_once_with()

    def test_noncallable_hook_does_not_defer_the_first_floating_fallback(self):
        self.mount.return_value.on_first_ready = None
        self.mount.return_value.loading = True
        self.owner.resizeDocks.side_effect = None
        dock = host.open_panel()
        dock.resize(212, 800)
        with patch.object(host, "fit_tool_window") as fit:
            self.settle()
            fit.assert_called_once_with(dock, self.owner)
        self.assertFalse(dock._awaiting_ready)
        self.assertTrue(dock.isFloating())

    def test_linked_sdk_removes_feedback_after_seven_seconds_before_readback(self):
        # Exercise both SDK surfaces and their real timer callbacks without a native view.
        self.configure_display(3840, 240)
        self.mount.side_effect = self.real_mount
        layout_timer, loader_timer, child_timer = self.core.QTimer.return_value, Mock(), Mock()
        self.core.QTimer.side_effect = [layout_timer, loader_timer, child_timer]
        self.widgets.QWidget.return_value.isVisible.return_value = True
        qt = SimpleNamespace(QtCore=Mock(), QtWidgets=self.widgets)
        qt.QtCore.QLocale.system.return_value.name.return_value = "en_US"
        entry = Future()
        view = Mock(is_loading=False, is_alive=True, current_url="")
        view.isVisible.return_value = True
        context = SourceContext("f264bca6-f71e-4742-b9d3-8b96c5357bb7")
        with patch.dict(sys.modules, qtpy=qt), patch.object(
            desktop_ui, "is_linked", return_value=True
        ), patch.object(desktop_ui, "LinkedPage") as page, patch.object(
            host.surface, "current_context", return_value=context
        ), patch.object(host.surface, "_maya_frontend") as factory, patch.object(
            shared, "DesktopSession"
        ) as session, patch.object(shared, "WebBridge") as bridge, patch.object(
            shared, "monotonic", return_value=0
        ) as clock:
            page.return_value.submit.return_value = entry
            factory.return_value.return_value = view
            bridge.return_value.document_ready = False
            dock = host.open_panel()
            self.addCleanup(dock.close)
            dock.logicalDpiX = lambda: 240
            dock.resize(212, 1500)
            poll = loader_timer.timeout.connect.call_args[0][0]
            poll()
            self.settle()
            self.assertEqual(dock.width(), 950)
            self.owner.resizeDocks.reset_mock()
            factory.assert_not_called()

            clock.return_value = 7
            entry.set_result(Path("verified/index.html"))
            poll()
            child_timer.timeout.connect.call_args[0][0]()
            poll()
            if not callable(getattr(shared.LinkedSurface, "on_first_ready", None)):
                # Older host SDKs clear loading and remove feedback as soon as the entry resolves.
                self.assertFalse(dock.view.loading)
                self.assertFalse(dock._awaiting_ready)
                layout_timer.start.assert_not_called()
                self.owner.resizeDocks.assert_not_called()
                factory.return_value.assert_called_once()
                view.show.assert_called_once_with()
                bridge.return_value.install.assert_called_once_with()
                session.assert_called_once()
                self.mount.assert_called_once()
                return
            self.assertTrue(dock.view.loading)
            layout_timer.start.assert_not_called()
            # A delayed handshake can finish well after the native QWidget was shown.
            order = []

            def remove_feedback(_):
                order.append("removed")
                dock.resize(212, 1500)

            self.widgets.QVBoxLayout.return_value.removeItem.side_effect = remove_feedback
            layout_timer.start.side_effect = lambda _: order.append("scheduled")
            bridge.return_value.document_ready = True
            clock.return_value = 8
            poll()
            self.assertFalse(dock.view.loading)
            self.assertEqual(dock.width(), 212)
            self.owner.resizeDocks.assert_not_called()
            self.assertEqual(order, ["removed", "scheduled"])
            self.settle()
            self.assertEqual(dock.size(), (950, 1500))
            self.owner.resizeDocks.assert_called_once_with([dock], [950], QT.Horizontal)
            factory.return_value.assert_called_once()
            view.show.assert_called_once_with()
            bridge.return_value.install.assert_called_once_with()
            session.assert_called_once()
            self.mount.assert_called_once()

    def test_new_dock_defers_floating_until_the_real_view_still_cannot_fit(self):
        self.configure_display(3840, 240)
        self.mount.return_value.loading = True
        self.owner.resizeDocks.side_effect = None
        dock = host.open_panel()
        dock.logicalDpiX = lambda: 240
        dock.resize(212, 1500)
        with patch.object(host, "fit_tool_window") as fit:
            self.settle()
            self.assertFalse(dock.isFloating())
            self.mount.return_value.loading = False
            self.ready_callback()
            self.settle()
            self.assertTrue(dock.isFloating())
            fit.assert_called_once_with(dock, self.owner)
        self.assertEqual(self.owner.resizeDocks.call_count, 2)
        self.mount.assert_called_once()

    def test_manual_splitter_resize_during_loading_cancels_late_correction(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.reset_mock()
        self.widgets.QApplication.mouseButtons.return_value = QT.LeftButton
        dock.resize(205, 480)
        event = SimpleNamespace(
            oldSize=lambda: SimpleNamespace(width=lambda: 380),
            size=lambda: SimpleNamespace(width=lambda: 205),
        )
        dock.resizeEvent(event)
        self.widgets.QApplication.mouseButtons.return_value = 0
        self.ready_callback()
        self.settle()
        self.owner.resizeDocks.assert_not_called()
        self.assertEqual(dock.size(), (205, 480))
        self.assertFalse(dock.floating)

    def test_drag_between_ready_request_and_readback_cancels_floating(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.side_effect = None
        dock.resize(212, 480)
        self.ready_callback()
        check = self.core.QTimer.return_value.timeout.connect.call_args[0][0]
        check()
        self.widgets.QApplication.mouseButtons.return_value = QT.LeftButton
        dock.resize(234, 480)
        dock.resizeEvent(
            SimpleNamespace(
                oldSize=lambda: SimpleNamespace(width=lambda: 212),
                size=lambda: SimpleNamespace(width=lambda: 234),
            )
        )
        self.widgets.QApplication.mouseButtons.return_value = 0
        check()  # A timer already in the event queue is harmless.
        self.assertFalse(dock.isFloating())
        self.assertEqual(dock.width(), 234)

    def test_host_resize_while_left_button_held_preserves_ready_correction(self):
        self.configure_display(3840, 240)
        self.mount.return_value.loading = True
        dock = host.open_panel()
        dock.logicalDpiX = lambda: 240
        dock.resize(212, 1500)

        def host_resize(docks, sizes, orientation):
            old = SimpleNamespace(width=lambda: docks[0].width())
            docks[0].resize(sizes[0], docks[0].height())
            docks[0].resizeEvent(
                SimpleNamespace(
                    oldSize=lambda: old,
                    size=lambda: SimpleNamespace(width=lambda: sizes[0]),
                )
            )

        self.owner.resizeDocks.side_effect = host_resize
        self.widgets.QApplication.mouseButtons.return_value = QT.LeftButton
        self.settle()
        self.widgets.QApplication.mouseButtons.return_value = 0
        self.assertEqual(dock.width(), 950)
        self.assertTrue(dock._awaiting_ready)
        self.mount.return_value.loading = False
        self.ready_callback()
        dock.resize(212, 1500)
        self.settle()
        self.assertEqual(dock.width(), 950)
        self.assertEqual(self.owner.resizeDocks.call_count, 2)

    def test_redocked_while_loading_never_forces_the_new_side_or_width(self):
        dock = host.open_panel()
        self.settle()
        self.owner.resizeDocks.reset_mock()
        dock.area, dock.w = QT.LeftDockWidgetArea, 205
        dock.dockLocationChanged.connect.call_args[0][0](dock.area)
        self.ready_callback()
        self.settle()
        self.owner.resizeDocks.assert_not_called()
        self.assertEqual((dock.area, dock.w), (QT.LeftDockWidgetArea, 205))

    def test_restored_or_floated_dock_ignores_late_ready_and_close(self):
        self.owner.restoreDockWidget.return_value = True
        dock = host.open_panel()
        dock.resize(212, 800)
        self.settle()
        ready = self.ready_callback
        ready()
        self.settle()
        self.owner.resizeDocks.assert_not_called()
        host.uninstall_menu()
        self.owner.restoreDockWidget.return_value = False
        self.core.QTimer.return_value = Mock()
        other = host.open_panel()
        other.setFloating(True)
        other.resize(215, 800)
        ready()
        self.ready_callback()
        self.settle()
        self.assertTrue(other.isFloating())
        self.assertEqual(other.size(), (215, 800))
        self.owner.resizeDocks.assert_not_called()
        other.move.assert_not_called()

    def test_first_show_repairs_late_top_strip_including_notice(self):
        with patch.object(host, "_mount_or_notice", return_value=None):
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
        self.owner.resizeDocks.assert_not_called()
        self.settle()
        self.owner.resizeDocks.assert_called_once_with([other], [380], QT.Horizontal)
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
