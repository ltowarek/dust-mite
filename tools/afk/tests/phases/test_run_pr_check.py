"""Guards the AFK PR run's check: its mark, its refusals and the conversation."""

import json
from pathlib import Path
from typing import Any

import pytest

from afk.phases import run_pr_check
from afk.phases.run_pr_check import Conversation, check, conversation, outputs
from afk.pr_check import Refusal, Target
from afk.writer import Writer
from tests.test_doubles import GhSpy, GitSpy, read_outputs
from tests.test_pr_check import AUTO_MERGE, TARGET
from tests.test_pr_check import make_view as make_pr_view

CONVERSATION = Conversation(
    issue_comments=({"author": "alice", "body": "Rename it."},),
)


class TestCheck:
    @pytest.mark.parametrize(
        ("decision", "conversation", "expected"),
        [
            pytest.param(
                Refusal("Refused."),
                Conversation(),
                Refusal("Refused."),
                id="passes on the PR's refusal, before its conversation check",
            ),
            pytest.param(
                TARGET,
                Conversation(),
                Refusal(
                    "Refused to run: this PR has no unresolved review threads, review "
                    "summaries or top-level comments to act on."
                ),
                id="refuses a PR with nothing to act on",
            ),
            pytest.param(
                TARGET, CONVERSATION, TARGET, id="goes ahead on a PR with feedback"
            ),
        ],
    )
    def test_decides_the_run(
        self,
        decision: Target | Refusal,
        conversation: Conversation,
        expected: Target | Refusal,
    ) -> None:
        assert check(decision, conversation) == expected


def make_view(**fields: object) -> dict[str, Any]:
    return make_pr_view(**{"comments": [], "reviews": [], **fields})


def make_threads(*threads: dict[str, Any]) -> dict[str, Any]:
    return {
        "data": {
            "repository": {"pullRequest": {"reviewThreads": {"nodes": list(threads)}}}
        }
    }


def make_thread(*, resolved: bool, line: int | None = 4) -> dict[str, Any]:
    return {
        "isResolved": resolved,
        "comments": {
            "nodes": [
                {
                    "databaseId": 501,
                    "path": "docs/a.md",
                    "line": line,
                    "originalLine": 3,
                    "body": "Add a line.",
                    "author": {"login": "alice"},
                },
                {
                    "databaseId": 502,
                    "path": "docs/a.md",
                    "line": line,
                    "originalLine": 3,
                    "body": "Agreed.",
                    "author": None,
                },
            ]
        },
    }


class TestConversation:
    def test_keeps_the_top_level_comments_except_afk_commands(self) -> None:
        view = make_view(
            comments=[
                {"author": {"login": "alice"}, "body": "Rename it."},
                {"author": {"login": "owner"}, "body": "/afk implement"},
            ]
        )

        assert conversation(view, make_threads()).issue_comments == (
            {"author": "alice", "body": "Rename it."},
        )

    def test_keeps_the_review_summaries_that_have_a_body(self) -> None:
        view = make_view(
            reviews=[
                {"author": {"login": "bob"}, "state": "APPROVED", "body": ""},
                {
                    "author": {"login": "alice"},
                    "state": "CHANGES_REQUESTED",
                    "body": "See inline.",
                },
            ]
        )

        assert conversation(view, make_threads()).review_summaries == (
            {"author": "alice", "state": "CHANGES_REQUESTED", "body": "See inline."},
        )

    @pytest.mark.parametrize(
        ("line", "expected_line"),
        [
            pytest.param(4, 4, id="anchors a thread at its line"),
            pytest.param(None, 3, id="anchors an outdated thread at its original line"),
        ],
    )
    def test_keeps_the_unresolved_threads_for_replies_to_their_first_comment(
        self, line: int | None, expected_line: int
    ) -> None:
        threads = make_threads(
            make_thread(resolved=True), make_thread(resolved=False, line=line)
        )

        assert conversation(make_view(), threads).review_threads == (
            {
                "comment_id": 501,
                "path": "docs/a.md",
                "line": expected_line,
                "comments": [
                    {"author": "alice", "body": "Add a line."},
                    {"author": None, "body": "Agreed."},
                ],
            },
        )


class TestOutputs:
    @pytest.mark.parametrize(
        ("decision", "expected"),
        [
            pytest.param(
                Refusal("Refused."),
                {"refusal": "Refused."},
                id="sets only the refusal of a refused run",
            ),
            pytest.param(
                TARGET,
                {
                    "url": "https://github.com/owner/repo/pull/9",
                    "branch": "feature",
                    "head-sha": "head123",
                    "conversation": '{"issue_comments": [{"author": "alice", '
                    '"body": "Rename it."}], "review_summaries": [], '
                    '"review_threads": []}',
                },
                id="sets the PR and its conversation as JSON for a run that goes ahead",
            ),
        ],
    )
    def test_returns_the_check_job_s_step_outputs(
        self, decision: Target | Refusal, expected: dict[str, str]
    ) -> None:
        assert outputs(decision, CONVERSATION) == expected


ENV = {
    "AFK_PR": "9",
    "AFK_HEAD_SHA": "",
    "AFK_APP_TOKEN": "app-token",
    "AFK_WORKFLOW_TOKEN": "workflow-token",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
}
GH_READS = {
    (
        "pr",
        "view",
        "9",
        "--json",
        "number,state,url,isCrossRepository,autoMergeRequest,headRefName,headRefOid,"
        "comments,reviews",
    ): json.dumps(
        make_view(comments=[{"author": {"login": "alice"}, "body": "Rename it."}])
    ),
    ("api", "graphql"): json.dumps(make_threads()),
}


class TestRun:
    def test_marks_the_pr_in_progress_before_its_reads(self, tmp_path: Path) -> None:
        gh = GhSpy(GH_READS)

        run_pr_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "output"))

        assert [c.args[:2] for c in gh.calls] == [
            ["issue", "edit"],
            ["pr", "view"],
            ["api", "graphql"],
        ]

    def test_reads_with_the_workflow_token(self, tmp_path: Path) -> None:
        gh = GhSpy(GH_READS)

        run_pr_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "output"))

        assert {c.token for c in gh.calls[1:]} == {"workflow-token"}

    def test_reads_the_pr_s_threads_by_its_number(self, tmp_path: Path) -> None:
        gh = GhSpy(GH_READS)

        run_pr_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "output"))

        assert gh.calls[2].args[-6:] == [
            "-f",
            "owner=owner",
            "-f",
            "repo=repo",
            "-F",
            "number=9",
        ]

    def test_sets_the_decision_and_the_planned_mark_as_outputs(
        self, tmp_path: Path
    ) -> None:
        gh = GhSpy(GH_READS)
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        run_pr_check.run(gh, env, writer)
        writer.report()

        assert read_outputs(output) == {
            "url": "https://github.com/owner/repo/pull/9",
            "branch": "feature",
            "head-sha": "head123",
            "conversation": '{"issue_comments": [{"author": "alice", "body": '
            '"Rename it."}], "review_summaries": [], "review_threads": []}',
            "effects": '[{"type": "EditLabels", "number": 9, '
            '"add": ["afk:in-progress"], "remove": []}]',
        }

    def test_refuses_a_pr_that_has_auto_merge_on(self, tmp_path: Path) -> None:
        gh = GhSpy(
            {
                ("pr", "view"): json.dumps(make_view(autoMergeRequest=AUTO_MERGE)),
                ("api", "graphql"): json.dumps(make_threads()),
            }
        )
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        run_pr_check.run(gh, env, writer)
        writer.report()

        assert read_outputs(output) == {
            "refusal": "Refused to run: this PR has auto-merge on, so an AFK push "
            "would merge without review.\n\n"
            "Turn auto-merge off and send the command again.",
            "effects": '[{"type": "EditLabels", "number": 9, '
            '"add": ["afk:in-progress"], "remove": []}]',
        }
