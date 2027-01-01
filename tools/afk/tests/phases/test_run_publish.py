"""Guards what an AFK run's publish phase reads, writes and sets for the finish job."""

import json
import subprocess
from pathlib import Path

import pytest

from afk.phases import run_publish
from afk.writer import Writer
from tests.agent_output import RENDERED_PR_BODY, make_output
from tests.test_doubles import GhSpy, GitSpy, read_outputs

PR_URL = "https://github.com/owner/repo/pull/9"
ENV = {
    "AFK_AGENT_OUTPUT": json.dumps(make_output()),
    "AFK_APP_TOKEN": "app-token",
    "AFK_BRANCH": "afk/issue-7-100",
    "AFK_LAST_RUN": "true",
    "AFK_TICKET": "7",
    "AFK_WORKED_TICKET": "8",
    "GH_REPO": "owner/repo",
    "GITHUB_RUN_ID": "100",
    "GITHUB_SERVER_URL": "https://github.com",
}
GH_READS: dict[tuple[str, ...], str] = {
    ("pr", "list", "--head", "afk/issue-7-100", "--state", "open", "--json", "url"): (
        json.dumps([{"url": PR_URL}])
    ),
}
GIT_READS: dict[tuple[str, ...], str] = {
    ("rev-parse", "HEAD"): "abc123\n",
}


class TestRun:
    def test_reads_the_open_pr_with_the_app_token(self, tmp_path: Path) -> None:
        gh, git = GhSpy(GH_READS), GitSpy(GIT_READS)

        run_publish.run(gh, git, ENV, Writer(gh, git, ENV, tmp_path / "output"))

        assert {c.token for c in gh.calls if c.args[:2] == ["pr", "list"]} == {
            "app-token"
        }

    def test_sets_the_outcome_the_pr_the_head_and_the_planned_writes_as_outputs(
        self, tmp_path: Path
    ) -> None:
        gh, git = GhSpy(GH_READS), GitSpy(GIT_READS)
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        run_publish.run(gh, git, env, writer)
        writer.report()

        assert read_outputs(output) == {
            "outcome": "done",
            "needs-car-reason": "",
            "pr-url": PR_URL,
            "sha": "abc123",
            "effects": json.dumps(
                [
                    {
                        "type": "PushBranch",
                        "repository": "owner/repo",
                        "branch": "afk/issue-7-100",
                        "lease": None,
                    },
                    {
                        "type": "EditPullRequest",
                        "branch": "afk/issue-7-100",
                        "title": "feat: add a thing",
                        "body": f"Closes #7\n\n{RENDERED_PR_BODY}\n\n[AFK run]"
                        "(https://github.com/owner/repo/actions/runs/100)\n",
                    },
                    {"type": "MarkPullRequestReady", "branch": "afk/issue-7-100"},
                ]
            ),
        }

    def test_sets_the_outcome_before_a_push_that_fails(self, tmp_path: Path) -> None:
        gh, git = GhSpy(GH_READS), GitSpy(GIT_READS, failing=("-c",))
        output = tmp_path / "output"

        with pytest.raises(subprocess.CalledProcessError):
            run_publish.run(gh, git, ENV, Writer(gh, git, ENV, output))

        assert read_outputs(output) == {"outcome": "done", "needs-car-reason": ""}

    def test_sets_no_pr_or_head_and_reads_no_commit_when_the_ticket_needs_the_car(
        self, tmp_path: Path
    ) -> None:
        agent_output = {
            "outcome": "needs_car",
            "needs_dut_run": False,
            "car_variant": "copper",
            "needs_car_reason": "Only on the car.",
        }
        env = {**ENV, "AFK_AGENT_OUTPUT": json.dumps(agent_output)}
        gh, git = GhSpy(), GitSpy()
        output = tmp_path / "output"

        run_publish.run(gh, git, env, Writer(gh, git, env, output))

        assert (read_outputs(output), git.calls) == (
            {"outcome": "needs_car", "needs-car-reason": "Only on the car."},
            [],
        )
