# Git Release TUI

轻量、键盘优先的终端 Git 发布工具。直接调用本机 `git`，不使用数据库或 Web 服务。

## 安装与运行

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python release_tui.py /path/to/repository
```

发布基线默认为 `stable`，可指定其他分支：

```bash
python release_tui.py /path/to/repository --baseline main
```

## 快捷键

| 按键 | 操作 |
| --- | --- |
| `↑` / `↓` | 移动列表光标 |
| `Space` | 选择或取消选择分支 |
| `Enter` | 切换到当前分支 |
| `m` | 将所选分支合并到当前分支 |
| `r` | 基于发布基线创建 `release-YYYYMMDD` 并合并所选分支 |
| `x` | 在当前分支执行仓库根目录的 `build.sh` |
| `b` / `c` / `l` | 打开分支、提交记录、本次会话日志 |
| `s` | 刷新 Git 状态 |
| `q` | 退出 |

Release 名称冲突时自动使用 `.2`、`.3` 等后缀。Git 命令和构建输出会实时显示在右侧日志面板。
