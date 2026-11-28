# 更新日志

本文件遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与[语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-11-28

首个正式版本，对应 Release `v1.0.0`。

### 新增

- **点击位置**：锁定启动瞬间的光标位置、跟随实时光标、自定义 X/Y 坐标；「拾取坐标」3 秒倒计时取点，支持多显示器负坐标。
- **点击参数**：左 / 右 / 中键，单击 / 双击，毫秒或秒级间隔（最小 1 ms），指定次数或无限循环。
- **辅助选项**：启动延时（可中断）、启动时最小化、窗口置顶。
- **全局热键**：启动 / 切换与停止热键独立可配，支持 `Ctrl` / `Alt` / `Shift` / `Win` 与 60+ 虚拟键；窗口失焦时仍生效；长按不重复触发；冲突时提示并自动回退到上一组生效热键。
- **图形界面**：tkinter / ttk 中文界面，实时显示运行阶段、已点击次数、目标坐标与进度条（80 ms 刷新）。
- **工程能力**：配置持久化到 `%APPDATA%\AutoClicker\settings.json`、异常堆栈落盘、内置 12 项自检、CI 自动构建并发布带 SHA-256 校验和的 Release。
- **分发**：PyInstaller 单文件 exe（约 12 MB），无需 Python 环境；多尺寸程序图标由标准库现场生成。

### 可靠性设计

- 使用 `SendInput` 而非已过时的 `mouse_event`；结构体按 x86 / x64 分别对齐，`INPUT` 在 x64 下为 40 字节。
- 启动时设置 Per-Monitor V2 DPI 感知，避免缩放与多显示器下的坐标偏移。
- 点击循环使用 `perf_counter` 基准补偿 + `Event.wait()` 可中断等待，停止即时生效且不产生累积漂移。
- 三个线程（GUI 主线程、点击工作线程、热键线程）通过命令队列与状态快照解耦，所有 tkinter 调用都在主线程完成。

### 文档

- `README.md`：功能、下载、参数、热键、构建、FAQ。
- `docs/ARCHITECTURE.md`：代码分层、Win32 API 清单、线程模型、状态机、已知限制。
- `CONTRIBUTING.md`：开发环境与提交规范。

[1.0.0]: https://github.com/w2107402207/windows-auto-clicker/releases/tag/v1.0.0
