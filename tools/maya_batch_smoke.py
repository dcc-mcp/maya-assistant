"""Run explicitly with mayapy and a fresh MAYA_APP_DIR; never opens/edits an artist scene."""

import sys
from pathlib import Path

if "--installed" not in sys.argv:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main():
    import maya.standalone

    maya.standalone.initialize(name="python")
    try:
        from maya import cmds

        from maya_assistant import plugin_path
        from maya_assistant.host import open_panel

        assert cmds.about(batch=True), "Use mayapy, not interactive Maya"
        print("Maya", cmds.about(version=True), "batch; Qt", cmds.about(qtVersion=True))
        plugin = cmds.loadPlugin(str(plugin_path()), quiet=True)[0]
        try:
            assert cmds.pluginInfo(plugin, query=True, loaded=True)
            assert open_panel() is None
            assert "auroraview" not in sys.modules
        finally:
            cmds.unloadPlugin(plugin)
        assert not cmds.pluginInfo(plugin, query=True, loaded=True)
    finally:
        maya.standalone.uninitialize()
    print("PASS: batch load, no native webview, unload")


if __name__ == "__main__":
    main()
