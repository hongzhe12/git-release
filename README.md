# Git Release TUI

轻量、键盘优先的终端 Git 发布工具。直接调用本机 `git`，不使用数据库或 Web 服务。

## 安装与运行

需要 Windows 已安装 Python 3.9+ 和 Git for Windows，建议使用 Windows Terminal。

```powershell
cd C:\path\to\release-workbench
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
release-tui C:\path\to\repository
```

如果 PowerShell 禁止运行激活脚本，先仅对当前窗口放开：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

发布基线默认为 `stable`，可指定其他分支：

```powershell
release-tui C:\path\to\repository --baseline main
```

## Windows 离线安装

离线机器必须同时拥有运行依赖和构建依赖。`requirements.txt` 只包含运行依赖，因此准备 wheel 时还要下载 `pip`、`setuptools` 和 `wheel`。

在一台能够联网的 Windows 机器上准备 wheel。准备机器和离线机器必须使用相同的 Python 次版本和 CPU 架构，例如都使用 Python 3.12 x64：

```powershell
cd C:\path\to\release-workbench
py -3.12 -m pip download -d wheels --only-binary=:all: -r requirements.txt
py -3.12 -m pip download -d wheels --only-binary=:all: pip "setuptools>=64" wheel
```

将整个项目目录复制到离线机器，必须包含 `wheels/`，然后在离线机器执行：

```powershell
cd C:\path\to\release-workbench
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --no-index --find-links wheels --upgrade pip setuptools wheel
python -m pip install --no-index --find-links wheels --no-build-isolation -e .

release-tui --help
```

安装完成后，`release-tui` 是当前 Python 环境中的命令行程序。激活该虚拟环境后，可以在任意目录运行：

```powershell
release-tui C:\path\to\git-repository
```

`-e .` 使用可编辑安装，命令会引用当前源码目录。不要删除或移动 `release-workbench` 源码目录，否则已安装的 `release-tui` 会失效。

如果要在不激活虚拟环境时也从任意目录运行，将下面的目录加入 Windows 用户环境变量 `Path`：

```text
C:\path\to\release-workbench\.venv\Scripts
```

重新打开 PowerShell 后直接执行：

```powershell
release-tui C:\path\to\git-repository
```

如果安装时仍访问网络，检查 `wheels/` 是否包含全部依赖，并确认安装命令使用了 `--no-index --find-links wheels`。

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
