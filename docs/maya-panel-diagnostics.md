# Maya 面板加载诊断

DCC Buddy 使用 Maya 现有的提示区域。诊断只读取当前进程里的依赖信息，不切换 Qt 绑定，不安装软件，不创建备用窗口。主窗口尚不可用时，通过相同的简短错误提示说明原因。

| 提示 | 核查方式 |
| --- | --- |
| AuroraView Core 缺少 Maya 适配器接口 | 使用适配器要求的 `auroraview>=0.5.24,<0.6.0`。两个接口都必须能从 `auroraview.adapter` 直接导入。检查环境中是否混入旧版包。 |
| Maya 适配器不可用 | 检查 `auroraview-maya==0.1.1` 是否提供 `create_frontend`。 |
| QtPy 或 PySide 不匹配 | 检查 QtPy 所选绑定。Maya 的 Qt 5 使用宿主自带的 PySide2，Qt 6 使用 PySide6。 |
| 原生库加载失败 | 核对操作系统、架构和 Maya 的 Python 版本。Maya 2022 的 Windows x64 环境使用 cp37 版。 |
| 前端文件无法验证 | 检查同一套件中的 Host SDK 和已校验前端资源。 |
| 其他依赖或初始化失败 | 核对套件组成和加载顺序。未知的导入错误不会被归为 Qt 缺失。 |

## 无窗口复核

在单独的 Python 进程中使用与宿主匹配的依赖，关闭自动预热。下面的检查只验证导入和接口，不启动 Maya，不创建 Qt 应用或 WebView。更换 Core 后请用新进程复核，避免 Python 复用已经导入的模块。

```python
import os

os.environ["AURORAVIEW_DISABLE_WARMUP"] = "1"
from auroraview import adapter
from auroraview_maya import create_frontend, get_qt_binding

print(get_qt_binding())
print(callable(create_frontend))
for name in ("register_host_package", "QtHostAdapterMixin"):
    print(name, callable(getattr(adapter, name, None)))
```

文案优先使用 Maya 的当前界面语言。无法读取时采用 `MAYA_UI_LANGUAGE`，未支持的语言使用英文。错误提示使用固定文案，不拼接路径、模块搜索列表或异常正文。内容校验先于 AuroraView 导入，兼容性检查先于子视图创建。握手、会话和场景操作不属于这项检查。

## Artwork 基准

遵循 [Artwork Studio 0.2.0-rc.1](https://github.com/dcc-mcp/artwork/tree/29a830a3b32e3745afbcadd706adbb9e85d6ba18) 的 Maya 通道盒档案。沿用原有控件、布局、焦点和按键行为，继续使用宿主的颜色、字体和 DPI 缩放。

| 来源文件 | SHA-256 |
| --- | --- |
| `README.md` | `8eccf122f4645cc92f6100d7028b0c6386e68a5e1eead85608a1ebe7831e2480` |
| `studio/system.json` | `61b17ee077983f508677704f4c7c2b9d21bb7b165eb5ef31b9f7512eafbc52d6` |
| `studio/ui/README.md` | `af7547950ba44119ef2a4a95c30fc68d6cd6df18fae7edb6c9f5711c252827cf` |
| `studio/ui/tokens.css` | `e7608365c29d3410247bbb59c4cf671ce18bda3542c6b9a8ecee434884bc0649` |
| `studio/brand/README.md` | `8a04db19a3d92adbe4cfe5d6483110d2ba9fab3a2e081490bf52005d25ca5081` |
| `studio/ui/hosts/profiles.json` | `81d6c9b9827cd7f1555f905634cba81936ce7d347f32ccc5e488b86bfea2584a` |
