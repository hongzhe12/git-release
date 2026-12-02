import subprocess
import tempfile
import unittest
from pathlib import Path

from textual.widgets import DataTable

from release_tui import (
    ReleaseWorkbench,
    branch_names,
    create_release,
    current_branch,
    merge_branches,
    recent_commits,
    run_build,
)


class GitTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp_dir.name)
        self.git("init", "-b", "stable")
        self.git("config", "user.name", "Release TUI Test")
        self.git("config", "user.email", "release-tui@example.test")
        (self.repo / "README.md").write_text("initial\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "initial")
        self.git("switch", "-c", "feature/orders")
        (self.repo / "orders.txt").write_text("orders\n", encoding="utf-8")
        self.git("add", "orders.txt")
        self.git("commit", "-m", "add orders")
        self.git("switch", "stable")

    def tearDown(self):
        self.temp_dir.cleanup()

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        )


class GitOperationTests(GitTestCase):
    def test_create_release_merges_selected_branch_without_verification_state(self):
        release = create_release(self.repo, ["feature/orders"], "stable")

        self.assertRegex(release, r"^release-\d{8}$")
        self.assertEqual(current_branch(self.repo), release)
        self.assertEqual(
            (self.repo / "orders.txt").read_text(encoding="utf-8"),
            "orders\n",
        )

    def test_second_release_on_same_day_gets_sequence_suffix(self):
        first = create_release(self.repo, ["feature/orders"], "stable")
        second = create_release(self.repo, ["feature/orders"], "stable")

        self.assertEqual(second, f"{first}.2")

    def test_merge_branches_updates_current_branch(self):
        merge_branches(self.repo, ["feature/orders"])

        self.assertEqual(current_branch(self.repo), "stable")
        self.assertEqual(
            (self.repo / "orders.txt").read_text(encoding="utf-8"),
            "orders\n",
        )

    def test_recent_commits_returns_hash_subject_and_author(self):
        commits = recent_commits(self.repo, "feature/orders")

        self.assertEqual(commits[0][1], "add orders")
        self.assertEqual(commits[0][2], "Release TUI Test")
        self.assertEqual(len(commits[0][0]), 7)

    def test_branch_names_lists_local_branches(self):
        self.assertEqual(
            branch_names(self.repo),
            ["feature/orders", "stable"],
        )

    def test_run_build_streams_output(self):
        script = self.repo / "build.sh"
        script.write_text(
            "#!/bin/sh\nset -eu\necho building\necho complete\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        output = []

        code = run_build(self.repo, output.append)

        self.assertEqual(code, 0)
        self.assertEqual(output, ["building", "complete"])


class TuiTests(GitTestCase, unittest.IsolatedAsyncioTestCase):
    async def test_branch_table_and_footer_render(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            table = app.query_one("#list", DataTable)
            for _ in range(40):
                await pilot.pause(0.05)
                if table.row_count >= 2:
                    break
            self.assertGreaterEqual(table.row_count, 2)
            await pilot.pause(0.1)
            footer_text = " ".join(
                str(child.render())
                for child in app.screen.query_one("Footer").children
            )
            self.assertIn("Merge", footer_text)

    async def test_space_marks_selected_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("space")
            self.assertEqual(app.selected_branches, {"feature/orders"})

    async def test_tui_switches_between_branches_commits_and_logs(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            table = app.query_one("#list", DataTable)
            for _ in range(40):
                await pilot.pause(0.05)
                if table.row_count:
                    break
            await pilot.press("c")
            self.assertEqual(app.mode, "commits")
            self.assertGreater(table.row_count, 0)
            await pilot.press("l")
            self.assertEqual(app.mode, "logs")
            await pilot.press("b")
            self.assertEqual(app.mode, "branches")

    async def test_build_runs_in_background_and_streams_log(self):
        script = self.repo / "build.sh"
        script.write_text(
            "#!/bin/sh\nsleep 0.3\necho build-done\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("x")
            await pilot.press("b")
            self.assertEqual(app.mode, "branches")
            for _ in range(40):
                await pilot.pause(0.05)
                if not app.busy:
                    break
            await pilot.pause(0.2)
            self.assertIn(
                "build-done",
                [line for _, line in app.operation_logs],
            )

    async def test_release_action_uses_selected_branches(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("space")
            await pilot.press("r")
            for _ in range(80):
                await pilot.pause(0.05)
                if not app.busy and any(
                    branch.startswith("release-") for branch in app.branches
                ):
                    break
            self.assertTrue(
                any(branch.startswith("release-") for branch in app.branches)
            )

    async def test_enter_switches_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("enter")
            for _ in range(40):
                await pilot.pause(0.05)
                if not app.busy and app.current == "feature/orders":
                    break
            self.assertEqual(app.current, "feature/orders")

    async def test_merge_action_merges_selection_into_current_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("space")
            await pilot.press("m")
            for _ in range(40):
                await pilot.pause(0.05)
                if not app.busy:
                    break
            await pilot.pause(0.2)
            self.assertTrue((self.repo / "orders.txt").is_file())
