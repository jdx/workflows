import base64
import json
import unittest
from datetime import datetime
from unittest.mock import patch

import test_observe_ci
from verify_msrv import verify, main, WORKFLOW, MAIN, REPO, MSRV


class Pilot(unittest.TestCase):
    def setUp(self):
        fixture = test_observe_ci.Replay()
        fixture.setUp()
        self.routes = routes = fixture.routes
        sha, tested, base = "a" * 40, "b" * 40, "c" * 40
        self.env = dict(
            GITHUB_SHA=sha,
            GITHUB_EVENT_NAME="push",
            GITHUB_REPOSITORY=REPO,
            GITHUB_REF=MAIN,
            REF_PROTECTED="true",
            GITHUB_RUN_ATTEMPT="1",
            GITHUB_ACTOR="jdx",
            TRIGGERING_ACTOR="jdx",
            GITHUB_RUN_ID="2",
        )
        self.event = dict(
            before=base,
            after=sha,
            ref=MAIN,
            sender=dict(id=216188),
            repository=dict(id=922514152),
            forced=False,
            created=False,
            deleted=False,
            commits=[dict(id=sha)],
        )
        self.pr = fixture.pr
        self.run_data = fixture.run_data
        self.run_data.update(workflow_id=WORKFLOW)
        current = routes["actions/runs/2"]
        current.update(workflow_id=WORKFLOW)
        current["status"] = "in_progress"
        self.now = datetime.fromisoformat("2027-01-01T10:01:00+00:00")
        routes["pulls/8"].update(
            self.pr, merged=True, merged_by=dict(id=216188, login="jdx")
        )
        routes["pulls/8/reviews?per_page=100"] = []
        routes["git/ref/heads/main"] = dict(object=dict(sha=sha))
        routes[f"commits/{sha}"] = dict(committer=dict(id=19864447))
        routes[f"git/commits/{sha}"].update(
            parents=[dict(sha=base)], verification=dict(verified=True)
        )
        fixture.synthetic["parents"][0]["sha"] = base

        policy = fixture.policy
        policy.update(required=[MSRV, "trusted / final", "final"])
        content = base64.b64encode(json.dumps(policy).encode()).decode()
        for rev in (base, sha):
            routes[f"contents/.github/ci-observe.json?ref={rev}"] = dict(
                sha="policy", content=content
            )
        routes[f"contents/.github/workflows?ref={base}"] = routes[
            f"contents/.github/workflows?ref={sha}"
        ]
        impl = dict(
            path=f"{REPO}/.github/workflows/ci-impl.yml@{base}", ref=MAIN, sha=base
        )
        self.control = dict(
            current,
            id=3,
            status="completed",
            head_sha=base,
            referenced_workflows=[impl],
        )
        routes[
            f"actions/workflows/ci.yml/runs?event=push&head_sha={base}&per_page=2"
        ] = dict(total_count=1, workflow_runs=[self.control])
        routes["actions/runs/3/attempts/1/jobs?per_page=100"] = fixture.after
        for rows, run, checkout in [
            (fixture.before, self.run_data, tested),
            (fixture.after, self.control, base),
        ]:
            rows.update(total_count=4)
            rows["jobs"].append(dict(name="trusted / final", conclusion="success"))
            rows["jobs"][2].update(
                name=MSRV,
                run_id=run["id"],
                run_attempt=1,
                head_sha=run["head_sha"],
                steps=[
                    dict(name=name, status="completed", conclusion="success")
                    for name in (
                        f"Verify MSRV checkout {checkout}",
                        "Run mise run msrv",
                    )
                ],
            )
        self.job = fixture.before["jobs"][2]
        self.parent = fixture.after["jobs"][2]

    def check(self):
        return verify(
            self.env,
            self.event,
            self.now,
            lambda path: self.routes[path.removeprefix("repos/jdx/hk/")],
        )

    def test_verified_squash(self):
        self.assertEqual(self.check(), (1, 3, 60))

    def test_race(self):
        for event in ("pull_request", "push"):
            for change in (dict(run_attempt=2), dict(id=4), dict(updated_at="changed")):
                with self.subTest(event=event, change=change):
                    reads = 0

                    def read(path):
                        nonlocal reads
                        data = self.routes[path.removeprefix("repos/jdx/hk/")]
                        if f"runs?event={event}&" in path:
                            reads += 1
                            if reads == 2:
                                return dict(
                                    data,
                                    workflow_runs=[
                                        dict(data["workflow_runs"][0], **change)
                                    ],
                                )
                        return data

                    with self.assertRaises(ValueError):
                        verify(self.env, self.event, self.now, read)
                    self.assertEqual(reads, 2)

    def test_full(self):
        for change in [
            lambda: self.env.update(GITHUB_RUN_ATTEMPT="2"),
            lambda: self.env.update(GITHUB_EVENT_NAME="workflow_dispatch"),
            lambda: self.event.update(forced=True),
            lambda: self.event["commits"].append(dict(id="stack")),
            lambda: self.pr.update(merge_commit_sha="unrelated"),
            lambda: self.pr["head"].update(repo=dict(full_name="fork/hk")),
            lambda: self.routes["pulls/8"]["merged_by"].update(id=123),
            lambda: self.routes["pulls/8/reviews?per_page=100"].append(
                dict(state="CHANGES_REQUESTED")
            ),
            lambda: self.routes["git/ref/heads/main"]["object"].update(sha="new"),
            lambda: self.job["steps"][0].update(name="another checkout"),
            lambda: self.job["steps"][1].update(conclusion="cancelled"),
            lambda: self.run_data.update(run_attempt=2),
            lambda: self.control.update(created_at="2026-01-01T10:00:00Z"),
            lambda: self.parent.update(conclusion="skipped"),
            lambda: self.parent.update(conclusion="failure"),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                self.setUp()
                change()
                with self.assertRaises(ValueError):
                    self.check()

    @patch("verify_msrv.Path.read_text", return_value="{}")
    @patch("verify_msrv.verify", side_effect=TimeoutError)
    @patch.dict("os.environ", GITHUB_EVENT_PATH="event")
    def test_timeout(self, *_):
        with patch("builtins.open") as output:
            main()
            output.assert_not_called()
