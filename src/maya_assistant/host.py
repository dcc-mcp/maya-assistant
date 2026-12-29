"""Own exactly one Maya menu and dock. No native imports run at module import time."""

import logging
import threading
import uuid

from dcc_assistant_host.qt_layout import fit_initial_panel, panel_sizes

from . import surface
from .context import current_context
from .diagnostics import PanelUnavailable, adapter_errors, language, text

MENU = "dccMcpMayaAssistantMenu"
DOCK = "dccMcpMayaAssistantDock"
TITLE = "DCC Buddy for Maya"
PARENT_MENU = "DccMcpMenu"
PARENT_LABEL = "DCC Buddy"
MENU_ITEM = "dccMcpAssistantOpenPanel"
ITEM_LABEL = "Open Assistant"
MENU_TAG = "dcc-buddy/assistant/menu"
LOG = logging.getLogger(__name__)
_menu = None
_owned_item = None
_dock = None


def _main_thread():
    # Maya Plug-in Manager and menu callbacks are main-thread entry points.
    # Refuse worker calls before importing any host SDK; never block a Maya worker.
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Maya AI Assistant must be called from Maya's UI thread.")


def _is_own_item(cmds, item):
    # Maya can serialize Python callbacks. A queryable docTag survives that
    # conversion and distinguishes a replaced menu item from our contribution.
    if not item or not cmds.menuItem(item["name"], exists=True):
        return False
    return cmds.menuItem(item["name"], query=True, docTag=True) == item["tag"]


def _remove_contribution(cmds, menu, item):
    if not _is_own_item(cmds, item):
        return
    cmds.deleteUI(item["name"], menuItem=True)
    if menu == MENU and cmds.menu(MENU, exists=True):
        if not cmds.menu(MENU, query=True, itemArray=True):
            cmds.deleteUI(MENU, menu=True)


def install_menu():
    global _menu, _owned_item
    _main_thread()
    from maya import cmds

    if cmds.about(batch=True):
        return
    shared = cmds.menu(PARENT_MENU, exists=True) and (
        cmds.menu(PARENT_MENU, query=True, label=True) == PARENT_LABEL
    )
    parent = PARENT_MENU if shared else MENU
    if _menu == parent and _is_own_item(cmds, _owned_item):
        return
    created = False
    if not shared:
        if cmds.menu(MENU, exists=True):
            # A root we created earlier may have been preserved because a third
            # party added children to it. Its docTag outlives our in-process
            # state, so recognize it as ours and reuse it instead of rejecting
            # it as unowned. An unrelated menu with the same name is still
            # refused, and its children are never touched.
            if cmds.menu(MENU, query=True, docTag=True) != MENU_TAG:
                raise RuntimeError("An unowned Maya AI Assistant menu already exists.")
        else:
            cmds.menu(
                MENU,
                label=PARENT_LABEL,
                parent="MayaWindow",
                tearOff=False,
                docTag=MENU_TAG,
            )
            created = True
    tag = "dcc-buddy/assistant/" + uuid.uuid4().hex
    try:
        name = MENU_ITEM
        if cmds.menuItem(name, exists=True):
            name += "_" + uuid.uuid4().hex
        item = cmds.menuItem(name, parent=parent, label=ITEM_LABEL, docTag=tag, command=open_panel)
    except Exception:
        if created:
            cmds.deleteUI(MENU, menu=True)
        raise

    # Install first so a failed migration leaves the independent menu working.
    previous_menu, previous_item = _menu, _owned_item
    _menu, _owned_item = parent, {"name": item, "tag": tag}
    _remove_contribution(cmds, previous_menu, previous_item)


def _qt_owner(cmds):
    # Select the PySide ABI supplied by this Maya before importing the adapter.
    major = str(cmds.about(qtVersion=True)).partition(".")[0]
    try:
        if major == "6":
            from PySide6 import QtCore, QtWidgets
        elif major == "5":
            from PySide2 import QtCore, QtWidgets
        else:
            raise PanelUnavailable("qt", cmds)
    except (ImportError, OSError):
        raise PanelUnavailable("qt", cmds) from None
    with adapter_errors(cmds):
        from auroraview_maya import get_maya_main_window, get_qt_binding

        binding, api = get_qt_binding()
        if (binding, api) != ("PySide6" if major == "6" else "PySide2", int(major)):
            raise PanelUnavailable("qt", cmds)
        return QtCore, QtWidgets, get_maya_main_window(base_type=QtWidgets.QMainWindow)


def _add_unavailable_notice(core, widgets, body, layout, code, lang):
    """Only the fallback owns a native status; a loaded page owns its own chrome."""
    layout.setContentsMargins(16, 16, 16, 12)
    layout.setSpacing(8)
    title = widgets.QLabel(text("title", lang), body)
    font = title.font()
    font.setBold(True)
    title.setFont(font)
    layout.addWidget(title)

    reason = widgets.QLabel(text(code, lang), body)
    reason.setTextFormat(core.Qt.PlainText)
    reason.setWordWrap(True)
    layout.addWidget(reason)

    toggle = widgets.QToolButton(body)
    toggle.setObjectName("mayaAssistantConnectionDetails")
    toggle.setText(text("details", lang))
    toggle.setCheckable(True)
    toggle.setFocusPolicy(core.Qt.StrongFocus)
    toggle.setToolButtonStyle(core.Qt.ToolButtonTextBesideIcon)
    toggle.setArrowType(core.Qt.RightArrow)
    layout.addWidget(toggle, 0, core.Qt.AlignLeft)
    diagnostics = widgets.QLabel(body)
    diagnostics.setTextFormat(core.Qt.PlainText)
    diagnostics.setWordWrap(True)
    diagnostics.setTextInteractionFlags(core.Qt.TextSelectableByMouse)
    diagnostics.hide()
    layout.addWidget(diagnostics)
    layout.addStretch(1)

    def show_details(expanded):
        if expanded:
            # Diagnostic only: never start a server or use an old ID to bind a chat.
            instance_id = current_context().instance_id
            registration = (
                text("instance", lang) + ": " + instance_id
                if instance_id
                else text("unbound", lang)
            )
            diagnostics.setText(registration + "\n" + text("offline", lang))
        else:
            diagnostics.clear()
        toggle.setArrowType(core.Qt.DownArrow if expanded else core.Qt.RightArrow)
        diagnostics.setVisible(expanded)

    toggle.toggled.connect(show_details)


def _mount_or_notice(cmds, core, widgets, body, layout):
    try:
        return surface.mount(body, layout, timer_type=core.QTimer)
    except PanelUnavailable as exc:
        code = exc.code
    except Exception:
        # Never forward native tracebacks or module search paths to Maya's log.
        LOG.error("DCC Buddy could not initialize the Maya panel.")
        code = "failed"
    _add_unavailable_notice(core, widgets, body, layout, code, language(cmds))
    return None


def _show_new(cmds, on_close):
    core, widgets, owner = _qt_owner(cmds)
    if owner.findChild(widgets.QDockWidget, DOCK):
        raise RuntimeError("An unowned Maya AI Assistant dock already exists.")

    class AssistantDock(widgets.QDockWidget):
        view = None

        def sizeHint(self):
            hint = super().sizeHint()
            if self.view is not None:
                hint.setWidth(panel_sizes(self.logicalDpiX(), owner.width())[1])
            return hint

        def closeEvent(self, event):
            super().closeEvent(event)
            if event.isAccepted():
                if self.view is not None:
                    self.view.close()
                    self.view = None
                on_close(self)
                # Qt deletes on close on the next event cycle. Release the name now
                # so an immediate reopen can make a distinct, owned generation.
                self.setObjectName("")

    dock = AssistantDock(TITLE, owner)
    try:
        dock.setObjectName(DOCK)
        dock.setAttribute(core.Qt.WA_DeleteOnClose, True)
        body = widgets.QWidget(dock)
        dock.setWidget(body)
        layout = widgets.QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        dock.view = _mount_or_notice(cmds, core, widgets, body, layout)
        owner.addDockWidget(core.Qt.RightDockWidgetArea, dock)
        dock.show()
        if dock.view is not None:
            dock.view.host_shown()
            fit_initial_panel(dock, owner, core)
        return dock
    except Exception:
        dock.close()
        raise


def _forget(dock):
    global _dock
    if _dock is dock:
        _dock = None


def open_panel(*_):
    global _dock
    _main_thread()
    from maya import cmds

    if cmds.about(batch=True):
        return None
    if _dock is not None:
        _dock.show()
        _dock.raise_()
        return _dock
    _dock = _show_new(cmds, _forget)
    return _dock


def uninstall_menu():
    global _menu, _owned_item
    _main_thread()
    from maya import cmds

    if _dock is not None:
        _dock.close()
    _remove_contribution(cmds, _menu, _owned_item)
    _menu, _owned_item = None, None
