"""The only frontend this host may load is a reviewed build from dcc-mcp/dcc-assistant."""

from pathlib import Path
from typing import NamedTuple, Optional


class Release(NamedTuple):
    version: str
    sha256: str

    @property
    def filename(self):
        return "dcc-assistant-web-{}.zip".format(self.version)


# Set in a reviewed host update after the shared frontend is released and tested
# disconnected. Never derive this value from a download, env var or CLI flag.
PIN: Optional[Release] = None


class NotReady(RuntimeError):
    pass


def packaged_entry() -> Path:
    if PIN is None:
        raise NotReady("No reviewed DCC Assistant web release is pinned in this Maya package.")
    root = Path(__file__).resolve().parent / "_web"
    marker = root / ".release-sha256"
    entry = root / "index.html"
    try:
        if not root.is_symlink() and not entry.is_symlink() and entry.is_file():
            if marker.read_text(encoding="ascii").strip() == PIN.sha256:
                return entry
    except (OSError, UnicodeError):
        pass
    raise NotReady("The pinned web bundle is missing from this installation. Reinstall the wheel.")
