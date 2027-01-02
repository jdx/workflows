# workflows

Reusable GitHub Actions workflows and composite actions shared by jdx repositories.

| Workflow | Purpose |
| --- | --- |
| `.github/workflows/draft-limit.yml` | Closes a draft pull request when its author already has another open draft |
| `.github/workflows/link-discussions.yml` | Comments on, and closes, the discussions a merged pull request references |
| `.github/workflows/upgrade-fixup.yml` | Regenerates files on the pull requests `mise upgrade --pr` opens |
| `retry/action.yml` | Composite action that retries a command on failure or timeout (replaces `nick-fields/retry`) |
| `gpg-import/action.yml` | Composite action that imports a GPG key and configures git signing (replaces `crazy-max/ghaction-import-gpg`) |
| `reuse-pr-ci/action.yml` | Composite action that finds the pull request run that already tested the tree just pushed to `main` |
| `own-runner/*/action.yml` | Composite actions that run jobs on our own machines first, and elsewhere if those are busy or off |
| `upgrade-prs.toml` | Shared rules for the update pull requests `mise upgrade --pr` opens |

Each workflow's header comment shows the caller setup.

## Releases

Each release is a tag `vX.Y.Z`, and moves `v1` to it. Call the workflows by `v1`, never by a
commit, so that every repository gets a fix with the release:

```yaml
uses: jdx/workflows/.github/workflows/draft-limit.yml@v1
```

arbitre wants a commit for every `uses:`. Allow the tag for this repository in
`.github/arbitre.yaml`:

```yaml
rules:
  unpinned-uses:
    policies:
      jdx/workflows: ref-pin
```

zizmor needs the same in `.github/zizmor.yml`, with the other actions still pinned:

```yaml
rules:
  unpinned-uses:
    config:
      policies:
        "*": hash-pin
        jdx/workflows/*: ref-pin
```

`upgrade-prs.toml` leaves these workflows out, since an update would turn `v1` into a commit
again. **Add a new reusable workflow to its `exclude_packages`.**

The actions `retry` and `gpg-import` are the exception in a repository with an `actions.lock`:
that file records a commit for every action, so they keep getting update pull requests.

Releases run with
[communique](https://communique.jdx.dev/guide/release-branches).
`start-release.yml` runs every day. If the previous release is a week old and a
`feat` or `fix` is pending, it cuts `release/<version>` from the newest commit on
`main` that passed its checks, with the version from the commit titles (`feat` bumps
the minor, `fix` the patch) and a new section in `CHANGELOG.md`. By hand, a release
starts whenever there is something to release. `release.yml` tests exactly that
commit, and waits until the maintainer has confirmed it. Then it tags `vX.Y.Z`,
creates the GitHub release, moves `v1`, and merges the branch back with a merge
commit. Never squash or merge a release pull request by hand.

The release workflows need a rule in [octroi](https://github.com/jdx/octroi) with the
variable `OCTROI_URL` and the environment `octroi` (its tokens let the release PR and
the merge back into `main` run CI), the repository variables `ANTHROPIC_FEDERATION_RULE_ID` and
`ANTHROPIC_ORGANIZATION_ID`, which sign communique in to Claude through GitHub
OIDC, and the environment `release` with the release site's rule.

## retry

`retry/action.yml` runs a command up to `max_attempts` times, killing an attempt
after `timeout_minutes` and sleeping `retry_wait_seconds` between attempts. It
takes the `nick-fields/retry` inputs mise uses (`command`, `max_attempts`,
`timeout_minutes`, `retry_wait_seconds`) without needing Node; `retry_on` and
`timeout_seconds` are not supported. Set
`shell: pwsh` to run the command as PowerShell 7.3 or newer, as on Windows runners:

```yaml
- uses: jdx/workflows/retry@<sha> # vX.Y.Z
  with:
    command: cargo test
    max_attempts: 2
    timeout_minutes: 30
    retry_wait_seconds: 30
```

## gpg-import

`gpg-import/action.yml` imports an ASCII-armored GPG private key and can turn on
git signing. It covers the inputs mise uses (`gpg_private_key`, `trust_level`,
`git_user_signingkey`, `git_commit_gpgsign`, `git_tag_gpgsign`) and outputs the
key's `fingerprint` and `keyid`. Git settings go in the global config, and keys
with a passphrase are not supported:

```yaml
- uses: jdx/workflows/gpg-import@<sha> # vX.Y.Z
  with:
    gpg_private_key: ${{ secrets.GPG_KEY }}
    git_user_signingkey: true
    git_commit_gpgsign: true
```

## draft-limit

GitHub has no setting that limits how many pull requests a contributor has
open. `draft-limit.yml` closes a draft pull request, with a comment, when its
author already has `max_drafts` other open drafts. Maintainers and bots are
exempt. See the workflow's header comment for the caller setup, including why
it needs `pull_request_target`.

## link-discussions

GitHub closes issues named with `Fixes #N` when a pull request merges, but
not discussions. `link-discussions.yml` takes the merged pull requests,
comments on each discussion their bodies reference, and closes the ones named
with a closing keyword (`Fixes #42`, `Fixes: #42`, or a full URL to a
discussion in the same repository). `Refs #42` and `Discussion: #42` only
comment. It parses closing references with the same code as
`comment-release-fixes.yml`, so every discussion it closes later gets the
"Fixed in vX" release comment. Both comments end by asking for a 👍 instead of a
write-up when the fix works (`REPLY_REQUEST` in
`scripts/comment-release-fixes.py`). Callers run it from the push to `main` that a
merge makes, and it finds the pull requests itself, all of them when a stack was
merged. See the workflow's header comment for the caller setup.

## upgrade-fixup

`mise upgrade --pr` updates manifests and lockfiles, but not files generated
from them, such as a CLI reference written by `usage`. `upgrade-fixup.yml` runs
a mise task on mise's pull request branches and commits the paths it wrote,
[marked as a fixup](https://mise.jdx.dev/dev-tools/update-automation.html#let-a-ci-job-fix-a-pull-request)
so that mise keeps updating the branch. The task runs without the token that
makes the commit. See the workflow's header comment for the caller setup.

For Octroi, pass `octroi: true` instead of a secret, set `OCTROI_URL` in
the caller and grant the call only `contents: read` and `id-token: write`.
The commit job inherits those permissions. The generator only gets read
access to contents. Bind the `upgrade-fixup` rule to the caller workflow,
the exact reusable workflow ref, push events and `contents: write`.
For grouped updates, restrict the rule to `refs/heads/mise/upgrade-*`.
For ungrouped updates, use the exact ref `refs/heads/mise/upgrade`.
Match `on.push.branches` to the rule. List generated files in the reusable
workflow's `with.paths` input. Leave `on.push.paths` unset so a push that
only changes a manifest or lockfile still regenerates those files.

## Shared update rules

`upgrade-prs.toml` holds the `[upgrade_prs]` groups that jdx's repositories
share. A repository takes them with
[`extends`](https://mise.jdx.dev/dev-tools/update-groups.html#extends) and adds
only what differs. Its own keys win, and a list replaces the shared one, so repeat
what still applies. Groups that only the repository has are matched first; a group
that the shared file has too keeps its place there:

```toml
min_version = "2026.12.23"

[upgrade_prs]
extends = "git::https://github.com/jdx/workflows.git//upgrade-prs.toml"
schedule = "tuesday"

# Waits for review, and the shared `tools` group leaves it alone.
[upgrade_prs.groups.communique]
tools = ["communique"]
bump = true
automerge = false

[upgrade_prs.groups.tools]
exclude_tools = ["communique"]
```

Groups for things a repository does not have, such as `cargo` without a
`Cargo.lock`, do nothing there. mise older than 2026.12.23 rejects the shared
rules, hence `min_version`, and the workflow that runs `mise upgrade --pr` needs
that version too.

`schedule` is the day of the repository's regular updates. Have the workflow run
every day: on the other days it updates `cargo-jdx`, and opens a pull request for
other packages only to fix a known vulnerability. Spread the days, so that not every
repository updates at once.

A key in a shared group beats a top-level key of the repository, so
`minimum_release_age = "30d"` at the top does not reach `cargo-jdx`, which sets
its own. Set the key in `[upgrade_prs.groups.cargo-jdx]` for that. A
top-level `automerge = false` is different: it applies to the shared groups too,
unless the repository turns it on again in a group. mise's docs, linked above,
have the full rules.

The file is not part of a release: every run reads it from `main`, so a merged
change reaches all repositories at once, including what merges without review.
Preview a change in a repository before merging it, by adding `?ref=<branch>` to
its `extends` and running `mise upgrade --pr --dry-run`.

## Entire checkpoints

This repository records [Entire](https://entire.io) checkpoints, which include
agent session transcripts, and pushes them to the private
`jdx/workflows-checkpoints` repository. Entire ignores that setting in a fork
owned by another account and pushes checkpoints to the fork instead, which is
public. If you work from a fork with Entire enabled, turn off session pushing
before you push:

```sh
entire configure --local --skip-push-sessions
```

or send checkpoints to a private repository you own:

```sh
entire configure --local --checkpoint-remote github:<you>/<private-repo>
```

Both write `.entire/settings.local.json`, which is not committed.

## own-runner

Runs jobs on our own machines, if they have room, and elsewhere otherwise. CI neither
fails nor waits for long because a machine is busy or off: after two minutes, the job
runs elsewhere. Only for repositories that the machines have runners for.
In a private one, the jobs with these actions also need the permission `actions: read`.

The jobs for our machines are in a workflow of their own, because a job that no runner
picks up waits for a day, and the run with it. `own-linux.yml`:

```yaml
# `route` finds the run by this name.
run-name: own-runner ${{ github.event.pull_request.number || github.ref_name }}
on:
  pull_request:
permissions:
  contents: read
jobs:
  test:
    if: vars.OWN_LINUX == 'true' # and a trusted author, the same as for `route`
    runs-on: jdx-linux-rented-v1
    timeout-minutes: 20
    steps:
      - id: permit
        uses: jdx/workflows/own-runner/permit@v1
      # `route` looks for a step with this name.
      - name: Admitted
        if: steps.permit.outputs.admitted == 'true'
        run: "true" # at once: `route` may stop waiting soon
      - if: steps.permit.outputs.admitted == 'true'
        run: rm -rf ~/.cache/mbx # what an earlier job must not leave to this one
      - if: steps.permit.outputs.admitted == 'true'
        run: cargo test # every other step needs this `if`
```

In `ci.yml`, the same job is the fallback:

```yaml
jobs:
  route:
    if: vars.OWN_LINUX == 'true' && github.run_attempt == 1 # and a trusted author
    runs-on: ubuntu-latest
    timeout-minutes: 5
    outputs:
      own: ${{ steps.route.outputs.own }}
      run: ${{ steps.route.outputs.run }}
    steps:
      - id: route
        continue-on-error: true # then everything runs here
        uses: jdx/workflows/own-runner/route@v1
        with:
          jobs: test

  test:
    needs: route
    if: ${{ !cancelled() && !contains(fromJSON(needs.route.outputs.own || '[]'), 'test') }}

  # Needs the slow jobs too, so that it has nothing left to wait for.
  own-result:
    needs: [route, windows]
    if: ${{ !cancelled() && (needs.route.outputs.own || '[]') != '[]' }}
    runs-on: ubuntu-latest
    timeout-minutes: 35
    steps:
      - uses: jdx/workflows/own-runner/result@v1
        with:
          jobs: ${{ needs.route.outputs.own }}
          run: ${{ needs.route.outputs.run }}
```

**The required check has to need `own-result`, and may accept a skipped `test` only if
`route` says that our machines took it.** Repeat all jobs of a failed run to use only the
other runners.

`cleanup` cancels a run that no machine picked up. Call it in a workflow with
`on: workflow_run` for `ci`, with the permission `actions: write`. It waits up to half
an hour for jobs that still work, so give it `timeout-minutes: 35`.

A machine keeps its home directory between jobs. So never send it forks, secrets or
releases, and don't send pull requests to the same machine as `main`.

To see how it went, in a checkout of this repository:

```sh
python3 scripts/own_runner.py report jdx/mr-boxington --days 7
```

## reuse-pr-ci

A squash merge usually puts a tree on `main` that its pull request has already
tested. `reuse-pr-ci/action.yml` finds that run, so that the push to `main` can skip
the jobs that would repeat it. Give it the job that gates the ones to skip, and
call it in a job that runs anyway:

```yaml
jobs:
  changes:
    runs-on: ubuntu-latest
    permissions:
      actions: read
      contents: read
      pull-requests: read
    outputs:
      reuse: ${{ steps.reuse.outputs.run }}
    steps:
      - id: reuse
        if: github.event_name == 'push' && github.ref == 'refs/heads/main'
        continue-on-error: true
        uses: jdx/workflows/reuse-pr-ci@v1
        with:
          jobs: maintainer / final

  test:
    needs: changes
    if: ${{ !needs.changes.outputs.reuse }}
```

`run` is the ID of the pull request's run. It is empty, and everything runs, unless
all of this is true:

- The push to the default branch is the merge of a pull request from the same
  repository, never a fork. Merges of `release/` branches run everything.
- The newest run of the same workflow for the pull request's head tested exactly
  the tree that is now on `main`. That covers the workflow files too. GitHub records
  the tested merge commit for runs that call a reusable workflow of their own
  repository. For others only a branch that was up to date with `main` counts, and
  the action takes `main` for the base of the run, which GitHub doesn't record.
  The pull request's jobs have to use the default checkout: the action can't see
  a `ref` that they pass to `actions/checkout`.
- Every job in `jobs` passed there. Name the gate (`maintainer / final`), not the
  required check: that one also passes when only the documentation was tested.
- It is the first attempt. "Re-run all jobs" on the run on `main` runs everything.

It takes four API requests with the workflow's own token, and a few seconds.

The result says nothing about what has changed outside the tree since, such as a
new compiler or a broken download, so a broken `main` can look green until the next
full run. Therefore:

- Keep the jobs on `main` that do more than test: those that save caches which pull
  requests only read, and those that publish. Skip the tests in them, or the build
  when the cache was an exact hit.
- Let the gate of the run on `main` accept a skipped job only when `run` is set.
- Never pass `run` to a release. It tests its own commit in full.
