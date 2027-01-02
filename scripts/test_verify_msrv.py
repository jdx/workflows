import base64
import json
import unittest
from datetime import datetime
from unittest.mock import patch

import test_observe_ci
import job_evidence as hk
from verify_msrv import verify, main, MAIN, MSRV

REPO = "jdx/hk"
WORKFLOW = 140491853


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
        policy.update(required=[MSRV, "maintainer / final", "final"])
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
            rows["jobs"].append(dict(name="maintainer / final", conclusion="success"))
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
            lambda path: self.routes[
                path.removeprefix(f"repos/{self.env['GITHUB_REPOSITORY']}/")
            ],
        )

    def test_verified_squash(self):
        self.assertEqual(self.check(), (1, 3, 60, False))

    def test_hosted_msrv_is_not_maintainer_evidence(self):
        self.job["name"] = "hosted / msrv"
        with self.assertRaises(ValueError):
            self.check()

    def platform_jobs(self):
        for path, file in self.routes.items():
            if path.startswith("contents/.github/ci-observe.json"):
                policy = json.loads(base64.b64decode(file["content"]))
                policy["platforms"] = True
                policy["required"].extend(hk.CONTRACT)
                file["content"] = base64.b64encode(json.dumps(policy).encode()).decode()
        for job, checkout in ((self.job, "b" * 40), (self.parent, "c" * 40)):
            rows = self.routes[
                f"actions/runs/{job['run_id']}/attempts/1/jobs?per_page=100"
            ]
            for name, (label, steps, skips) in hk.CONTRACT.items():
                sequence = [
                    hk.CHECKOUT,
                    f"Verify platform checkout {checkout}",
                    *steps,
                    *sorted(skips),
                ]
                rows["jobs"].append(
                    dict(
                        job,
                        name=name,
                        labels=[label],
                        steps=[
                            dict(
                                name=s,
                                status="completed",
                                conclusion="skipped" if s in skips else "success",
                            )
                            for s in sequence
                        ],
                    )
                )
                rows["total_count"] += 1

    def test_platforms(self):
        self.platform_jobs()
        self.assertEqual(self.check(), (1, 3, 180, True))

    def replay_jobs(self, contract, observed):
        from observe_ci import observe

        current = self.routes["actions/runs/2"]
        current.update(status="completed")
        policy = json.loads(
            base64.b64decode(
                self.routes["contents/.github/ci-observe.json?ref=" + "a" * 40][
                    "content"
                ]
            )
        )
        policy["observe"] = observed
        rows = self.routes["actions/runs/3/attempts/1/jobs?per_page=100"]
        self.routes["actions/runs/2/attempts/1/jobs?per_page=100"] = rows
        for job in rows["jobs"]:
            if job["name"] in contract:
                job.update(run_id=2, head_sha="a" * 40)
                job["steps"][1]["name"] = "Verify platform checkout " + "a" * 40
                for step in job["steps"]:
                    step.update(
                        started_at=job["started_at"],
                        completed_at="2027-01-01T10:00:05Z",
                    )

        def replay():
            return observe(
                policy,
                2,
                lambda path: self.routes[
                    path.removeprefix("repos/" + policy["repository"] + "/")
                ],
            )["observations"]

        return replay, {job["name"]: job for job in rows["jobs"]}

    def test_platform_replay(self):
        self.platform_jobs()
        replay, rows = self.replay_jobs(
            hk.CONTRACT, {hk.WIN: "Run cargo tests", hk.MAC1: hk.LIB, hk.MAC2: hk.LIB}
        )
        self.assertEqual(replay()[hk.WIN]["runner_seconds"], 10)
        self.assertEqual(replay()[hk.MAC1]["runner_seconds"], 60)
        rows[hk.MAC2]["conclusion"] = "failure"
        self.assertTrue(replay()[hk.MAC2]["possible_false_reuse"])

    def test_incomplete_platform_evidence(self):
        for run in (1, 3):
            for name, change in [
                (hk.MAC1, lambda j: j["steps"][4].update(conclusion="skipped")),
                (hk.MAC2, lambda j: j["steps"].pop(3)),
                (hk.MAC_BUILD, lambda j: j["steps"][1].update(name="wrong checkout")),
                (hk.WIN_BUILD, lambda j: j.update(run_attempt=2)),
                (hk.WIN, lambda j: j.update(labels=["ubuntu-latest"])),
                (hk.WIN, lambda j: j["steps"][2].update(conclusion="failure")),
                (hk.WIN, lambda j: j["steps"][-1].update(conclusion="skipped")),
                (hk.WIN, lambda j: j["steps"].reverse()),
            ]:
                with self.subTest(run=run, name=name, change=change):
                    self.setUp()
                    self.platform_jobs()
                    jobs = self.routes[
                        f"actions/runs/{run}/attempts/1/jobs?per_page=100"
                    ]["jobs"]
                    change(next(j for j in jobs if j["name"] == name))
                    with self.assertRaises(ValueError):
                        self.check()

    def fnox(self):
        self.env["GITHUB_REPOSITORY"] = "jdx/fnox"
        self.event["repository"]["id"] = 1078762196
        for run in (self.routes["actions/runs/2"], self.run_data, self.control):
            run["workflow_id"] = 199045587
            run["repository"]["full_name"] = "jdx/fnox"
            impl = run["referenced_workflows"][0]
            impl["path"] = impl["path"].replace(REPO, "jdx/fnox")
        for key, file in self.routes.items():
            if key.startswith("contents/.github/ci-observe.json"):
                policy = json.loads(base64.b64decode(file["content"]))
                policy.update(repository="jdx/fnox", fnox_rust=True)
                policy["required"].append("maintainer / no-default-features")
                file["content"] = base64.b64encode(json.dumps(policy).encode()).decode()
        for job, checkout in ((self.job, "b" * 40), (self.parent, "c" * 40)):
            rows = self.routes[
                f"actions/runs/{job['run_id']}/attempts/1/jobs?per_page=100"
            ]
            rows["jobs"].remove(job)
            for name, (runner, steps, _) in hk.FNOX.items():
                labels = [
                    "Check out fnox",
                    f"Verify platform checkout {checkout}",
                    *steps,
                ]
                rows["jobs"].append(
                    dict(
                        job,
                        name=name,
                        labels=[runner],
                        steps=[
                            dict(name=s, status="completed", conclusion="success")
                            for s in labels
                        ],
                    )
                )
            rows["total_count"] = len(rows["jobs"])

    def test_fnox(self):
        self.fnox()
        self.assertEqual(self.check(), (1, 3, 120, False))

    def test_fnox_replay(self):
        self.fnox()
        replay, rows = self.replay_jobs(
            hk.FNOX,
            {
                MSRV: "Run cargo msrv verify",
                "maintainer / no-default-features": "Run tests without default features",
            },
        )
        self.assertEqual(set(replay()), set(hk.FNOX))
        for name in hk.FNOX:
            with self.subTest(name=name):
                job = rows[name]
                self.assertEqual(replay()[name]["runner_seconds"], 60)
                self.assertFalse(replay()[name]["possible_false_reuse"])
                with patch.dict(job, labels=["other"]), self.assertRaises(ValueError):
                    replay()
                with (
                    patch.dict(job["steps"][1], name="wrong"),
                    self.assertRaises(ValueError),
                ):
                    replay()
                with patch.dict(job, conclusion="failure"):
                    self.assertTrue(replay()[name]["possible_false_reuse"])

    def test_fnox_requires_opt_in(self):
        for setting in ({"fnox_rust": False}, {"platforms": True}):
            with self.subTest(setting=setting):
                self.setUp()
                self.fnox()
                for path, file in self.routes.items():
                    if path.startswith("contents/.github/ci-observe.json"):
                        policy = json.loads(base64.b64decode(file["content"]))
                        policy.update(setting)
                        file["content"] = base64.b64encode(
                            json.dumps(policy).encode()
                        ).decode()
                with self.assertRaisesRegex(ValueError, "fnox opt-in"):
                    self.check()

    def test_fnox_reject(self):
        for change in [
            lambda: self.event["repository"].update(id=922514152),
            lambda: self.control.update(workflow_id=WORKFLOW),
            lambda: self.run_data.update(workflow_id=WORKFLOW),
            lambda: self.routes["actions/runs/1/attempts/1/jobs?per_page=100"]["jobs"][
                -1
            ]["steps"].pop(),
            lambda: self.routes["actions/runs/3/attempts/1/jobs?per_page=100"]["jobs"][
                -1
            ].update(conclusion="skipped"),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                self.setUp()
                self.fnox()
                change()
                with self.assertRaises(ValueError):
                    self.check()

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
