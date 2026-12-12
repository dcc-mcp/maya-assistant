"""Mount the shared, verified surface inside Maya's owned Qt panel."""

from dcc_assistant_host.bundle import NotReady, packaged_entry
from dcc_assistant_host.surface import AssistantSurface, create_child_view

from .context import current_context


def mount(parent, layout, timer_type=None):
    entry = packaged_entry()  # Resolve BEFORE importing Core (which loads native libraries).
    try:
        from auroraview_maya import create_frontend
    except (ImportError, OSError) as exc:
        raise NotReady("Install an AuroraView Maya adapter with create_frontend support.") from exc

    try:
        view = create_child_view(create_frontend, parent, entry, title="DCC Buddy for Maya")
    except ImportError as exc:
        raise NotReady(
            "AuroraView's Qt backend requires QtPy and Maya's matching PySide binding."
        ) from exc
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
