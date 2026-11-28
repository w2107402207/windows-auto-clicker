## 改动说明

<!-- 一句话说明这个 PR 做了什么，以及为什么需要它 -->

## 关联 Issue

<!-- 例如 Closes #12；没有则填「无」 -->

## 改动类型

- [ ] `feat` 新功能
- [ ] `fix` 缺陷修复
- [ ] `perf` 计时 / 性能改进
- [ ] `refactor` 重构（行为不变）
- [ ] `docs` 文档
- [ ] `test` 自检 / 测试
- [ ] `build` 打包 / CI
- [ ] `chore` 其它

## 验证方式

- [ ] `python -m py_compile auto_clicker.py build_exe.py` 通过
- [ ] `python auto_clicker.py --self-test` 12 项全部 PASS
- [ ] 真机验证：启动热键开始、停止热键中断、有限次数自动完成
- [ ] `python build_exe.py` 可正常产出 `dist/连点器.exe`

<!-- 涉及 Win32 行为的改动，请附上真机验证结果（截图或文字描述） -->

## 清单

- [ ] 未引入第三方运行时依赖（仅标准库）
- [ ] 新增 Win32 调用已声明 `argtypes` / `restype`
- [ ] 工作线程没有直接操作 tkinter 控件
- [ ] 相关文档（README / CHANGELOG / ARCHITECTURE / 界面示意图）已同步更新
- [ ] 没有提交二进制产物（`dist/`、`icon.ico`、`preview.png`）

## 补充说明

<!-- 风险点、后续计划、截图等 -->
