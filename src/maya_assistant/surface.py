"""The native surface is an unprivileged viewer. There is no Desktop/session bridge yet."""

from .bundle import NotReady, packaged_entry


def mount(parent, layout):
    entry = packaged_entry()  # Resolve BEFORE importing Core (which loads native libraries).
    try:
        from auroraview import create_webview
        from auroraview_maya import register
    except (ImportError, OSError) as exc:
        raise NotReady("AuroraView Core and the approved Maya adapter must be installed.") from exc

    register()
    view = create_webview(
        parent=parent,
        title="Maya AI Assistant",
        mode="child",
        asset_root=str(entry.parent),
        debug=False,
        context_menu=False,
        allow_file_protocol=False,
        allow_new_window=False,
        capture_file_drop=False,
        window_api=False,
    )
    try:
        layout.addWidget(view)
        view.load_file(str(entry))  # Core maps beneath asset_root to its own local protocol.
        view.show()
        return view
    except Exception:
        view.close()
        view.deleteLater()
        raise
