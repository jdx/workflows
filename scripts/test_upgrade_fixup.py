"""Runs the two scripts of upgrade-fixup.yml, one after the other as its jobs do."""

import base64
import json
import os
import re
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).parent.parent / ".github/workflows/upgrade-fixup.yml"


def step_script(name):
    text = WORKFLOW.read_text()
    match = re.search(
        rf"^      - name: {re.escape(name)}\n.*?^        run: \|\n((?:          [^\n]*\n|\n)+)",
        text,
        re.M | re.S,
    )
    return textwrap.dedent(match.group(1))


class UpgradeFixupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.runner = self.tmp / "runner"
        self.bin = self.tmp / "bin"
        for path in (self.repo / "docs/cli", self.runner / "fixup", self.bin):
            path.mkdir(parents=True)
        # Records the request that would make the commit.
        (self.bin / "gh").write_text('#!/bin/sh\ncp "$4" "$RUNNER_TEMP/request.json"\n')
        (self.bin / "gh").chmod(0o755)
        self.write("docs/cli/old.md", "old\n")
        self.write("docs/cli/index.md", "one\n")
        self.write("cli.kdl", "one\n")
        self.write("README.md", "one\n")
        self.write("docs/cli/run.sh", "one\n")
        (self.repo / "docs/cli/run.sh").chmod(0o755)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init")
        self.sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()

    def write(self, path, text):
        (self.repo / path).write_text(text)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True)

    def run_step(self, name, paths="cli.kdl\ndocs/cli\n"):
        # Nothing may pass on what an earlier run in the same test wrote.
        for output in ("changes.json", "request.json"):
            if name == "Collect the changed files" or output == "request.json":
                (self.runner / output).unlink(missing_ok=True)
        env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "PATHS": paths,
            "GIT_LITERAL_PATHSPECS": "1",
            "RUNNER_TEMP": str(self.runner),
            "GITHUB_OUTPUT": str(self.tmp / "output"),
            "GITHUB_REPOSITORY": "jdx/example",
            "GITHUB_REF_NAME": "mise/upgrade-tools",
            "GITHUB_SHA": self.sha,
        }
        return subprocess.run(
            ["bash", "-e", "-c", step_script(name)], cwd=self.repo, env=env, capture_output=True, text=True
        )

    def commit(self, changes, paths="cli.kdl\ndocs/cli\n"):
        (self.runner / "fixup/changes.json").write_text(json.dumps(changes))
        return self.run_step("Commit the files", paths)

    def test_publishing_credential_is_required(self):
        script = step_script("Check the publishing credential")
        for value in ("true", "false", ""):
            with self.subTest(value=value):
                result = subprocess.run(["bash", "-e", "-c", script], env={"HAS_TOKEN": value}, capture_output=True)
                self.assertEqual(result.returncode == 0, value == "true")

    def test_commits_only_the_changes_under_paths(self):
        self.write("cli.kdl", "two\n")
        self.write("docs/cli/new page.md", "new\n")
        (self.repo / "docs/cli/old.md").unlink()
        self.write("README.md", "two\n")
        result = self.run_step("Collect the changed files")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.tmp / "output").read_text(), "changed=true\n")

        result = self.commit(json.loads((self.runner / "changes.json").read_text()))
        self.assertEqual(result.returncode, 0, result.stderr)
        request = json.loads((self.runner / "request.json").read_text())["variables"]["input"]
        files = request["fileChanges"]
        self.assertEqual(
            {a["path"]: base64.b64decode(a["contents"]).decode() for a in files["additions"]},
            {"cli.kdl": "two\n", "docs/cli/new page.md": "new\n"},
        )
        self.assertEqual(files["deletions"], [{"path": "docs/cli/old.md"}])
        self.assertEqual(request["expectedHeadOid"], self.sha)
        self.assertEqual(request["branch"]["branchName"], "mise/upgrade-tools")
        self.assertEqual(request["message"]["body"], "Mise-Upgrade-Fixup: mise/upgrade-tools")

    def test_changes_nothing_when_files_are_current(self):
        self.write("README.md", "two\n")
        result = self.run_step("Collect the changed files")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.tmp / "output").exists())

    def test_refuses_a_symlink(self):
        (self.repo / "cli.kdl").unlink()
        (self.repo / "cli.kdl").symlink_to("/etc/hostname")
        result = self.run_step("Collect the changed files")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cli.kdl is a symlink", result.stderr)

    def test_refuses_a_symlink_hidden_from_git(self):
        self.write("cli.kdl", "two\n")
        self.git("add", "cli.kdl")
        self.git("update-index", "--assume-unchanged", "cli.kdl")
        (self.repo / "cli.kdl").unlink()
        (self.repo / "cli.kdl").symlink_to("/etc/hostname")
        result = self.run_step("Collect the changed files")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cli.kdl is a symlink", result.stderr)
        self.assertFalse((self.runner / "changes.json").exists())

    def test_notices_files_hidden_from_git(self):
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag):
                self.git("update-index", flag, "cli.kdl")
                self.write("cli.kdl", f"{flag}\n")
                self.assertEqual(self.run_step("Collect the changed files").returncode, 0)
                changes = json.loads((self.runner / "changes.json").read_text())
                self.assertEqual([a["path"] for a in changes["additions"]], ["cli.kdl"])

    def test_uses_the_lfs_rules_of_the_commit(self):
        self.write(".gitattributes", "cli.kdl filter=lfs\n")
        self.git("add", ".gitattributes")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "lfs")
        self.sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        self.write(".gitattributes", "")
        self.write("cli.kdl", "two\n")
        result = self.run_step("Collect the changed files")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cli.kdl is in Git LFS", result.stderr)

    def test_uses_the_lfs_rules_of_the_working_tree(self):
        self.write(".gitattributes", "cli.kdl filter=lfs\n")
        self.write("cli.kdl", "two\n")
        result = self.run_step("Collect the changed files")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cli.kdl is in Git LFS", result.stderr)

    def test_refuses_lfs_files(self):
        (self.repo / ".git/info/attributes").write_text("cli.kdl filter=lfs\n")
        self.write("cli.kdl", "two\n")
        result = self.run_step("Collect the changed files")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cli.kdl is in Git LFS", result.stderr)

    def test_fails_on_a_path_that_does_not_exist(self):
        self.assertNotEqual(self.run_step("Collect the changed files", "missing\n").returncode, 0)

    def test_accepts_other_spellings_of_a_path(self):
        self.write("cli.kdl", "two\n")
        self.write("docs/cli/index.md", "two\n")
        for paths in ("./docs/cli/\n./cli.kdl\n", "docs//cli//\n\ncli.kdl", "docs/./cli\n././cli.kdl\n"):
            with self.subTest(paths):
                result = self.run_step("Collect the changed files", paths)
                self.assertEqual(result.returncode, 0, result.stderr)
                result = self.commit(json.loads((self.runner / "changes.json").read_text()), paths)
                self.assertEqual(result.returncode, 0, result.stderr)
                files = json.loads((self.runner / "request.json").read_text())["variables"]["input"]["fileChanges"]
                self.assertEqual([a["path"] for a in files["additions"]], ["cli.kdl", "docs/cli/index.md"])

    def test_refuses_the_whole_repository(self):
        for paths in (f"{self.repo}\n", ".\n", "./\n", "cli.kdl\n.//\n", "docs/..\n", "docs/../docs/cli\n"):
            with self.subTest(paths):
                result = self.run_step("Collect the changed files", paths)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("whole repository", result.stderr)

    def test_refuses_modes_the_api_cannot_commit(self):
        self.write("docs/cli/new.sh", "new\n")
        for path in ("docs/cli/new.sh", "docs/cli/index.md"):
            with self.subTest(path):
                (self.repo / path).chmod(0o755)
                result = self.run_step("Collect the changed files")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"{path} is a symlink, a new executable or a change of mode", result.stderr)
                (self.repo / path).chmod(0o644)

    def test_updates_an_existing_executable(self):
        # 644 is what a task leaves when it replaces the file with a new one.
        for mode in (0o755, 0o644):
            with self.subTest(oct(mode)):
                self.write("docs/cli/run.sh", "two\n")
                (self.repo / "docs/cli/run.sh").chmod(mode)
                result = self.run_step("Collect the changed files")
                self.assertEqual(result.returncode, 0, result.stderr)
                changes = json.loads((self.runner / "changes.json").read_text())
                self.assertEqual([a["path"] for a in changes["additions"]], ["docs/cli/run.sh"])

    def test_refuses_only_a_change_of_mode(self):
        (self.repo / "docs/cli/run.sh").chmod(0o644)
        self.assertNotEqual(self.run_step("Collect the changed files").returncode, 0)

    def test_notices_modes_when_git_is_set_to_ignore_them(self):
        self.git("config", "core.filemode", "false")
        (self.repo / "cli.kdl").chmod(0o755)
        self.assertNotEqual(self.run_step("Collect the changed files").returncode, 0)

    def test_refuses_no_paths(self):
        self.write("README.md", "two\n")
        for paths in ("", "\n\n"):
            with self.subTest(paths):
                result = self.run_step("Collect the changed files", paths)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("paths input is empty", result.stderr)

    def test_collects_what_git_would_commit(self):
        # A clean filter changes what is committed, compared with the file.
        self.git("config", "filter.up.clean", "tr a-z A-Z")
        (self.repo / ".git/info/attributes").write_text("cli.kdl filter=up\n")
        self.write("cli.kdl", "two\n")
        self.assertEqual(self.run_step("Collect the changed files").returncode, 0)
        changes = json.loads((self.runner / "changes.json").read_text())
        self.assertEqual(base64.b64decode(changes["additions"][0]["contents"]), b"TWO\n")

    def test_collects_a_deletion_the_task_committed(self):
        self.git("rm", "-q", "cli.kdl")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "by the task")
        result = self.run_step("Collect the changed files")
        self.assertEqual(result.returncode, 0, result.stderr)
        changes = json.loads((self.runner / "changes.json").read_text())
        self.assertEqual(changes, {"additions": [], "deletions": [{"path": "cli.kdl"}]})

    def test_compares_with_the_pushed_commit(self):
        self.write("cli.kdl", "two\n")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "by the task")
        self.assertEqual(self.run_step("Collect the changed files").returncode, 0)
        changes = json.loads((self.runner / "changes.json").read_text())
        self.assertEqual([a["path"] for a in changes["additions"]], ["cli.kdl"])

    def test_refuses_to_commit_other_paths(self):
        for path in (".github/workflows/ci.yml", "docs/client.md", "docs/cli/../../README.md", "cli.kdl.bak"):
            with self.subTest(path):
                result = self.commit({"additions": [], "deletions": [{"path": path}]})
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.runner / "request.json").exists())


if __name__ == "__main__":
    unittest.main()
