"""Guards the writes that end an AFK update-branch run."""

import json
from pathlib import Path
from typing import Any

from afk.effects import Comment, React
from afk.finish import AfkRun, FailedStep, plan
from afk.phases import update_branch_finish
from afk.phases.update_branch_finish import UpdateBranchFinish
from afk.writer import Writer
from tests.agent_output import make_update_branch_output
from tests.finish_context import (
    BLOCK,
    RELEASE,
    RUN_URL,
    SEP,
    UNBLOCK,
    make_failure_report,
    make_needs_context,
    make_posted_body,
)
from tests.test_doubles import GhSpy, GitSpy, read_outputs

RUN = AfkRun(number=12, comment_id=555, url=RUN_URL)


def make_update_branch_context(
    check: dict[str, str] | None = None,
    update_branch: dict[str, str] | None = None,
    update_branch_result: str = "success",
) -> dict[str, Any]:
    return make_needs_context(
        "update-branch",
        check=check,
        agent=update_branch,
        agent_result=update_branch_result,
    )


class TestPlan:
    def test_refuses_with_the_check_jobs_reason_then_reacts_confused(self) -> None:
        refused = UpdateBranchFinish.parse(
            make_update_branch_context(
                check={"refusal": "Refused."}, update_branch_result="skipped"
            )
        )

        assert plan(RUN, refused, None) == [
            Comment(number=12, body="Refused."),
            RELEASE,
            React(comment_id=555, content="confused"),
        ]

    def test_files_nothing_from_an_invalid_output_and_releases_the_pr(self) -> None:
        follow_up = {
            "title": "Fix the camera",
            "type": "bug",
            "components": ["camera"],
            "body": "It breaks.",
        }
        output = make_update_branch_output(follow_ups=[follow_up])
        del output["conflict_summary"]
        context = make_needs_context(
            "update-branch", agent={"agent-output": json.dumps(output)}
        )
        context["publish"]["result"] = "failure"

        assert plan(RUN, UpdateBranchFinish.parse(context), FailedStep("publish")) == [
            BLOCK,
            make_failure_report(
                "The AFK run that updates this PR's branch failed",
                "`publish` failed.",
                "/afk update-branch",
            ),
            RELEASE,
            React(comment_id=555, content="confused"),
        ]

    def test_clears_afk_blocked_then_reacts_rocket_after_its_work(self) -> None:
        assert plan(
            RUN, UpdateBranchFinish.parse(make_update_branch_context()), None
        ) == [
            UNBLOCK,
            RELEASE,
            React(comment_id=555, content="rocket"),
        ]

    def test_leaves_the_follow_ups_already_covered_to_its_merge_comment(
        self,
    ) -> None:
        output = make_update_branch_output(
            already_covered=[{"problem": "X.", "covered_by": 30}]
        )
        finished = UpdateBranchFinish.parse(
            make_update_branch_context(
                update_branch={"agent-output": json.dumps(output)}
            )
        )

        assert plan(RUN, finished, None) == [
            UNBLOCK,
            RELEASE,
            React(comment_id=555, content="rocket"),
        ]

    def test_reports_a_failed_update_branch_job_retried_by_its_own_command(
        self,
    ) -> None:
        failed = UpdateBranchFinish.parse(
            make_update_branch_context(update_branch_result="failure")
        )

        assert plan(RUN, failed, FailedStep(f"update-branch{SEP}Merge main")) == [
            BLOCK,
            make_failure_report(
                "The AFK run that updates this PR's branch failed",
                f"`update-branch{SEP}Merge main` failed.",
                "/afk update-branch",
            ),
            RELEASE,
            React(comment_id=555, content="confused"),
        ]


class TestRun:
    def test_reads_the_agent_s_error_from_the_update_branch_job(
        self, tmp_path: Path
    ) -> None:
        jobs = ("api", "repos/owner/repo/actions/runs/99/attempts/1/jobs?per_page=100")
        gh, git = GhSpy({jobs: json.dumps({"jobs": []})}), GitSpy()
        context = make_update_branch_context(
            update_branch={"agent-error": "Out of turns."},
            update_branch_result="failure",
        )
        env = {
            "AFK_APP_TOKEN": "app-token",
            "AFK_WORKFLOW_TOKEN": "workflow-token",
            "GH_REPO": "owner/repo",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "99",
            "GITHUB_RUN_ATTEMPT": "1",
            "AFK_TICKET": "12",
            "AFK_NEEDS": json.dumps(context),
            "AFK_DRY_RUN": "true",
        }
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        update_branch_finish.run(gh, env, writer)
        writer.report()

        body = json.loads(read_outputs(output)["effects"])[1]["body"]
        assert body == make_posted_body(
            make_failure_report(
                "The AFK run that updates this PR's branch failed",
                "`unknown step` failed. The agent reported: Out of turns.",
                "/afk update-branch",
            )
        )
