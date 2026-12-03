from __future__ import annotations

import argparse
import subprocess
from datetime import datetime
from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Header, Input, RichLog, Static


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


def git_log(repo, limit=200):
    result = run_git(
        repo,
        "log",
        "--all",
        "--decorate=short",
        "--oneline",
        f"-n{limit}",
        "--",
    )
    return result.stdout.splitlines()


def merge_branches(repo, branches, log=None):
    for branch in branches:
        try:
            run_git(repo, "merge", "--no-edit", "--no-ff", branch, log=log)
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


def undo_merge(repo, branch, before, after, log=None):
    if current_branch(repo) != branch:
        raise GitError("Current branch changed; cannot undo merge.")
    merging = run_git(
        repo,
        "rev-parse",
        "--verify",
        "--quiet",
        "MERGE_HEAD",
        check=False,
    ).returncode == 0
    if merging:
        run_git(repo, "merge", "--abort", log=log)
    else:
        if not after:
            raise GitError("No completed merge to undo.")
        if run_git(repo, "rev-parse", "HEAD").stdout.strip() != after:
            raise GitError("Branch changed after merge; cannot undo.")
        if working_tree(repo):
            raise GitError("Working tree is not clean.")
    run_git(repo, "reset", "--hard", before, log=log)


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
    original = current_branch(repo)
    if not original:
        raise GitError("Checkout a branch before creating a release.")
    if working_tree(repo):
        raise GitError("Working tree is not clean.")
    name = release_name(repo)
    run_git(repo, "switch", "-c", name, baseline, log=log)
    try:
        merge_branches(repo, branches, log=log)
    except GitError:
        run_git(repo, "merge", "--abort", check=False)
        run_git(repo, "switch", original, check=False)
        run_git(repo, "branch", "-D", name, check=False)
        raise
    return name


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
    #filter {
        display: none;
        height: 3;
        border: solid #263241;
    }
    #filter.visible {
        display: block;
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
        Binding("escape", "show_branches", "Back", priority=True),
        Binding("b", "show_branches", "Branches"),
        Binding("slash", "filter_branches", "Filter"),
        Binding("c", "checkout", "Checkout"),
        Binding("l", "show_git_log", "Git Log"),
        Binding("space", "toggle_branch", "Select", priority=True),
        Binding("enter", "toggle_branch", "Select"),
        Binding("m", "merge", "Merge"),
        Binding("r", "release", "Release"),
        Binding("u", "undo", "Undo"),
        Binding("s", "refresh", "Refresh"),
        Binding("q", "quit", "Quit", priority=True),
    ]

    def __init__(self, repo, baseline="stable"):
        super().__init__()
        self.repo = Path(repo).expanduser().resolve()
        self.baseline = baseline
        self.mode = "branches"
        self.branches = []
        self.selected_branches = set()
        self.current = ""
        self.status_lines = []
        self.branch_filter = ""
        self.git_log_lines = []
        self.busy = False
        self.failed_to_load = ""
        self.undo_merge = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static("Loading repository...", id="status")
        with Horizontal(id="body"):
            with Vertical(id="list-pane"):
                yield Input(
                    placeholder="Filter branches...",
                    id="filter",
                    disabled=True,
                )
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
        self.query_one("#list", DataTable).focus()
        self.load_data()
        self.set_interval(3, self.action_refresh)

    def current_branch_key(self):
        table = self.query_one("#list", DataTable)
        if not table.row_count:
            return ""
        return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value

    def write_log(self, line):
        self.query_one("#live", RichLog).write(line)

    def log_from_worker(self, line):
        self.call_from_thread(self.write_log, line)

    @work(thread=True, exclusive=True)
    def load_data(self):
        try:
            branches = branch_names(self.repo)
            current = current_branch(self.repo)
            status = working_tree(self.repo)
        except Exception as exc:
            self.call_from_thread(self.show_load_error, str(exc))
            return
        self.call_from_thread(
            self.apply_data,
            branches,
            current,
            status,
        )

    def show_load_error(self, message):
        self.failed_to_load = message
        self.query_one("#status", Static).update(
            Text(f"{self.repo}\n{message}", style="bold red")
        )
        self.write_log(message)

    def apply_data(self, branches, current, status):
        self.failed_to_load = ""
        self.branches = branches
        self.selected_branches.intersection_update(branches)
        self.current = current
        self.status_lines = status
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
            branches = [
                branch
                for branch in self.branches
                if self.branch_filter.casefold() in branch.casefold()
            ]
            for branch in branches:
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
        elif self.mode == "git_log":
            table.add_columns("GIT LOG")
            for line in self.git_log_lines:
                table.add_row(Text(line))
        else:
            table.add_columns("BRANCH")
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
            changed = "\n".join(self.status_lines) or "clean"
            selected = ", ".join(sorted(self.selected_branches)) or "none"
            text = Text()
            text.append("BRANCH\n", style="bold #6f8297")
            text.append(f"{self.current or '-'}\n\n", style="bold cyan")
            text.append("SELECTED\n", style="bold #6f8297")
            text.append(f"{selected}\n\n")
            text.append("WORKTREE\n", style="bold #6f8297")
            text.append(changed)
        elif self.mode == "git_log":
            text = Text()
            text.append("GIT LOG\n\n", style="bold #6f8297")
            text.append("All branches\n\n")
            text.append(f"{len(self.git_log_lines)} commits")
        else:
            text = Text("BRANCHES\n\n", style="bold #6f8297")
        details.update(text)

    def switch_mode(self, mode):
        self.mode = mode
        self.render_table(preserve_cursor=False)

    def action_show_branches(self):
        filter_input = self.query_one("#filter", Input)
        filter_input.value = ""
        self.branch_filter = ""
        filter_input.remove_class("visible")
        filter_input.disabled = True
        self.query_one("#list", DataTable).focus()
        self.switch_mode("branches")

    def action_filter_branches(self):
        if self.mode != "branches":
            return
        filter_input = self.query_one("#filter", Input)
        filter_input.disabled = False
        filter_input.add_class("visible")
        filter_input.focus()

    def on_input_changed(self, event: Input.Changed):
        if event.input.id == "filter":
            self.branch_filter = event.value
            if self.mode == "branches":
                self.render_table(preserve_cursor=False)

    def on_input_submitted(self, event: Input.Submitted):
        if event.input.id == "filter":
            self.query_one("#list", DataTable).focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        self.action_toggle_branch()

    def action_show_git_log(self):
        self.switch_mode("git_log")
        self.load_git_log()

    @work(thread=True, exclusive=True)
    def load_git_log(self):
        try:
            lines = git_log(self.repo)
        except Exception as exc:
            self.call_from_thread(self.show_load_error, str(exc))
            return
        self.call_from_thread(self.apply_git_log, lines)

    def apply_git_log(self, lines):
        self.git_log_lines = lines
        self.render_table(preserve_cursor=False)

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
            self.undo_merge = None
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
        if working_tree(self.repo):
            self.notify("Commit or stash changes before merging.", severity="warning")
            return
        branch = current_branch(self.repo)
        if not branch:
            self.notify("Checkout a branch before merging.", severity="warning")
            return
        branches = sorted(self.selected_branches)
        before = run_git(self.repo, "rev-parse", "HEAD").stdout.strip()
        self.undo_merge = (branch, before, None)
        self.start_operation(
            "Merge " + ", ".join(branches),
            lambda: merge_branches(
                self.repo,
                branches,
                log=self.log_from_worker,
            ),
        )

    def action_undo(self):
        if self.busy:
            return
        if not self.undo_merge:
            self.notify("Nothing to undo.", severity="warning")
            return
        branch, before, after = self.undo_merge
        self.start_operation(
            "Undo merge",
            lambda: undo_merge(
                self.repo,
                branch,
                before,
                after,
                log=self.log_from_worker,
            ),
        )

    def action_release(self):
        if self.busy:
            return
        if not self.selected_branches:
            self.notify("Select branches with Space first.", severity="warning")
            return
        self.undo_merge = None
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

    def action_refresh(self):
        if not self.busy:
            if self.mode == "git_log":
                self.load_git_log()
            else:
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
        if success and label.startswith("Merge ") and self.undo_merge:
            branch, before, _ = self.undo_merge
            after = run_git(self.repo, "rev-parse", "HEAD").stdout.strip()
            self.undo_merge = (branch, before, after)
        elif success and label == "Undo merge":
            self.undo_merge = None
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
