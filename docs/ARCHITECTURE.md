# 代码架构与实现详情

本文面向想阅读或修改源码的开发者，逐层说明 `auto_clicker.py` 的设计。文件约 1,070 行，**单文件、零第三方运行依赖**，按注释分隔为六个逻辑层。

## 1. 设计目标与约束

| 目标 | 实现约束 |
| --- | --- |
| 双击 exe 即可运行 | 仅用标准库；PyInstaller 只参与构建，不进入运行时 |
| 点击精准、不漂移 | `SendInput` + `perf_counter` 基准补偿；DPI 感知 |
| 随时可停、不卡界面 | 点击与热键各占独立线程；可中断等待；状态快照轮询 |
| 参数不丢、出错不崩 | JSON 配置持久化、异常落盘、热键冲突回退 |
| 可验证 | 内置自检，用假设备替换 Win32 层，不产生真实点击 |

## 2. 源码分区

| 行区间（约） | 分区 | 关键符号 |
| --- | --- | --- |
| 1–150 | 常量、ctypes 结构、虚拟键表 | `MOUSEINPUT`、`KEYBDINPUT`、`HARDWAREINPUT`、`_INPUTUNION`、`INPUT`、`KEY_TO_VK`、`MOD_*` |
| 156–220 | Win32 层 | `enable_dpi_awareness()`、`Win32` |
| 223–340 | 模型层 | `Hotkey`、`Config`、`resource_path()`、`load_config()`、`save_config()` |
| 342–464 | 点击引擎 | `ClickEngine` |
| 466–575 | 全局热键 | `HotkeyThread`、`HotkeyService` |
| 577–960 | 图形界面 | `App`（含 `_build_ui` / `read_config` / `_poll` / `on_close`） |
| 970–1064 | 自检 | `_FakeWin32`、`run_self_test()` |
| 1066– | 入口 | `main()` |

## 3. Win32 API 清单

| API | 用途 | 注意点 |
| --- | --- | --- |
| `SetProcessDpiAwarenessContext(-4)` | 设置 Per-Monitor V2 DPI 感知 | 必须在创建窗口前调用；旧系统回退到 `shcore.SetProcessDpiAwareness(2)` / `SetProcessDpiAware()`；结果缓存避免重复调用失败 |
| `GetCursorPos` | 读取当前光标 | 返回虚拟桌面物理像素，副屏可为负值 |
| `SetCursorPos` | 把光标移到目标点 | 固定点模式下每次点击前调用，抵御用户中途移动鼠标 |
| `SendInput` | 注入按下 / 抬起事件 | 现代推荐 API，替代 `mouse_event`；返回成功注入的事件数，不等于预期则抛 `WinError` |
| `RegisterHotKey` / `UnregisterHotKey` | 全局热键 | **注册与注销必须在同一线程**；`MOD_NOREPEAT` 防止长按重复触发 |
| `GetMessageW` / `PostThreadMessageW` | 热键消息循环与退出通知 | `WM_QUIT` 唤醒阻塞的 `GetMessageW`，实现干净退出 |
| `GetCurrentThreadId` | 记录热键线程 ID | 供 `PostThreadMessageW(WM_QUIT)` 定位 |

所有函数都显式声明了 `argtypes` / `restype`。这是 64 位 Windows 上最容易踩的坑：默认 `c_int` 返回值会把 `HDC`、`HWND`、指针截断。

### `INPUT` 结构内存布局

`SendInput` 的 `cbSize` 必须与结构体实际大小一致，否则返回 0。程序同时声明了 `MOUSEINPUT` / `KEYBDINPUT` / `HARDWAREINPUT` 并放进 `union`，使大小与系统头文件一致：

| 平台 | `ULONG_PTR` | `MOUSEINPUT` | `INPUT`（含 4 字节 type + 对齐） |
| --- | --- | --- | --- |
| x64 | `c_uint64` | 32 B | **40 B** |
| x86 | `c_uint32` | 24 B | **28 B** |

自检第一项就是断言这个大小，防止 Python 版本或打包环境导致结构体对齐变化。

双击不是一次发送 `DOWN/UP/DOWN/UP`，而是分两批、中间 `sleep(0.045)`，让目标程序有时间生成双击消息。

## 4. DPI 与坐标

Windows 缩放（125% / 150%）下，未声明 DPI 感知的进程拿到的是虚拟化后的逻辑坐标，而 `SetCursorPos` 操作的是物理像素，两者不一致会导致「点偏」。程序在 `main()` 最开始调用 `enable_dpi_awareness()`，并在自检中确认结果不是 `Unaware`。

三种坐标模式：

| 模式 | 循环外 | 每次点击前 |
| --- | --- | --- |
| `current`（锁定启动瞬间） | `GetCursorPos()` 取一次 | `SetCursorPos(fixed)` |
| `fixed`（自定义） | 读 `Config.x/y` | `SetCursorPos(fixed)` |
| `follow`（跟随） | — | `GetCursorPos()` 更新目标快照，不移动鼠标 |

## 5. 线程模型

```mermaid
sequenceDiagram
    participant U as 用户
    participant HK as 热键线程
    participant Q as queue.Queue
    participant UI as GUI 主线程
    participant EN as 点击工作线程
    participant W as Win32

    U->>HK: 按下 Ctrl+F2
    HK->>Q: put("toggle")
    UI->>Q: 每 80ms 取命令
    Q-->>UI: "toggle"
    UI->>EN: ClickEngine.start(cfg)
    EN->>W: GetCursorPos / SetCursorPos / SendInput
    EN->>EN: count += 1（加锁）
    UI->>EN: snapshot() 轮询
    EN-->>UI: status / count / target
    UI->>UI: 刷新标签与进度条
    U->>HK: 按下 Ctrl+F3
    HK->>Q: put("stop")
    UI->>EN: stop() → Event.set()
    EN-->>UI: status = stopped
```

| 线程 | 生命周期 | 职责边界 |
| --- | --- | --- |
| GUI 主线程 | 进程全程 | 唯一的 tkinter 调用者；`after(80, _poll)` 定时刷新 |
| 点击工作线程 `AutoClickerWorker` | 每次启动新建，daemon | 只调用 `Win32` 与自身状态；用 `_lock` 保护 `count` / `status` / `target` |
| 热键线程 `AutoClickerHotkey` | 常驻，热键变更时重建 | 注册热键并跑 `GetMessageW`；**只投递字符串命令**，不碰 UI |

关键点：热键线程不直接调用 `start()` / `stop()`，而是把 `"toggle"` / `"stop"` 放进队列；GUI 主线程在 `_poll()` 里取出后执行。这样彻底规避了 tkinter 的跨线程调用未定义行为。

退出时 `on_close()` 依次：保存配置 → `engine.stop()` + `join(1.0)` → `hotkeys.shutdown()`（投递 `WM_QUIT` 并 join）→ `root.destroy()`。热键线程在退出前于**同一线程**注销热键。

## 6. 点击定时算法

```python
next_at = time.perf_counter()
while not stop_event.is_set():
    if max_count and count >= max_count:
        status = FINISHED; return
    move_cursor(); inject_click()
    with lock: count += 1
    next_at += interval
    wait = next_at - time.perf_counter()
    if wait > 0:
        if stop_event.wait(wait): break   # 可中断睡眠，停止零延迟
    else:
        next_at = time.perf_counter()     # 落后过多则重置基准，避免补偿式暴连
```

- 使用**绝对基准**而非「每次 sleep(interval)」，长时间运行不累积误差。
- `Event.wait()` 兼作定时器与停止信号，无需额外的轮询标志。
- 间隔下限 1 ms；上限由参数校验限制为 3600 秒。
- 启动延时阶段同样用 `Event.wait()`，可被随时中止；界面显示 `delay_ends_at - monotonic()` 的剩余秒数。

## 7. 热键注册与冲突回退

```mermaid
flowchart LR
    A[读取界面热键] --> B{与已生效组合相同且线程存活?}
    B -->|是| C[直接返回，不重建线程]
    B -->|否| D[关停旧线程 / 注销旧热键]
    D --> E[新线程注册 start / stop]
    E -->|成功| F[更新状态行，applied = 新组合]
    E -->|失败| G[注销本次已注册项]
    G --> H{存在上一组?}
    H -->|是| I[重建上一组线程，错误信息附加「已自动恢复」]
    H -->|否| J[提示更换组合键]
```

- `RegisterHotKey` 传 `hWnd=None`，热键消息投递到调用线程的消息队列，`wParam` 区分启动 / 停止 ID。
- 启动与停止设为同一组合时只注册一个 ID，`ID_START` 收到消息即执行 toggle。
- 修饰键掩码固定带上 `MOD_NOREPEAT`。
- 单独使用字母 / 数字等可打印键会被 `_read_hotkeys()` 拒绝；`F1`~`F12` 等功能键允许单键。
- **实现陷阱**：早期版本把参数命名为 `self.start`，覆盖了 `Thread.start` 方法导致 `TypeError: 'Hotkey' object is not callable`；现已改名为 `self.hk_start` / `self.hk_stop`。

## 8. 状态机

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> delay: start(cfg)
    delay --> running: 延时结束
    delay --> stopped: 手动停止
    running --> finished: 达到指定次数
    running --> stopped: 手动停止 / 异常
    finished --> delay: 再次启动
    stopped --> delay: 再次启动
    finished --> [*]: 关闭窗口
    stopped --> [*]: 关闭窗口
```

`snapshot()` 在锁内返回 `{status, count, target, total, delay_left}`，GUI 只读取快照，不直接访问引擎内部字段。

## 9. 配置与异常

- `Config` 与 `Hotkey` 用 `dataclass`；`to_dict()` / `from_dict()` 负责 JSON 往返，`from_dict()` 会清洗非法枚举值，避免手工改坏配置导致启动崩溃。
- 配置路径 `%APPDATA%\AutoClicker\settings.json`，`resource_path()` 同时兼容源码运行与 PyInstaller 的 `_MEIPASS` 解压目录。
- 点击线程捕获所有异常：写 `error.log`、置 `stopped`、在状态行显示最后一行错误。
- `root.report_callback_exception` 重写为「落盘 + 弹窗」，tkinter 回调异常不会静默丢失。
- 配置写入失败被静默忽略，不影响主功能（例如只读目录）。

## 10. 自检设计

`_FakeWin32` 实现与 `Win32` 相同的三个方法（`get_cursor_pos` / `set_cursor_pos` / `click`），因此 `ClickEngine` 无需改动即可在纯逻辑环境下测试：

| 组 | 断言 |
| --- | --- |
| 结构 / API | `sizeof(INPUT)`、DPI 级别、`GetCursorPos`、`SendInput` 零位移事件返回 1 |
| 有限次数 | 6 次点击后 `count == 6`、`status == FINISHED`、坐标恒为 `(640, 480)`、按键与双击参数正确 |
| 无限循环 | `stop()` 后计数在合理范围且状态为 `STOPPED` |
| 启动延时 | 延时阶段可中断且计数为 0 |
| 配置 / 热键 | JSON 往返相等、`RegisterHotKey` 可注册并注销 |

`--self-test` 不移动鼠标、不产生真实点击，适合放进 CI（CI 中作为非阻断步骤，因为托管 Runner 未必有可交互桌面）。

## 11. 构建与发布

`build_exe.py`：

1. 用 `struct` + `zlib` 手写 PNG / ICO 编码器，逐像素绘制渐变底 + 靶环 + 中心点，输出 16 / 24 / 32 / 48 / 64 / 128 / 256 px 多尺寸图标（不依赖 Pillow）。
2. 生成 Windows 版本资源文件。
3. 调用 `PyInstaller --onefile --windowed --icon --version-file --add-data icon.ico`，产物 `dist/连点器.exe`（约 12 MB）。

`.github/workflows/build.yml` 在 `windows-latest` 上复现构建，生成 `SHA256SUMS.txt`，上传到 Actions Artifact，并由 GitHub 自带的 `GITHUB_TOKEN` 发布 `v1.0.0` Release。二进制产物不进入 git 仓库，符合 GitHub 的分发惯例。

## 12. 已知限制

| 限制 | 原因 / 应对 |
| --- | --- |
| 无法点击以更高完整性级别运行的窗口 | Windows UIPI；以管理员身份运行本程序 |
| 部分全屏游戏 / 反作弊环境收不到点击 | 会过滤合成输入；属系统限制，无通用解决方案 |
| 极小间隔 CPU 占用高 | 1 ms 时循环几乎不睡眠，建议 ≥ 50 ms |
| 系统缩放在运行中改变 | 已启用 Per-Monitor V2，个别场景重启程序即可 |
| 全局热键被其它程序占用 | 界面提示并自动回退到上一组生效组合 |
| 仅支持 Windows | 依赖 Win32 API 与 `RegisterHotKey` |

## 13. 安全与隐私

程序不联网、不包含遥测、不读取剪贴板或键盘内容；热键注册仅监听自身组合。所有配置与日志都保存在用户本机 `%APPDATA%\AutoClicker\` 下。请仅在合法、合规且获得授权的场景使用。
