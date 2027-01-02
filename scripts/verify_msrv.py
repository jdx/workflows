"""Narrow live pilot. No checkout, cache, artifacts or write API calls."""

import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import time

# The composite runs in isolated mode, importing only from the pinned action.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from job_evidence import CONTRACT, FNOX, MAC1, MAC2, signature  # noqa: E402
from observe_ci import api, jobs, require, timestamp, trusted_pr, verify_run  # noqa: E402

# Repository and ci.yml IDs are paired. Never take either from the policy.
PILOTS = {
    "jdx/hk": (922514152, 140491853),
    "jdx/fnox": (1078762196, 199045587),
}
MAIN = "refs/heads/main"
MSRV = "maintainer / msrv"


def successful_run(get, event, sha, workflow):
    path = f"actions/workflows/ci.yml/runs?event={event}&head_sha={sha}&per_page=2"
    data = get(path)
    require(data["total_count"] == 1, "ambiguous run")
    (run,) = data["workflow_runs"]
    require(
        run["workflow_id"] == workflow
        and run["head_sha"] == sha
        and run["status"] == "completed"
        and run["conclusion"] == "success"
        and run["run_attempt"] == 1,
        "run changed",
    )
    return run


def check_steps(run, rows, tested):
    job = rows[MSRV]
    require(
        job["run_id"] == run["id"]
        and job["head_sha"] == run["head_sha"]
        and job["run_attempt"] == 1
        and job["conclusion"] == "success",
        "MSRV job",
    )
    steps = job["steps"]
    names = [s["name"] for s in steps]
    checkout = f"Verify MSRV checkout {tested}"
    test = "Run mise run msrv"
    require(
        names.count(checkout) == names.count(test) == 1
        and names.index(checkout) < names.index(test)
        and all(
            s["status"] == "completed" and s["conclusion"] == "success" for s in steps
        ),
        "MSRV steps",
    )


def verify(env, event, now, read=api):
    repo = env["GITHUB_REPOSITORY"]
    repository_id, workflow = PILOTS[repo]
    sha, base = env["GITHUB_SHA"], event["before"]
    require(
        env["GITHUB_EVENT_NAME"] == "push"
        and env["GITHUB_REF"] == event["ref"] == MAIN
        and env["REF_PROTECTED"] == "true"
        and env["GITHUB_RUN_ATTEMPT"] == "1"
        and env["GITHUB_ACTOR"] == env["TRIGGERING_ACTOR"] == "jdx"
        and event["sender"]["id"] == 216188
        and event["repository"]["id"] == repository_id
        and event["forced"] is False
        and event["created"] is False
        and event["deleted"] is False
        and event["after"] == sha
        and [c["id"] for c in event["commits"]] == [sha],
        "push",
    )

    def get(path):
        return read(f"repos/{repo}/{path}")

    main = get(f"actions/runs/{int(env['GITHUB_RUN_ID'])}")
    created = timestamp(main["created_at"])
    require(
        main["workflow_id"] == workflow
        and main["path"] == ".github/workflows/ci.yml"
        and main["run_attempt"] == 1
        and main["event"] == "push"
        and main["head_sha"] == sha
        and main["head_branch"] == "main"
        and timedelta() <= now - created < timedelta(hours=1),
        "current run",
    )

    policy_path = "contents/.github/ci-observe.json?ref="
    file = get(policy_path + sha)
    require(file["sha"] == get(policy_path + base)["sha"], "policy changed")
    policy = json.loads(base64.b64decode(file["content"]))
    require(
        policy["repository"] == repo
        and {MSRV, "final", "maintainer / final"}
        <= set(policy["required"]) - set(policy["skipped"]),
        "policy",
    )
    base_files = get(f"contents/.github/workflows?ref={base}")
    blobs = {f["name"]: f["sha"] for f in base_files if f["type"] == "file"}
    require(
        all(blobs[name] == value for name, value in policy["workflows"].items()),
        "control workflow drift",
    )
    run, before, pr, pushed = trusted_pr(get, policy, sha, workflow, main["created_at"])
    require(
        pushed["parents"][0]["sha"] == base
        and pushed["verification"]["verified"] is True
        and get(f"commits/{sha}")["committer"]["id"] == 19864447
        and pr["merged_by"]["id"] == 216188
        and pr["merged"] is True
        and pr["head"]["sha"] == run["head_sha"]
        and pr["base"]["ref"] == "main",
        "signed owner merge",
    )
    tested = run["referenced_workflows"][0]["sha"]

    # A skipped parent cannot sponsor another skip. This also forces full CI
    # after a quiet week without introducing another scheduled workflow.
    control = successful_run(get, "push", base, workflow)
    require(
        verify_run(control, repo, "push", MAIN) == base
        and now - timedelta(days=7)
        <= timestamp(control["created_at"])
        <= timestamp(control["updated_at"])
        <= created,
        "control age",
    )
    previous = jobs(get, control)
    require(previous["final"]["conclusion"] == "success", "control final")

    platforms = policy.get("platforms") is True
    if repo == "jdx/fnox":
        require(policy.get("fnox_rust") is True and not platforms, "fnox opt-in")
        contract = FNOX
        names = tuple(FNOX)
    else:
        check_steps(run, before, tested)
        check_steps(control, previous, base)
        contract = CONTRACT if platforms else {}
        # Windows can decide only after cache restore. Don't count it here.
        names = (MSRV, MAC1, MAC2) if platforms else (MSRV,)
    for name in contract:
        require(
            signature(run, name, before[name], tested)
            == signature(control, name, previous[name], base),
            "job drift",
        )

    reviews = get(f"pulls/{pr['number']}/reviews?per_page=100")
    require(
        len(reviews) < 100
        and all(r["state"] in ("COMMENTED", "APPROVED") for r in reviews),
        "review state",
    )
    for original in (control, run):
        latest = successful_run(get, original["event"], original["head_sha"], workflow)
        require(
            latest["id"] == original["id"]
            and latest["updated_at"] == original["updated_at"],
            "run race",
        )
    require(get("git/ref/heads/main")["object"]["sha"] == sha, "main advanced")
    seconds = sum(
        (
            timestamp(previous[name]["completed_at"])
            - timestamp(previous[name]["started_at"])
        ).total_seconds()
        for name in names
    )
    return run["id"], control["id"], seconds, platforms


def main():
    start = time.monotonic()
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        source, control, seconds, platforms = verify(
            os.environ, event, datetime.now(timezone.utc)
        )
    except Exception as error:
        # Never forward arbitrary API response text as runner commands.
        print(f"Full MSRV required ({type(error).__name__})")
        return
    elapsed = time.monotonic() - start
    scope = (
        "MSRV and hosted macOS Bats (Windows excluded from estimate)"
        if platforms
        else "MSRV"
    )
    if os.environ["GITHUB_REPOSITORY"] == "jdx/fnox":
        scope = "MSRV and no-default-features"
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(
            f"{scope} verified from PR run {source}. Main control {control} took {seconds:.1f}s. "
            f"Verification took {elapsed:.1f}s. Estimated net {seconds - elapsed:.1f}s.",
            file=summary,
        )
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        if platforms:
            print(f"platforms={os.environ['GITHUB_SHA']}", file=output)
        print(f"verified={os.environ['GITHUB_SHA']}", file=output)


if __name__ == "__main__":
    main()
