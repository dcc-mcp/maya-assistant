"""Read the registration of *this* Maya process without starting or selecting anything."""

import sys
from dataclasses import dataclass
from typing import Optional
from uuid import UUID


@dataclass(frozen=True)
class SourceContext:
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
        value = getter()
        if isinstance(value, str):
            identity = UUID(value)
            if identity.int and str(identity) == value.lower():
                return SourceContext(instance_id=str(identity))
    except (ValueError, TypeError, RuntimeError):
        pass
    return SourceContext()
