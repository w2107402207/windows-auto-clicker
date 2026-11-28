# v1.0.0 · Windows 连点器

首个正式版本。一个零第三方依赖、双击即用的 Windows 鼠标连点工具。

## 下载

| 文件 | 说明 |
| --- | --- |
| `AutoClicker.exe` | 主程序，单文件约 12 MB，Windows 10 / 11 x64，**无需安装 Python** |
| `SHA256SUMS.txt` | exe 的 SHA-256 校验值 |

校验方式（PowerShell）：

```powershell
certutil -hashfile .\AutoClicker.exe SHA256
```

若目标程序以管理员权限运行，请右键 exe → **以管理员身份运行**。

## 功能

- 点击位置：锁定启动瞬间的光标位置 / 跟随实时光标 / 自定义 X·Y 坐标，附 3 秒「拾取坐标」，支持多显示器负坐标
- 点击参数：左·右·中键，单击·双击，毫秒或秒级间隔（最小 1 ms），指定次数或无限循环
- 辅助选项：启动延时、启动时最小化、窗口置顶
- 全局热键：默认 `Ctrl+F2` 启动/切换、`Ctrl+F3` 停止，可自定义；窗口失焦或最小化时依然生效
- 实时状态：运行阶段、已点击次数、目标坐标、进度条
- 配置自动保存，异常写入 `%APPDATA%\AutoClicker\error.log`

## 快速开始

1. 双击 `AutoClicker.exe`（与源码构建产出的 `dist/连点器.exe` 为同一程序）
2. 设置间隔与次数，选择点击位置
3. 把鼠标移到目标，`Ctrl+F2` 开始；再按一次或按 `Ctrl+F3` 停止

## 实现要点

- `SendInput` 注入鼠标事件，`RegisterHotKey` + 独立消息循环实现全局热键
- Per-Monitor V2 DPI 感知，避免缩放 / 副屏坐标偏移
- `perf_counter` 基准补偿 + `Event.wait()` 可中断等待，计时不漂移、停止零延迟
- GUI 主线程 / 点击线程 / 热键线程三线程解耦，所有界面更新都在主线程

## 已知限制

- 无法向更高完整性级别（管理员）窗口注入点击，除非本程序同样以管理员身份运行
- 部分全屏游戏或反作弊环境会过滤合成输入
- 1~5 ms 的极短间隔会明显提高 CPU 占用，常规场景建议 ≥ 50 ms

完整文档见 [README](https://github.com/w2107402207/windows-auto-clicker#readme) 与 [代码架构](https://github.com/w2107402207/windows-auto-clicker/blob/main/docs/ARCHITECTURE.md)，变更记录见 [CHANGELOG](https://github.com/w2107402207/windows-auto-clicker/blob/main/CHANGELOG.md)。

> 请仅在合法、合规且获得授权的场景使用；使用者需自行遵守目标软件的服务条款。
