from __future__ import annotations

import argparse
import subprocess
from collections import deque
from datetime import datetime
from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Header, RichLog, Static


class GitError(RuntimeError):
    pass


def run_git(repo, *args, check=True, log=None):
    command = ["git", *args]
    if log:
        log("$ " + " ".join(command))
    result = subprocess.run(
        command,
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    output = "\n".join(
        part.strip() for part in (result.stdout, result.stderr) if part.strip()
    )
    if log and output:
        for line in output.splitlines():
            log(line)
    if check and result.returncode:
        raise GitError(output or f"git {args[0]} failed")
    return result


def branch_names(repo):
    result = run_git(
        repo,
        "for-each-ref",
        "--format=%(refname:short)",
        "refs/heads",
    )
    return sorted(result.stdout.splitlines())


def current_branch(repo):
    return run_git(repo, "branch", "--show-current").stdout.strip()


def working_tree(repo):
    return [line for line in run_git(repo, "status", "--short").stdout.splitlines()]


def recent_commits(repo, ref="HEAD", limit=100):
    result = run_git(
        repo,
        "log",
        f"-n{limit}",
        "--format=%h%x1f%an%x1f%s",
        ref,
        "--",
    )
    return [
        (
            commit_hash,
            subject,
            author,
        )
        for commit_hash, author, subject in (
            line.split("\x1f", 2) for line in result.stdout.splitlines() if line
        )
    ]


def merge_branches(repo, branches, log=None):
    for branch in branches:
        try:
            run_git(repo, "merge", "--no-edit", branch, log=log)
        except GitError as exc:
            conflicts = run_git(
                repo,
                "diff",
                "--name-only",
                "--diff-filter=U",
                check=False,
            ).stdout.strip()
            detail = f"\nConflicts:\n{conflicts}" if conflicts else ""
            raise GitError(f"{exc}{detail}") from exc


def release_name(repo):
    base = f"release-{datetime.now():%Y%m%d}"
    name = base
    sequence = 2
    while run_git(
        repo,
        "show-ref",
        "--verify",
        "--quiet",
        f"refs/heads/{name}",
        check=False,
    ).returncode == 0:
        name = f"{base}.{sequence}"
        sequence += 1
    return name


def create_release(repo, branches, baseline="stable", log=None):
    if not branches:
        raise GitError("Select at least one branch.")
    name = release_name(repo)
    run_git(repo, "switch", baseline, log=log)
    run_git(repo, "switch", "-c", name, log=log)
    merge_branches(repo, branches, log=log)
    return name


def run_build(repo, output, script="build.sh"):
    path = Path(repo) / script
    if not path.is_file():
        raise GitError(f"Build script not found: {path}")
    process = subprocess.Popen(
        ["/bin/sh", str(path)],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    for line in iter(process.stdout.readline, ""):
        output(line.rstrip("\n"))
    process.stdout.close()
    return process.wait()


class ReleaseWorkbench(App):
    TITLE = "Git Release"
    SUB_TITLE = "terminal release workbench"

    CSS = """
    Screen {
        background: #0b0f14;
        color: #d8dee8;
    }
    Header {
        background: #111820;
        color: #e6edf3;
    }
    #status {
        height: 3;
        padding: 0 1;
        background: #111820;
        color: #9fb0c3;
        border-bottom: solid #263241;
    }
    #body {
        height: 1fr;
    }
    #list-pane {
        width: 2fr;
        min-width: 42;
        border-right: solid #263241;
    }
    #detail-pane {
        width: 1fr;
        min-width: 34;
    }
    DataTable {
        height: 1fr;
        background: #0b0f14;
    }
    DataTable > .datatable--header {
        background: #16202a;
        color: #9fb0c3;
    }
    DataTable > .datatable--cursor {
        background: #1f6feb;
        color: #ffffff;
    }
    #details {
        height: 12;
        padding: 1;
        border-bottom: solid #263241;
        background: #0e141c;
    }
    #live {
        height: 1fr;
        padding: 0 1;
        background: #080b10;
        border: solid #1d2935;
    }
    Footer {
        background: #111820;
        color: #aebdcc;
    }
    """

    BINDINGS = [
        Binding("b", "show_branches", "Branches"),
        Binding("c", "show_commits", "Commits"),
        Binding("l", "show_logs", "Logs"),
        Binding("space", "toggle_branch", "Select", priority=True),
        Binding("enter", "checkout", "Checkout", priority=True),
        Binding("m", "merge", "Merge"),
        Binding("r", "release", "Release"),
        Binding("x", "build", "Build"),
        Binding("s", "refresh", "Refresh"),
        Binding("q", "quit", "Quit", priority=True),
    ]

    def __init__(self, repo, baseline="stable"):
        super().__init__()
        self.repo = Path(repo).expanduser().resolve()
        self.baseline = baseline
        self.mode = "branches"
        self.branches = []
        self.commits = []
        self.selected_branches = set()
        self.current = ""
        self.status_lines = []
        self.operation_logs = deque(maxlen=2000)
        self.busy = False
        self.failed_to_load = ""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("Loading repository...", id="status")
        with Horizontal(id="body"):
            with Vertical(id="list-pane"):
                yield DataTable(id="list", cursor_type="row")
            with Vertical(id="detail-pane"):
                yield Static(id="details")
                yield RichLog(id="live", markup=False, wrap=True)
        yield Footer()

    def on_mount(self):
        self.query_one("#list", DataTable).add_columns(
            "SEL",
            "BRANCH",
            "CURRENT",
        )
        self.load_data()
        self.set_interval(3, self.action_refresh)

    def current_branch_key(self):
        table = self.query_one("#list", DataTable)
        if not table.row_count:
            return ""
        return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value

    def write_log(self, line):
        stamp = datetime.now().strftime("%H:%M:%S")
        self.operation_logs.append((stamp, line))
        self.query_one("#live", RichLog).write(line)
        if self.mode == "logs":
            self.render_table()

    def log_from_worker(self, line):
        self.call_from_thread(self.write_log, line)

    @work(thread=True, exclusive=True)
    def load_data(self):
        try:
            branches = branch_names(self.repo)
            current = current_branch(self.repo)
            status = working_tree(self.repo)
            commits = recent_commits(self.repo, current or "HEAD")
        except Exception as exc:
            self.call_from_thread(self.show_load_error, str(exc))
            return
        self.call_from_thread(
            self.apply_data,
            branches,
            current,
            status,
            commits,
        )

    def show_load_error(self, message):
        self.failed_to_load = message
        self.query_one("#status", Static).update(
            Text(f"{self.repo}\n{message}", style="bold red")
        )
        self.write_log(message)

    def apply_data(self, branches, current, status, commits):
        self.failed_to_load = ""
        self.branches = branches
        self.current = current
        self.status_lines = status
        self.commits = commits
        state = "dirty" if status else "clean"
        state_style = "bold yellow" if status else "bold green"
        line = Text.assemble(
            (self.repo.as_posix(), "bold #d8dee8"),
            (" | branch ", "#6f8297"),
            (current or "detached", "bold cyan"),
            (" | ", "#6f8297"),
            (state, state_style),
            (f" | baseline {self.baseline}", "#6f8297"),
            (" | press s to refresh", "#6f8297"),
        )
        self.query_one("#status", Static).update(line)
        self.render_table()

    def render_table(self, preserve_cursor=True):
        table = self.query_one("#list", DataTable)
        selected_key = (
            self.current_branch_key()
            if preserve_cursor and table.row_count
            else ""
        )
        table.clear(columns=True)
        if self.mode == "branches":
            table.add_columns("SEL", "BRANCH", "")
            for branch in self.branches:
                marker = "●" if branch in self.selected_branches else "○"
                style = (
                    "bold green"
                    if branch == self.current
                    else "bold yellow"
                    if branch.startswith("release-")
                    else ""
                )
                table.add_row(
                    Text(marker, style="cyan"),
                    Text(branch, style=style),
                    Text("HEAD" if branch == self.current else "", style="green"),
                    key=branch,
                )
        elif self.mode == "commits":
            table.add_columns("HASH", "AUTHOR", "SUBJECT")
            for commit_hash, subject, author in self.commits:
                table.add_row(
                    Text(commit_hash, style="cyan"),
                    Text(author),
                    Text(subject),
                    key=commit_hash,
                )
        else:
            table.add_columns("TIME", "LOG")
            for stamp, line in self.operation_logs:
                table.add_row(
                    Text(stamp, style="#6f8297"),
                    Text(line),
                )
        if table.row_count:
            index = 0
            if selected_key:
                try:
                    index = table.get_row_index(selected_key)
                except Exception:
                    pass
            table.move_cursor(row=index)
        self.update_details()

    def update_details(self):
        details = self.query_one("#details", Static)
        if self.mode == "branches":
            key = self.current_branch_key()
            changed = "\n".join(self.status_lines) or "clean"
            selected = ", ".join(sorted(self.selected_branches)) or "none"
            text = Text()
            text.append("BRANCH\n", style="bold #6f8297")
            text.append(f"{key or '-'}\n\n", style="bold cyan")
            text.append("SELECTED\n", style="bold #6f8297")
            text.append(f"{selected}\n\n")
            text.append("WORKTREE\n", style="bold #6f8297")
            text.append(changed)
        elif self.mode == "commits":
            key = self.current_branch_key()
            commit = next((row for row in self.commits if row[0] == key), None)
            text = Text()
            text.append("COMMIT\n", style="bold #6f8297")
            if commit:
                text.append(f"{commit[0]}\n\n", style="bold cyan")
                text.append(f"{commit[1]}\n\n")
                text.append(f"Author: {commit[2]}")
        else:
            text = Text("SESSION LOG\n\n", style="bold #6f8297")
        details.update(text)

    def switch_mode(self, mode):
        self.mode = mode
        self.render_table(preserve_cursor=False)

    def action_show_branches(self):
        self.switch_mode("branches")

    def action_show_commits(self):
        self.switch_mode("commits")

    def action_show_logs(self):
        self.switch_mode("logs")

    def action_toggle_branch(self):
        if self.mode != "branches":
            return
        branch = self.current_branch_key()
        if not branch:
            return
        if branch in self.selected_branches:
            self.selected_branches.remove(branch)
        else:
            self.selected_branches.add(branch)
        self.render_table()

    def action_checkout(self):
        if self.mode != "branches" or self.busy:
            return
        branch = self.current_branch_key()
        if branch:
            self.start_operation(
                f"Checkout {branch}",
                lambda: run_git(
                    self.repo,
                    "switch",
                    branch,
                    log=self.log_from_worker,
                ),
            )

    def action_merge(self):
        if self.busy:
            return
        if not self.selected_branches:
            self.notify("Select branches with Space first.", severity="warning")
            return
        branches = sorted(self.selected_branches)
        self.start_operation(
            "Merge " + ", ".join(branches),
            lambda: merge_branches(
                self.repo,
                branches,
                log=self.log_from_worker,
            ),
        )

    def action_release(self):
        if self.busy:
            return
        if not self.selected_branches:
            self.notify("Select branches with Space first.", severity="warning")
            return
        branches = sorted(self.selected_branches)
        self.start_operation(
            "Create release",
            lambda: create_release(
                self.repo,
                branches,
                baseline=self.baseline,
                log=self.log_from_worker,
            ),
        )

    def action_build(self):
        if self.busy:
            return
        self.start_operation(
            "Build",
            lambda: run_build(self.repo, self.log_from_worker),
        )

    def action_refresh(self):
        if not self.busy:
            self.load_data()

    def start_operation(self, label, operation):
        self.busy = True
        self.query_one("#status", Static).update(
            Text(f"{label}...", style="bold yellow")
        )
        self.write_log(f"== {label} ==")
        self.execute_operation(label, operation)

    @work(thread=True)
    def execute_operation(self, label, operation):
        try:
            result = operation()
        except Exception as exc:
            self.call_from_thread(self.finish_operation, label, False, str(exc))
        else:
            detail = f" -> {result}" if isinstance(result, str) else ""
            self.call_from_thread(self.finish_operation, label, True, detail)

    def finish_operation(self, label, success, detail):
        self.busy = False
        self.write_log(("OK " if success else "ERROR ") + label + detail)
        self.notify(label + detail, severity="information" if success else "error")
        self.load_data()


def main():
    parser = argparse.ArgumentParser(description="Keyboard-first Git release TUI")
    parser.add_argument("repo", nargs="?", default=".", help="Git repository path")
    parser.add_argument("--baseline", default="stable", help="Release base branch")
    args = parser.parse_args()
    ReleaseWorkbench(args.repo, baseline=args.baseline).run()


if __name__ == "__main__":
    main()
