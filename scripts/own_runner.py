"""Lets jobs run on our own machines first, and elsewhere if those can't take them.

  own_runner.py route     wait until each job has started there or can't any more,
                          and print `own=` with the ones that did
  own_runner.py result    wait for those jobs, and fail unless all succeeded
  own_runner.py cleanup   cancel a run that no machine picked up
  own_runner.py report    how it went in the last days, next to the other runners

The first three are the actions in own-runner/, which pass their inputs in the
environment. `report` runs anywhere with a signed-in `gh`, and makes about two requests
for each run of both workflows.
"""

import argparse
import datetime
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

# A job starts within this many seconds of its run or not at all. own-runner/permit has
# the same number.
DEADLINE = 90
# What GitHub may take to show that a job has started.
MARGIN = 25
# How long `cleanup` waits for jobs that still work. None should take longer than this.
CLEANUP = 1800


def api(path):
    """One GET, tried again, because one failed request must not decide a check."""
    for attempt in range(4):
        done = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        if done.returncode == 0:
            return json.loads(done.stdout)
        time.sleep(2**attempt)
    raise RuntimeError(f"{path}: {done.stderr.strip()}")


def epoch(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def workflow():
    return os.environ["WORKFLOW"]


def admitted(job):
    """Whether a machine took the job. Otherwise it ended without building anything."""
    return any(
        step["name"] == "Admitted" and step["conclusion"] == "success"
        for step in job.get("steps") or []
    )


def own_run(repo):
    """The run on our machines that belongs to the run this is called from.

    Two pull requests can have the same commit, so the run's name has to match too. An
    earlier event of the same pull request has the same name, but is older.
    """
    ci = api(f"repos/{repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    since = epoch(ci["created_at"]) - 60
    query = urllib.parse.urlencode(
        {"head_sha": os.environ["HEAD_SHA"], "event": os.environ["GITHUB_EVENT_NAME"]}
    )
    runs = api(f"repos/{repo}/actions/workflows/{workflow()}/runs?{query}")["workflow_runs"]
    runs = [
        run
        for run in runs
        if run["display_title"] == os.environ["RUN_NAME"] and epoch(run["created_at"]) >= since
    ]
    return max(runs, key=lambda run: run["created_at"], default=None)


def own_jobs(repo, run_id):
    jobs = api(f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    return {job["name"]: job for job in jobs}


def route(names):
    """The jobs that our machines took, and the ID of their run."""
    repo = os.environ["GITHUB_REPOSITORY"]
    run = own_run(repo)
    for _ in range(3):
        if run:
            break
        time.sleep(5)
        run = own_run(repo)
    if not run:
        print(f"No run named {os.environ['RUN_NAME']!r} of {workflow()}", file=sys.stderr)
        return [], ""
    end = epoch(run["run_started_at"]) + DEADLINE + MARGIN
    while True:
        late = time.time() > end
        jobs = own_jobs(repo, run["id"])
        taken = [name for name in names if name in jobs and admitted(jobs[name])]
        open_ = [
            name
            for name in names
            if name not in taken
            and (name not in jobs or jobs[name]["status"] != "completed")
        ]
        if late or not open_:
            return taken, run["id"]
        time.sleep(5)


def result(names, run_id):
    while True:
        jobs = own_jobs(os.environ["GITHUB_REPOSITORY"], run_id)
        if all(name in jobs and jobs[name]["status"] == "completed" for name in names):
            break
        time.sleep(15)
    good = True
    for name in names:
        job = jobs[name]
        passed = job["conclusion"] == "success" and admitted(job)
        good = good and passed
        print(f"{name}: {'passed' if passed else 'did not pass'} {job['html_url']}")
    if not good:
        print("Repeat all jobs of this run, not only the failed ones, to use other runners.")
    return good


def cleanup():
    """Cancels the runs for a commit in which nothing works, only waits.

    A job that starts after the deadline is refused, so none of those can be needed. Jobs
    that still work get a few minutes to end, because the others in their run wait on.
    """
    repo = os.environ["GITHUB_REPOSITORY"]
    path = f"repos/{repo}/actions/workflows/{workflow()}/runs?head_sha={os.environ['HEAD_SHA']}"
    give_up = time.time() + CLEANUP
    while True:
        runs = [run for run in api(path)["workflow_runs"] if run["status"] != "completed"]
        for run in list(runs):
            if time.time() <= epoch(run["run_started_at"]) + DEADLINE + MARGIN:
                continue
            jobs = own_jobs(repo, run["id"]).values()
            if any(job["status"] == "in_progress" for job in jobs):
                continue
            print(f"Cancelling {run['html_url']}")
            cancel = f"repos/{repo}/actions/runs/{run['id']}/cancel"
            # If this fails, the run has ended in the meantime, or the next round tries again.
            if subprocess.run(["gh", "api", "-X", "POST", cancel], check=False).returncode == 0:
                runs.remove(run)
        if not runs or time.time() > give_up:
            return
        time.sleep(30)


def minutes(values):
    return f"{statistics.median(values) / 60:.1f}" if values else "-"


def all_runs(repo, name, since):
    """Each run of a workflow with its jobs, a few requests at a time."""
    page = 1
    while True:
        runs = api(
            f"repos/{repo}/actions/workflows/{name}/runs"
            f"?created=>={since}&per_page=100&page={page}"
        )["workflow_runs"]
        with ThreadPoolExecutor(8) as pool:
            yield from zip(runs, pool.map(lambda run: own_jobs(repo, run["id"]), runs))
        if len(runs) < 100:
            return
        page += 1


def report(repo, days, own_name, other_name):
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    since = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    count = defaultdict(lambda: defaultdict(int))
    waits, times = defaultdict(list), defaultdict(list)

    def add(name, place, job):
        count[name][place] += 1
        waits[name, place].append(epoch(job["started_at"]) - epoch(job["created_at"]))
        if job["conclusion"] == "success":
            times[name, place].append(epoch(job["completed_at"]) - epoch(job["started_at"]))

    for run, jobs in all_runs(repo, own_name, since):
        for name, job in jobs.items():
            if job["conclusion"] == "skipped" or job["status"] != "completed":
                continue
            if admitted(job):
                add(name, "own", job)
                continue
            deadline = epoch(run["run_started_at"]) + DEADLINE
            # A newer commit came before the machine had answered.
            if job["conclusion"] == "cancelled" and epoch(job["completed_at"]) <= deadline:
                continue
            started = job.get("runner_name") and epoch(job["started_at"]) <= deadline
            count[name]["refused" if started else "late"] += 1
    for _, jobs in all_runs(repo, other_name, since):
        for full_name, job in jobs.items():
            # A job of a called workflow is "CALLER / NAME".
            name = full_name.split(" / ")[-1]
            ran = job.get("runner_name") and job["conclusion"] in ("success", "failure")
            if name in count and ran:
                add(name, "other", job)

    print("Median minutes. `refused`: the machine was busy. `late`: no runner was free in time.\n")
    row = "{:<22}{:>6}{:>9}{:>6}{:>7}{:>10}{:>9}{:>12}{:>11}"
    heads = ["job", "own", "refused", "late", "other"]
    print(row.format(*heads, "own wait", "own run", "other wait", "other run"))
    for name in sorted(count):
        numbers = [count[name][head] for head in heads[1:]]
        medians = [minutes(d[name, place]) for place in ("own", "other") for d in (waits, times)]
        print(row.format(name, *numbers, *medians))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("route", "result", "cleanup"):
        commands.add_parser(name)
    parsed = commands.add_parser("report")
    parsed.add_argument("repo", help="such as jdx/mise")
    parsed.add_argument("--days", type=int, default=7)
    parsed.add_argument("--own", default="own-linux.yml", help="workflow on our machines")
    parsed.add_argument("--other", default="ci.yml", help="workflow with the fallback")
    args = parser.parse_args()
    if args.command == "route":
        own, run_id = route(os.environ["JOBS"].split())
        print(f"own={json.dumps(own)}\nrun={run_id}")
    elif args.command == "result":
        sys.exit(0 if result(json.loads(os.environ["JOBS"]), os.environ["RUN"]) else 1)
    elif args.command == "cleanup":
        cleanup()
    else:
        report(args.repo, args.days, args.own, args.other)


if __name__ == "__main__":
    main()
