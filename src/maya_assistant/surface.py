"""Mount the shared, verified surface inside Maya's owned Qt panel."""

from dcc_assistant_host.bundle import NotReady, packaged_entry
from dcc_assistant_host.surface import AssistantSurface, create_child_view

from .context import current_context
from .diagnostics import PanelUnavailable, adapter_errors


def _maya_frontend():
    """Check the public Core exports used by auroraview-maya before registration."""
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


def mount(parent, layout, timer_type=None):
    try:
        entry = packaged_entry()  # Verify before importing Core or any native libraries.
    except NotReady:
        raise PanelUnavailable("bundle") from None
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
