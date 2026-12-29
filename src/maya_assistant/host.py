"""Own exactly one Maya menu and dock. No native imports run at module import time."""

import logging
import threading
import uuid
from enum import Enum
from typing import NamedTuple

from dcc_assistant_host.qt_layout import fit_tool_window, panel_sizes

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
_last_layout = None

# A title strip and one control need about 64 logical pixels. The SDK's
# preferred reading width is intentionally not a minimum for an artist's dock.
_STRIP_EXTENT = 64
_LAYOUT_DELAY_MS = 100


class _LayoutPass(Enum):
    FIRST = "first"
    READY = "ready"
    PRESERVE = "preserve"


class _DockLayout(NamedTuple):
    """Value copies only. No surviving widgets, settings writes or whole-workspace snapshots."""

    area: object
    size: object
    floating_geometry: object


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


def _mount_or_notice(cmds, core, widgets, body, layout, *, on_ready=None):
    try:
        return surface.mount(body, layout, timer_type=core.QTimer, on_ready=on_ready)
    except PanelUnavailable as exc:
        code = exc.code
    except Exception:
        # Never forward native tracebacks or module search paths to Maya's log.
        LOG.error("DCC Buddy could not initialize the Maya panel.")
        code = "failed"
    _add_unavailable_notice(core, widgets, body, layout, code, language(cmds))
    return None


def _panel_widths(dock, owner):
    """Measure in the same coordinates as QMainWindow.resizeDocks."""
    width = owner.width()
    dpi = dock.logicalDpiX()
    # Older Maya Qt builds expose the screen only on the top-level QWindow.
    window = owner if hasattr(owner, "screen") else owner.windowHandle()
    screen = window.screen() if window is not None else None
    if screen is not None:
        available = screen.availableGeometry().width()
        if available > 0:
            width = min(width, available)
        # A new child may still report 96 DPI on an unscaled, high-DPI Qt 5
        # screen. Scaled Qt coordinates already include the device ratio.
        if screen.devicePixelRatio() == 1:
            dpi = max(dpi, screen.logicalDotsPerInchX())
    return panel_sizes(dpi, width)


def _preferred_height(minimum, owner):
    return min(2 * minimum, max(minimum, owner.height() // 2))


def _strip_extent(dock):
    return round(_STRIP_EXTENT * max(1.0, dock.logicalDpiX() / 96.0))


def _remember_layout(dock, owner, qt):
    global _last_layout
    if dock is not _dock:
        return
    try:
        if owner.isMinimized() or min(dock.width(), dock.height()) < _strip_extent(dock):
            return
        area = owner.dockWidgetArea(dock)
        if area not in (qt.LeftDockWidgetArea, qt.RightDockWidgetArea):
            area = qt.RightDockWidgetArea
        geometry = dock.saveGeometry() if dock.isFloating() else None
        _last_layout = _DockLayout(area, dock.size(), geometry)
    except RuntimeError:
        # Maya can release the native owner first during shutdown. Never let a
        # best-effort layout snapshot prevent closing the view and its bridge.
        return


def _repair_layout(dock, owner, qt, phase):
    """Request space only for this dock. Remember which axes need a readback."""
    width, height = dock.width(), dock.height()
    strip = _strip_extent(dock)
    floating = dock.isFloating()
    if floating and phase is not _LayoutPass.PRESERVE:
        return None
    if phase is _LayoutPass.PRESERVE and min(width, height) >= strip:
        return None
    minimum, preferred = _panel_widths(dock, owner)
    floor = strip if phase is _LayoutPass.PRESERVE else minimum
    short = height < strip
    # Give a new panel the reading width once. After that accept any usable
    # width, including a smaller allocation from Maya's splitters.
    target = preferred if phase is _LayoutPass.FIRST and not short else floor
    if width >= target and not short:
        return None
    if floating:
        dock.resize(
            preferred if width < floor else width,
            _preferred_height(minimum, owner) if short else height,
        )
        return None

    # A workspace restored from an older version can still have a top strip.
    # Moving it to a side may itself fix one or both dimensions.
    if owner.dockWidgetArea(dock) not in (qt.LeftDockWidgetArea, qt.RightDockWidgetArea):
        owner.addDockWidget(qt.RightDockWidgetArea, dock)
    requested = set()
    if dock.width() < target:
        owner.resizeDocks([dock], [preferred], qt.Horizontal)
        requested.add(qt.Horizontal)
    if dock.height() < strip:
        owner.resizeDocks([dock], [_preferred_height(minimum, owner)], qt.Vertical)
        requested.add(qt.Vertical)
    return requested


def _still_squeezed(dock, owner, qt, phase, requested):
    # The owner can cross screens while Maya is redistributing splitter space.
    strip = _strip_extent(dock)
    if qt.Vertical in requested and dock.height() < strip:
        return True
    if qt.Horizontal not in requested:
        return False
    minimum = strip if phase is _LayoutPass.PRESERVE else _panel_widths(dock, owner)[0]
    return dock.width() < minimum


def _show_new(cmds, on_close):
    core, widgets, owner = _qt_owner(cmds)
    if owner.findChild(widgets.QDockWidget, DOCK):
        raise RuntimeError("An unowned Maya AI Assistant dock already exists.")

    class AssistantDock(widgets.QDockWidget):
        view = None
        reopen_size = None

        def __init__(self):
            super().__init__(TITLE, owner)
            self.setAllowedAreas(core.Qt.LeftDockWidgetArea | core.Qt.RightDockWidgetArea)
            self._closed = False
            self._awaiting_ready = False
            self._applying_layout = False
            self._phase = self._readback = None
            self._layout_timer = core.QTimer(self)
            self._layout_timer.setSingleShot(True)
            self._layout_timer.timeout.connect(self._check_layout)

        def sizeHint(self):
            if self.reopen_size is not None:
                return self.reopen_size
            hint = super().sizeHint()
            if self.view is not None:
                minimum, width = _panel_widths(self, owner)
                hint.setWidth(width)
                if hint.height() < _strip_extent(self):
                    hint.setHeight(_preferred_height(minimum, owner))
            return hint

        def begin_layout(self, fresh):
            if fresh and self.view is not None and not self.isFloating():
                # Older linked panels expose loading but cannot notify the dock.
                self._awaiting_ready = callable(getattr(self.view, "on_first_ready", None))
                self.topLevelChanged.connect(self._preserve_layout)
                self.dockLocationChanged.connect(self._preserve_layout)
                self.visibilityChanged.connect(self._resume_layout)
                self.request_layout_check(_LayoutPass.FIRST)
            else:
                self.request_layout_check()

        def _preserve_layout(self, *_):
            self._awaiting_ready = False
            if self._phase is not None:
                self._phase = self._readback = None
                self._layout_timer.stop()

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if (
                not self._closed
                and (self._awaiting_ready or self._phase is not None)
                and event.oldSize().width() >= 0
                and event.oldSize() != event.size()
                and not self._applying_layout
                and widgets.QApplication.mouseButtons() & core.Qt.LeftButton
            ):
                self._preserve_layout()

        def web_ready(self):
            if self._closed or not self._awaiting_ready:
                return
            self._awaiting_ready = False
            # A cache hit may finish before the first layout pass.
            initial = self._phase is _LayoutPass.FIRST and self._readback is None
            self.request_layout_check(_LayoutPass.FIRST if initial else _LayoutPass.READY)

        def request_layout_check(self, phase=_LayoutPass.PRESERVE):
            if self._closed:
                return
            # Raising the panel must not supersede its final startup check.
            if phase is not _LayoutPass.PRESERVE or self._phase is not _LayoutPass.READY:
                self._phase, self._readback = phase, None
            self._layout_timer.start(_LAYOUT_DELAY_MS)

        def _resume_layout(self, visible):
            if visible and not self._closed and self._phase is not None:
                self._layout_timer.start(_LAYOUT_DELAY_MS)

        def _check_layout(self):
            phase, readback = self._phase, self._readback
            if self._closed or phase is None or not self.isVisible() or owner.isMinimized():
                return
            self._phase = self._readback = None
            if readback is None:
                self._applying_layout = True
                try:
                    requested = _repair_layout(self, owner, core.Qt, phase)
                finally:
                    self._applying_layout = False
                if requested and not self._closed and self._phase is None:
                    self._phase, self._readback = phase, requested
                    self._layout_timer.start(_LAYOUT_DELAY_MS)
                return
            if self.isFloating() or not _still_squeezed(self, owner, core.Qt, phase, readback):
                return
            if (
                phase is _LayoutPass.FIRST
                and self._awaiting_ready
                and getattr(self.view, "loading", False) is True
            ):
                return  # The temporary controls have not given way to the WebView yet.
            self.setFloating(True)
            if not self._closed and self.isFloating():
                fit_tool_window(self, owner)

        def closeEvent(self, event):
            super().closeEvent(event)
            if event.isAccepted():
                self._closed = True
                self._awaiting_ready = False
                self._phase = self._readback = None
                self._layout_timer.stop()
                _remember_layout(self, owner, core.Qt)
                if self.view is not None:
                    self.view.close()
                    self.view = None
                on_close(self)
                # Qt deletes on close on the next event cycle. Release the name now
                # so an immediate reopen can make a distinct, owned generation.
                self.setObjectName("")

    dock = AssistantDock()
    try:
        dock.setObjectName(DOCK)
        dock.setAttribute(core.Qt.WA_DeleteOnClose, True)
        body = widgets.QWidget(dock)
        dock.setWidget(body)
        layout = widgets.QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        dock.view = _mount_or_notice(cmds, core, widgets, body, layout, on_ready=dock.web_ready)
        restored = owner.restoreDockWidget(dock)
        if not restored:
            # WA_DeleteOnClose can leave no Qt placeholder on an immediate reopen.
            previous = _last_layout
            if previous:
                dock.reopen_size = previous.size
            owner.addDockWidget(previous.area if previous else core.Qt.RightDockWidgetArea, dock)
            if previous and previous.floating_geometry is not None:
                dock.setFloating(True)
                dock.restoreGeometry(previous.floating_geometry)
        dock.show()
        dock.begin_layout(not restored and _last_layout is None)
        if dock.view is not None:
            dock.view.host_shown()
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
        _dock.request_layout_check()
        return _dock
    _dock = _show_new(cmds, _forget)
    return _dock


def uninstall_menu():
    global _menu, _owned_item, _last_layout
    _main_thread()
    from maya import cmds

    if _dock is not None:
        _dock.close()
    _last_layout = None
    _remove_contribution(cmds, _menu, _owned_item)
    _menu, _owned_item = None, None
