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
        context = current_context()
        message = "Personal Agent is not connected. This preview cannot send messages or run tools."
        if context.instance_id:
            message += "\nMaya registration (not a session grant): " + context.instance_id
        else:
            message += "\nThis Maya process has no confirmed DCC-MCP instance ID."
        status = widgets.QLabel(message, body)
        status.setWordWrap(True)
        layout.addWidget(status)
        try:
            dock.view = surface.mount(body, layout)
        except NotReady as exc:
            status.setText(message + "\n" + str(exc))
        except Exception:
            LOG.exception("Native DCC Assistant surface failed to initialize")
            status.setText(
                message + "\nAuroraView could not open the panel. See Maya's Script Editor."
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
