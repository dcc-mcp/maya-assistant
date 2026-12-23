# Working on Maya AI Assistant

This is an optional UI consumer, not a DCC-MCP adapter or the chat application.
Keep Maya/Qt/AuroraView imports inside guarded UI entry points; CPython and batch
Maya must be able to import the plugin without creating windows or starting services.
Prefer the public Maya instance accessor. Identity is an observation, not authorization.

- `src/maya_assistant/host.py`: native menu, dock and disposal (Maya main thread only).
- `bundle.py`: re-exports the reviewed static release pin from dcc-assistant-host.
  Stage the web assets in that shared package before distributing it.
- `surface.py`: opt in to AuroraView Maya; use Core's child WebView/asset protocol.
- `context.py`: query this process only. Never read scene contents or raw credentials here.
- Desktop/CueMesh own agent selection, scoped grants and session lifetime. Until a real
  scoped Desktop contract is available, no binding or chat is better than a fake session.

Use `vx just check`. Packaging is `vx just package` after installing the `build` frontend.
Do not commit downloaded web releases, wheels, screenshots, or environment-specific paths.
The host acceptance checklist in the README is separate from no-SDK unit tests.
