# -*- coding: utf-8 -*-
"""构建脚本：生成程序图标 + 调用 PyInstaller 打包成单文件 exe。

用法：python build_exe.py
产物：dist/连点器.exe
仅依赖 Python 标准库与 PyInstaller。
"""

from __future__ import annotations

import math
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ICON = ROOT / "icon.ico"
VERSION_FILE = ROOT / "version_info.txt"
SCRIPT = ROOT / "auto_clicker.py"


# --------------------------------------------------------------------------
# 极简 PNG / ICO 编码器（避免引入 Pillow 等第三方依赖）
# --------------------------------------------------------------------------

def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def encode_png_rgba(width: int, height: int, pixels: bytes) -> bytes:
    """pixels: RGBA，自上而下，每行 width*4 字节。"""
    row = width * 4
    raw = b"".join(b"\x00" + pixels[y * row:(y + 1) * row] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b""))


def _icon_pixel(u: float, v: float) -> tuple[int, int, int, int]:
    """圆角方形渐变底 + 白色靶环 + 红色中心点 + 十字准星。"""
    radius = 0.22
    dx = abs(u - 0.5) - (0.5 - radius)
    dy = abs(v - 0.5) - (0.5 - radius)
    sdf = math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0)
    if sdf > 0.0:
        return (0, 0, 0, 0)

    t = max(0.0, min(1.0, (u + v) / 2.0))
    r = int(46 + (109 - 46) * t)
    g = int(124 + (59 - 124) * t)
    b = int(246 + (232 - 246) * t)

    # 左上角轻微高光
    gloss = max(0.0, 1.0 - math.hypot(u - 0.18, v - 0.14) / 0.55) * 32
    r, g, b = min(255, int(r + gloss)), min(255, int(g + gloss)), min(255, int(b + gloss))

    d = math.hypot(u - 0.5, v - 0.5)
    if 0.300 < d < 0.352 or 0.170 < d < 0.205:
        return (255, 255, 255, 255)
    if d < 0.088:
        return (255, 77, 79, 255)
    if ((abs(u - 0.5) < 0.013 and 0.375 < abs(v - 0.5) < 0.445) or
            (abs(v - 0.5) < 0.013 and 0.375 < abs(u - 0.5) < 0.445)):
        return (255, 255, 255, 235)
    return (r, g, b, 255)


def render_icon(size: int, samples: int = 3) -> bytes:
    out = bytearray()
    for y in range(size):
        for x in range(size):
            ar = ag = ab = aa = 0
            for sy in range(samples):
                v = (y + (sy + 0.5) / samples) / size
                for sx in range(samples):
                    u = (x + (sx + 0.5) / samples) / size
                    r, g, b, a = _icon_pixel(u, v)
                    ar += r * a
                    ag += g * a
                    ab += b * a
                    aa += a
            n = samples * samples
            if aa == 0:
                out += b"\x00\x00\x00\x00"
            else:
                out += bytes((min(255, ar // aa), min(255, ag // aa),
                              min(255, ab // aa), min(255, aa // n)))
    return bytes(out)


def build_icon() -> None:
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images = []
    for s in sizes:
        png = encode_png_rgba(s, s, render_icon(s, 3 if s <= 64 else 2))
        images.append((s, png))
        print(f"  图标尺寸 {s}x{s} 已生成")

    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries, blobs = b"", b""
    for s, png in images:
        w = 0 if s >= 256 else s  # ICO 中 256 用 0 表示
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        blobs += png
    ICON.write_bytes(header + entries + blobs)
    print(f"  已写入 {ICON.name} ({ICON.stat().st_size / 1024:.1f} KB)")


VERSION_TEXT = """VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904b0', [
        StringStruct('CompanyName', 'AutoClicker'),
        StringStruct('FileDescription', 'Windows Auto Clicker'),
        StringStruct('FileVersion', '1.0.0.0'),
        StringStruct('InternalName', 'AutoClicker'),
        StringStruct('LegalCopyright', 'Free to use'),
        StringStruct('OriginalFilename', 'AutoClicker.exe'),
        StringStruct('ProductName', 'AutoClicker'),
        StringStruct('ProductVersion', '1.0.0.0')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main() -> int:
    print("[1/3] 生成程序图标...")
    build_icon()
    VERSION_FILE.write_text(VERSION_TEXT, encoding="ascii")
    print("[2/3] 写入版本信息...")

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile", "--windowed",
        "--name", "连点器",
        "--icon", str(ICON),
        "--add-data", f"{ICON}{os.pathsep}.",
        "--version-file", str(VERSION_FILE),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT),
        "--exclude-module", "numpy",
        "--exclude-module", "PIL",
        str(SCRIPT),
    ]
    print("[3/3] 正在打包（约需 1 分钟）...")
    proc = subprocess.run(cmd, cwd=str(ROOT))
    if proc.returncode != 0:
        print("打包失败，请检查上方 PyInstaller 输出。")
        return proc.returncode
    exe = ROOT / "dist" / "连点器.exe"
    print(f"\n完成：{exe}")
    print(f"文件大小：{exe.stat().st_size / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
