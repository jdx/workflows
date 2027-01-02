"""Replay public CI metadata. Never authorizes a skip or changes a check."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import subprocess

import job_evidence


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def api(path):
    return json.loads(
        subprocess.check_output(
            ["gh", "api", "--hostname", "github.com", path], timeout=20
        )
    )


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def jobs(get, run):
    result = get(f"actions/runs/{run['id']}/attempts/1/jobs?per_page=100")
    rows = result["jobs"]
    by_name = {job["name"]: job for job in rows}
    require(len(by_name) == len(rows) == result["total_count"], "ambiguous jobs")
    return by_name


def verify_run(run, repo, event, ref):
    require(
        run["repository"]["full_name"] == run["head_repository"]["full_name"] == repo
        and run["actor"]["login"] == run["triggering_actor"]["login"] == "jdx"
        and run["event"] == event
        and run["run_attempt"] == 1
        and run["status"] == "completed"
        and run["path"] == ".github/workflows/ci.yml",
        "run provenance",
    )
    (impl,) = run["referenced_workflows"]
    sha = impl["sha"]
    require(
        impl["ref"] == ref
        and re.fullmatch("[0-9a-f]{40}", sha)
        and impl["path"] == f"{repo}/.github/workflows/ci-impl.yml@{sha}",
        "implementation",
    )
    return sha


def trusted_pr(get, policy, sha, workflow_id, created_at):
    """Return evidence for a squash. Live callers must also verify push and control."""
    repo = policy["repository"]
    (pr,) = get(f"commits/{sha}/pulls?per_page=2")
    head = pr["head"]["sha"]
    require(
        pr["merge_commit_sha"] == sha
        and pr["state"] == "closed"
        and pr["base"]["repo"]["full_name"] == pr["head"]["repo"]["full_name"] == repo
        and pr["base"]["ref"] == "main"
        and pr["user"]["login"] == "jdx"
        and pr["head"]["ref"].partition("/")[0] != "release",
        "merge",
    )
    detail = get(f"pulls/{pr['number']}")
    require(
        detail["merged_by"]["login"] == "jdx" and detail["merge_commit_sha"] == sha,
        "merger",
    )
    merged = timestamp(pr["merged_at"])
    require(
        timedelta() <= timestamp(created_at) - merged <= timedelta(minutes=5),
        "late push",
    )
    runs = get(
        f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={head}&per_page=2"
    )
    require(runs["total_count"] == 1, "ambiguous PR CI")
    (run,) = runs["workflow_runs"]
    tested = verify_run(run, repo, "pull_request", f"refs/pull/{pr['number']}/merge")
    require(
        run["workflow_id"] == workflow_id
        and run["head_sha"] == head
        and run["conclusion"] == "success"
        and merged - timedelta(hours=24)
        <= timestamp(run["created_at"])
        <= timestamp(run["updated_at"])
        <= merged,
        "PR CI",
    )
    pushed = get(f"git/commits/{sha}")
    synthetic = get(f"git/commits/{tested}")
    require(
        len(pushed["parents"]) == 1
        and [p["sha"] for p in synthetic["parents"]]
        == [pushed["parents"][0]["sha"], head]
        and synthetic["tree"]["sha"] == pushed["tree"]["sha"],
        "tree or parents",
    )
    files = get(f"contents/.github/workflows?ref={sha}")
    blobs = {f["name"]: f["sha"] for f in files if f["type"] == "file"}
    for name in ("ci.yml", "ci-impl.yml", "actions.lock"):
        require(blobs[name] == policy["workflows"][name], "workflow drift")

    before = jobs(get, run)
    expected = dict.fromkeys(policy["required"], "success")
    expected.update(dict.fromkeys(policy["skipped"], "skipped"))
    require({k: v["conclusion"] for k, v in before.items()} == expected, "coverage")
    return run, before, detail, pushed


def observe(policy, run_id, read=api):
    repo = policy["repository"]
    require(repo in ("jdx/hk", "jdx/fnox"), "outside pilot")

    def get(path):
        return read(f"repos/{repo}/{path}")

    main = get(f"actions/runs/{run_id}")
    sha = verify_run(main, repo, "push", "refs/heads/main")
    require(main["head_sha"] == sha and main["head_branch"] == "main", "main")
    run, before, _, _ = trusted_pr(
        get, policy, sha, main["workflow_id"], main["created_at"]
    )
    after = jobs(get, main)
    require(set(before) == set(after), "main coverage")
    results = {}
    contract = (
        job_evidence.CONTRACT
        if repo == "jdx/hk"
        else (job_evidence.FNOX if policy.get("fnox_rust") is True else {})
    )
    for name, step in policy["observe"].items():
        prior, actual = before[name], after[name]
        require(
            prior["conclusion"] == "success"
            and [s["conclusion"] for s in prior["steps"] if s["name"] == step]
            == ["success"]
            and (
                name in contract
                or all(s["conclusion"] == "success" for s in prior["steps"])
            ),
            "PR steps",
        )
        if name in contract:
            expected = job_evidence.signature(
                run, name, prior, run["referenced_workflows"][0]["sha"]
            )
            if actual["conclusion"] == "success":
                require(
                    expected == job_evidence.signature(main, name, actual, sha),
                    "platform drift",
                )
        require(actual["conclusion"] != "skipped", "no main control")
        if actual["conclusion"] == "success" and name not in contract:

            def signature(job, commit):
                checkout = f"Verify MSRV checkout {commit}"
                return [
                    (
                        "Verify MSRV checkout" if s["name"] == checkout else s["name"],
                        s["conclusion"],
                    )
                    for s in job["steps"]
                ]

            require(
                signature(actual, sha)
                == signature(prior, run["referenced_workflows"][0]["sha"]),
                "step drift",
            )
        duration = timestamp(actual["completed_at"]) - timestamp(actual["started_at"])
        seconds = duration.total_seconds()
        if name == job_evidence.WIN and actual["conclusion"] == "success":
            seconds = sum(
                (
                    timestamp(s["completed_at"]) - timestamp(s["started_at"])
                ).total_seconds()
                for s in actual["steps"]
                if s["name"] in job_evidence.WINDOWS_TESTS
            )
        results[name] = dict(
            runner_seconds=seconds,
            main_result=actual["conclusion"],
            possible_false_reuse=actual["conclusion"] != "success",
        )
    return dict(pr_run=run["id"], main_result=main["conclusion"], observations=results)


def main(argv=None, read=api):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("policy", type=Path)
    parser.add_argument("run", type=int)
    args = parser.parse_args(argv)
    report = dict(main_run=args.run, avoided_seconds=0, decision="full")
    try:
        report.update(observe(json.loads(args.policy.read_text()), args.run, read))
    except (
        OSError,
        subprocess.SubprocessError,
        LookupError,
        TypeError,
        ValueError,
        AttributeError,
    ) as error:
        report["inconclusive"] = str(error)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
