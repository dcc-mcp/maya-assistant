"""Read the registration of *this* Maya process without starting or selecting anything."""

import sys
from dataclasses import dataclass
from typing import Optional

from dcc_assistant_host.context import SourceContext as HostContext


@dataclass(frozen=True)
class SourceContext(HostContext):
    instance_id: Optional[str] = None
    source: str = "maya-panel"
    dcc: str = "maya"


def current_context() -> SourceContext:
    # The MCP plugin owns its lifetime. Do not import/start it, inspect private handles,
    # or choose a gateway row merely to open this optional dock.
    getter = getattr(sys.modules.get("dcc_mcp_maya"), "get_current_instance_id", None)
    if not callable(getter):
        return SourceContext()
    try:
        return SourceContext(instance_id=getter())
    except (ValueError, TypeError, RuntimeError):
        return SourceContext()
