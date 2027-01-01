"""Guards what an AFK PR run pushes and posts from the agent's structured output."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from afk.agent_output import PR_RUN
from afk.effects import (
    Comment,
    CreateReviewComment,
    EditLabels,
    Effect,
    PushBranch,
    ReplyToReviewComment,
)
from afk.github import PullRequest
from afk.phases import run_pr_publish
from afk.phases.run_pr_publish import acted, plan
from afk.writer import Writer
from tests.agent_output import make_pr_run_output, parse_valid
from tests.test_doubles import GhSpy, GitSpy, read_outputs

PR = PullRequest(number=9, branch="feature", head_sha="head123")
PUSH = PushBranch(repository="owner/repo", branch="feature", lease="head123")


class TestPlan:
    @pytest.mark.parametrize(
        ("output", "commits", "effects"),
        [
            pytest.param(
                make_pr_run_output(),
                2,
                [PUSH],
                id="pushes the agent's commits with a lease on the PR's head",
            ),
            pytest.param(
                make_pr_run_output(top_level_comments=["Nothing to change."]),
                0,
                [Comment(number=9, body="Nothing to change.")],
                id="pushes nothing without commits",
            ),
            pytest.param(
                make_pr_run_output(
                    thread_replies=[{"comment_id": 501, "body": "Done."}],
                    inline_comments=[{"path": "docs/a.md", "line": 4, "body": "Note."}],
                    top_level_comments=["Summary."],
                ),
                1,
                [
                    PUSH,
                    ReplyToReviewComment(number=9, comment_id=501, body="Done."),
                    CreateReviewComment(
                        number=9,
                        commit="abc123",
                        path="docs/a.md",
                        line=4,
                        body="Note.",
                    ),
                    Comment(number=9, body="Summary."),
                ],
                id="posts the replies then the inline then the top-level comments",
            ),
            pytest.param(
                make_pr_run_output(dut_run="copper"),
                1,
                [PUSH, EditLabels(number=9, add=("needs-car:copper",))],
                id="labels the PR for the car when its commits need a DUT run",
            ),
            pytest.param(
                make_pr_run_output(
                    dut_run="copper",
                    top_level_comments=["Needs the car."],
                ),
                0,
                [Comment(number=9, body="Needs the car.")],
                id="leaves the car label when there are no commits to run",
            ),
            pytest.param(
                make_pr_run_output(
                    top_level_comments=["\n    make check\n\nRan it.\n"]
                ),
                0,
                [Comment(number=9, body="    make check\n\nRan it.")],
                id="keeps the indent of a comment that opens with a code block",
            ),
        ],
    )
    def test_plans_the_pushes_comments_and_label(
        self, output: dict[str, Any], commits: int, effects: list[Effect]
    ) -> None:
        assert (
            plan(
                parse_valid(PR_RUN, output),
                PR,
                repository="owner/repo",
                commits=commits,
                head="abc123",
            )
            == effects
        )


class TestActed:
    @pytest.mark.parametrize(
        ("output", "commits", "expected"),
        [
            pytest.param(make_pr_run_output(), 1, True, id="acted when it committed"),
            pytest.param(
                make_pr_run_output(thread_replies=[{"comment_id": 501, "body": "No."}]),
                0,
                True,
                id="acted when it only replied",
            ),
            pytest.param(
                make_pr_run_output(
                    inline_comments=[{"path": "a", "line": 1, "body": "x"}]
                ),
                0,
                True,
                id="acted when it only commented inline",
            ),
            pytest.param(
                make_pr_run_output(top_level_comments=["Done."]),
                0,
                True,
                id="acted when it only commented on the PR",
            ),
            pytest.param(
                make_pr_run_output(),
                0,
                False,
                id="did not act without commits or comments",
            ),
        ],
    )
    def test_tells_whether_the_agent_committed_or_commented(
        self, output: dict[str, Any], commits: int, *, expected: bool
    ) -> None:
        assert acted(parse_valid(PR_RUN, output), commits) is expected


ENV = {
    "AFK_AGENT_OUTPUT": json.dumps(
        make_pr_run_output(
            inline_comments=[
                {"path": "docs/a.md", "line": 4, "body": "Note."},
                {"path": "docs/b.md", "line": 2, "body": "Other."},
            ],
            top_level_comments=["Summary."],
        )
    ),
    "AFK_APP_TOKEN": "app-token",
    "AFK_BRANCH": "feature",
    "AFK_HEAD_SHA": "head123",
    "AFK_PR": "9",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
}
RUN_LINE = "\n\n**Run:** https://github.com/owner/repo/actions/runs/99"
GIT_READS: dict[tuple[str, ...], str] = {
    ("rev-list", "--count", "head123..HEAD"): "1\n",
    ("rev-parse", "HEAD"): "abc123\n",
}


class TestRun:
    def test_fails_when_the_agent_neither_committed_nor_commented(
        self, tmp_path: Path
    ) -> None:
        env = {**ENV, "AFK_AGENT_OUTPUT": json.dumps(make_pr_run_output())}
        gh = GhSpy()
        git = GitSpy({**GIT_READS, ("rev-list", "--count", "head123..HEAD"): "0\n"})

        with pytest.raises(SystemExit, match="neither committed nor commented"):
            run_pr_publish.run(git, env, Writer(gh, git, env, tmp_path / "out"))

        assert gh.calls == []

    def test_reads_without_a_token(self, tmp_path: Path) -> None:
        env = {**ENV, "AFK_DRY_RUN": "true"}
        gh, git = GhSpy(), GitSpy(GIT_READS)

        run_pr_publish.run(git, env, Writer(gh, git, env, tmp_path / "out"))

        assert [call.config for call in git.calls if call.config] == []

    def test_reports_the_planned_writes_in_a_dry_run(self, tmp_path: Path) -> None:
        env = {**ENV, "AFK_DRY_RUN": "true"}
        gh, git = GhSpy(), GitSpy(GIT_READS)
        output = tmp_path / "out"
        writer = Writer(gh, git, env, output)

        run_pr_publish.run(git, env, writer)
        writer.report()

        assert json.loads(read_outputs(output)["effects"]) == [
            {
                "type": "PushBranch",
                "repository": "owner/repo",
                "branch": "feature",
                "lease": "head123",
            },
            {
                "type": "CreateReviewComment",
                "number": 9,
                "commit": "abc123",
                "path": "docs/a.md",
                "line": 4,
                "body": f"Note.{RUN_LINE}",
            },
            {
                "type": "CreateReviewComment",
                "number": 9,
                "commit": "abc123",
                "path": "docs/b.md",
                "line": 2,
                "body": f"Other.{RUN_LINE}",
            },
            {"type": "Comment", "number": 9, "body": f"Summary.{RUN_LINE}"},
        ]

    def test_stops_at_the_first_write_that_fails(self, tmp_path: Path) -> None:
        inline = ("api", "--method", "POST", "repos/{owner}/{repo}/pulls/9/comments")
        gh, git = GhSpy(failing=inline), GitSpy(GIT_READS)

        with pytest.raises(subprocess.CalledProcessError):
            run_pr_publish.run(git, ENV, Writer(gh, git, ENV, tmp_path / "out"))

        assert gh.calls[-1].args[:4] == list(inline)
