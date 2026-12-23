"""Opt-in Maya AI Assistant. Importing this package does not access Maya, Qt or the network."""

from pathlib import Path

__version__ = "0.1.0"


def plugin_path() -> Path:
    """Path to the Maya Plug-in Manager entry shipped in this distribution."""
    return Path(__file__).parent / "plug_ins" / "maya_ai_assistant_plugin.py"
