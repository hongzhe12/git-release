# Git Release TUI

轻量、键盘优先的终端 Git 发布工具。直接调用本机 `git`，不使用数据库或 Web 服务。

## 源码运行

需要 Windows 已安装 Python 3.9+ 和 Git for Windows，建议使用 Windows Terminal。

```powershell
cd C:\path\to\release-workbench
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python release_tui.py C:\path\to\repository
```

如果 PowerShell 禁止运行激活脚本，先仅对当前窗口放开：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

发布基线默认为 `stable`，可指定其他分支：

```powershell
python release_tui.py C:\path\to\repository --baseline main
```

## 构建 Windows 可执行文件

Nuitka 不能从 macOS 交叉编译 Windows 程序，必须在 Windows 上构建。构建机需要 Python 3.9+ 和网络连接。

```powershell
cd C:\path\to\release-workbench
powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```

构建脚本会创建独立的 `.venv-build` 环境，并生成：

```text
dist\release-tui.exe
```

把 `release-tui.exe` 复制到目标 Windows 机器即可。目标机器不需要 Python，也不需要复制源码或 wheel 目录，但必须安装 Git for Windows。

```powershell
.\release-tui.exe C:\path\to\git-repository
```

要让它成为全局命令，将 `release-tui.exe` 放到固定目录，并把该目录加入 Windows 用户环境变量 `Path`。重新打开 PowerShell 后运行：

```powershell
release-tui C:\path\to\git-repository
```

## 快捷键

| 按键 | 操作 |
| --- | --- |
| `↑` / `↓` | 移动列表光标 |
| `Space` / `Enter` | 选择或取消选择分支 |
| `/` | 按分支名过滤，`Esc` 清空过滤 |
| `c` | 切换到当前分支 |
| `m` | 将所选分支合并到当前分支 |
| `u` | 撤销最近一次合并 |
| `r` | 基于发布基线创建 `release-YYYYMMDD` 并合并所选分支 |
| `b` / `l` | 打开分支列表、所有分支 Git 日志 |
| `Esc` | 从 Git 日志返回分支列表 |
| `s` | 刷新 Git 状态 |
| `q` | 退出 |

Release 名称冲突时自动使用 `.2`、`.3` 等后缀。Git 命令和构建输出会实时显示在右侧日志面板。
