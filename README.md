<div align="center">

# Windows 连点器 · AutoClicker

**零第三方依赖、开箱即用的 Windows 鼠标连点工具**

自定义坐标 / 跟随光标 · 毫秒级间隔 · 有限次数或无限循环 · 全局热键启停 · 实时状态显示

[![Build & Release](https://github.com/w2107402207/windows-auto-clicker/actions/workflows/build.yml/badge.svg)](https://github.com/w2107402207/windows-auto-clicker/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/w2107402207/windows-auto-clicker?label=release)](https://github.com/w2107402207/windows-auto-clicker/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-blue)](#下载与运行)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](#从源码运行)

</div>

---

## 目录

- [特性](#特性)
- [界面](#界面)
- [下载与运行](#下载与运行)
- [快速开始](#快速开始)
- [参数说明](#参数说明)
- [全局热键](#全局热键)
- [项目结构](#项目结构)
- [代码架构](#代码架构)
- [从源码运行与构建](#从源码运行与构建)
- [测试](#测试)
- [常见问题](#常见问题)
- [贡献与许可](#贡献与许可)

## 特性

| 类别 | 能力 |
| --- | --- |
| 点击位置 | 锁定启动瞬间的光标位置、跟随实时光标、自定义 X/Y 坐标（支持 3 秒「拾取坐标」，允许多显示器负坐标） |
| 点击参数 | 左键 / 右键 / 中键，单击 / 双击，毫秒或秒级间隔（最小 1 ms），指定次数（1 ~ 10,000,000）或无限循环 |
| 辅助选项 | 启动延时（0 ~ 60 秒，便于切换到目标窗口）、启动时最小化、窗口置顶 |
| 全局热键 | 启动与停止热键分别自定义，`Ctrl` / `Alt` / `Shift` / `Win` + 主键；窗口失焦、最小化时依然生效 |
| 状态反馈 | 已停止 / 准备中 / 运行中 / 已完成、已点击次数、目标坐标、进度条，80 ms 刷新 |
| 可靠性 | DPI 感知（Per-Monitor V2）、`SendInput` 注入、`perf_counter` 补偿定时、可中断等待、热键冲突自动回退 |
| 工程化 | 配置持久化、异常日志、内置 12 项自检、CI 自动构建并发布带 SHA-256 校验和的 Release |
| 依赖 | 仅 Python 标准库（`tkinter` + `ctypes`），打包后为单个 exe，**无需安装 Python 或任何运行库** |

> 本工具只在本机运行，不联网、不上传任何数据、不读写除自身配置与日志外的文件。

## 界面

<img src="assets/ui-preview.svg" alt="连点器主界面示意" width="520">

<div align="center"><sub>主界面示意图（实际窗口为原生 Windows / Tk 控件，固定尺寸、不可缩放）</sub></div>

## 下载与运行

1. 前往 [Releases](https://github.com/w2107402207/windows-auto-clicker/releases/latest) 下载 `AutoClicker.exe`（约 12 MB，Windows 10/11，x64；与源码构建产出的 `dist/连点器.exe` 是同一个程序，Release 附件使用 ASCII 文件名以便命令行校验）。
2. 双击即可运行，**无需安装**。建议同时下载 `SHA256SUMS.txt` 校验完整性：

   ```powershell
   certutil -hashfile .\AutoClicker.exe SHA256
   ```

3. 若目标程序以管理员权限运行，请右键 `AutoClicker.exe` → **以管理员身份运行**，否则 Windows 的 UIPI 机制会拦截点击注入。

> 首次运行时部分安全软件可能对 PyInstaller 打包的 exe 误报，可对照源码自行构建（见[从源码运行与构建](#从源码运行与构建)）。

## 快速开始

| 步骤 | 操作 |
| --- | --- |
| 1 | 打开程序，设置「点击间隔」和「点击次数 / 无限循环」 |
| 2 | 选择点击位置：默认锁定启动瞬间的光标位置；需要固定点时选「自定义坐标」并点「拾取坐标 (3秒)」，在倒计时内把鼠标移到目标 |
| 3 | 把鼠标放到目标位置（可设置「启动延时」留出切窗口时间） |
| 4 | 按 `Ctrl + F2` 开始；再按一次 `Ctrl + F2` 或按 `Ctrl + F3` 停止 |
| 5 | 运行状态区实时显示已点击次数与目标坐标 |

也可以直接点界面底部的 **▶ 开始点击** / **■ 停止** 按钮。

## 参数说明

| 参数 | 取值 | 说明 |
| --- | --- | --- |
| 点击位置 · 锁定启动瞬间 | 默认 | 启动时读取一次光标坐标，之后每次点击都回到该点，不受中途移动鼠标影响 |
| 点击位置 · 跟随光标 | 可选 | 每次点击前重新读取当前光标位置，点击落点随鼠标移动 |
| 点击位置 · 自定义坐标 | 可选 | 直接填 X / Y 整数，或用「拾取坐标」3 秒取点；支持副屏负坐标 |
| 鼠标按键 | 左 / 右 / 中 | 对应 `MOUSEEVENTF_(LEFT\|RIGHT\|MIDDLE)(DOWN\|UP)` |
| 点击方式 | 单击 / 双击 | 双击分两次注入，中间留 45 ms，确保目标程序收到 `WM_LBUTTONDBLCLK` |
| 点击间隔 | ≥ 1 ms，单位毫秒 / 秒 | 内部统一换算为秒；1 ~ 5 ms 会明显提高 CPU 占用 |
| 点击次数 | 1 ~ 10,000,000 | 选「无限循环」时忽略，需手动停止 |
| 启动延时 | 0 ~ 60 秒 | 延时阶段可随时中止；界面显示剩余秒数 |
| 开始时最小化 | 复选 | 避免窗口遮挡目标区域 |
| 窗口置顶 | 复选 | 便于随时查看运行状态 |

## 全局热键

| 热键 | 默认 | 行为 |
| --- | --- | --- |
| 启动 / 切换 | `Ctrl + F2` | 空闲时启动；运行中再次按下即停止（toggle） |
| 停止 | `Ctrl + F3` | 任何时刻强制停止 |

- 修饰键 `Ctrl` / `Alt` / `Shift` / `Win` 可任意组合，主键支持 `F1`~`F12`、字母数字、方向键、空格等 60+ 个虚拟键。
- 为防止拦截正常输入：**不建议**把字母 / 数字单独设为全局热键；`F1`~`F12`、方向键等功能键允许单键使用。
- 修改后点 **应用热键**（或直接点「开始点击」，程序会自动应用），状态行会显示当前生效组合。
- 若组合已被其它软件占用，程序会提示并**自动回退到上一次生效的组合**，不会让程序处于「无热键」状态。
- 启动与停止设为同一组合时自动合并为「一键切换」模式。

配置自动保存到 `%APPDATA%\AutoClicker\settings.json`，异常堆栈写入同目录 `error.log`。

## 项目结构

```text
windows-auto-clicker/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.yml           # Bug 反馈表单
│   │   ├── feature_request.yml      # 功能建议表单
│   │   └── config.yml               # Issue 模板配置
│   ├── workflows/
│   │   └── build.yml                # CI：自检 → 打包 → 校验和 → Release
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── RELEASE_NOTES.md             # Release 说明正文
├── assets/
│   └── ui-preview.svg               # 界面示意图（纯文本 SVG）
├── docs/
│   └── ARCHITECTURE.md              # 代码详情：分层、API、线程模型、状态机
├── auto_clicker.py                  # 主程序：Win32 层 / 配置 / 引擎 / 热键 / GUI / 自检
├── build_exe.py                     # 图标生成 + PyInstaller 打包
├── README.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
└── .gitignore
```

## 代码架构

程序为**单文件应用**，内部按职责分层：

```mermaid
flowchart TB
    subgraph GUI["GUI 主线程 (tkinter)"]
        A[App: 参数表单 / 状态显示] --> B[queue.Queue 命令队列]
        A --> C[ClickEngine.start / stop]
    end
    subgraph HK["热键线程"]
        D[RegisterHotKey + GetMessageW] -- WM_HOTKEY --> B
    end
    subgraph ENG["点击工作线程"]
        C --> E[定时循环 perf_counter]
        E --> F[Win32: SetCursorPos + SendInput]
        E --> G[snapshot 状态 / 计数]
    end
    G -- 80ms 轮询 --> A
```

| 层 | 主要类型 | 职责 |
| --- | --- | --- |
| Win32 层 | `INPUT` 联合体、`Win32`、`enable_dpi_awareness()` | 结构体声明、`SendInput`、`Get/SetCursorPos`、DPI 感知 |
| 模型层 | `Hotkey`、`Config`、`load_config()` / `save_config()` | 参数校验、JSON 序列化、虚拟键映射 |
| 引擎层 | `ClickEngine` | 点击节奏、次数控制、可中断等待、状态快照 |
| 热键层 | `HotkeyThread`、`HotkeyService` | 独占线程注册热键、消息循环、失败回退、生命周期 |
| GUI 层 | `App` | ttk 界面、参数读写、坐标拾取、状态轮询、异常兜底 |
| 自检 | `_FakeWin32`、`run_self_test()` | 无副作用验证计时、计数、停止、配置、Win32 API |

完整设计说明、Win32 API 清单、线程模型、状态机与已知限制见 **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**。

## 从源码运行与构建

要求：Windows + Python 3.10 以上且包含 `tkinter`（官方安装包默认包含）。

```powershell
# 直接运行
python auto_clicker.py

# 运行 12 项内置自检（不产生真实点击）
python auto_clicker.py --self-test

# 构建单文件 exe（自动安装依赖仅 PyInstaller，图标由标准库现场生成）
python -m pip install pyinstaller
python build_exe.py
# 产物：dist/连点器.exe
```

`build_exe.py` 会：

1. 用标准库 `struct` + `zlib` 手写 PNG/ICO 编码器，生成 16~256 px 多尺寸图标；
2. 写入 Windows 版本资源（产品名称、版本、版权）；
3. 调用 `PyInstaller --onefile --windowed` 打包，输出 `dist/连点器.exe`。

CI 在 `windows-latest` 上执行同样的构建，并自动生成 `SHA256SUMS.txt` 发布到 Release。

## 测试

`python auto_clicker.py --self-test` 覆盖 12 项：

| 组 | 检查项 |
| --- | --- |
| Win32 | `INPUT` 结构大小（x64 为 40 字节）、DPI 感知、读取光标、`SendInput` 零位移注入 |
| 引擎 | 有限次数点击数、完成状态、固定坐标生效、按键 / 双击参数、无限循环可停止、延时阶段可中断 |
| 配置 | JSON 往返一致性 |
| 热键 | `RegisterHotKey` 注册 / 注销 |

点击逻辑通过注入 `_FakeWin32` 测试，因此自检**不会真的点击鼠标**。另已在真实桌面环境完成端到端验证：全局热键启动 → 真实 `SendInput` 点击 → 界面显示「已完成 / 已点击 1 次」，以及无限循环运行 7 次后被停止热键干净中断。

## 常见问题

<details>
<summary>按了热键没反应？</summary>

检查状态行是否显示「已生效」。若提示被占用，换一组修饰键；若目标程序以管理员权限运行，请以管理员身份运行本程序；部分全屏游戏 / 反作弊环境会屏蔽合成输入，这属于系统限制。
</details>

<details>
<summary>点击位置偏了？</summary>

程序已启用 Per-Monitor V2 DPI 感知，坐标使用物理像素。若系统缩放曾在运行中改变，重启本程序即可。多显示器负坐标是允许的，用「拾取坐标」可自动获得正确值。
</details>

<details>
<summary>间隔设得很小会怎样？</summary>

最小 1 ms。极短间隔会持续占用一个 CPU 核心并可能让目标程序来不及响应；常规场景建议 ≥ 50 ms。
</details>

<details>
<summary>配置存在哪里？如何重置？</summary>

`%APPDATA%\AutoClicker\settings.json`。删除该文件后重启程序即恢复默认参数。
</details>

<details>
<summary>exe 被杀毒软件报毒？</summary>

PyInstaller 打包的 Python 程序常被启发式误报。可审阅源码并用上面的命令自行构建，或把文件提交给安全厂商申诉。
</details>

## 贡献与许可

欢迎 Issue 与 Pull Request，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [CHANGELOG.md](CHANGELOG.md)。

本项目采用 [MIT License](LICENSE)。

> 请仅在合法、合规且获得授权的场景使用本工具；在线游戏、票务、考试等场景可能违反服务条款，使用者自行承担责任。
