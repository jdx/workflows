# workflows

Reusable GitHub Actions workflows and composite actions shared by jdx repositories.

| Workflow | Purpose |
| --- | --- |
| `.github/workflows/draft-limit.yml` | Closes a draft pull request when its author already has another open draft |
| `.github/workflows/link-discussions.yml` | Comments on, and closes, the discussions a merged pull request references |
| `.github/workflows/upgrade-fixup.yml` | Regenerates files on the pull requests `mise upgrade --pr` opens |
| `retry/action.yml` | Composite action that retries a command on failure or timeout (replaces `nick-fields/retry`) |
| `gpg-import/action.yml` | Composite action that imports a GPG key and configures git signing (replaces `crazy-max/ghaction-import-gpg`) |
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

## Replay main CI

Use Python 3.10+ and authenticated gh with a reviewed policy from a local checkout
and the numeric Actions run ID of a completed main push.

```sh
python3 scripts/observe_ci.py ../hk/.github/ci-observe.json 53208510000
```

The observer reads public GitHub metadata and always reports full CI. It never
executes the checkout or changes a check. The policy pins Git blob IDs for
ci.yml, ci-impl.yml and actions.lock, enumerates the entire trusted job set
(including skips) and names the key step in each monitored job. Review the
checkout ref, event conditions, matrix, secrets and side effects again before
updating those IDs. fnox can observe MSRV and no-default-features. hk can also observe hosted macOS Bats and Windows tests.

For each distinct main run, count possible_false_reuse when the corresponding
main job did not pass. Investigate cancellation separately. Sum runner_seconds
for passing matches as potential elapsed job time, without billing multipliers.
Keep inconclusive runs in the denominator. Actual avoided time is always zero.

The referenced local workflow SHA identifies the synthetic merge whose default
checkout these workflow revisions use. This is retrospective evidence. It does
not attest the workspace, establish approval or prove the push event's before
SHA. Never wire this report into final. A live gate needs independent evidence
of those facts, protection against reruns during verification and full controls.

## Live MSRV pilot

Only hk and fnox can use `verify-msrv`. Pin the composite action to a reviewed commit
in the classification job. It needs read access to actions, contents and pull
requests. Run it only on protected main pushes with a one-minute timeout and
`continue-on-error: true`. Accept its output only on step success, only when
`verified` equals the current SHA, and only on the original attempt. Otherwise
run MSRV. Never pass that decision into a release call.

The action reads GitHub metadata without checking out code. It checks a
single GitHub-signed squash merged by the owner, rejecting requested changes
and ambiguous reviews. Both pilots require an owner merge. It grants no
approval and cannot serve as a separate reviewer or passkey check.

The pinned MSRV workflow must verify its clean checkout against GITHUB_SHA
and include it in the verification step name. Both workflow blobs, the
Actions lock and the reviewed policy must agree across the push. A complete
trusted PR run must match the synthetic merge and job manifest. The previous
main push must have passed MSRV in full within a week, so consecutive skips
cannot qualify. A fresh query checks the PR attempt and main tip before the
decision. Later reruns cannot revoke an already made decision.

The job summary estimates net seconds using that preceding control. Replay
full controls with the observer above to detect disagreements. An intentionally
skipped job has no control measurement. Remove the caller input to disable reuse.

### Optional hk platform checks

Set `"platforms": true` in the reviewed policy and use the separate `platforms`
output under the same guards as `verified`. A missing output requires full
platform CI. The verifier checks the PR and the previous main control for
both builds and all three test jobs. Each must verify its checkout and use
the reviewed workflow's same-run artifact path. The verifier reads metadata
only. It never imports a PR binary into main or asserts byte-identical builds.

Omit only the two hosted macOS Bats rows. Keep Linux, timing uploads, builds
and cache writes. On Windows keep setup and run both test steps unless the
main job also reports an exact mbx cache hit. The summary excludes Windows
because cache status is unknown at classification time. On full controls the
observer measures only Cargo and Pester seconds for Windows.

### fnox Rust checks

With `"fnox_rust": true`, the `verified` SHA covers both MSRV and the
no-default-features job. Both the PR and previous main run must show a clean
checkout with recursive submodules, matching runner labels, and all required
steps in order, including Clippy, tests and the libudev linkage check.
An older observation-only policy cannot authorize reuse. The hk platform
output is unavailable to fnox.

Keep the verifier before any checkout in the classification job. Pass its SHA
only into the trusted main call. Keep Windows cache population, secret-bearing
jobs, signing and release validation on their normal paths.
