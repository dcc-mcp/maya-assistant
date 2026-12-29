# DCC Buddy for Maya

This optional Maya plug-in opens **DCC Buddy for Maya → Open Assistant**. It uses the same reviewed web bundle as Desktop and the other DCC panels. Loading the Python package alone neither starts Maya nor connects to a service.

## Install an integration preview

Use the [shared offline installer](https://github.com/dcc-mcp/dcc-assistant-host/blob/main/docs/quickstart.md) and enable the Maya entry in the kit. An existing pipeline can instead install the pure Python wheels from a trusted wheelhouse into a staging directory.

```sh
python -m pip install --no-index --find-links ./wheelhouse --no-compile --target ./stage/python maya-assistant==0.1.0
```

The host needs the following compatible components.

| Component | Required capability |
| --- | --- |
| [AuroraView Maya](https://github.com/try-auroraview/auroraview-maya/releases/tag/auroraview-maya-v0.1.1) | `auroraview-maya==0.1.1` provides `create_frontend` and a typed Maya main window. Use AuroraView Core 0.5.24 or later in the 0.5 series. |
| [AuroraView Core](https://github.com/try-auroraview/auroraview) | QtWebView with child embedding, call dispatch and support for the current Maya Python and PySide ABI. Provide QtPy and the PySide version supplied by Maya. |
| [DCC Assistant Host](https://github.com/dcc-mcp/dcc-assistant-host) | Use the [linked kit](https://github.com/dcc-mcp/dcc-assistant-host/blob/f40925faa5a9187ce839379fbefe02f3c2213f60/docs/desktop-ui.md) with a matching Windows Desktop or a full kit with reviewed assets staged into `dcc_assistant_host/_web`. A source-only wheel does not install the UI. |

Opening a linked panel requests Desktop once if its service is offline and the Windows handler is registered. The panel loads the verified page in place. Use `dcc-buddy://launch` to show Desktop explicitly. Set `DCC_BUDDY_LAUNCH_DESKTOP=0` in the Maya environment for manual startup. Quitting Desktop after connection leaves the Maya panel waiting for the next owner. No pending edit is resubmitted.
| [DCC-MCP Maya](https://github.com/dcc-mcp/dcc-mcp-maya/pull/652) | Register this Maya process and expose `get_current_instance_id()` for its current sidecar. |
| [DCC-MCP Core](https://github.com/dcc-mcp/dcc-mcp-core/pull/3080) | A build containing `deployment.confirm_sidecar_registration`. A version number alone does not guarantee this API. |
| Local services | The shared DCC-MCP Gateway and a configured model provider. For this preview use an authenticated Claude Code installation. |

The preview uses Windows native loopback TCP. Enable `DCC_BUDDY_EMBEDDED_ASSISTANT=1` on a compatible Desktop, or use a standalone kit with `DCC_BUDDY_AUTOSTART=1` in the Maya launch environment. The standalone helper is part of the SDK under `dcc_assistant_host/_native`. Both modes use the same `CUEMESH_HOME` and Gateway port as the host. No public firewall exception is required.

## Open and unload

Add the kit's `current/python` or your staging directory to Maya's Python search path before startup. Register DCC-MCP Maya first. Then run `current/launch/open_maya.py` in Maya or use these Python commands on the UI thread.

```python
from maya import cmds
from maya_assistant import plugin_path
from maya_assistant.host import open_panel

plugin = cmds.loadPlugin(str(plugin_path()), quiet=True)[0]
open_panel()  # Focuses the current dock when it is already open.
```

The first dock requests a reading width of roughly 380 logical pixels within
the available host space. On a linked install, the SDK can notify Maya once
the first document has replaced the startup controls. Maya then checks for
a squeezed layout and can float the same panel if its dock cannot be enlarged.
Moving or resizing the dock takes precedence. Reconnecting does not resize it.

When finished, use `cmds.unloadPlugin(plugin)`. This closes the dock, releases the bridge and removes the plug-in's menu. The DCC-MCP adapter has its own lifetime. Do not change an existing studio startup script to test the preview.

## Ownership and verification

The Maya adapter owns thread selection, main-window wrapping and WebView construction. The plug-in owns the dock and current Maya registration reader. The SDK verifies the web files, waits for document readiness and keeps credentials out of JavaScript. Desktop or the DCC Buddy service verifies the native caller's PID, user and full instance UUID. A stopped, unconfirmed or replaced adapter cannot redirect this conversation to another editor.

Batch Maya does not create a menu or panel. A host with the wrong Qt ABI fails before creating a WebView. With the native dependencies installed but the web bundle missing, the dock shows diagnostics. A valid web bundle without a registration stays unbound.

## When a panel cannot open

If QtPy and Maya's PySide load but the panel reports an incompatible Core, check the
**public** `auroraview.adapter` exports `register_host_package` and `QtHostAdapterMixin`.
Both are required by `auroraview-maya==0.1.1`. A copy in an internal module does not
satisfy that contract. Use an AuroraView Core build in `>=0.5.24,<0.6.0` matching
Maya's Python ABI. For Maya 2022 on Windows use the CPython 3.7 x64 wheel. Check
the active Python search order before changing dependencies. Save your work before
restarting Maya with the corrected environment.

The [diagnostic guide](docs/maya-panel-diagnostics.md) distinguishes a missing
adapter, an incompatible Core, Qt binding errors and web package verification.
The existing notice follows Maya's UI language in English, Chinese and Japanese.
It never displays the native exception or its local module paths.

## Development

Install the shared SDK wheel in the test interpreter or add its `src` directory to `PYTHONPATH`. Run `vx just check` and `vx just package` with the Python build frontend installed. Native dependencies are optional for no-SDK unit tests. The Qt-only tests require an offscreen Qt 6 test environment. For a separate batch smoke test use an isolated `MAYA_APP_DIR` and run `mayapy tools/maya_batch_smoke.py --installed` after provisioning both wheels on the host search path.

The 0.1.0 plug-in and SDK wheels passed batch load and unload on Maya 2025 / Qt 6.5.3 without importing AuroraView or opening a panel.

Before signing off a new host build, open and reopen the menu, resize the dock at supported DPI values, test attachments and close/unload. In isolated scenes A and B, submit a read-only scene request from A, activate B before the reply and compare the Gateway receipt to A's PID, UUID and scene. Record the exact web digest and host builds used. Unit tests alone cannot certify this path.

[MIT license](LICENSE) · [Notices](NOTICE)
