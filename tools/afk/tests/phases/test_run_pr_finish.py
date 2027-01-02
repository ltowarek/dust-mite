"""Guards the writes that end an AFK run on a PR."""

import json
from pathlib import Path

from afk.effects import Comment, React
from afk.finish import AfkRun, FailedStep, plan
from afk.phases import run_pr_finish
from afk.phases.run_pr_finish import RunPrFinish
from afk.writer import Writer
from tests.agent_output import make_pr_run_output
from tests.finish_context import (
    BLOCK,
    RELEASE,
    RUN_URL,
    SEP,
    UNBLOCK,
    make_failure_report,
    make_needs_context,
)
from tests.test_doubles import GhSpy, GitSpy, read_outputs

RUN = AfkRun(number=12, comment_id=555, url=RUN_URL)


class TestPlan:
    def test_refuses_with_the_check_jobs_reason_then_reacts_confused(self) -> None:
        refused = RunPrFinish.parse(
            make_needs_context(
                "implement", check={"refusal": "Refused."}, agent_result="skipped"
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
        output = make_pr_run_output(follow_ups=[follow_up])
        del output["thread_replies"]
        context = make_needs_context(
            "implement", agent={"agent-output": json.dumps(output)}
        )
        context["publish"]["result"] = "failure"

        assert plan(RUN, RunPrFinish.parse(context), FailedStep("publish")) == [
            BLOCK,
            make_failure_report(
                "The AFK run on this PR failed", "`publish` failed.", "/afk implement"
            ),
            RELEASE,
            React(comment_id=555, content="confused"),
        ]

    def test_clears_afk_blocked_then_reacts_rocket_after_its_work(self) -> None:
        assert plan(RUN, RunPrFinish.parse(make_needs_context("implement")), None) == [
            UNBLOCK,
            RELEASE,
            React(comment_id=555, content="rocket"),
        ]

    def test_comments_the_follow_ups_already_covered_on_the_pr(self) -> None:
        output = make_pr_run_output(
            already_covered=[
                {"problem": "The camera\n   breaks.", "covered_by": 30},
                {"problem": "The drive stalls.", "covered_by": 31},
            ]
        )
        finished = RunPrFinish.parse(
            make_needs_context("implement", agent={"agent-output": json.dumps(output)})
        )

        assert plan(RUN, finished, None) == [
            Comment(
                number=12,
                body="Follow-ups this AFK run found are already covered.\n\n"
                "## Follow-ups already covered\n\n"
                "- The camera breaks. Covered by #30.\n"
                "- The drive stalls. Covered by #31.",
            ),
            UNBLOCK,
            RELEASE,
            React(comment_id=555, content="rocket"),
        ]

    def test_reports_a_failed_implement_job_then_reacts_confused(self) -> None:
        failed = RunPrFinish.parse(
            make_needs_context(
                "implement",
                agent={"agent-error": "Out of turns."},
                agent_result="failure",
            )
        )

        assert plan(RUN, failed, FailedStep(f"implement{SEP}Run the agent")) == [
            BLOCK,
            make_failure_report(
                "The AFK run on this PR failed",
                f"`implement{SEP}Run the agent` failed. "
                "The agent reported: Out of turns.",
            ),
            RELEASE,
            React(comment_id=555, content="confused"),
        ]


class TestRun:
    def test_reports_the_plan_in_a_dry_run(self, tmp_path: Path) -> None:
        gh, git = GhSpy(), GitSpy()
        env = {
            "AFK_APP_TOKEN": "app-token",
            "GH_REPO": "owner/repo",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "99",
            "AFK_TICKET": "12",
            "AFK_NEEDS": json.dumps(make_needs_context("implement")),
            "AFK_DRY_RUN": "true",
        }
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        run_pr_finish.run(gh, env, writer)
        writer.report()

        assert json.loads(read_outputs(output)["effects"]) == [
            {"type": "EditLabels", "number": 12, "add": [], "remove": ["afk:blocked"]},
            {
                "type": "EditLabels",
                "number": 12,
                "add": [],
                "remove": ["afk:in-progress"],
            },
        ]
