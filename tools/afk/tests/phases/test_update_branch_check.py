"""Guards the AFK update-branch run's check: its mark and its refusals."""

import json
from pathlib import Path

import pytest

from afk.phases import update_branch_check
from afk.phases.update_branch_check import Issue, check
from afk.pr_check import Refusal, Target
from afk.writer import Writer
from tests.test_doubles import GhSpy, GitSpy, read_outputs
from tests.test_pr_check import AUTO_MERGE, TARGET, make_view


class TestCheck:
    def test_refuses_an_issue(self) -> None:
        assert check(Issue()) == Refusal(
            "Refused to run: this is not a PR, and `/afk update-branch` works "
            "only on a PR."
        )

    @pytest.mark.parametrize(
        "decision",
        [
            pytest.param(Refusal("Refused."), id="passes on the PR's refusal"),
            pytest.param(TARGET, id="goes ahead on the PR"),
        ],
    )
    def test_passes_on_the_pr_s_decision(self, decision: Target | Refusal) -> None:
        assert check(decision) == decision


ENV = {
    "AFK_PR": "9",
    "AFK_HEAD_SHA": "",
    "AFK_APP_TOKEN": "app-token",
    "AFK_WORKFLOW_TOKEN": "workflow-token",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
}
PR_READS: dict[tuple[str, ...], str] = {
    ("api", "repos/owner/repo/issues/9"): json.dumps(
        {"number": 9, "pull_request": {"url": "https://api.github.com/x"}}
    ),
    (
        "pr",
        "view",
        "9",
        "--json",
        "number,state,url,isCrossRepository,autoMergeRequest,headRefName,headRefOid",
    ): json.dumps(make_view()),
}


class TestRun:
    def test_marks_the_target_in_progress_before_its_reads(
        self, tmp_path: Path
    ) -> None:
        gh = GhSpy(PR_READS)

        update_branch_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "o"))

        assert [c.args[:2] for c in gh.calls] == [
            ["issue", "edit"],
            ["api", "repos/owner/repo/issues/9"],
            ["pr", "view"],
        ]

    def test_reads_with_the_workflow_token(self, tmp_path: Path) -> None:
        gh = GhSpy(PR_READS)

        update_branch_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "o"))

        assert {c.token for c in gh.calls[1:]} == {"workflow-token"}

    def test_refuses_an_issue_without_reading_a_pr(self, tmp_path: Path) -> None:
        gh = GhSpy({("api",): json.dumps({"number": 9})})
        output = tmp_path / "output"

        update_branch_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, output))

        assert [c.args[0] for c in gh.calls] == ["issue", "api"]
        assert read_outputs(output)["refusal"].startswith(
            "Refused to run: this is not a PR"
        )

    def test_sets_the_decision_and_the_planned_mark_as_outputs(
        self, tmp_path: Path
    ) -> None:
        gh = GhSpy(PR_READS)
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        update_branch_check.run(gh, env, writer)
        writer.report()

        assert read_outputs(output) == {
            "url": "https://github.com/owner/repo/pull/9",
            "branch": "feature",
            "head-sha": "head123",
            "effects": '[{"type": "EditLabels", "number": 9, '
            '"add": ["afk:in-progress"], "remove": []}]',
        }

    def test_refuses_a_pr_that_has_auto_merge_on(self, tmp_path: Path) -> None:
        gh = GhSpy(
            {
                ("api",): json.dumps(
                    {"number": 9, "pull_request": {"url": "https://api.github.com/x"}}
                ),
                ("pr", "view"): json.dumps(make_view(autoMergeRequest=AUTO_MERGE)),
            }
        )
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        update_branch_check.run(gh, env, writer)
        writer.report()

        assert read_outputs(output) == {
            "refusal": "Refused to run: this PR has auto-merge on, so an AFK push "
            "would merge without review.\n\n"
            "Turn auto-merge off and send the command again.",
            "effects": '[{"type": "EditLabels", "number": 9, '
            '"add": ["afk:in-progress"], "remove": []}]',
        }
