import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from dcc_assistant_host import bundle  # noqa: E402

from maya_assistant import context, host, plugin_path, surface  # noqa: E402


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
    def test_adapter_wraps_the_native_owner_only_with_matching_maya_qt(self):
        cmds, adapter, side = Mock(), Mock(), Mock()
        cmds.about.return_value = "5.15.2"
        with patch.dict(sys.modules, auroraview_maya=adapter, PySide2=side):
            adapter.get_qt_binding.return_value = ("PySide6", 6)
            with self.assertRaises(bundle.NotReady):
                host._qt_owner(cmds)
            adapter.get_maya_main_window.assert_not_called()
            adapter.get_qt_binding.return_value = ("PySide2", 5)
            _, _, owner = host._qt_owner(cmds)
        self.assertIs(owner, adapter.get_maya_main_window.return_value)
        adapter.get_maya_main_window.assert_called_once_with(base_type=side.QtWidgets.QMainWindow)

    def test_missing_maya_factory_never_falls_back_to_generic_core(self):
        core = Mock()
        with patch.dict(
            sys.modules, auroraview=core, auroraview_maya=SimpleNamespace()
        ), patch.object(surface, "packaged_entry", return_value=Path("index.html")):
            with self.assertRaisesRegex(bundle.NotReady, "create_frontend"):
                surface.mount(object(), Mock())
        core.create_webview.assert_not_called()

    def test_no_pin_does_not_initialize_auroraview(self):
        av = Mock()
        with patch.dict(sys.modules, auroraview_maya=av), patch.object(bundle, "PIN", None):
            with self.assertRaises(bundle.NotReady):
                surface.mount(object(), Mock())
        av.create_frontend.assert_not_called()

    def test_child_only_local_entry_and_no_window_bridge(self):
        entry = Path("staged/_web/index.html")
        core, maya, parent, layout = Mock(), Mock(), object(), Mock()
        with patch.dict(sys.modules, auroraview=core, auroraview_maya=maya):
            with patch.object(surface, "packaged_entry", return_value=entry):
                view = surface.mount(parent, layout)
        maya.create_frontend.assert_called_once()
        core.create_webview.assert_not_called()
        self.assertIs(view, maya.create_frontend.return_value)
        args = maya.create_frontend.call_args[1]
        self.assertIs(args["parent"], parent)
        self.assertEqual(args["frontend"], entry)
        self.assertEqual(args["embed_mode"], "child")
        self.assertNotIn("url", args)
        self.assertNotIn("window_api", args)
        self.assertNotIn("api", args)
        for key in (
            "allow_file_protocol",
            "context_menu",
            "allow_new_window",
            "debug",
            "capture_file_drop",
        ):
            self.assertIs(args[key], False)
        view.load_file.assert_not_called()
        layout.addWidget.assert_called_once_with(view)

    def test_partial_initialization_releases_child(self):
        core, maya = Mock(), Mock()
        view = maya.create_frontend.return_value
        view.show.side_effect = OSError
        with patch.dict(sys.modules, auroraview=core, auroraview_maya=maya):
            with patch.object(surface, "packaged_entry", return_value=Path("index.html")):
                with self.assertRaises(OSError):
                    surface.mount(object(), Mock())
        view.close.assert_called_once_with()
        view.deleteLater.assert_called_once_with()

    def test_uses_registered_maya_context_with_the_shared_surface(self):
        core, maya, layout, clock = Mock(), Mock(), Mock(), Mock()
        with patch.dict(sys.modules, auroraview=core, auroraview_maya=maya), patch.object(
            surface, "packaged_entry", return_value=Path("web/index.html")
        ), patch.object(surface, "AssistantSurface") as shared:
            panel = surface.mount(object(), layout, clock)
        shared.assert_called_once_with(
            maya.create_frontend.return_value, clock, read_context=context.current_context
        )
        self.assertIs(panel, shared.return_value)


class TestHost(unittest.TestCase):
    def setUp(self):
        self.cmds = Mock()
        self.cmds.about.return_value = False
        self.menus = set()
        self.menu_labels = {}
        self.menu_tags = {}
        self.items = {}

        self.cmds.menu.side_effect = self._menu_query
        self.cmds.deleteUI.side_effect = self._delete_ui
        self.cmds.menuItem.side_effect = self._menu_item
        for mock in (
            patch.dict(sys.modules, maya=SimpleNamespace(cmds=self.cmds)),
            patch.object(host, "_menu", None),
            patch.object(host, "_owned_item", None),
            patch.object(host, "_dock", None),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def _menu_query(self, name, exists=False, query=False, **kwargs):
        if exists:
            return name in self.menus
        if query:
            if kwargs.get("label"):
                return self.menu_labels.get(name)
            if kwargs.get("itemArray"):
                return [key for key, entry in self.items.items() if entry["parent"] == name]
            if kwargs.get("docTag"):
                return self.menu_tags.get(name)
            raise ValueError("Unexpected query")
        self.menus.add(name)
        if "label" in kwargs:
            self.menu_labels[name] = kwargs["label"]
        if "docTag" in kwargs:
            self.menu_tags[name] = kwargs["docTag"]
        return name

    def _menu_item(self, name=None, exists=False, **kwargs):
        if exists:
            return name in self.items
        if kwargs.get("query"):
            self.assertTrue(kwargs["docTag"])
            return self.items[name].get("docTag")
        if getattr(self, "fail_menu_item", False):
            raise RuntimeError("menu failed")
        self.items[name] = {
            "parent": kwargs["parent"],
            "label": kwargs["label"],
            "command": kwargs.get("command"),
            "docTag": kwargs["docTag"],
        }
        return name

    def _created_menu_items(self):
        return [
            call
            for call in self.cmds.menuItem.call_args_list
            if not call[1].get("exists") and not call[1].get("query")
        ]

    def _delete_ui(self, name, **kwargs):
        if kwargs.get("menuItem"):
            self.items.pop(name, None)
        else:
            self.menus.discard(name)
            self.menu_labels.pop(name, None)
            self.menu_tags.pop(name, None)

    def _add_adapter_menu(self):
        self._menu_query(host.PARENT_MENU, label=host.PARENT_LABEL)
        self.items["foreignItem"] = {
            "parent": host.PARENT_MENU,
            "label": "Studio Tool",
            "command": Mock(),
        }

    def test_menu_reopen_close_unload_and_reload(self):
        host.install_menu()
        host.install_menu()
        self.assertEqual(len(self._created_menu_items()), 1)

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

    def test_reuses_adapter_menu_without_owning_or_deleting_it(self):
        self._add_adapter_menu()
        host.install_menu()
        host.install_menu()

        self.assertEqual(self.menus, {host.PARENT_MENU})
        owned = host._owned_item["name"]
        self.assertEqual(self.items[owned]["parent"], host.PARENT_MENU)
        self.assertEqual(self.items[owned]["label"], host.ITEM_LABEL)
        self.assertIs(self.items[owned]["command"], host.open_panel)
        self.assertIn("foreignItem", self.items)
        self.assertEqual(len(self._created_menu_items()), 1)

        host.uninstall_menu()
        self.assertEqual(self.menus, {host.PARENT_MENU})
        self.assertEqual(set(self.items), {"foreignItem"})

    def test_parent_menu_rebuild_is_repaired_on_next_install(self):
        self._add_adapter_menu()
        host.install_menu()
        self._delete_ui(host.PARENT_MENU)
        self.items.clear()
        self._add_adapter_menu()
        self.items["foreignItem2"] = {
            "parent": host.PARENT_MENU,
            "label": "Second Tool",
            "command": Mock(),
        }

        host.install_menu()

        self.assertTrue(any(entry["label"] == host.ITEM_LABEL for entry in self.items.values()))
        self.assertIn("foreignItem2", self.items)
        self.assertEqual(len(self._created_menu_items()), 2)

    def test_unrelated_parent_label_keeps_the_fallback_menu(self):
        self._menu_query(host.PARENT_MENU, label="Some Other Vendor")
        host.install_menu()

        self.assertEqual(self.menus, {host.PARENT_MENU, host.MENU})
        host.uninstall_menu()
        self.assertEqual(self.menus, {host.PARENT_MENU})
        self.assertFalse(self.items)

    def test_matching_parent_item_failure_rolls_back_only_own_item(self):
        self._add_adapter_menu()
        self.fail_menu_item = True
        with self.assertRaises(RuntimeError):
            host.install_menu()

        self.assertEqual(self.menus, {host.PARENT_MENU})
        self.assertIn("foreignItem", self.items)
        self.assertIsNone(host._menu)

    def test_same_named_foreign_item_is_never_adopted_or_deleted(self):
        self._add_adapter_menu()
        foreign = Mock(name="foreign-command")
        self.items[host.MENU_ITEM] = {
            "parent": host.PARENT_MENU,
            "label": host.ITEM_LABEL,
            "command": foreign,
        }

        host.install_menu()
        created = host._owned_item["name"]
        self.assertNotEqual(created, host.MENU_ITEM)
        self.assertIn(host.MENU_ITEM, self.items)

        host.uninstall_menu()
        self.assertIn(host.MENU_ITEM, self.items)
        self.assertNotIn(created, self.items)

    def test_same_name_replacement_is_preserved_at_unload(self):
        self._add_adapter_menu()
        host.install_menu()
        item = host._owned_item["name"]
        self.items[item]["docTag"] = "other/menu/contribution"
        host.uninstall_menu()
        self.assertIn(item, self.items)
        self.assertIn(host.PARENT_MENU, self.menus)

    def test_replaced_callback_representation_does_not_duplicate_menu_items(self):
        self._add_adapter_menu()
        host.install_menu()
        self.items[host._owned_item["name"]]["command"] = "python callback"
        host.install_menu()
        self.assertEqual(len(self._created_menu_items()), 1)

    def test_standalone_root_with_third_party_children_is_preserved(self):
        host.install_menu()
        self.items["other"] = {"parent": host.MENU, "label": "Other"}
        host.uninstall_menu()
        self.assertIn(host.MENU, self.menus)
        self.assertEqual(set(self.items), {"other"})

    def test_standalone_root_is_reused_after_preservation(self):
        # A preserved root must be recognizable and reusable on a later install.
        host.install_menu()
        original_tag = self.menu_tags[host.MENU]
        self.items["other"] = {"parent": host.MENU, "label": "Other"}
        host.uninstall_menu()
        self.assertIn(host.MENU, self.menus)
        self.assertEqual(set(self.items), {"other"})
        self.assertIsNone(host._menu)

        host.install_menu()

        self.assertIn(host.MENU, self.menus)
        self.assertIn("other", self.items)
        self.assertEqual(self.menu_tags[host.MENU], original_tag)
        owned = host._owned_item["name"]
        self.assertEqual(self.items[owned]["parent"], host.MENU)
        self.assertIs(self.items[owned]["command"], host.open_panel)
        self.assertEqual(len(self._created_menu_items()), 2)

        # Uninstalling again still preserves the third-party child, then a
        # further install keeps working rather than erroring as unowned.
        host.uninstall_menu()
        self.assertIn(host.MENU, self.menus)
        self.assertEqual(set(self.items), {"other"})
        host.install_menu()
        self.assertIn(host.MENU, self.menus)
        self.assertIn("other", self.items)

    def test_unrelated_menu_root_is_still_rejected(self):
        self._menu_query(host.MENU, label="Some Other Vendor")
        with self.assertRaisesRegex(RuntimeError, "unowned"):
            host.install_menu()
        self.assertFalse(self.items)

    def test_migration_to_parent_removes_old_owned_menu(self):
        host.install_menu()
        old_item = host._owned_item["name"]
        self.assertIn(host.MENU, self.menus)

        self._add_adapter_menu()
        host.install_menu()

        self.assertNotIn(host.MENU, self.menus)
        self.assertNotIn(old_item, self.items)
        self.assertEqual(self.menus, {host.PARENT_MENU})
        self.assertEqual(
            len([entry for entry in self.items.values() if entry["label"] == host.ITEM_LABEL]),
            1,
        )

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
