import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maya_assistant import bundle, context, host, plugin_path, surface  # noqa: E402


class TestIdentity(unittest.TestCase):
    def test_only_current_canonical_uuid_is_accepted(self):
        identity = "f264bca6-f71e-4742-b9d3-8b96c5357bb7"
        for value in (identity, None, "unknown", identity.replace("-", ""), "0" * 32, 123, {}):
            with self.subTest(value=value):
                adapter = SimpleNamespace(get_current_instance_id=lambda: value)
                with patch.dict(sys.modules, dcc_mcp_maya=adapter):
                    got = context.current_context()
                self.assertEqual(got.instance_id, identity if value == identity else None)
                self.assertEqual(got.source, "maya-panel")

    def test_older_and_unavailable_api_are_unbound(self):
        for adapter in (
            None,
            object(),
            SimpleNamespace(get_current_instance_id=Mock(side_effect=RuntimeError)),
        ):
            with patch.dict(sys.modules, dcc_mcp_maya=adapter):
                self.assertIsNone(context.current_context().instance_id)


class TestSurface(unittest.TestCase):
    def test_no_pin_does_not_initialize_auroraview(self):
        av = Mock()
        with patch.dict(sys.modules, auroraview_maya=av), patch.object(bundle, "PIN", None):
            with self.assertRaises(bundle.NotReady):
                surface.mount(object(), Mock())
        av.register.assert_not_called()

    def test_child_only_local_entry_and_no_window_bridge(self):
        entry = Path("staged/_web/index.html")
        core, maya, parent, layout = Mock(), Mock(), object(), Mock()
        with patch.dict(sys.modules, auroraview=core, auroraview_maya=maya):
            with patch.object(surface, "packaged_entry", return_value=entry):
                view = surface.mount(parent, layout)
        maya.register.assert_called_once_with()
        self.assertIs(view, core.create_webview.return_value)
        args = core.create_webview.call_args[1]
        self.assertIs(args["parent"], parent)
        self.assertEqual(args["asset_root"], str(entry.parent))
        self.assertEqual(args["mode"], "child")
        self.assertNotIn("url", args)
        self.assertNotIn("api", args)
        for key in (
            "allow_file_protocol",
            "window_api",
            "allow_new_window",
            "debug",
            "capture_file_drop",
        ):
            self.assertIs(args[key], False)
        view.load_file.assert_called_once_with(str(entry))
        layout.addWidget.assert_called_once_with(view)

    def test_partial_initialization_releases_child(self):
        core, maya = Mock(), Mock()
        view = core.create_webview.return_value
        view.load_file.side_effect = OSError
        with patch.dict(sys.modules, auroraview=core, auroraview_maya=maya):
            with patch.object(surface, "packaged_entry", return_value=Path("index.html")):
                with self.assertRaises(OSError):
                    surface.mount(object(), Mock())
        view.close.assert_called_once_with()
        view.deleteLater.assert_called_once_with()


class TestHost(unittest.TestCase):
    def setUp(self):
        self.cmds = Mock()
        self.cmds.about.return_value = False
        self.menus = set()

        def menu(name, exists=False, **kwargs):
            if exists:
                return name in self.menus
            self.menus.add(name)
            return name

        self.cmds.menu.side_effect = menu
        self.cmds.deleteUI.side_effect = lambda name, **kw: self.menus.remove(name)
        for mock in (
            patch.dict(sys.modules, maya=SimpleNamespace(cmds=self.cmds)),
            patch.object(host, "_menu", None),
            patch.object(host, "_dock", None),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def test_menu_reopen_close_unload_and_reload(self):
        host.install_menu()
        host.install_menu()
        self.cmds.menuItem.assert_called_once()

        def new(cmds, on_close):
            dock = Mock()
            dock.close.side_effect = lambda: on_close(dock)
            return dock

        with patch.object(host, "_show_new", side_effect=new) as made:
            first = host.open_panel()
            self.assertIs(host.open_panel(), first)
            first.raise_.assert_called_once_with()
            first.close()
            second = host.open_panel()
            self.assertIsNot(first, second)
            host._forget(first)
            host.uninstall_menu()
            second.close.assert_called_once_with()
            self.assertIsNone(host._dock)
            self.assertFalse(self.menus)
            self.assertEqual(made.call_count, 2)
        host.uninstall_menu()
        host.install_menu()
        self.assertEqual(self.menus, {host.MENU})

    def test_batch_and_no_unowned_menu_deletion(self):
        self.cmds.about.return_value = True
        host.install_menu()
        self.assertIsNone(host.open_panel())
        self.cmds.menu.assert_not_called()
        self.cmds.about.return_value = False
        self.menus.add(host.MENU)
        with self.assertRaisesRegex(RuntimeError, "unowned"):
            host.install_menu()
        host.uninstall_menu()
        self.cmds.deleteUI.assert_not_called()

    def test_install_rolls_back_own_menu_on_failure(self):
        self.cmds.menuItem.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            host.install_menu()
        self.assertFalse(self.menus)

    def test_workers_are_rejected_before_access_to_native_objects(self):
        errors = []

        def worker():
            for func in (host.install_menu, host.open_panel, host.uninstall_menu):
                try:
                    func()
                except RuntimeError as exc:
                    errors.append(str(exc))

        th = threading.Thread(target=worker)
        th.start()
        th.join()
        self.assertEqual(len(errors), 3)
        self.cmds.about.assert_not_called()
        self.assertTrue(plugin_path().is_file())
