# -*- coding: utf-8 -*-
"""
Windows 连点器 / AutoClicker

纯 Python 标准库实现（tkinter + ctypes 调用 Win32 API），无第三方运行依赖。

功能：
  * 点击位置：锁定启动时光标位置 / 跟随实时光标 / 自定义坐标（支持 3 秒取点）
  * 点击参数：左/右/中键、单击/双击、毫秒或秒级间隔、指定次数或无限循环
  * 全局热键：自定义启动/停止组合键，窗口失焦甚至最小化时依然生效
  * 实时状态：运行阶段、已点击次数、目标坐标、进度条
  * 配置持久化到 %APPDATA%\\AutoClicker\\settings.json

启动：  python auto_clicker.py
自检：  python auto_clicker.py --self-test
"""

from __future__ import annotations

import ctypes
import json
import os
import queue
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

IS_WINDOWS = os.name == "nt"

if not IS_WINDOWS:
    print("本程序仅支持 Windows 系统。", file=sys.stderr)
    sys.exit(1)

from ctypes import wintypes  # noqa: E402
import tkinter as tk  # noqa: E402
from tkinter import messagebox, ttk  # noqa: E402

# --------------------------------------------------------------------------
# Win32 常量与结构
# --------------------------------------------------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


INPUT_MOUSE = 0
MOUSE_FLAGS = {
    "left": (0x0002, 0x0004),    # LEFTDOWN / LEFTUP
    "right": (0x0008, 0x0010),   # RIGHTDOWN / RIGHTUP
    "middle": (0x0020, 0x0040),  # MIDDLEDOWN / MIDDLEUP
}

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # 长按热键不重复触发

ID_START = 1
ID_STOP = 2

# 可注册热键的虚拟键码表
KEY_TO_VK: dict[str, int] = {f"F{i}": 0x6F + i for i in range(1, 13)}
KEY_TO_VK.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
KEY_TO_VK.update({str(i): ord("0") + i for i in range(10)})
KEY_TO_VK.update({
    "空格": 0x20, "Tab": 0x09, "回车": 0x0D, "退格": 0x08,
    "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23,
    "PageUp": 0x21, "PageDown": 0x22,
    "↑": 0x26, "↓": 0x28, "←": 0x25, "→": 0x27,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC,
})
KEY_CHOICES = list(KEY_TO_VK.keys())
# 无修饰键时禁止用可打印字符做全局热键（会拦截正常输入）；F1~F12 等功能键允许单键
PRINTABLE_KEYS = (
    {str(i) for i in range(10)}
    | {chr(c) for c in range(ord("A"), ord("Z") + 1)}
    | {"空格", "`", "-", "=", "[", "]", ";", "'", ",", ".", "/", "\\",
       "Tab", "回车", "退格"}
)

MOD_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win"}
MOD_BITS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}

# 设置函数原型，避免 64 位下指针/句柄被截断
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                               wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                      wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


_DPI_MODE: str | None = None


def enable_dpi_awareness() -> str:
    """让坐标使用物理像素，避免缩放 / 多显示器下点击位置偏移。"""
    global _DPI_MODE
    if _DPI_MODE is not None:
        return _DPI_MODE
    mode = "Unaware"
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        # PER_MONITOR_AWARE_V2 = -4
        if fn(ctypes.c_void_p(-4)):
            mode = "PerMonitorV2"
    except (AttributeError, OSError, ValueError):
        pass
    if mode == "Unaware":
        try:
            shcore = ctypes.WinDLL("shcore")
            if shcore.SetProcessDpiAwareness(2) == 0:
                mode = "PerMonitor"
        except Exception:
            pass
    if mode == "Unaware":
        try:
            if user32.SetProcessDpiAware():
                mode = "System"
        except Exception:
            pass
    _DPI_MODE = mode
    return mode


class Win32:
    """鼠标与键盘底层操作的薄封装。"""

    def get_cursor_pos(self) -> tuple[int, int]:
        pt = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(pt)):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(pt.x), int(pt.y)

    def set_cursor_pos(self, x: int, y: int) -> None:
        if not user32.SetCursorPos(int(x), int(y)):
            raise ctypes.WinError(ctypes.get_last_error())

    def _send(self, flags: list[int]) -> None:
        arr = (INPUT * len(flags))()
        for i, flag in enumerate(flags):
            arr[i].type = INPUT_MOUSE
            arr[i].u.mi.dwFlags = flag
        sent = user32.SendInput(len(flags), arr, ctypes.sizeof(INPUT))
        if sent != len(flags):
            raise ctypes.WinError(ctypes.get_last_error())

    def click(self, button: str, double: bool = False) -> None:
        down, up = MOUSE_FLAGS[button]
        self._send([down, up])
        if double:
            # 两击之间留出系统可识别的间隔，确保目标程序收到双击消息
            time.sleep(0.045)
            self._send([down, up])


# --------------------------------------------------------------------------
# 配置模型
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Hotkey:
    mods: tuple[str, ...] = ("ctrl",)
    key: str = "F2"

    @property
    def mask(self) -> int:
        m = MOD_NOREPEAT
        for name in self.mods:
            m |= MOD_BITS[name]
        return m

    @property
    def vk(self) -> int:
        return KEY_TO_VK[self.key]

    @property
    def label(self) -> str:
        return " + ".join([MOD_NAMES[m] for m in self.mods] + [self.key])

    def as_list(self) -> list:
        return [list(self.mods), self.key]


@dataclass
class Config:
    mode: str = "current"          # current | follow | fixed
    x: int = 0
    y: int = 0
    button: str = "left"           # left | right | middle
    click_type: str = "single"     # single | double
    interval_value: float = 100.0
    interval_unit: str = "ms"      # ms | s
    count_mode: str = "infinite"   # limited | infinite
    count: int = 100
    start_delay: float = 0.0
    minimize: bool = False
    topmost: bool = False
    start_hotkey: Hotkey = field(default_factory=lambda: Hotkey(("ctrl",), "F2"))
    stop_hotkey: Hotkey = field(default_factory=lambda: Hotkey(("ctrl",), "F3"))

    @property
    def interval(self) -> float:
        return self.interval_value / 1000.0 if self.interval_unit == "ms" else self.interval_value

    @property
    def max_count(self) -> int:
        return self.count if self.count_mode == "limited" else 0

    def to_dict(self) -> dict:
        return {
            "mode": self.mode, "x": self.x, "y": self.y,
            "button": self.button, "click_type": self.click_type,
            "interval_value": self.interval_value, "interval_unit": self.interval_unit,
            "count_mode": self.count_mode, "count": self.count,
            "start_delay": self.start_delay, "minimize": self.minimize,
            "topmost": self.topmost,
            "start_hotkey": self.start_hotkey.as_list(),
            "stop_hotkey": self.stop_hotkey.as_list(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        c = cls()
        for k, v in data.items():
            if k in ("start_hotkey", "stop_hotkey"):
                if isinstance(v, list) and len(v) == 2:
                    mods = tuple(m for m in v[0] if m in MOD_BITS)
                    key = v[1] if v[1] in KEY_TO_VK else getattr(c, k).key
                    setattr(c, k, Hotkey(mods, key))
            elif k in ("minimize", "topmost"):
                setattr(c, k, bool(v))
            elif hasattr(c, k) and k not in ("start_hotkey", "stop_hotkey"):
                setattr(c, k, v)
        # 清洗非法值
        if c.mode not in ("current", "follow", "fixed"):
            c.mode = "current"
        if c.button not in MOUSE_FLAGS:
            c.button = "left"
        if c.click_type not in ("single", "double"):
            c.click_type = "single"
        if c.interval_unit not in ("ms", "s"):
            c.interval_unit = "ms"
        if c.count_mode not in ("limited", "infinite"):
            c.count_mode = "infinite"
        return c


APP_DIR = Path(os.environ.get("APPDATA") or str(Path.home())) / "AutoClicker"
CONFIG_PATH = APP_DIR / "settings.json"
LOG_PATH = APP_DIR / "error.log"


def resource_path(name: str) -> Path:
    """兼容 PyInstaller 单文件模式（资源解压到 _MEIPASS）。"""
    base = getattr(sys, "_MEIPASS", None) or str(Path(__file__).resolve().parent)
    return Path(base) / name


def load_config() -> Config:
    try:
        return Config.from_dict(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except Exception:
        return Config()


def save_config(cfg: Config) -> None:
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2),
                               encoding="utf-8")
    except Exception:
        pass  # 配置写失败不影响主功能


# --------------------------------------------------------------------------
# 点击引擎
# --------------------------------------------------------------------------

class ClickEngine:
    """在独立线程中按设定节奏点击，支持即时停止。"""

    IDLE = "idle"
    DELAY = "delay"
    RUNNING = "running"
    FINISHED = "finished"
    STOPPED = "stopped"

    def __init__(self, win32: Win32, on_error: Callable[[str], None] | None = None):
        self.win32 = win32
        self.on_error = on_error
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.status = self.IDLE
        self.count = 0
        self.target: tuple[int, int] | None = None
        self.delay_ends_at = 0.0
        self.total = 0

    @property
    def is_running(self) -> bool:
        return self.status in (self.DELAY, self.RUNNING)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self.status, "count": self.count,
                "target": self.target, "total": self.total,
                "delay_left": max(0.0, self.delay_ends_at - time.monotonic()),
            }

    def start(self, cfg: Config) -> bool:
        if self.is_running:
            return False
        self._stop.clear()
        with self._lock:
            self.count = 0
            self.total = cfg.max_count
            self.target = None
            self.status = self.DELAY
            self.delay_ends_at = time.monotonic() + cfg.start_delay
        self._thread = threading.Thread(target=self._run, args=(cfg,),
                                        name="AutoClickerWorker", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if self.is_running:
            self._stop.set()

    def join(self, timeout: float = 1.0) -> None:
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout)

    def _set(self, **kw) -> None:
        with self._lock:
            for k, v in kw.items():
                setattr(self, k, v)

    def _run(self, cfg: Config) -> None:
        try:
            if cfg.start_delay > 0 and self._stop.wait(cfg.start_delay):
                self._set(status=self.STOPPED)
                return

            follow = cfg.mode == "follow"
            if not follow:
                if cfg.mode == "current":
                    fixed = self.win32.get_cursor_pos()
                else:
                    fixed = (cfg.x, cfg.y)
                self._set(target=fixed)
            self._set(status=self.RUNNING)

            interval = max(0.001, cfg.interval)
            max_count = cfg.max_count
            double = cfg.click_type == "double"
            next_at = time.perf_counter()

            while not self._stop.is_set():
                if max_count and self.snapshot()["count"] >= max_count:
                    self._set(status=self.FINISHED)
                    return

                if follow:
                    pos = self.win32.get_cursor_pos()
                    self._set(target=pos)
                else:
                    self.win32.set_cursor_pos(*fixed)
                self.win32.click(cfg.button, double)

                with self._lock:
                    self.count += 1

                next_at += interval
                wait = next_at - time.perf_counter()
                if wait > 0:
                    if self._stop.wait(wait):
                        break
                else:
                    # 落后过多时重置基准，避免补偿式暴连
                    next_at = time.perf_counter()

            self._set(status=self.STOPPED)
        except Exception:
            self._set(status=self.STOPPED)
            msg = traceback.format_exc()
            try:
                APP_DIR.mkdir(parents=True, exist_ok=True)
                with LOG_PATH.open("a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
            except Exception:
                pass
            if self.on_error:
                self.on_error(str(msg).strip().splitlines()[-1])


# --------------------------------------------------------------------------
# 全局热键
# --------------------------------------------------------------------------

class HotkeyThread(threading.Thread):
    """RegisterHotKey 要求注册与消息循环在同一线程，故独占一个线程。"""

    def __init__(self, cmdq: "queue.Queue[str]", start: Hotkey, stop: Hotkey):
        super().__init__(name="AutoClickerHotkey", daemon=True)
        self.cmdq = cmdq
        self.hk_start = start
        self.hk_stop = stop
        self._ready = threading.Event()
        self._tid: int | None = None
        self.error: str | None = None

    def run(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        same = self.hk_start == self.hk_stop
        registered: list[int] = []

        def reg(hk: Hotkey, ident: int) -> bool:
            if user32.RegisterHotKey(None, ident, hk.mask, hk.vk):
                registered.append(ident)
                return True
            return False

        ok = reg(self.hk_start, ID_START)
        if not same:
            ok = reg(self.hk_stop, ID_STOP) and ok
        if not ok:
            for ident in registered:
                user32.UnregisterHotKey(None, ident)
            code = ctypes.get_last_error()
            self.error = (f"热键 {self.hk_start.label} / {self.hk_stop.label} 注册失败"
                          f"（错误码 {code}），可能已被其它程序占用。请更换组合键。")
        self._ready.set()

        if self.error:
            return

        msg = wintypes.MSG()
        while True:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:  # WM_QUIT 或出错
                break
            if msg.message == WM_HOTKEY:
                if msg.wParam == ID_START:
                    self.cmdq.put("toggle")
                elif msg.wParam == ID_STOP:
                    self.cmdq.put("stop")

        for ident in registered:
            user32.UnregisterHotKey(None, ident)

    def shutdown(self) -> None:
        self._ready.wait(2.0)
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        self.join(timeout=2.0)


class HotkeyService:
    def __init__(self, cmdq: "queue.Queue[str]"):
        self.cmdq = cmdq
        self.thread: HotkeyThread | None = None
        self.applied: tuple[Hotkey, Hotkey] | None = None

    def apply(self, start: Hotkey, stop: Hotkey) -> str | None:
        """返回 None 表示成功，否则返回错误信息。"""
        if self.applied == (start, stop) and self.thread and self.thread.is_alive():
            return None
        prev = self.applied
        err = self._spawn(start, stop)
        if err is None:
            return None
        # 新组合被占用时，自动回退到上一次生效的组合，避免程序处于「无热键」状态
        restored = False
        if prev and prev != (start, stop):
            restored = self._spawn(*prev) is None
        if restored:
            err += f"\n\n已自动恢复为上次生效的热键：{prev[0].label} / {prev[1].label}。"
        else:
            err += "\n\n当前没有生效的热键，请更换组合键后重新点击「应用热键」。"
        return err

    def _spawn(self, start: Hotkey, stop: Hotkey) -> str | None:
        self.shutdown()
        t = HotkeyThread(self.cmdq, start, stop)
        t.start()
        t._ready.wait(3.0)
        self.thread = t
        if t.error:
            self.applied = None
            return t.error
        self.applied = (start, stop)
        return None

    def shutdown(self) -> None:
        t = self.thread
        self.thread = None
        self.applied = None
        if t:
            t.shutdown()


# --------------------------------------------------------------------------
# 图形界面
# --------------------------------------------------------------------------

BUTTON_LABELS = {"左键": "left", "右键": "right", "中键": "middle"}
CLICK_LABELS = {"单击": "single", "双击": "double"}
UNIT_LABELS = {"毫秒": "ms", "秒": "s"}


def _reverse(mapping: dict[str, str], value: str) -> str:
    for k, v in mapping.items():
        if v == value:
            return k
    return next(iter(mapping))


class App:
    def __init__(self, root: tk.Tk, cfg: Config, win32: Win32):
        self.root = root
        self.win32 = win32
        self.cmdq: "queue.Queue[str]" = queue.Queue()
        self.engine = ClickEngine(win32, on_error=self._engine_error)
        self.hotkeys = HotkeyService(self.cmdq)
        self._pick_left = 0
        self._closing = False

        self.root.title("连点器 · AutoClicker v1.0")
        self.root.resizable(False, False)
        try:
            self.root.iconbitmap(str(resource_path("icon.ico")))
        except Exception:
            pass
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.report_callback_exception = self._tk_exception
        self.root.geometry("+140+140")

        self._build_style()
        self._build_ui(cfg)
        self._apply_config_to_ui(cfg)
        self.root.attributes("-topmost", bool(cfg.topmost))
        self.apply_hotkeys(silent=True)
        self.root.after(80, self._poll)

    # ---------------- 界面构建 ----------------

    def _build_style(self) -> None:
        style = ttk.Style()
        font = ("Microsoft YaHei UI", 9)
        for name in ("TLabel", "TButton", "TCheckbutton", "TRadiobutton",
                     "TLabelframe.Label", "TCombobox"):
            try:
                style.configure(name, font=font)
            except Exception:
                pass
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 13, "bold"))
        style.configure("Hint.TLabel", font=("Microsoft YaHei UI", 8), foreground="#667085")
        self.root.option_add("*Font", font)

    def _frame(self, parent, title: str, pad: int = 10) -> ttk.LabelFrame:
        f = ttk.LabelFrame(parent, text=title, padding=pad)
        f.pack(fill="x", padx=12, pady=6)
        return f

    def _build_ui(self, cfg: Config) -> None:
        root = self.root
        head = ttk.Frame(root)
        head.pack(fill="x", padx=12, pady=(10, 2))
        ttk.Label(head, text="Windows 连点器", style="Title.TLabel").pack(side="left")
        ttk.Label(head, text="  全局热键 · 精准点击", style="Hint.TLabel").pack(side="left", pady=(4, 0))

        # ---- 点击位置 ----
        pos = self._frame(root, " 点击位置 ")
        self.mode_var = tk.StringVar(value=cfg.mode)
        ttk.Radiobutton(pos, text="锁定启动瞬间的光标位置（推荐）",
                        value="current", variable=self.mode_var).grid(row=0, column=0,
                                                                     columnspan=4, sticky="w", pady=2)
        ttk.Radiobutton(pos, text="跟随光标：每次点击时读取实时位置",
                        value="follow", variable=self.mode_var).grid(row=1, column=0,
                                                                    columnspan=4, sticky="w", pady=2)
        ttk.Radiobutton(pos, text="自定义坐标", value="fixed",
                        variable=self.mode_var).grid(row=2, column=0, sticky="w", pady=2)
        self.x_var = tk.StringVar(value=str(cfg.x))
        self.y_var = tk.StringVar(value=str(cfg.y))
        ttk.Label(pos, text="X").grid(row=2, column=1, padx=(8, 2))
        ttk.Entry(pos, textvariable=self.x_var, width=8, justify="center").grid(row=2, column=2)
        ttk.Label(pos, text="Y").grid(row=2, column=3, padx=(8, 2))
        ttk.Entry(pos, textvariable=self.y_var, width=8, justify="center").grid(row=2, column=4)
        self.pick_btn = ttk.Button(pos, text="拾取坐标 (3秒)", command=self.pick_position, width=15)
        self.pick_btn.grid(row=2, column=5, padx=(10, 0))

        # ---- 点击参数 ----
        par = self._frame(root, " 点击参数 ")
        self.button_var = tk.StringVar()
        self.click_var = tk.StringVar()
        ttk.Label(par, text="鼠标按键").grid(row=0, column=0, sticky="w")
        ttk.Combobox(par, textvariable=self.button_var, values=list(BUTTON_LABELS),
                     width=7, state="readonly").grid(row=0, column=1, padx=(6, 18))
        ttk.Label(par, text="点击方式").grid(row=0, column=2, sticky="w")
        ttk.Combobox(par, textvariable=self.click_var, values=list(CLICK_LABELS),
                     width=7, state="readonly").grid(row=0, column=3, padx=6)

        ttk.Label(par, text="点击间隔").grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.interval_var = tk.StringVar()
        ttk.Entry(par, textvariable=self.interval_var, width=10,
                  justify="center").grid(row=1, column=1, padx=(6, 4), pady=(10, 0))
        self.unit_var = tk.StringVar()
        ttk.Combobox(par, textvariable=self.unit_var, values=list(UNIT_LABELS),
                     width=5, state="readonly").grid(row=1, column=2, sticky="w", pady=(10, 0))
        ttk.Label(par, text="最小 1 毫秒", style="Hint.TLabel").grid(
            row=1, column=3, columnspan=2, sticky="w", padx=6, pady=(10, 0))

        self.count_mode_var = tk.StringVar(value=cfg.count_mode)
        self.count_mode_var.trace_add("write", self._sync_count_entry)
        ttk.Radiobutton(par, text="点击次数", value="limited",
                        variable=self.count_mode_var).grid(row=2, column=0, sticky="w", pady=(10, 0))
        self.count_var = tk.StringVar()
        self.count_entry = ttk.Entry(par, textvariable=self.count_var, width=10, justify="center")
        self.count_entry.grid(row=2, column=1, padx=(6, 4), pady=(10, 0))
        ttk.Radiobutton(par, text="无限循环（按停止热键结束）", value="infinite",
                        variable=self.count_mode_var).grid(row=2, column=2,
                                                           columnspan=3, sticky="w", pady=(10, 0))

        ttk.Label(par, text="启动延时").grid(row=3, column=0, sticky="w", pady=(10, 0))
        self.delay_var = tk.StringVar()
        ttk.Entry(par, textvariable=self.delay_var, width=10, justify="center").grid(
            row=3, column=1, padx=(6, 4), pady=(10, 0))
        ttk.Label(par, text="秒（留时间切换到目标窗口）", style="Hint.TLabel").grid(
            row=3, column=2, columnspan=3, sticky="w", pady=(10, 0))
        self.minimize_var = tk.BooleanVar()
        self.topmost_var = tk.BooleanVar()
        ttk.Checkbutton(par, text="开始时最小化窗口",
                        variable=self.minimize_var).grid(row=4, column=0, columnspan=2,
                                                         sticky="w", pady=(10, 0))
        ttk.Checkbutton(par, text="窗口置顶", variable=self.topmost_var,
                        command=self._on_topmost).grid(row=4, column=2, columnspan=3,
                                                       sticky="w", pady=(10, 0))

        # ---- 热键 ----
        hk = self._frame(root, " 全局热键（窗口失焦时同样有效） ")
        self.start_mods = {m: tk.BooleanVar() for m in MOD_BITS}
        self.stop_mods = {m: tk.BooleanVar() for m in MOD_BITS}
        self.start_key_var = tk.StringVar()
        self.stop_key_var = tk.StringVar()
        for row, (label, mods, keyvar) in enumerate([
            ("启动 / 切换", self.start_mods, self.start_key_var),
            ("停止", self.stop_mods, self.stop_key_var),
        ]):
            ttk.Label(hk, text=label, width=11).grid(row=row, column=0, sticky="w", pady=3)
            for col, m in enumerate(("ctrl", "alt", "shift", "win"), start=1):
                ttk.Checkbutton(hk, text=MOD_NAMES[m], variable=mods[m]).grid(
                    row=row, column=col, sticky="w", padx=(0, 6))
            ttk.Label(hk, text="+").grid(row=row, column=5, padx=2)
            ttk.Combobox(hk, textvariable=keyvar, values=KEY_CHOICES,
                         width=9, state="readonly").grid(row=row, column=6, sticky="w")
        self.apply_hk_btn = ttk.Button(hk, text="应用热键", command=self.apply_hotkeys, width=12)
        self.apply_hk_btn.grid(row=0, column=7, rowspan=2, padx=(14, 0))
        self.hk_state = ttk.Label(hk, text="热键状态：检测中…", style="Hint.TLabel")
        self.hk_state.grid(row=2, column=0, columnspan=8, sticky="w", pady=(8, 0))

        # ---- 运行状态 ----
        st = self._frame(root, " 运行状态 ")
        line = ttk.Frame(st)
        line.pack(fill="x")
        self.status_label = tk.Label(line, text="● 已停止", font=("Microsoft YaHei UI", 10, "bold"),
                                     foreground="#98A2B3", width=15, anchor="w")
        self.status_label.pack(side="left")
        self.count_label = ttk.Label(line, text="已点击 0 次")
        self.count_label.pack(side="left", padx=(4, 0))
        self.coord_label = ttk.Label(line, text="目标：—")
        self.coord_label.pack(side="right")
        self.progress = ttk.Progressbar(st, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(8, 4))

        btns = ttk.Frame(root)
        btns.pack(fill="x", padx=12, pady=(4, 6))
        self.start_btn = ttk.Button(btns, text="▶  开始点击", command=self.start_clicking)
        self.start_btn.pack(side="left", expand=True, fill="x", padx=(0, 5), ipady=4)
        self.stop_btn = ttk.Button(btns, text="■  停止", command=self.stop_clicking)
        self.stop_btn.pack(side="left", expand=True, fill="x", padx=(5, 0), ipady=4)

        ttk.Label(root, text="提示：运行中再按一次「启动」热键即可停止；点击间隔过短会占用较多 CPU。",
                  style="Hint.TLabel").pack(padx=12, pady=(0, 10), anchor="w")

    def _apply_config_to_ui(self, cfg: Config) -> None:
        self.mode_var.set(cfg.mode)
        self.x_var.set(str(cfg.x))
        self.y_var.set(str(cfg.y))
        self.button_var.set(_reverse(BUTTON_LABELS, cfg.button))
        self.click_var.set(_reverse(CLICK_LABELS, cfg.click_type))
        self.interval_var.set(_fmt(cfg.interval_value))
        self.unit_var.set(_reverse(UNIT_LABELS, cfg.interval_unit))
        self.count_mode_var.set(cfg.count_mode)
        self.count_var.set(str(cfg.count))
        self.delay_var.set(_fmt(cfg.start_delay))
        self.minimize_var.set(bool(cfg.minimize))
        self.topmost_var.set(bool(cfg.topmost))
        for name in MOD_BITS:
            self.start_mods[name].set(name in cfg.start_hotkey.mods)
            self.stop_mods[name].set(name in cfg.stop_hotkey.mods)
        self.start_key_var.set(cfg.start_hotkey.key)
        self.stop_key_var.set(cfg.stop_hotkey.key)
        self._sync_count_entry()

    # ---------------- 配置读取 ----------------

    def _read_hotkeys(self) -> tuple[Hotkey, Hotkey]:
        def build(mods: dict, keyvar: tk.StringVar) -> Hotkey:
            key = keyvar.get()
            if key not in KEY_TO_VK:
                raise ValueError("请为热键选择一个有效的主键。")
            chosen = tuple(m for m in ("ctrl", "alt", "shift", "win") if mods[m].get())
            if not chosen and key in PRINTABLE_KEYS:
                raise ValueError("不建议把字母 / 数字等按键单独设为全局热键，会拦截正常输入。\n"
                                 "请勾选至少一个修饰键（Ctrl / Alt / Shift / Win），\n"
                                 "或改用 F1~F12、方向键等功能键单键。")
            return Hotkey(chosen, key)
        return build(self.start_mods, self.start_key_var), build(self.stop_mods, self.stop_key_var)

    def read_config(self) -> Config:
        c = Config()
        c.mode = self.mode_var.get()
        try:
            c.x = int(float(self.x_var.get()))
            c.y = int(float(self.y_var.get()))
        except ValueError:
            raise ValueError("自定义坐标 X / Y 必须是整数（多显示器可为负数）。")
        c.button = BUTTON_LABELS[self.button_var.get()]
        c.click_type = CLICK_LABELS[self.click_var.get()]
        try:
            c.interval_value = float(self.interval_var.get())
        except ValueError:
            raise ValueError("点击间隔必须是数字。")
        c.interval_unit = UNIT_LABELS[self.unit_var.get()]
        if c.interval <= 0:
            raise ValueError("点击间隔必须大于 0。")
        if c.interval > 3600:
            raise ValueError("点击间隔不能超过 3600 秒。")
        c.count_mode = self.count_mode_var.get()
        if c.count_mode == "limited":
            try:
                c.count = int(self.count_var.get())
            except ValueError:
                raise ValueError("点击次数必须是整数。")
            if c.count < 1 or c.count > 10_000_000:
                raise ValueError("点击次数需在 1 ~ 10000000 之间。")
        try:
            c.start_delay = float(self.delay_var.get())
        except ValueError:
            raise ValueError("启动延时必须是数字。")
        if c.start_delay < 0 or c.start_delay > 60:
            raise ValueError("启动延时需在 0 ~ 60 秒之间。")
        c.minimize = self.minimize_var.get()
        c.topmost = self.topmost_var.get()
        c.start_hotkey, c.stop_hotkey = self._read_hotkeys()
        return c

    # ---------------- 行为 ----------------

    def _sync_count_entry(self, *_args) -> None:
        self.count_entry.configure(state=("normal" if self.count_mode_var.get() == "limited"
                                          else "disabled"))

    def _on_topmost(self) -> None:
        self.root.attributes("-topmost", bool(self.topmost_var.get()))

    def apply_hotkeys(self, silent: bool = False) -> bool:
        try:
            start, stop = self._read_hotkeys()
        except ValueError as e:
            if not silent:
                messagebox.showerror("热键配置有误", str(e), parent=self.root)
            return False
        err = self.hotkeys.apply(start, stop)
        if err:
            self.hk_state.configure(text="热键状态：未生效（被占用）")
            if not silent:
                messagebox.showerror("热键注册失败", err, parent=self.root)
            return False
        if start == stop:
            text = f"已生效：{start.label} 一键切换（启动 / 停止）"
        else:
            text = f"已生效：{start.label} 启动/切换 · {stop.label} 停止"
        self.hk_state.configure(text="热键状态：" + text)
        return True

    def start_clicking(self) -> None:
        if self._closing:
            return
        if self.engine.is_running:
            self.stop_clicking()
            return
        try:
            cfg = self.read_config()
        except (ValueError, KeyError) as e:
            messagebox.showerror("参数有误", str(e), parent=self.root)
            return
        if not self.apply_hotkeys(silent=True):
            self.apply_hotkeys()  # 弹出具体错误
            return
        save_config(cfg)
        self.progress.configure(value=0, maximum=max(1, cfg.max_count))
        self.engine.start(cfg)
        if cfg.minimize:
            self.root.iconify()

    def stop_clicking(self) -> None:
        self.engine.stop()

    def pick_position(self) -> None:
        if self._pick_left:
            return
        self._pick_left = 3
        self.pick_btn.configure(state="disabled")
        self._tick_pick()

    def _tick_pick(self) -> None:
        if self._closing:
            return
        if self._pick_left > 0:
            self.pick_btn.configure(text=f"请把鼠标移到目标 · {self._pick_left}s")
            self._pick_left -= 1
            self.root.after(1000, self._tick_pick)
            return
        try:
            x, y = self.win32.get_cursor_pos()
            self.x_var.set(str(x))
            self.y_var.set(str(y))
            self.mode_var.set("fixed")
        except Exception as e:
            messagebox.showerror("取点失败", str(e), parent=self.root)
        self.pick_btn.configure(text="拾取坐标 (3秒)", state="normal")

    def _poll(self) -> None:
        if self._closing:
            return
        # 热键线程只投递命令，实际动作一律在主线程执行，保证 tkinter 线程安全
        try:
            while True:
                cmd = self.cmdq.get_nowait()
                if cmd == "toggle":
                    self.start_clicking()
                elif cmd == "stop":
                    self.stop_clicking()
        except queue.Empty:
            pass

        s = self.engine.snapshot()
        status, count, target, total = s["status"], s["count"], s["target"], s["total"]
        colors = {
            ClickEngine.IDLE: ("● 已停止", "#98A2B3"),
            ClickEngine.DELAY: (f"● 准备中 {s['delay_left']:.1f}s", "#F79009"),
            ClickEngine.RUNNING: ("● 运行中", "#12B76A"),
            ClickEngine.FINISHED: ("● 已完成", "#1570EF"),
            ClickEngine.STOPPED: ("● 已停止", "#98A2B3"),
        }
        text, color = colors.get(status, colors[ClickEngine.IDLE])
        self.status_label.configure(text=text, foreground=color)
        extra = f" / 共 {total} 次" if total else ""
        self.count_label.configure(text=f"已点击 {count} 次{extra}")
        self.coord_label.configure(text=(f"目标：({target[0]}, {target[1]})"
                                         if target else "目标：—"))
        self.progress.configure(value=(count if total else 0),
                                maximum=max(1, total))
        self.start_btn.configure(text=("■  停止点击" if self.engine.is_running
                                       else "▶  开始点击"))
        self.root.after(80, self._poll)

    def _engine_error(self, msg: str) -> None:
        self.hk_state.configure(text="点击线程异常：" + msg[:60] + "（详见 error.log）")

    def _tk_exception(self, exc, val, tb) -> None:
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            with LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        except Exception:
            pass
        messagebox.showerror("程序异常", str(val), parent=self.root)

    def on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            save_config(self.read_config())
        except Exception:
            pass
        self.engine.stop()
        self.engine.join(1.0)
        self.hotkeys.shutdown()
        self.root.destroy()


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


# --------------------------------------------------------------------------
# 自检（不产生真实鼠标点击）
# --------------------------------------------------------------------------

class _FakeWin32:
    def __init__(self):
        self.pos = (100, 200)
        self.clicks: list[tuple] = []

    def get_cursor_pos(self):
        return self.pos

    def set_cursor_pos(self, x, y):
        self.pos = (x, y)

    def click(self, button, double=False):
        self.clicks.append((button, double, self.pos))


def run_self_test() -> int:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, cond: bool, detail: str = ""):
        results.append((name, bool(cond), detail))

    check("INPUT 结构大小", ctypes.sizeof(INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28),
          f"{ctypes.sizeof(INPUT)} bytes")
    check("DPI 感知", enable_dpi_awareness() != "Unaware", enable_dpi_awareness())
    try:
        p = Win32().get_cursor_pos()
        check("读取光标坐标", isinstance(p[0], int) and isinstance(p[1], int), str(p))
    except Exception as e:
        check("读取光标坐标", False, str(e))

    # 注入一个零位移事件：验证 SendInput 真能投递鼠标输入，且不产生实际点击
    try:
        arr = (INPUT * 1)()
        arr[0].type = INPUT_MOUSE
        arr[0].u.mi.dwFlags = 0x0001  # MOUSEEVENTF_MOVE, dx=dy=0
        sent = user32.SendInput(1, arr, ctypes.sizeof(INPUT))
        check("SendInput 注入鼠标事件", sent == 1, f"sent={sent}")
    except Exception as e:
        check("SendInput 注入鼠标事件", False, str(e))

    # 有限次数
    fake = _FakeWin32()
    cfg = Config(mode="fixed", x=640, y=480, interval_value=5, interval_unit="ms",
                 count_mode="limited", count=6, button="right", click_type="double")
    eng = ClickEngine(fake)
    eng.start(cfg)
    eng.join(3.0)
    check("有限次数点击", eng.snapshot()["count"] == 6, f"count={eng.snapshot()['count']}")
    check("完成后状态", eng.snapshot()["status"] == ClickEngine.FINISHED, eng.snapshot()["status"])
    check("固定坐标生效", all(c[2] == (640, 480) for c in fake.clicks), str(fake.clicks[:1]))
    check("按键 / 双击参数", all(c[0] == "right" and c[1] is True for c in fake.clicks), "")

    # 手动停止
    fake2 = _FakeWin32()
    eng2 = ClickEngine(fake2)
    eng2.start(Config(mode="follow", interval_value=10, interval_unit="ms",
                      count_mode="infinite"))
    time.sleep(0.12)
    eng2.stop()
    eng2.join(2.0)
    n = eng2.snapshot()["count"]
    check("无限循环可停止", 1 <= n <= 60 and eng2.snapshot()["status"] == ClickEngine.STOPPED,
          f"count={n}, status={eng2.snapshot()['status']}")

    # 启动延时可中断
    fake3 = _FakeWin32()
    eng3 = ClickEngine(fake3)
    eng3.start(Config(start_delay=5, interval_value=10, interval_unit="ms"))
    time.sleep(0.05)
    eng3.stop()
    eng3.join(2.0)
    check("延时阶段可中断", eng3.snapshot()["count"] == 0 and
          eng3.snapshot()["status"] == ClickEngine.STOPPED, str(eng3.snapshot()["status"]))

    # 配置序列化
    c = Config(mode="fixed", x=-1920, y=1080, count_mode="limited", count=42,
               start_hotkey=Hotkey(("ctrl", "alt"), "F9"))
    c2 = Config.from_dict(json.loads(json.dumps(c.to_dict())))
    check("配置存取", c2 == c, "")

    # 热键注册 / 注销（选一个不常用组合，不进入消息循环）
    hk = Hotkey(("ctrl", "alt", "shift"), "F12")
    ok = user32.RegisterHotKey(None, 0x6A55, hk.mask, hk.vk)
    if ok:
        user32.UnregisterHotKey(None, 0x6A55)
    check("RegisterHotKey 注册", bool(ok), hk.label)

    failed = [r for r in results if not r[1]]
    for name, ok_, detail in results:
        print(f"[{'PASS' if ok_ else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    print(f"\n{len(results) - len(failed)}/{len(results)} 项通过")
    return 1 if failed else 0


# --------------------------------------------------------------------------

def main() -> None:
    enable_dpi_awareness()
    if "--self-test" in sys.argv:
        sys.exit(run_self_test())
    cfg = load_config()
    root = tk.Tk()
    App(root, cfg, Win32())
    root.mainloop()


if __name__ == "__main__":
    main()
