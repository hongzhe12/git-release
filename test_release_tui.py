import subprocess
import tempfile
import unittest
from pathlib import Path

from textual.widgets import DataTable, Input, Static

from release_tui import (
    GitError,
    ReleaseWorkbench,
    branch_names,
    create_release,
    current_branch,
    git_log,
    merge_branches,
    working_tree,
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

    def test_create_release_rolls_back_when_merge_conflicts(self):
        self.git("switch", "-c", "feature/readme", "stable")
        (self.repo / "README.md").write_text("feature\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "feature readme")
        self.git("switch", "stable")
        (self.repo / "README.md").write_text("stable\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "stable readme")

        with self.assertRaises(GitError):
            create_release(
                self.repo,
                ["feature/orders", "feature/readme"],
                "stable",
            )

        self.assertEqual(current_branch(self.repo), "stable")
        self.assertEqual(working_tree(self.repo), [])
        self.assertEqual(self.git("branch", "--list", "release-*").stdout.strip(), "")
        self.assertEqual(
            (self.repo / "README.md").read_text(encoding="utf-8"),
            "stable\n",
        )

    def test_create_release_rejects_dirty_worktree_without_side_effects(self):
        (self.repo / "README.md").write_text("dirty\n", encoding="utf-8")

        with self.assertRaises(GitError):
            create_release(self.repo, ["feature/orders"], "stable")

        self.assertEqual(current_branch(self.repo), "stable")
        self.assertEqual(working_tree(self.repo), [" M README.md"])
        self.assertEqual(self.git("branch", "--list", "release-*").stdout.strip(), "")
        self.assertEqual(
            (self.repo / "README.md").read_text(encoding="utf-8"),
            "dirty\n",
        )

    def test_merge_branches_updates_current_branch(self):
        merge_branches(self.repo, ["feature/orders"])

        self.assertEqual(current_branch(self.repo), "stable")
        self.assertEqual(
            (self.repo / "orders.txt").read_text(encoding="utf-8"),
            "orders\n",
        )

    def test_merge_branches_creates_a_merge_commit(self):
        before = self.git("rev-parse", "HEAD").stdout.strip()

        merge_branches(self.repo, ["feature/orders"])

        head = self.git("rev-parse", "HEAD").stdout.strip()
        parents = self.git("rev-list", "--parents", "-n1", head).stdout.split()[1:]
        self.assertEqual(parents, [before, self.git("rev-parse", "feature/orders").stdout.strip()])

    def test_git_log_returns_commits_from_all_branches(self):
        lines = git_log(self.repo)

        self.assertTrue(any("add orders" in line for line in lines))
        self.assertTrue(any("initial" in line for line in lines))

    def test_git_log_uses_compact_format(self):
        lines = git_log(self.repo)

        self.assertFalse(any("Release TUI Test" in line for line in lines))
        for line in lines:
            self.assertNotRegex(line, r"\d{4}-\d{2}-\d{2}")

    def test_branch_names_lists_local_branches(self):
        self.assertEqual(
            branch_names(self.repo),
            ["feature/orders", "stable"],
        )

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

    async def test_details_shows_current_branch_instead_of_cursor_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.current == "stable":
                    break

            details = str(app.query_one("#details", Static).render())

            self.assertIn("BRANCH\nstable", details)
            self.assertNotIn("BRANCH\nfeature/orders", details)

    async def test_space_marks_selected_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("space")
            self.assertEqual(app.selected_branches, {"feature/orders"})

    async def test_slash_filters_branches_and_escape_clears_filter(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            table = app.query_one("#list", DataTable)
            for _ in range(40):
                await pilot.pause(0.05)
                if table.row_count >= 2:
                    break
            await pilot.press("slash")
            await pilot.press(*"stable")
            await pilot.pause(0.1)
            filter_input = app.query_one("#filter", Input)
            self.assertEqual(filter_input.value, "stable")
            self.assertEqual(table.row_count, 1)
            await pilot.press("escape")
            self.assertEqual(filter_input.value, "")
            self.assertEqual(table.row_count, 2)

    async def test_branch_refresh_clears_selection_for_missing_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("space")
            self.assertEqual(app.selected_branches, {"feature/orders"})

            app.apply_data(["stable"], "stable", [])

            self.assertEqual(app.selected_branches, set())

    async def test_x_shortcut_does_not_run_build_script(self):
        script = self.repo / "build.sh"
        script.write_text(
            "#!/bin/sh\ntouch build-ran\n",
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
            await pilot.pause(0.3)
            self.assertFalse((self.repo / "build-ran").exists())

    async def test_tui_switches_between_branches_and_git_log(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            table = app.query_one("#list", DataTable)
            for _ in range(40):
                await pilot.pause(0.05)
                if table.row_count:
                    break
            await pilot.press("l")
            for _ in range(40):
                await pilot.pause(0.05)
                if app.mode == "git_log" and table.row_count:
                    break
            self.assertEqual(app.mode, "git_log")
            self.assertGreater(table.row_count, 0)
            await pilot.press("b")
            self.assertEqual(app.mode, "branches")

    async def test_escape_returns_from_git_log_to_branches(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("l")
            self.assertEqual(app.mode, "git_log")
            await pilot.press("escape")
            self.assertEqual(app.mode, "branches")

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

    async def test_enter_selects_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("enter")
            self.assertEqual(app.selected_branches, {"feature/orders"})

    async def test_c_switches_branch(self):
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("c")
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

    async def test_merge_action_can_be_undone(self):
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
                if not app.busy and (self.repo / "orders.txt").is_file():
                    break

            await pilot.press("u")
            for _ in range(40):
                await pilot.pause(0.05)
                if not app.busy and not (self.repo / "orders.txt").exists():
                    break

            self.assertFalse((self.repo / "orders.txt").exists())
            self.assertEqual(working_tree(self.repo), [])

    async def test_conflicted_merge_can_be_aborted_with_undo(self):
        self.git("switch", "-c", "feature/readme", "stable")
        (self.repo / "README.md").write_text("feature\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "feature readme")
        self.git("switch", "stable")
        (self.repo / "README.md").write_text("stable\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "stable readme")
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            table = app.query_one("#list", DataTable)
            for _ in range(40):
                await pilot.pause(0.05)
                if table.row_count >= 3:
                    break
            table.move_cursor(row=1)
            await pilot.press("space")
            await pilot.press("m")
            for _ in range(40):
                await pilot.pause(0.05)
                if not app.busy and working_tree(self.repo):
                    break

            await pilot.press("u")
            for _ in range(40):
                await pilot.pause(0.05)
                if not app.busy and not working_tree(self.repo):
                    break

            self.assertEqual(current_branch(self.repo), "stable")
            self.assertEqual(working_tree(self.repo), [])
            self.assertEqual(
                (self.repo / "README.md").read_text(encoding="utf-8"),
                "stable\n",
            )

    async def test_merge_action_rejects_dirty_worktree(self):
        (self.repo / "README.md").write_text("dirty\n", encoding="utf-8")
        app = ReleaseWorkbench(self.repo)

        async with app.run_test(size=(120, 36)) as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if app.query_one("#list", DataTable).row_count:
                    break
            await pilot.press("space")
            await pilot.press("m")
            await pilot.pause(0.3)

            self.assertFalse((self.repo / "orders.txt").exists())
            self.assertEqual(working_tree(self.repo), [" M README.md"])

    async def test_undo_refuses_after_a_new_commit(self):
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
                if not app.busy and (self.repo / "orders.txt").is_file():
                    break

            (self.repo / "later.txt").write_text("later\n", encoding="utf-8")
            self.git("add", "later.txt")
            self.git("commit", "-m", "later work")
            head_after_commit = self.git("rev-parse", "HEAD").stdout.strip()

            await pilot.press("u")
            await pilot.pause(0.3)

            self.assertTrue((self.repo / "orders.txt").is_file())
            self.assertTrue((self.repo / "later.txt").is_file())
            self.assertEqual(
                self.git("rev-parse", "HEAD").stdout.strip(),
                head_after_commit,
            )
