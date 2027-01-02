"""Find the pull request CI run that already tested the tree just pushed to main.

Prints a reason and leaves the output empty unless a run was found, so a caller
runs its jobs as usual when the evidence is missing or can't be read.
"""

import json
import os
from pathlib import Path
import re
import subprocess
import time


class Full(Exception):
    """The jobs have to run. The message says why."""


def api(path):
    return json.loads(
        subprocess.check_output(
            ["gh", "api", "--hostname", "github.com", path], timeout=20
        )
    )


def merged_pull(get, sha, sleep):
    # GitHub can take a moment to associate a new commit with its pull request.
    for attempt in range(3):
        if attempt:
            sleep(5)
        for pr in get(f"commits/{sha}/pulls"):
            if pr["merged_at"] and pr["merge_commit_sha"] == sha:
                return pr
    raise Full("no pull request was merged as this commit")


def tested_tree(get, repo, run, number, before):
    """The tree that a default checkout in the run got, from GitHub's records."""
    prefix = f"{repo}/.github/workflows/"
    # A reusable workflow of the repository itself is read from the merge
    # commit that the run tested.
    for used in run.get("referenced_workflows") or []:
        ref = used.get("ref") or ""
        if used["path"].startswith(prefix) and re.fullmatch(r"refs/pull/\d+/merge", ref):
            if ref != f"refs/pull/{number}/merge":
                raise Full("the run was for another pull request")
            return get(f"git/commits/{used['sha']}")["tree"]["sha"]
    # Without one only the head is known. The run tested its tree if the head
    # already had everything that was on main until now. This takes main for the
    # base of the run, which GitHub doesn't record.
    if get(f"compare/{before}...{run['head_sha']}?per_page=1")["behind_by"]:
        raise Full("the branch was behind main")
    return run["head_commit"]["tree_id"]


def find(env, event, jobs, read=api, sleep=time.sleep):
    repo, sha = env["GITHUB_REPOSITORY"], env["GITHUB_SHA"]
    if (
        env["GITHUB_EVENT_NAME"] != "push"
        or env["GITHUB_REF"] != f"refs/heads/{event['repository']['default_branch']}"
        or event["forced"]
        or event["head_commit"]["id"] != sha
    ):
        raise Full("not a plain push to the default branch")
    if env["GITHUB_RUN_ATTEMPT"] != "1":
        raise Full("a rerun of all jobs runs them")
    if not jobs:
        raise Full("no jobs to look for")

    def get(path):
        return read(f"repos/{repo}/{path}")

    pr = merged_pull(get, sha, sleep)
    head = pr["head"]
    if (head["repo"] or {}).get("full_name") != repo:
        raise Full("the pull request came from a fork")
    if head["ref"].startswith("release/"):
        raise Full("a release runs everything")

    # owner/repo/.github/workflows/ci.yml@refs/heads/main
    workflow = env["GITHUB_WORKFLOW_REF"].partition("@")[0].rpartition("/")[2]
    runs = get(
        f"actions/workflows/{workflow}/runs"
        f"?event=pull_request&head_sha={head['sha']}&per_page=5"
    )["workflow_runs"]
    runs = [
        run
        for run in runs
        if (run["head_repository"] or {}).get("full_name") == repo
        and run["head_sha"] == head["sha"]
    ]
    if not runs:
        raise Full("the pull request has no run of this workflow")
    run = runs[0]  # the newest
    if tested_tree(get, repo, run, pr["number"], event["before"]) != event["head_commit"]["tree_id"]:
        raise Full("the pull request tested another tree")

    # The latest attempt of every job. Ask for the jobs, not the conclusion of
    # the run: one that only tested documentation has passed too.
    found = get(f"actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
    for name in jobs:
        results = [job["conclusion"] for job in found if job["name"] == name]
        if results != ["success"]:
            raise Full(f"'{name}' did not pass in the pull request")
    return run["id"]


def main():
    jobs = [line.strip() for line in os.environ["JOBS"].splitlines() if line.strip()]
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        run = int(find(os.environ, event, jobs))
    except Full as reason:
        print(f"Running all jobs: {reason}")
        return
    except Exception as error:
        # Don't print text from the API: the runner would read commands in it.
        print(f"Running all jobs: {type(error).__name__}")
        return
    url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run}"
    message = f"The pull request already tested this tree: {url}"
    print(message)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(message, file=summary)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"run={run}", file=output)


if __name__ == "__main__":
    main()
