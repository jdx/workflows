import importlib.util
import pathlib
import re
import subprocess
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("release", pathlib.Path(__file__).with_name("comment-release-fixes.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class API:
    def __init__(self, responses=None, discussions=None):
        self.responses = responses or {}
        self.discussions = discussions or {}
        self.calls = []

    def api(self, path, method="GET", data=None):
        self.calls.append((path, method, data))
        response = self.responses.get(path, self.responses.get(path.split("?")[0], []))
        if callable(response):
            return response(path, method, data)
        if isinstance(response, Exception):
            raise response
        return response

    def gql(self, query, **values):
        self.calls.append(("graphql", "POST", values))
        if "addDiscussionComment" in query:
            return {}
        item = self.discussions.get(values["number"])
        return {"repository": {"discussion": item}}


def release_fixture(pulls, issues=None, discussions=None):
    responses = {
        "user": {"login": "automation-user"},
        "repos/acme/tool/releases?per_page=100&page=1": [
            {"tag_name": "v2", "draft": False, "prerelease": False},
            {"tag_name": "v1", "draft": False, "prerelease": False},
        ],
        "repos/acme/tool/compare/v1...v2?per_page=1": {"status": "ahead", "ahead_by": len(pulls)},
        "repos/acme/tool/compare/v1...v2?per_page=100&page=1": {
            "commits": [{"sha": p["merge_commit_sha"], "commit": {"message": f"x (#{p['number']})"}} for p in pulls]
        },
    }
    for pull in pulls:
        responses[f"repos/acme/tool/pulls/{pull['number']}"] = pull
    responses.update(issues or {})
    return API(responses, discussions)


class ReleaseTests(unittest.TestCase):
    def test_template_and_full_url_refs_exclude_all_code_examples(self):
        body = """Fixes #12
Resolves https://github.com/acme/tool/discussions/13
`Fixes #14`
    Fixes #15
> Fixes #16
~~~
Fixes #17
~~~
Fixes https://github.com/other/tool/issues/18"""
        self.assertEqual(release.refs(body, "acme", "tool"), [12, 13])

    def test_four_backtick_double_and_multiline_inline_examples_are_ignored(self):
        body = """Fixes #1
````markdown
Fixes #2
```
still an example
`````
``Fixes #3``
`Fixes
#4`"""
        self.assertEqual(release.refs(body, "acme", "tool"), [1])

    def test_unclosed_fence_runs_to_end_of_body(self):
        self.assertEqual(release.refs("Fixes #1\n~~~\nFixes #5", "acme", "tool"), [1])
        self.assertEqual(release.refs("Fixes #1\n````md\n```\nFixes #5\n```", "acme", "tool"), [1])
        self.assertEqual(release.refs("Fixes #1\n```", "acme", "tool"), [1])

    def test_fences_are_read_in_order(self):
        body = "~~~markdown\n```\nexample\n~~~\n\nFixes #42"
        self.assertEqual(release.refs(body, "acme", "tool"), [42])
        body = "```md\n~~~\nFixes #1\n```\nFixes #2"
        self.assertEqual(release.refs(body, "acme", "tool"), [2])

    def test_crlf_fences_close(self):
        self.assertEqual(release.refs("```\r\nFixes #1\r\n```\r\nFixes #2", "acme", "tool"), [2])

    def test_inline_triple_backtick_span_is_not_a_fence(self):
        body = "```foo``` is supported\nFixes #7"
        self.assertEqual(release.refs(body, "acme", "tool"), [7])

    def test_interleaved_tags_choose_closest_ancestor_not_list_order(self):
        api = API({
            "repos/acme/tool/releases?per_page=100&page=1": [
                {"tag_name": "v3", "draft": False, "prerelease": False},
                {"tag_name": "v1", "draft": False, "prerelease": False},
                {"tag_name": "v2", "draft": False, "prerelease": False},
                {"tag_name": "v2-alias", "draft": False, "prerelease": False},
            ],
            "repos/acme/tool/compare/v1...v3?per_page=1": {"status": "ahead", "ahead_by": 9},
            "repos/acme/tool/compare/v2...v3?per_page=1": {"status": "ahead", "ahead_by": 2},
            "repos/acme/tool/compare/v2-alias...v3?per_page=1": {"status": "identical", "ahead_by": 0},
        })
        self.assertEqual(release.base_release(api, "acme/tool", "v3", re.compile(r"^v.*")), ("v2-alias", True))

    def test_prior_same_commit_tag_is_an_empty_range_by_publication_order(self):
        api = API({
            "repos/acme/tool/releases?per_page=100&page=1": [
                {"tag_name": "v3-alias", "draft": False, "prerelease": False},
                {"tag_name": "v3", "draft": False, "prerelease": False},
            ],
            "repos/acme/tool/compare/v3...v3-alias?per_page=1": {"status": "identical", "ahead_by": 0},
        })
        self.assertEqual(release.base_release(api, "acme/tool", "v3-alias", re.compile(r"^v.*")), ("v3", True))

    def test_alias_wins_over_an_older_ancestor(self):
        api = API({
            "repos/acme/tool/releases?per_page=100&page=1": [
                {"tag_name": "v3", "draft": False, "prerelease": False},
                {"tag_name": "v2", "draft": False, "prerelease": False},
                {"tag_name": "v1", "draft": False, "prerelease": False},
            ],
            "repos/acme/tool/compare/v2...v3?per_page=1": {"status": "identical", "ahead_by": 0},
            "repos/acme/tool/compare/v1...v3?per_page=1": {"status": "ahead", "ahead_by": 4},
        })
        self.assertEqual(release.base_release(api, "acme/tool", "v3", re.compile(r"^v.*")), ("v2", True))

    def test_tags_with_no_common_ancestor_are_skipped(self):
        api = API({
            "repos/acme/tool/releases?per_page=100&page=1": [
                {"tag_name": "v2", "draft": False, "prerelease": False},
                {"tag_name": "v1", "draft": False, "prerelease": False},
                {"tag_name": "v0.1", "draft": False, "prerelease": False},
            ],
            "repos/acme/tool/compare/v1...v2?per_page=1": {"status": "ahead", "ahead_by": 3},
            "repos/acme/tool/compare/v0.1...v2?per_page=1": release.Failure(
                "repos/acme/tool/compare/v0.1...v2?per_page=1: gh: No common ancestor between v0.1 and v2. (HTTP 404)", 404),
        })
        self.assertEqual(release.base_release(api, "acme/tool", "v2", re.compile(r"^v.*")), ("v1", False))

    def test_missing_and_uncomparable_tags_fail_closed(self):
        missing = API({"repos/acme/tool/releases?per_page=100&page=1": [{"tag_name": "v1", "draft": False, "prerelease": False}]})
        with self.assertRaisesRegex(release.Failure, "not a stable"):
            release.base_release(missing, "acme/tool", "v2", re.compile(r"^v.*"))
        blocked = API({
            "repos/acme/tool/releases?per_page=100&page=1": [{"tag_name": "v2", "draft": False, "prerelease": False}, {"tag_name": "v1", "draft": False, "prerelease": False}],
            "repos/acme/tool/compare/v1...v2?per_page=1": release.Failure("404 tag missing"),
        })
        with self.assertRaisesRegex(release.Failure, "cannot safely"):
            release.base_release(blocked, "acme/tool", "v2", re.compile(r"^v.*"))

    def test_paginated_comparison_and_only_verified_merged_prs_ship(self):
        api = API({
            "repos/acme/tool/compare/v1...v2?per_page=100&page=1": {"commits": [{"sha": "m", "commit": {"message": "x (#1)"}}] * 100},
            "repos/acme/tool/compare/v1...v2?per_page=100&page=2": {"commits": [{"sha": "last", "commit": {"message": "x (#2)"}}]},
            "repos/acme/tool/pulls/1": {"number": 1, "merged_at": "yes", "merge_commit_sha": "m"},
            "repos/acme/tool/pulls/2": {"number": 2, "merged_at": None, "merge_commit_sha": "last"},
        })
        changes = release.commits(api, "acme/tool", "v1", "v2")
        self.assertEqual(len(changes), 101)
        self.assertEqual([p["number"] for p in release.shipped_prs(api, "acme/tool", changes)], [1])

    def test_squash_subject_uses_only_terminal_pr_number_and_skips_bad_leads(self):
        api = API({
            "repos/acme/tool/pulls/345": {"number": 345, "merged_at": "yes", "merge_commit_sha": "m"},
        })
        changes = [{"sha": "m", "commit": {"message": "Fix regression (#12) (#345)"}}]
        self.assertEqual([p["number"] for p in release.shipped_prs(api, "acme/tool", changes)], [345])

    def test_pr_404_is_ignored_but_a_500_for_pr_404_propagates(self):
        changes = [{"sha": "m", "commit": {"message": "x (#404)"}}]
        missing = API({"repos/acme/tool/pulls/404": release.Failure("not found", 404)})
        self.assertEqual(release.shipped_prs(missing, "acme/tool", changes), [])
        broken = API({"repos/acme/tool/pulls/404": release.Failure("server error", 500)})
        with self.assertRaisesRegex(release.Failure, "server error"):
            release.shipped_prs(broken, "acme/tool", changes)

    def test_issue_dedup_paginates_and_requires_current_token_identity(self):
        api = API({
            "repos/acme/tool/issues/4/comments?per_page=100&page=1": [{"user": {"login": "old-bot"}, "body": "<!-- x:v1 -->"}] * 100,
            "repos/acme/tool/issues/4/comments?per_page=100&page=2": [{"user": {"login": "token-user"}, "body": "<!-- x:v1 -->"}],
        })
        self.assertTrue(release.has_issue_comment(api, "acme/tool", 4, "<!-- x:v1 -->", "token-user"))

    def test_github_actions_graphql_and_rest_author_aliases_deduplicate_safely(self):
        api = API({"repos/acme/tool/issues/4/comments?per_page=100&page=1": [{"user": {"login": "github-actions[bot]"}, "body": "<!-- x:v1 -->"}]})
        self.assertTrue(release.has_issue_comment(api, "acme/tool", 4, "<!-- x:v1 -->", "github-actions[bot]"))
        self.assertTrue(release.owned("github-actions", "github-actions[bot]"))
        self.assertFalse(release.owned(None, "github-actions[bot]"))

    def test_reopened_discussion_is_skipped(self):
        pull = {"number": 1, "merged_at": "yes", "merge_commit_sha": "m", "body": "Fixes discussion #9"}
        api = release_fixture([pull], {"repos/acme/tool/issues/9": release.Failure("404 Not Found", 404)}, {
            9: {"id": "D_9", "closed": False, "comments": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}
        })
        output = []
        release.notify(api, "acme/tool", "v2", "fixed", "", False, output.append)
        self.assertIn("skip discussion #9: still open", output)
        self.assertFalse(any(path == "graphql" and values.get("id") == "D_9" for path, _, values in api.calls))

    def test_actual_owner_name_is_used_for_discussion_full_url_contract(self):
        pull = {"number": 1, "merged_at": "yes", "merge_commit_sha": "m", "body": "Fixes https://github.com/acme/tool/discussions/9"}
        api = release_fixture([pull], {"repos/acme/tool/issues/9": release.Failure("404 Not Found", 404)}, {
            9: {"id": "D_9", "closed": True, "comments": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}
        })
        release.notify(api, "acme/tool", "v2", "fixed", "", False, lambda _: None)
        lookups = [values for path, _, values in api.calls if path == "graphql" and "number" in values]
        self.assertEqual(lookups[0]["owner"], "acme")
        self.assertEqual(lookups[0]["repo"], "tool")
        self.assertTrue(any(path == "graphql" and values.get("id") == "D_9" for path, _, values in api.calls))

    def test_null_discussion_author_is_safe_in_notification_flow(self):
        pull = {"number": 1, "merged_at": "yes", "merge_commit_sha": "m", "body": "Fixes discussion #9"}
        api = release_fixture([pull], {"repos/acme/tool/issues/9": release.Failure("404 Not Found", 404)}, {
            9: {"id": "D_9", "closed": True, "comments": {"nodes": [{"author": None, "body": "<!-- fixed:v2 -->"}], "pageInfo": {"hasNextPage": False, "endCursor": None}}}
        })
        release.notify(api, "acme/tool", "v2", "fixed", "", True, lambda _: None)

    def test_partial_failure_then_retry_deduplicates_first_target(self):
        pulls = [
            {"number": 1, "merged_at": "yes", "merge_commit_sha": "m1", "body": "Fixes #2"},
            {"number": 2, "merged_at": "yes", "merge_commit_sha": "m2", "body": "Fixes #3"},
        ]
        state = {"first": False, "second_fails": True, "comments": []}
        def issues(path, method, data):
            if method == "POST": state["comments"].append(data["body"]); return {"id": 1}
            if path.endswith("/issues/2"): return {"state": "closed"}
            if path.endswith("/issues/3"):
                if state["second_fails"]: raise release.Failure("403 private-repo permission denied")
                return {"state": "closed"}
            if "/comments?" in path: return [{"user": {"login": "github-actions[bot]"}, "body": body} for body in state["comments"]] if path.endswith("2/comments?per_page=100&page=1") else []
        api = release_fixture(pulls)
        api.responses.update({
            "repos/acme/tool/issues/2": issues, "repos/acme/tool/issues/3": issues,
            "repos/acme/tool/issues/2/comments": issues, "repos/acme/tool/issues/3/comments": issues,
        })
        with self.assertRaisesRegex(release.Failure, "PR #2"):
            release.notify(api, "acme/tool", "v2", "fixed", "", False, lambda _: None)
        state["second_fails"] = False
        release.notify(api, "acme/tool", "v2", "fixed", "", False, lambda _: None)
        self.assertEqual(len(state["comments"]), 2)

    def test_normal_and_manual_recovery_use_same_dry_run_and_write_no_comments(self):
        pull = {"number": 1, "merged_at": "yes", "merge_commit_sha": "m", "body": "Fixes #2"}
        api = release_fixture([pull], {
            "repos/acme/tool/issues/2": {"state": "closed"},
            "repos/acme/tool/issues/2/comments?per_page=100&page=1": [],
        })
        output = []
        release.notify(api, "acme/tool", "v2", "fixed", "", True, output.append)
        self.assertIn('"dry_run": true', output[0])
        self.assertTrue(any("[dry run] would comment on issue #2" in line for line in output))
        self.assertFalse(any(method == "POST" for _, method, _ in api.calls))


class TextTests(unittest.TestCase):
    def test_reply_request_is_its_own_paragraph(self):
        fixed = "<!-- acme:v2 -->\nFixed in [v2](https://github.com/acme/tool/releases/tag/v2) by #9."
        self.assertEqual(release.text("acme/tool", "v2", 9, "acme", ""), f"{fixed}\n\n{release.REPLY_REQUEST}")
        self.assertEqual(release.text("acme/tool", "v2", 9, "acme", "Run `up`."), f"{fixed} Run `up`.\n\n{release.REPLY_REQUEST}")

    def test_reply_request_shows_details_as_text(self):
        self.assertNotIn("<details>", release.REPLY_REQUEST.replace("`<details>`", ""))


class GHRetryTests(unittest.TestCase):
    def run_gh(self, results, method="GET"):
        calls, sleeps = [], []
        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            code, out, err = results.pop(0)
            return subprocess.CompletedProcess(cmd, code, out, err)
        with mock.patch.object(release.subprocess, "run", fake_run):
            gh = release.GH(sleep=sleeps.append)
            try:
                return gh.api("repos/acme/tool/compare/v1...v2", method), calls, sleeps
            except release.Failure as e:
                return e, calls, sleeps

    def test_server_error_on_a_read_is_retried(self):
        result, calls, sleeps = self.run_gh([
            (1, "", "gh: Server Error (HTTP 502)"),
            (0, '{"status": "ahead"}', ""),
        ])
        self.assertEqual(result, {"status": "ahead"})
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [2])

    def test_persistent_server_error_fails_after_retries(self):
        result, calls, sleeps = self.run_gh([(1, "", "gh: Server Error (HTTP 502)")] * 4)
        self.assertIsInstance(result, release.Failure)
        self.assertEqual(result.status, 502)
        self.assertEqual(len(calls), 4)
        self.assertEqual(sleeps, list(release.RETRY_DELAYS))

    def test_client_errors_and_writes_are_not_retried(self):
        result, calls, _ = self.run_gh([(1, "", "gh: Not Found (HTTP 404)")])
        self.assertEqual((result.status, len(calls)), (404, 1))
        result, calls, _ = self.run_gh([(1, "", "gh: Server Error (HTTP 502)")], method="POST")
        self.assertEqual((result.status, len(calls)), (502, 1))


if __name__ == "__main__":
    unittest.main()
