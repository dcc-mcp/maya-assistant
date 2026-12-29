"""Short, path-free diagnostics for Maya's existing unavailable-panel controls."""

import os
from contextlib import contextmanager

from .bundle import NotReady

# Use a closed vocabulary. Native loader messages can include local paths,
# module search lists and private environment values.
_MESSAGES = {
    "core": (
        "AuroraView Core lacks the Maya adapter API. Use Core 0.5.24 or later in the 0.5 series.",
        "AuroraView Core 缺少 Maya 适配器接口。请使用 0.5.24 或更高的 0.5.x 版本。",
        "Maya アダプター用 API がありません。AuroraView Core 0.5.24 以降の 0.5 系が必要です。",
    ),
    "adapter": (
        "Check that auroraview-maya 0.1.1 is installed and provides create_frontend.",
        "请检查是否已安装 auroraview-maya 0.1.1，并确认它提供 create_frontend。",
        "auroraview-maya 0.1.1 がインストールされ、create_frontend が使えるか確認してください。",
    ),
    "qt": (
        "Check QtPy and the PySide binding supplied with this version of Maya.",
        "请检查 QtPy 是否可用，并确认使用的是当前 Maya 自带的 PySide。",
        "QtPy と、この Maya に付属する PySide の設定を確認してください。",
    ),
    "native": (
        "Check that the AuroraView native library matches Maya's Python and platform.",
        "请检查 AuroraView 原生库是否匹配 Maya 的 Python 版本和系统平台。",
        "AuroraView のネイティブ版が Maya の Python と OS に合うか確認してください。",
    ),
    "dependency": (
        "A panel dependency could not load. Check the DCC Buddy kit for this Maya version.",
        "面板依赖加载失败。请检查 DCC Buddy 套件是否匹配当前 Maya 版本。",
        "依存関係を読み込めません。DCC Buddy キットがこの Maya に対応しているか確認してください。",
    ),
    "bundle": (
        "DCC Buddy could not verify the web files. Check the installed kit.",
        "DCC Buddy 前端文件未通过校验。请检查已安装的套件。",
        "DCC Buddy の Web ファイルを検証できません。インストール済みのキットを確認してください。",
    ),
    "failed": (
        "DCC Buddy could not open the panel. Check the Maya integration.",
        "DCC Buddy 无法打开面板。请检查 Maya 集成。",
        "DCC Buddy のパネルを開けません。Maya との連携を確認してください。",
    ),
    "title": ("Chat unavailable", "暂时无法对话", "チャットを利用できません"),
    "details": ("Connection details", "连接详情", "接続の詳細"),
    "instance": ("Maya MCP instance", "Maya MCP 实例", "Maya MCP インスタンス"),
    "unbound": (
        "No confirmed Maya MCP instance.",
        "未确认 Maya MCP 实例。",
        "Maya MCP は未確認です。",
    ),
    "offline": (
        "Personal Agent session: not connected.",
        "个人助手会话未连接。",
        "パーソナルエージェントのセッションは未接続です。",
    ),
}


def language(cmds=None):
    """Prefer Maya's actual UI language. No SDK imports or locale changes."""
    value = None
    if cmds is not None:
        try:
            value = cmds.about(uiLanguage=True)
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            pass
    if not isinstance(value, str) or not value:
        value = os.environ.get("MAYA_UI_LANGUAGE", "")
    return value.lower().replace("-", "_").partition("_")[0]


def text(key, lang):
    return _MESSAGES[key][{"zh": 1, "ja": 2}.get(lang, 0)]


class PanelUnavailable(NotReady):
    """Keep the SDK failure contract while carrying only a public reason code."""

    def __init__(self, code, cmds=None):
        self.code = code
        super().__init__(text(code, language(cmds)))


@contextmanager
def adapter_errors(cmds=None):
    """Keep third-party loader exceptions out of the panel and Script Editor."""
    try:
        yield
    except PanelUnavailable:
        raise
    except (ImportError, OSError, RuntimeError, SyntaxError, ValueError) as exc:
        raise PanelUnavailable(_dependency_code(exc), cmds) from None


def _dependency_code(error):
    """Use structured import metadata, including QtPy's wrapped import failures."""
    fallback = "dependency" if isinstance(error, ImportError) else "failed"
    # Some Qt backends wrap the missing binding in an unnamed ImportError.
    for _ in range(4):
        name = getattr(error, "name", None)
        module = name.partition(".")[0] if isinstance(name, str) else ""
        if module in {"qtpy", "PySide2", "PySide6", "shiboken2", "shiboken6"}:
            return "qt"
        if type(error).__module__.partition(".")[0] == "qtpy":
            return "qt"
        if name == "auroraview._core":
            return "native"
        if isinstance(error, OSError):
            fallback = "native"
        if module == "auroraview":
            return "core"
        if module == "auroraview_maya":
            return "adapter"
        if error.__cause__ is None:
            break
        error = error.__cause__
    return fallback
