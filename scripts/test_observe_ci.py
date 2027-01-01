import unittest
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from observe_ci import main, observe


class Replay(unittest.TestCase):
    def setUp(self):
        repo = "jdx/hk"
        user = {"login": "jdx"}
        project = {"full_name": repo}
        now = "2027-01-01T10:00:00Z"
        blobs = dict.fromkeys(["ci.yml", "ci-impl.yml", "actions.lock"], "blob")
        self.policy = dict(
            repository=repo,
            workflows=blobs,
            required=["msrv", "final"],
            skipped=["docs"],
            observe={"msrv": "verify"},
        )

        def run(i, event, ref, sha):
            impl = dict(
                path=f"{repo}/.github/workflows/ci-impl.yml@{sha}", ref=ref, sha=sha
            )
            return dict(
                id=i,
                event=event,
                repository=project,
                head_repository=project,
                actor=user,
                triggering_actor=user,
                workflow_id=7,
                run_attempt=1,
                path=".github/workflows/ci.yml",
                status="completed",
                conclusion="success",
                head_branch="main",
                head_sha=sha if i == 2 else "head",
                created_at=now,
                updated_at=now,
                referenced_workflows=[impl],
            )

        def jobs():
            return dict(
                total_count=3,
                jobs=[
                    dict(name="final", conclusion="success"),
                    dict(name="docs", conclusion="skipped"),
                    dict(
                        name="msrv",
                        conclusion="success",
                        started_at=now,
                        completed_at="2027-01-01T10:01:00Z",
                        steps=[dict(name="verify", conclusion="success")],
                    ),
                ],
            )

        main, tested = "a" * 40, "b" * 40
        self.run_data = run(1, "pull_request", "refs/pull/8/merge", tested)
        self.pr = dict(
            number=8,
            state="closed",
            merge_commit_sha=main,
            merged_at=now,
            user=user,
            base=dict(repo=project, ref="main", sha="base"),
            head=dict(repo=project, ref="feature", sha="head"),
        )
        self.synthetic = dict(
            tree=dict(sha="tree"), parents=[dict(sha="base"), dict(sha="head")]
        )
        self.before, self.after = jobs(), jobs()
        self.routes = {
            "actions/runs/2": run(2, "push", "refs/heads/main", main),
            f"commits/{main}/pulls?per_page=2": [self.pr],
            "pulls/8": dict(merged_by=user, merge_commit_sha=main),
            "actions/workflows/ci.yml/runs?event=pull_request&head_sha=head&per_page=2": dict(
                total_count=1, workflow_runs=[self.run_data]
            ),
            f"git/commits/{main}": dict(
                tree=dict(sha="tree"), parents=[dict(sha="base")]
            ),
            f"git/commits/{tested}": self.synthetic,
            f"contents/.github/workflows?ref={main}": [
                dict(name=k, sha=v, type="file") for k, v in blobs.items()
            ],
            "actions/runs/1/attempts/1/jobs?per_page=100": self.before,
            "actions/runs/2/attempts/1/jobs?per_page=100": self.after,
        }

    def replay(self):
        return observe(
            self.policy, 2, lambda path: self.routes[path.removeprefix("repos/jdx/hk/")]
        )

    def test_command_reports(self):
        with TemporaryDirectory() as directory:
            policy = Path(directory) / "policy.json"

            def report():
                output = StringIO()
                with redirect_stdout(output):
                    main(
                        [str(policy), "2"],
                        lambda path: self.routes[path.removeprefix("repos/jdx/hk/")],
                    )
                result = json.loads(output.getvalue())
                self.assertEqual(result["decision"], "full")
                self.assertEqual(result["avoided_seconds"], 0)
                return result

            self.assertIn("inconclusive", report())
            policy.write_text("{")
            self.assertIn("inconclusive", report())
            policy.write_text(json.dumps(self.policy))
            self.assertEqual(report()["pr_run"], 1)
            self.run_data["conclusion"] = "cancelled"
            self.assertEqual(report()["inconclusive"], "PR CI")

    def test_shadow(self):
        self.pr["base"]["sha"] = "stale snapshot"
        self.assertEqual(self.replay()["observations"]["msrv"]["runner_seconds"], 60)
        self.after["jobs"][2]["conclusion"] = "failure"
        self.assertTrue(self.replay()["observations"]["msrv"]["possible_false_reuse"])

    def test_reject(self):
        for change in [
            lambda: self.synthetic.update(tree=dict(sha="other")),
            lambda: self.synthetic["parents"].reverse(),
            lambda: self.synthetic["parents"][0].update(sha="other"),
            lambda: self.pr["head"].update(ref="release"),
            lambda: self.pr["head"].update(ref="release/1.0"),
            lambda: self.pr["head"].update(repo=dict(full_name="fork/hk")),
            lambda: self.pr.update(merge_commit_sha="other"),
            lambda: self.run_data.update(workflow_id=8),
            lambda: self.run_data.update(run_attempt=2),
            lambda: self.run_data.update(created_at="2026-12-01T00:00:00Z"),
            lambda: self.run_data.update(conclusion="cancelled"),
            lambda: self.run_data.update(referenced_workflows=[]),
            lambda: self.before["jobs"][0].update(conclusion="skipped"),
            lambda: self.before["jobs"][2]["steps"][0].update(conclusion="failure"),
            lambda: self.before.update(total_count=101),
            lambda: self.policy["workflows"].update({"ci.yml": "different"}),
            lambda: self.routes.pop("pulls/8"),
            lambda: self.routes["commits/" + "a" * 40 + "/pulls?per_page=2"].clear(),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                self.setUp()
                change()
                with self.assertRaises((ValueError, KeyError)):
                    self.replay()
