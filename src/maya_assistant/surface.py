"""Mount the shared, verified surface inside Maya's owned Qt panel."""

import sys
from functools import partial

from dcc_assistant_host.bundle import NotReady, packaged_entry
from dcc_assistant_host.surface import AssistantSurface, create_child_view

from .context import current_context
from .diagnostics import PanelUnavailable, adapter_errors, language, text


def _maya_frontend():
    """Check the public Core exports required by pinned auroraview-maya==0.1.1.

    ``auroraview-maya==0.1.1`` still imports ``register_host_package`` during
    registration and ``QtHostAdapterMixin`` in its host class.  Accepting a
    Core that only exports ``register_host_adapter`` and ``HostAdapter`` would
    pass this preflight and then fail inside ``create_frontend()``, so keep
    checking the legacy exports until a compatible adapter release is pinned.
    """
    import auroraview_maya

    factory = getattr(auroraview_maya, "create_frontend", None)
    if not callable(factory):
        raise PanelUnavailable("adapter")

    from auroraview import adapter

    if not callable(getattr(adapter, "register_host_package", None)) or not callable(
        getattr(adapter, "QtHostAdapterMixin", None)
    ):
        raise PanelUnavailable("core")
    return factory


def _diagnose(error, locale):
    if isinstance(error, PanelUnavailable):
        return text(error.code, locale)
    return text("failed", locale)


def mount(parent, layout, timer_type=None, *, on_ready=None):
    """Register the dock's optional layout check before the linked panel is shown."""
    if timer_type is not None:
        from dcc_assistant_host import qt_assistant_panel

        # Older complete kits have no linked mode and can still mount offline.
        linked_panel = getattr(qt_assistant_panel, "linked_panel", None)

        if callable(linked_panel):
            with adapter_errors():
                pending = linked_panel(
                    parent,
                    layout,
                    timer_type,
                    current_context,
                    partial(_mount_verified, parent, layout, timer_type),
                    language=language(sys.modules.get("maya.cmds")),
                    diagnose=_diagnose,
                )
            if pending is not None:
                register = getattr(pending, "on_first_ready", None)
                if on_ready is not None and callable(register):
                    register(on_ready)
                return pending
    try:
        entry = packaged_entry()  # Verify before importing Core or any native libraries.
    except NotReady:
        raise PanelUnavailable("bundle") from None
    return _mount_verified(parent, layout, timer_type, entry)


def _mount_verified(parent, layout, timer_type, entry):
    with adapter_errors():
        view = create_child_view(_maya_frontend(), parent, entry, title="DCC Buddy for Maya")
    panel = None
    try:
        panel = (
            AssistantSurface(view, timer_type, read_context=current_context)
            if timer_type is not None
            else view
        )
        layout.addWidget(view)
        view.show()
        return panel
    except Exception:
        try:
            (panel if panel is not None else view).close()
        finally:
            view.deleteLater()
        raise
