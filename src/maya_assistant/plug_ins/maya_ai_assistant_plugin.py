"""Maya Plug-in Manager entry; do nothing until Maya explicitly loads the plug-in."""


def maya_useNewAPI():
    pass


def initializePlugin(plugin):
    from maya.api.OpenMaya import MFnPlugin

    MFnPlugin(plugin, "DCC-MCP", "0.0.1.dev0", "Any")
    from maya_assistant.host import install_menu

    install_menu()


def uninitializePlugin(plugin):
    from maya_assistant.host import uninstall_menu

    uninstall_menu()
