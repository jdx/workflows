"""Tests own_runner.py against a made-up GitHub, without waiting."""

import contextlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

import own_runner

NAMES = ["lint", "linux", "linux-musl"]
START = 1_800_000_000


def stamp(seconds):
    return own_runner.datetime.datetime.fromtimestamp(
        START + seconds, own_runner.datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def job(status, conclusion=None, admitted=None):
    steps = [{"name": "Admitted", "conclusion": admitted}] if admitted else []
    return {"status": status, "conclusion": conclusion, "steps": steps, "html_url": "URL"}


QUEUED = job("queued")
ASKING = job("in_progress")
TAKEN = job("in_progress", admitted="success")
REFUSED = job("completed", "success", "skipped")
SKIPPED = job("completed", "skipped")
PASSED = job("completed", "success", "success")
FAILED = job("completed", "failure", "success")


class OwnRunner(unittest.TestCase):
    def setUp(self):
        self.now = START + 5
        self.own_created = 0
        self.changes = []
        for patch in (
            mock.patch.dict(
                os.environ,
                GITHUB_REPOSITORY="o/r",
                GITHUB_RUN_ID="1",
                WORKFLOW="own-linux.yml",
                GITHUB_EVENT_NAME="push",
                HEAD_SHA="abc",
                RUN_NAME="own-runner 7",
            ),
            mock.patch.object(own_runner, "api", self.api),
            mock.patch.object(own_runner.time, "time", lambda: self.now),
            mock.patch.object(own_runner.time, "sleep", self.sleep),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def sleep(self, seconds):
        self.now += seconds
        self.assertLess(self.now, START + 3600, "waits forever")

    def api(self, path):
        if "own-linux.yml" in path:
            if self.own_created is None:
                return {"workflow_runs": []}
            created = stamp(self.own_created)
            run = {
                "created_at": created,
                "run_started_at": created,
                "status": "queued",
                "html_url": "URL",
            }
            # The newer one is of another pull request with the same commit.
            other = {**run, "id": 3, "created_at": stamp(self.own_created + 1)}
            return {
                "workflow_runs": [
                    {**other, "display_title": "own-runner 8", "status": "completed"},
                    {**run, "id": 2, "display_title": "own-runner 7"},
                ]
            }
        if path.endswith("runs/1"):
            return {"created_at": stamp(0)}
        self.assertIn("/runs/2/jobs", path)
        # The latest (second, jobs) that has come.
        states = [jobs for second, jobs in self.changes if START + second <= self.now]
        return {"jobs": [{"name": n, **j} for n, j in zip(NAMES, states[-1])]}

    def test_each_job_goes_its_own_way(self):
        self.changes = [(0, (ASKING, QUEUED, ASKING)), (20, (TAKEN, REFUSED, PASSED))]
        self.assertEqual(own_runner.route(NAMES), (["lint", "linux-musl"], 2))
        self.assertLess(self.now, START + 30)

    def test_a_machine_that_is_off_costs_two_minutes(self):
        self.changes = [(0, (QUEUED, QUEUED, QUEUED))]
        self.assertEqual(own_runner.route(NAMES)[0], [])
        self.assertLess(self.now, START + 125)

    def test_a_job_that_starts_at_the_deadline_is_seen(self):
        self.changes = [(0, (TAKEN, QUEUED, QUEUED)), (95, (TAKEN, TAKEN, QUEUED))]
        self.assertEqual(own_runner.route(NAMES), (["lint", "linux"], 2))

    def test_skipped_jobs_need_no_wait(self):
        self.changes = [(0, (SKIPPED, SKIPPED, SKIPPED))]
        self.assertEqual(own_runner.route(NAMES)[0], [])
        self.assertEqual(self.now, START + 5)

    def test_a_run_of_an_earlier_event_does_not_count(self):
        for self.own_created in (-600, None):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(own_runner.route(NAMES), ([], ""))

    def result(self, *names):
        with contextlib.redirect_stdout(io.StringIO()):
            return own_runner.result(list(names), "2")

    def test_result_waits_and_only_looks_at_its_jobs(self):
        self.changes = [(0, (TAKEN, QUEUED, TAKEN)), (400, (PASSED, QUEUED, FAILED))]
        self.assertTrue(self.result("lint"))
        self.assertGreater(self.now, START + 400)
        self.assertFalse(self.result("lint", "linux-musl"))
        self.assertFalse(self.result("linux-musl", "lint"))

    def test_a_refused_repeat_is_not_a_pass(self):
        self.changes = [(0, (REFUSED, PASSED, PASSED))]
        self.assertFalse(self.result("lint"))

    def cleanup(self, *changes, codes=(0,)):
        self.changes = changes
        with (
            mock.patch.object(own_runner.subprocess, "run") as run,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            run.side_effect = [mock.Mock(returncode=code) for code in codes]
            own_runner.cleanup()
        return run.call_count

    def test_cleanup_cancels_what_just_waits_after_the_deadline(self):
        self.assertEqual(1, self.cleanup((0, (QUEUED, REFUSED, QUEUED))))
        self.assertGreater(self.now, START + own_runner.DEADLINE)

    def test_cleanup_waits_for_a_job_that_works(self):
        self.assertEqual(1, self.cleanup((0, (QUEUED, TAKEN, QUEUED)), (300, (QUEUED, FAILED, QUEUED))))
        self.assertGreater(self.now, START + 300)

    def test_cleanup_repeats_a_cancellation_that_failed(self):
        self.assertEqual(3, self.cleanup((0, (QUEUED, QUEUED, QUEUED)), codes=(1, 1, 0)))

    def test_cleanup_gives_up_while_a_job_works(self):
        self.assertEqual(0, self.cleanup((0, (QUEUED, TAKEN, QUEUED))))

    def test_report_counts_only_answers(self):
        run = {"run_started_at": stamp(0)}

        def ended(second, **more):
            times = {"created_at": stamp(0), "started_at": stamp(5), "completed_at": stamp(second)}
            return {**times, "runner_name": None, **more}

        own = [
            {**QUEUED, **ended(0)},
            {**job("completed", "cancelled"), **ended(20)},
            {**job("completed", "cancelled"), **ended(900)},
            {**REFUSED, **ended(20, runner_name="machine")},
            {**PASSED, **ended(300, runner_name="machine")},
        ]
        other = [{**job("completed", "success"), **ended(600, runner_name="else")}]
        runs = {
            "own": [(run, {"lint": one}) for one in own],
            "ci": [(run, {"ci / lint": one}) for one in other],
        }
        out = io.StringIO()
        with (
            mock.patch.object(own_runner, "all_runs", lambda repo, name, since: runs[name]),
            contextlib.redirect_stdout(out),
        ):
            own_runner.report("o/r", 7, "own", "ci")
        # own, refused, late, other
        self.assertEqual(out.getvalue().splitlines()[-1].split()[:5], ["lint", "1", "1", "1", "1"])

    def test_the_permit_has_the_same_deadline(self):
        action = Path(__file__).parents[1] / "own-runner/permit/action.yml"
        self.assertIn(f"started + {own_runner.DEADLINE} ))", action.read_text())


if __name__ == "__main__":
    unittest.main()
