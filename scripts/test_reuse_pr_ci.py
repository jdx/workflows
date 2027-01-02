import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import reuse_pr_ci
from reuse_pr_ci import Full, find

REPO = "jdx/hk"
SHA, HEAD, MERGE, BASE = "a" * 40, "b" * 40, "c" * 40, "e" * 40
GATE = "maintainer / final"
PULLS = f"commits/{SHA}/pulls"
RUNS = f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={HEAD}&per_page=5"
COMPARE = f"compare/{BASE}...{HEAD}?per_page=1"
JOBS = "actions/runs/7/jobs?per_page=100"


class Find(unittest.TestCase):
    def setUp(self):
        self.env = dict(
            GITHUB_REPOSITORY=REPO,
            GITHUB_SHA=SHA,
            GITHUB_EVENT_NAME="push",
            GITHUB_REF="refs/heads/main",
            GITHUB_RUN_ATTEMPT="1",
            GITHUB_WORKFLOW_REF=f"{REPO}/.github/workflows/ci.yml@refs/heads/main",
        )
        self.event = dict(
            forced=False,
            before=BASE,
            repository=dict(default_branch="main"),
            head_commit=dict(id=SHA, tree_id="tree"),
        )
        self.pr = dict(
            number=8,
            merged_at="2027-01-01T10:00:00Z",
            merge_commit_sha=SHA,
            head=dict(sha=HEAD, ref="fix", repo=dict(full_name=REPO)),
        )
        self.run_data = dict(
            id=7,
            head_sha=HEAD,
            head_repository=dict(full_name=REPO),
            head_commit=dict(tree_id="head tree"),
            referenced_workflows=[
                dict(
                    path=f"{REPO}/.github/workflows/ci-impl.yml@{MERGE}",
                    sha=MERGE,
                    ref="refs/pull/8/merge",
                )
            ],
        )
        self.jobs = [
            dict(name=GATE, conclusion="success"),
            dict(name="final", conclusion="success"),
            dict(name="hosted", conclusion="skipped"),
        ]
        self.routes = {
            PULLS: [self.pr],
            RUNS: dict(workflow_runs=[self.run_data]),
            f"git/commits/{MERGE}": dict(tree=dict(sha="tree")),
            JOBS: dict(jobs=self.jobs),
        }
        self.requests = []

    def read(self, path):
        path = path.removeprefix(f"repos/{REPO}/")
        self.requests.append(path)
        return self.routes[path]

    def find(self, jobs=(GATE,)):
        return find(self.env, self.event, jobs, self.read, lambda _: None)

    def assert_full(self, reason, **kwargs):
        with self.assertRaisesRegex(Full, reason):
            self.find(**kwargs)

    def test_reuses_with_four_requests(self):
        self.assertEqual(self.find(), 7)
        self.assertEqual(len(self.requests), 4)

    def test_other_events_make_no_request(self):
        for key, value, reason in (
            ("GITHUB_EVENT_NAME", "pull_request", "plain push"),
            ("GITHUB_REF", "refs/tags/v1", "plain push"),
            ("GITHUB_RUN_ATTEMPT", "2", "rerun"),
        ):
            with self.subTest(key), patch.dict(self.env, {key: value}):
                self.assert_full(reason)
        self.event["forced"] = True
        self.assert_full("plain push")
        self.assertEqual(self.requests, [])

    def test_direct_push(self):
        self.routes[PULLS] = []
        self.assert_full("no pull request")

    def test_commit_of_a_pull_request_merged_as_another_commit(self):
        self.pr["merge_commit_sha"] = "d" * 40
        self.assert_full("no pull request")

    def test_waits_for_the_association(self):
        answers = [[], [self.pr]]
        read = self.read
        self.read = lambda path: answers.pop(0) if "/pulls" in path else read(path)
        self.assertEqual(self.find(), 7)

    def test_fork(self):
        for repo in (dict(full_name="someone/hk"), None):
            self.pr["head"]["repo"] = repo
            self.assert_full("fork")

    def test_run_of_a_fork_with_the_same_head(self):
        self.run_data["head_repository"] = dict(full_name="someone/hk")
        self.assert_full("no run")

    def test_run_of_another_pull_request_with_the_same_head(self):
        self.run_data["referenced_workflows"][0]["ref"] = "refs/pull/9/merge"
        self.assert_full("another pull request")

    def test_release(self):
        self.pr["head"]["ref"] = "release/1.2.3"
        self.assert_full("release")

    def test_main_moved_after_the_run(self):
        self.routes[f"git/commits/{MERGE}"]["tree"]["sha"] = "older"
        self.assert_full("another tree")

    def test_head_decides_without_a_workflow_of_the_repository(self):
        self.run_data["referenced_workflows"] = [
            dict(path="jdx/workflows/.github/workflows/x.yml@v1", sha=MERGE)
        ]
        self.routes[COMPARE] = dict(behind_by=0)
        self.assert_full("another tree")
        self.run_data["head_commit"]["tree_id"] = "tree"
        self.assertEqual(self.find(), 7)
        # The same tree, but the run may have tested it with a change on main
        # that has been reverted since.
        self.routes[COMPARE] = dict(behind_by=2)
        self.assert_full("behind main")

    def test_gate_must_have_passed(self):
        for conclusion in ("failure", "cancelled", "skipped", None):
            with self.subTest(conclusion):
                self.jobs[0]["conclusion"] = conclusion
                self.assert_full("did not pass")
        del self.jobs[0]  # a pull request that only changed documentation
        self.assert_full("did not pass")

    def test_every_named_job_must_have_passed(self):
        self.assert_full("'lint' did not pass", jobs=(GATE, "lint"))
        self.assert_full("no jobs", jobs=())


class Main(unittest.TestCase):
    def run_main(self, result):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {
                key: str(Path(tmp, key))
                for key in ("GITHUB_EVENT_PATH", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")
            }
            Path(paths["GITHUB_EVENT_PATH"]).write_text("{}")
            Path(paths["GITHUB_OUTPUT"]).touch()
            env = dict(paths, JOBS=f"{GATE}\n", GITHUB_REPOSITORY=REPO)
            with (
                patch.dict(os.environ, env),
                patch.object(reuse_pr_ci, "find", side_effect=result),
                patch("builtins.print") as out,
            ):
                out.side_effect = lambda *a, file=None: file and file.write(a[0] + "\n")
                reuse_pr_ci.main()
            return Path(paths["GITHUB_OUTPUT"]).read_text(), str(out.call_args_list)

    def test_output(self):
        self.assertEqual(self.run_main([7])[0], "run=7\n")

    def test_errors_leave_the_output_empty(self):
        for error in (Full("why"), KeyError("::error::x"), json.JSONDecodeError("", "", 0)):
            output, printed = self.run_main(error)
            self.assertEqual(output, "")
            self.assertNotIn("::error::", printed)


if __name__ == "__main__":
    unittest.main()
