# Maya AI Assistant

An **optional Maya plug-in** that adds **Maya AI Assistant → Open Assistant**. Its dock hosts the same versioned static frontend as DCC MCP Desktop; this repository owns only the Maya entry point. It does not install an agent, run an MCP server or change a scene.

**Current status: disconnected development preview.** With this checkout, opening the menu shows a native status panel, not a working chatbot: no reviewed shared web release is pinned yet, and there is no scoped Desktop→Maya session broker. Installing or running Desktop alone does not establish a session. Existing DCC-MCP automation works independently of this plug-in.

| Owner | Responsibility |
|---|---|
| [dcc-assistant](https://github.com/dcc-mcp/dcc-assistant) | Build one shared static web release: `dcc-assistant-web-<version>.zip`, with `index.html` at its root. No copy of its frontend source lives here. |
| This package | Install/uninstall one menu, create/focus/close one native dock, query this Maya process's registered identity, verify a pinned frontend during packaging. |
| [AuroraView Maya](https://github.com/try-auroraview/auroraview-maya) / [Core](https://github.com/try-auroraview/auroraview) | Host registration/scheduling; Qt child WebView, asset protocol and native rendering. |
| [DCC MCP Desktop](https://github.com/dcc-mcp/dcc-mcp-desktop) / CueMesh | Agent selection, authorization, session lifecycle, runtime health and revocation. The native Tauri transport is **not** a public Maya endpoint. |
| [dcc-mcp-maya](https://github.com/dcc-mcp/dcc-mcp-maya) | Maya tools and registration; optional for displaying the disconnected dock. |

## Try the disconnected dock

Use a Maya host with Python 3.7+ and its matching Qt 5/PySide2 or Qt 6/PySide6. This is a source candidate, not a published package or a GUI compatibility claim. In the repository, build a wheel with `python -m pip install build` then `python -m build`. Install that wheel into the **intended Maya interpreter** or add this checkout's `src` to your studio-managed Python path. No startup files need editing; import is inert.

In the interactive Maya **Python** Script Editor:

```python
from maya import cmds
from maya_assistant import plugin_path

plugin = cmds.loadPlugin(str(plugin_path()), quiet=True)[0]
# Choose Maya AI Assistant → Open Assistant. Repeated opens focus the existing dock.
# When finished (also closes any owned dock and removes the menu):
cmds.unloadPlugin(plugin)
```

Batch Maya loads/unloads the plug-in without a menu, dock or native AuroraView imports. A missing MCP adapter, a stopped/unregistered instance, or an older adapter without the proposed [read-only getter](https://github.com/dcc-mcp/dcc-mcp-maya/pull/639) leaves the source unbound. This host never starts a server to obtain an ID, guesses from selection, or picks the first instance. A displayed UUID is diagnostic, **not a credential**. No source context, scene data or bearer token is sent anywhere in this preview.

## What owns the controls?

When the web surface cannot load, the dock shows the actual blocking reason and one keyboard-operable **Connection details** disclosure. Opening it reads the current local registration for diagnostics; it does not connect, grant access, send a message, or start a server. A mounted web surface owns its own connection indicator, mode switch and composer: the native host does not draw a duplicate toolbar. The stock unpinned preview has no chat controls. Do not use a debug bridge or an arbitrary URL to simulate them.

## Package the web surface (maintainers)

1. Review a published `dcc-mcp/dcc-assistant` release, verify its provenance, offline/no-bridge behavior and redistribution terms. Pin its exact version and SHA-256 in `src/maya_assistant/bundle.py` in a reviewed host PR. No released pin exists in this revision; no command-line override or development URL is accepted.
2. In a **clean source checkout**, run `python tools/stage_web.py /path/to/dcc-assistant-web-<version>.zip` before building the wheel. The offline tool verifies the archive bytes and bounded archive contents, then stages assets atomically. It never fetches from the internet. Install only wheels from a trusted distribution; the runtime marker checks packaging consistency, not post-install filesystem integrity.
3. Provision matching AuroraView native dependencies separately. Target API: [Core 0.5.15](https://github.com/try-auroraview/auroraview/blob/auroraview-v0.5.15/python/auroraview/api.py) and the explicitly registered [Maya adapter source candidate](https://github.com/try-auroraview/auroraview-maya/tree/7adc076adae004582ff8740396a01a7be0023801). Check wheel availability and Python/Qt ABI in the target Maya version. Neither a native renderer nor Qt is vendored or auto-installed here.
4. Open the dock on Maya's UI thread. `create_webview(parent=…, mode="child", asset_root=…)` and [`load_file()`](https://github.com/try-auroraview/auroraview/blob/auroraview-v0.5.15/python/auroraview/integration/qt/_core.py) use Core's virtual asset origin, **not** raw `file://`. Developer tools, native context menu, file drops and new windows are disabled; no application API, script executor or Desktop invoke method is bound. A web surface is not evidence of a working Personal Agent.

## Validation

`vx just check` runs formatting, lint and isolated no-SDK unit tests. `vx just package` builds the wheel/sdist (install Python `build` first). CI checks Linux/Windows, the org repository contract and an isolated wheel import. CI has no Maya license.

**Actual batch smoke:** Autodesk Maya 2025 `mayapy`, Python 3.11.4 / Qt 6.5.3 (Windows): load, no interactive panel or AuroraView import, unload. Reproduce with an isolated `MAYA_APP_DIR` and `mayapy tools/maya_batch_smoke.py`. This is not an interactive Maya GUI test.

**Host acceptance before claiming integration:** confirm the menu in a licensed Maya GUI; open twice (same dock); close, reopen and unload (no stale widgets); load the verified static pack and its JS/CSS from Core's virtual origin; exercise missing/revoked runtime grants and multi-instance provenance. No live chat, account login or scene action is tested by the isolated tests.

Open gates: [Desktop scoped Maya panel attachment](https://github.com/dcc-mcp/dcc-mcp-desktop/issues/32), [AuroraView Maya native acceptance](https://github.com/try-auroraview/auroraview-maya/issues/3), [Desktop capability boundaries](https://github.com/dcc-mcp/dcc-mcp-desktop/blob/main/docs/adr/0006-personal-agent-workspace.md).

[MIT license](LICENSE) · [Notices](NOTICE)
