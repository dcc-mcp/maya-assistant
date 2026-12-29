"""Drive a Maya dock's linked page without loading a Qt binding, Maya or Desktop."""

import sys
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dcc_assistant_host import desktop_ui, launch_protocol  # noqa: E402

from maya_assistant import surface  # noqa: E402
from maya_assistant.context import SourceContext  # noqa: E402
from maya_assistant.diagnostics import PanelUnavailable  # noqa: E402


class LinkedMayaTests(unittest.TestCase):
    def setUp(self):
        self.widgets, self.clock = Mock(), Mock()
        self.parent, self.layout = Mock(), Mock()
        self.parent.isVisible.return_value = True
        self.context = SourceContext("f264bca6-f71e-4742-b9d3-8b96c5357bb7")
        self.future = Future()
        qt = SimpleNamespace(QtCore=Mock(), QtWidgets=self.widgets)
        cmds = Mock()
        cmds.about.return_value = "zh_CN"
        self.stub(patch.dict(sys.modules, {"qtpy": qt, "maya.cmds": cmds}))
        self.stub(patch.object(launch_protocol, "request_launch", side_effect=AssertionError))
        self.stub(patch.object(desktop_ui, "is_linked", return_value=True))
        self.page = self.stub(patch.object(desktop_ui, "LinkedPage"))
        self.page.return_value.submit.return_value = self.future
        self.read = self.stub(patch.object(surface, "current_context", return_value=self.context))
        self.factory = self.stub(patch.object(surface, "_maya_frontend"))
        self.shared = self.stub(patch.object(surface, "AssistantSurface"))
        self.sync = self.stub(patch.object(surface, "packaged_entry", side_effect=AssertionError))
        self.panel = surface.mount(self.parent, self.layout, self.clock)
        self.addCleanup(self.panel.close)
        self.tick = self.clock.return_value.timeout.connect.call_args[0][0]

    def stub(self, change):
        value = change.start()
        self.addCleanup(change.stop)
        return value

    def test_maya_show_waits_then_uses_the_verified_child_and_live_context(self):
        self.tick()
        self.read.assert_not_called()
        self.panel.host_shown()
        self.tick()
        self.tick()
        self.page.assert_called_once_with(self.context)
        self.page.return_value.submit.assert_called_once_with()
        self.factory.assert_not_called()
        entry = Path("verified/index.html")
        self.future.set_result(entry)
        self.tick()
        self.tick()
        self.factory.assert_called_once_with()
        create = self.factory.return_value
        options = create.call_args[1]
        self.assertEqual(options["frontend"], entry)
        self.assertEqual(options["title"], "DCC Buddy for Maya")
        self.assertEqual(options["embed_mode"], "child")
        self.assertFalse(options["allow_file_protocol"])
        self.assertIs(options["parent"], self.parent)
        self.shared.assert_called_once_with(create.return_value, self.clock, read_context=self.read)
        self.layout.addWidget.assert_called_with(create.return_value)
        create.return_value.show.assert_called_once_with()
        self.shared.return_value.host_shown.assert_called_once_with()
        self.panel.close()
        self.shared.return_value.close.assert_called_once_with()
        self.sync.assert_not_called()

    def test_adapter_failure_after_download_keeps_the_localized_maya_diagnosis(self):
        self.panel.host_shown()
        self.tick()
        self.factory.side_effect = PanelUnavailable("core")
        self.future.set_result(Path("verified/index.html"))
        self.tick()
        message = self.widgets.QLabel.return_value.setText.call_args[0][0]
        self.assertIn("AuroraView Core", message)
        self.assertIn("适配器", message)
        self.widgets.QPushButton.return_value.setText.assert_called_with("重试")
        self.shared.assert_not_called()

    def test_cancel_then_retry_ignores_a_late_first_result(self):
        self.panel.host_shown()
        self.tick()
        self.future.set_running_or_notify_cancel()
        button = self.widgets.QPushButton.return_value
        click = button.clicked.connect.call_args[0][0]
        button.setText.assert_called_with("取消")
        click()
        self.page.return_value.cancel.assert_called_once_with()
        button.setText.assert_called_with("重试")
        next_page = Mock()
        next_page.submit.return_value = Future()
        self.page.return_value = next_page
        click()
        self.tick()
        self.future.set_result(Path("old/index.html"))
        self.tick()
        self.factory.assert_not_called()
        next_page.submit.return_value.set_result(Path("new/index.html"))
        self.tick()
        self.assertEqual(self.factory.return_value.call_args[1]["frontend"], Path("new/index.html"))
        self.widgets.QLabel.return_value.deleteLater.assert_called_once_with()
        button.deleteLater.assert_called_once_with()

    def test_close_during_child_creation_disposes_it_without_host_shown(self):
        self.panel.host_shown()
        self.tick()
        self.future.set_result(Path("verified/index.html"))
        self.factory.return_value.return_value.show.side_effect = self.panel.close
        self.tick()
        self.tick()
        self.factory.assert_called_once_with()
        self.shared.return_value.host_shown.assert_not_called()
        self.shared.return_value.close.assert_called_once_with()

    def test_parent_destruction_while_waiting_never_touches_the_deleted_controls(self):
        self.panel.host_shown()
        self.tick()
        self.future.set_running_or_notify_cancel()
        self.parent.destroyed.connect.call_args[0][0](self.parent)
        self.widgets.reset_mock()
        self.future.set_result(Path("late/index.html"))
        self.tick()
        self.panel.close()
        self.page.return_value.cancel.assert_called_once_with()
        self.factory.assert_not_called()
        self.assertFalse(self.widgets.mock_calls)

    def test_hidden_dock_never_requests_activation_and_late_download_times_out(self):
        self.parent.isVisible.return_value = False
        with patch("dcc_assistant_host.surface.monotonic", return_value=10) as now:
            self.panel.host_shown()
            self.tick()
            self.read.assert_not_called()
            self.page.assert_not_called()
            self.parent.isVisible.return_value = True
            self.tick()
            self.future.set_running_or_notify_cancel()
            now.return_value = 41
            self.tick()
        self.clock.return_value.stop.assert_called_once_with()
        self.page.return_value.cancel.assert_called_once_with()
        self.assertIn("超时", self.widgets.QLabel.return_value.setText.call_args[0][0])
        self.widgets.QPushButton.return_value.setText.assert_called_with("重试")
        self.future.set_result(Path("late/index.html"))
        self.tick()
        self.factory.assert_not_called()

    def test_failed_launch_guides_manual_start_then_stops_on_verification_error(self):
        self.panel.host_shown()
        self.tick()
        self.page.return_value.start_manually = True
        self.future.set_result(None)
        self.tick()
        label = self.widgets.QLabel.return_value
        self.assertIn("请启动", label.setText.call_args[0][0])
        rejected = Future()
        rejected.set_exception(surface.NotReady("private response"))
        self.page.return_value.submit.return_value = rejected
        self.tick()
        self.tick()
        self.tick()
        self.assertEqual(self.page.return_value.submit.call_count, 2)
        self.assertIn("校验", label.setText.call_args[0][0])
        self.assertNotIn("private", str(label.setText.call_args_list))
        self.factory.assert_not_called()
