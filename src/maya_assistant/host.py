"""Own exactly one Maya menu and dock. No native imports run at module import time."""

import logging
import threading

from . import surface
from .bundle import NotReady
from .context import current_context

MENU = "dccMcpMayaAssistantMenu"
DOCK = "dccMcpMayaAssistantDock"
TITLE = "Maya AI Assistant"
LOG = logging.getLogger(__name__)
_menu = None
_dock = None


def _main_thread():
    # Maya Plug-in Manager and menu callbacks are main-thread entry points.
    # Refuse worker calls before importing any host SDK; never block a Maya worker.
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Maya AI Assistant must be called from Maya's UI thread.")


def install_menu():
    global _menu
    _main_thread()
    from maya import cmds

    if cmds.about(batch=True):
        return
    if _menu and cmds.menu(_menu, exists=True):
        return
    if cmds.menu(MENU, exists=True):
        raise RuntimeError("An unowned Maya AI Assistant menu already exists.")
    _menu = cmds.menu(MENU, label=TITLE, parent="MayaWindow", tearOff=False)
    try:
        cmds.menuItem(parent=_menu, label="Open Assistant", command=open_panel)
    except Exception:
        uninstall_menu()
        raise


def _qt_owner(cmds):
    from maya.OpenMayaUI import MQtUtil

    # Match Maya's actual Qt ABI, not whichever PySide happens to be importable.
    major = str(cmds.about(qtVersion=True)).partition(".")[0]
    if major == "6":
        from PySide6 import QtCore, QtWidgets
        from shiboken6 import wrapInstance
    elif major == "5":
        from PySide2 import QtCore, QtWidgets
        from shiboken2 import wrapInstance
    else:
        raise RuntimeError("Unsupported Maya Qt version; expected Qt 5 or 6.")
    ptr = MQtUtil.mainWindow()
    if not ptr:
        raise RuntimeError("Maya has no interactive main window.")
    return QtCore, QtWidgets, wrapInstance(int(ptr), QtWidgets.QMainWindow)


def _add_unavailable_notice(core, widgets, body, layout, detail):
    """Only the fallback owns a native status; a loaded page owns its own chrome."""
    layout.setContentsMargins(16, 16, 16, 12)
    layout.setSpacing(8)
    title = widgets.QLabel("Chat unavailable", body)
    font = title.font()
    font.setBold(True)
    title.setFont(font)
    layout.addWidget(title)

    reason = widgets.QLabel(detail, body)
    reason.setTextFormat(core.Qt.PlainText)
    reason.setWordWrap(True)
    layout.addWidget(reason)

    toggle = widgets.QToolButton(body)
    toggle.setObjectName("mayaAssistantConnectionDetails")
    toggle.setText("Connection details")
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
                "Maya MCP instance: " + instance_id
                if instance_id
                else "No confirmed Maya MCP instance."
            )
            diagnostics.setText(registration + "\nPersonal Agent session: not connected.")
        else:
            diagnostics.clear()
        toggle.setArrowType(core.Qt.DownArrow if expanded else core.Qt.RightArrow)
        diagnostics.setVisible(expanded)

    toggle.toggled.connect(show_details)


def _show_new(cmds, on_close):
    core, widgets, owner = _qt_owner(cmds)
    if owner.findChild(widgets.QDockWidget, DOCK):
        raise RuntimeError("An unowned Maya AI Assistant dock already exists.")

    class AssistantDock(widgets.QDockWidget):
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
    dock.view = None
    try:
        dock.setObjectName(DOCK)
        dock.setAttribute(core.Qt.WA_DeleteOnClose, True)
        body = widgets.QWidget(dock)
        dock.setWidget(body)
        layout = widgets.QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        try:
            dock.view = surface.mount(body, layout)
        except NotReady as exc:
            _add_unavailable_notice(core, widgets, body, layout, str(exc))
        except Exception:
            LOG.exception("Native DCC Assistant surface failed to initialize")
            _add_unavailable_notice(
                core,
                widgets,
                body,
                layout,
                "AuroraView could not open the assistant. See Maya's Script Editor.",
            )
        owner.addDockWidget(core.Qt.RightDockWidgetArea, dock)
        dock.show()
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
    global _menu
    _main_thread()
    from maya import cmds

    if _dock is not None:
        _dock.close()
    if _menu and cmds.menu(_menu, exists=True):
        cmds.deleteUI(_menu, menu=True)
    _menu = None
