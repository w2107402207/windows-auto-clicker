# 贡献指南

感谢你愿意改进这个项目。本文档说明开发环境、验证方式与提交规范。

## 适用范围

本项目仅面向 **Windows**（Win32 API），且刻意保持**零第三方运行依赖**：`auto_clicker.py` 只允许使用 Python 标准库。构建阶段可以使用 PyInstaller，但不得把它引入运行时依赖。

## 开发环境

- Windows 10 / 11，Python 3.10+（需带 `tkinter`，官方安装包默认包含）
- PyInstaller 6.x（仅构建时需要）
- 编辑器任意；提交前请保证文件为 UTF-8 编码、LF 或 CRLF 均可

```powershell
python -m pip install pyinstaller
python auto_clicker.py             # 启动 GUI
python auto_clicker.py --self-test # 12 项自检，必须全部 PASS
python build_exe.py                # 构建 dist/连点器.exe
```

## 提交前检查清单

- [ ] `python -m py_compile auto_clicker.py build_exe.py` 通过
- [ ] `python auto_clicker.py --self-test` 全部通过
- [ ] 手工验证：启动热键开始、停止热键中断、有限次数自动完成、状态数字正确
- [ ] 若改动了界面，更新 `assets/ui-preview.svg` 与 README 截图说明
- [ ] 若改动了对外行为，更新 `README.md`、`CHANGELOG.md`
- [ ] 不提交二进制产物（`dist/`、`icon.ico`、`preview.png` 已在 `.gitignore` 中）

## 代码约定

- 保持单文件主程序结构，按 `Win32 层 / 模型层 / 引擎层 / 热键层 / GUI 层` 分区，新增代码放进对应分区。
- 所有 Win32 函数声明 `argtypes` / `restype`，避免 64 位下句柄或指针被截断。
- 跨线程只通过 `queue.Queue` 投递命令、通过 `snapshot()` 读取状态；**禁止在工作线程里直接操作 tkinter 控件**。
- 任何可能失败的外部调用（热键注册、坐标读取、点击注入）都要有错误提示或回退，不能静默失败。
- 自检使用 `_FakeWin32` 注入，不得产生真实鼠标点击。

## 提交信息规范

采用 [Conventional Commits](https://www.conventionalcommits.org/)：

| 前缀 | 用途 |
| --- | --- |
| `feat:` | 新功能 |
| `fix:` | 缺陷修复 |
| `perf:` | 计时 / 性能改进 |
| `refactor:` | 重构（不改变行为） |
| `docs:` | 文档 |
| `test:` | 自检或测试 |
| `build:` | 打包 / CI |
| `chore:` | 其它杂项 |

示例：`fix: 修正副屏负坐标下 SetCursorPos 的取整问题`

## Pull Request 流程

1. Fork 仓库并基于 `main` 创建分支，如 `feat/random-interval`。
2. 提交时使用上面的前缀，一个 PR 聚焦一件事。
3. 在 PR 描述中说明改动动机、验证方式与受影响的参数。
4. CI 会自动在 `windows-latest` 上做语法检查与打包，请确认通过。
5. 涉及 Win32 行为的改动，请附上真机验证结果（截图或文字描述）。

## 安全与合规

请勿提交用于绕过反作弊、批量刷量、自动化作弊的改动。本项目定位为办公与日常重复操作提效工具，使用者需自行遵守目标软件的服务条款。
