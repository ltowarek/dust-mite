"""Guards the last writes of an AFK run on a ticket, and its release after a failure."""

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from afk.effects import (
    CloseIssue,
    Comment,
    CommentPullRequest,
    CreateIssue,
    DispatchWorkflow,
    EditLabels,
    Effect,
    React,
    Unreact,
)
from afk.finish import AfkRun, FailedStep, plan, plan_failure
from afk.phases import run_finish
from afk.phases.run_finish import RunFinish
from afk.writer import Writer
from tests.agent_output import make_outcome_output, make_output
from tests.finish_context import (
    BLOCK,
    RELEASE,
    RUN_LINE,
    RUN_URL,
    SEP,
    UNBLOCK,
    make_failure_report,
    make_needs_context,
    make_posted_body,
)
from tests.test_doubles import GhCall, GhSpy, GitSpy, read_outputs

RUN = AfkRun(number=12, comment_id=None, url=RUN_URL)
BRANCH = "afk/issue-12-99"
SPEC_RUN = {"spec": "true", "child-ticket": "14"}
DONE = {
    "outcome": "done",
    "pr-url": "https://github.com/owner/repo/pull/40",
    "sha": "abc123",
}
ROCKET = React(comment_id=555, content="rocket")
CONFUSED = React(comment_id=555, content="confused")
UNREACT_EYES = Unreact(comment_id=555, reaction_id=31)


def make_spec_stop(reason: str) -> Comment:
    return Comment(
        number=12,
        body="AFK spec implementation stopped at child ticket #14.\n\n"
        f"**Reason:** {reason}\n\n"
        "Comment `/afk implement` to resume it.",
    )


def make_run_finish(
    check: dict[str, str] | None = None,
    implement: dict[str, str] | None = None,
    publish: dict[str, str] | None = None,
    check_result: str = "success",
    implement_result: str = "success",
) -> RunFinish:
    context = make_needs_context(
        "implement", check, implement, publish, implement_result
    )
    context["check"]["result"] = check_result
    return RunFinish.parse(context)


class TestPlan:
    def test_refuses_with_the_check_jobs_reason_then_releases(self) -> None:
        refused = make_run_finish(
            check={"refusal": "Refused."}, implement_result="skipped"
        )

        assert plan(RUN, refused, None) == [
            Comment(number=12, body="Refused."),
            RELEASE,
        ]

    def test_labels_a_blocked_refusal_afk_blocked_before_commenting(self) -> None:
        refused = make_run_finish(
            check={"refusal": "Refused.", "block": "true"}, implement_result="skipped"
        )

        assert plan(RUN, refused, None) == [
            BLOCK,
            Comment(number=12, body="Refused."),
            RELEASE,
        ]

    def test_clears_afk_blocked_then_releases_after_its_work(self) -> None:
        assert plan(RUN, make_run_finish(publish=DONE), None) == [UNBLOCK, RELEASE]

    @pytest.mark.parametrize(
        ("finished", "effects"),
        [
            pytest.param(
                make_run_finish(publish=DONE),
                [UNBLOCK, RELEASE, ROCKET],
                id="rocket when done",
            ),
            pytest.param(
                make_run_finish(
                    check={"refusal": "Refused."}, implement_result="skipped"
                ),
                [Comment(number=12, body="Refused."), RELEASE, CONFUSED],
                id="confused when refused",
            ),
            pytest.param(
                make_run_finish(publish={"outcome": "spec_gap"}),
                [UNBLOCK, RELEASE, CONFUSED],
                id="confused at a spec gap",
            ),
            pytest.param(
                make_run_finish(publish={"outcome": "needs_car"}),
                [UNBLOCK, RELEASE, CONFUSED],
                id="confused when the fix needs the car",
            ),
            pytest.param(
                make_run_finish(implement_result="failure"),
                [
                    BLOCK,
                    make_failure_report("The AFK run failed", "`unknown step` failed."),
                    RELEASE,
                    CONFUSED,
                ],
                id="confused when the implement job failed",
            ),
        ],
    )
    def test_reacts_to_the_afk_command_last(
        self, finished: RunFinish, effects: list[Effect]
    ) -> None:
        assert plan(replace(RUN, comment_id=555), finished, None) == effects

    def test_removes_the_app_s_eyes_after_its_end_reaction(self) -> None:
        effects = plan(
            replace(RUN, comment_id=555, eyes_reaction_id=31),
            make_run_finish(publish=DONE),
            None,
        )

        assert effects == [UNBLOCK, RELEASE, ROCKET, UNREACT_EYES]

    @pytest.mark.parametrize(
        ("check", "worked", "then"),
        [
            pytest.param({}, 12, [UNBLOCK, RELEASE], id="on the ticket"),
            pytest.param(
                SPEC_RUN,
                14,
                [
                    UNBLOCK,
                    BLOCK,
                    make_spec_stop("It has a spec gap, whose questions are on it."),
                    RELEASE,
                ],
                id="on a spec's child ticket",
            ),
        ],
    )
    def test_files_each_follow_up_ticket_from_the_worked_ticket(
        self, check: dict[str, str], worked: int, then: list[Effect]
    ) -> None:
        output = {
            **make_outcome_output("spec_gap", spec_gaps="Which port?"),
            "follow_ups": [
                {
                    "title": "Fix the camera",
                    "type": "bug",
                    "components": ["camera", "web"],
                    "body": "It breaks.",
                },
                {
                    "title": "Document the drive",
                    "type": "documentation",
                    "components": ["drive"],
                    "body": "It is undocumented.",
                },
            ],
        }
        finished = make_run_finish(
            check=check,
            implement={"agent-output": json.dumps(output)},
            publish={"outcome": "spec_gap"},
        )

        effects = plan(RUN, finished, None)

        header = (
            f"> *Follow-up ticket filed by an AFK agent session while working "
            f"#{worked}.* ([run]({RUN_URL}))\n\n"
        )
        assert effects == [
            CreateIssue(
                title="Fix the camera",
                body=f"{header}It breaks.\n",
                labels=("needs-triage", "source:follow-up", "bug", "camera", "web"),
            ),
            CreateIssue(
                title="Document the drive",
                body=f"{header}It is undocumented.\n",
                labels=("needs-triage", "source:follow-up", "documentation", "drive"),
            ),
            *then,
        ]

    def test_comments_the_follow_ups_already_covered_on_its_branch_s_pr(
        self,
    ) -> None:
        output = {
            **make_output(),
            "already_covered": [
                {"problem": "The camera\n   breaks.", "covered_by": 30},
                {"problem": "The drive stalls.", "covered_by": 31},
            ],
        }
        finished = make_run_finish(
            check={"branch": BRANCH},
            implement={"agent-output": json.dumps(output)},
            publish=DONE,
        )

        assert plan(RUN, finished, None) == [
            CommentPullRequest(
                branch=BRANCH,
                body="Follow-ups this AFK run found are already covered.\n\n"
                "## Follow-ups already covered\n\n"
                "- The camera breaks. Covered by #30.\n"
                "- The drive stalls. Covered by #31.",
            ),
            UNBLOCK,
            RELEASE,
        ]

    @pytest.mark.parametrize(
        ("implement", "publish"),
        [
            pytest.param(
                {"agent-output": json.dumps(make_output())},
                DONE,
                id="without follow-ups already covered",
            ),
            pytest.param(
                {
                    "agent-output": json.dumps(
                        {
                            **make_outcome_output("spec_gap", spec_gaps="?"),
                            "already_covered": [{"problem": "X.", "covered_by": 30}],
                        }
                    ),
                },
                {"outcome": "spec_gap"},
                id="without a PR",
            ),
        ],
    )
    def test_comments_nothing_on_a_pr(
        self, implement: dict[str, str], publish: dict[str, str]
    ) -> None:
        finished = make_run_finish(implement=implement, publish=publish)

        assert plan(RUN, finished, None) == [UNBLOCK, RELEASE]

    def test_closes_the_spec_s_child_ticket_with_the_pushed_commit(self) -> None:
        finished = make_run_finish(check={**SPEC_RUN, "last-run": "true"}, publish=DONE)

        assert plan(RUN, finished, None) == [
            CloseIssue(number=14, comment="Implemented in abc123"),
            UNBLOCK,
            RELEASE,
        ]

    @pytest.mark.parametrize(
        ("publish", "reason"),
        [
            pytest.param(
                {"outcome": "spec_gap"},
                "It has a spec gap, whose questions are on it.",
                id="at a spec gap",
            ),
            pytest.param(
                {"outcome": "needs_car", "needs-car-reason": "Only the car shows it."},
                "Finding the fix needs the car: Only the car shows it.",
                id="when the fix needs the car",
            ),
        ],
    )
    def test_stops_the_spec_s_implementation(
        self, publish: dict[str, str], reason: str
    ) -> None:
        assert plan(RUN, make_run_finish(check=SPEC_RUN, publish=publish), None) == [
            UNBLOCK,
            BLOCK,
            make_spec_stop(reason),
            RELEASE,
        ]

    @pytest.mark.parametrize(
        ("failed", "step", "effects"),
        [
            pytest.param(
                make_run_finish(implement_result="failure"),
                FailedStep(f"implement{SEP}Run the AFK agent session"),
                [
                    BLOCK,
                    make_failure_report(
                        "The AFK run failed",
                        f"`implement{SEP}Run the AFK agent session` failed.",
                    ),
                    RELEASE,
                ],
                id="names the failed step",
            ),
            pytest.param(
                make_run_finish(
                    implement={"agent-error": "Out of turns."},
                    implement_result="failure",
                ),
                FailedStep(f"implement{SEP}Run the AFK agent session"),
                [
                    BLOCK,
                    make_failure_report(
                        "The AFK run failed",
                        f"`implement{SEP}Run the AFK agent session` failed. "
                        "The agent reported: Out of turns.",
                    ),
                    RELEASE,
                ],
                id="adds the agent's error",
            ),
            pytest.param(
                make_run_finish(implement_result="failure"),
                FailedStep(
                    f"implement{SEP}Run the AFK agent session",
                    errors=("Action failed.\n\nAdd the bot.", "Disk full."),
                ),
                [
                    BLOCK,
                    make_failure_report(
                        "The AFK run failed",
                        f"`implement{SEP}Run the AFK agent session` failed. "
                        "Its job reported:\n\n> Action failed.\n>\n> Add the bot."
                        "\n\n> Disk full.",
                    ),
                    RELEASE,
                ],
                id="quotes each error that its job reported",
            ),
            pytest.param(
                make_run_finish(
                    implement={"agent-error": "Out of turns."},
                    implement_result="failure",
                ),
                FailedStep(
                    f"implement{SEP}Run the AFK agent session",
                    errors=("Out of turns.",),
                ),
                [
                    BLOCK,
                    make_failure_report(
                        "The AFK run failed",
                        f"`implement{SEP}Run the AFK agent session` failed. "
                        "The agent reported: Out of turns.",
                    ),
                    RELEASE,
                ],
                id="leaves out a job error that repeats the agent's error",
            ),
            pytest.param(
                make_run_finish(implement_result="failure"),
                None,
                [
                    BLOCK,
                    make_failure_report("The AFK run failed", "`unknown step` failed."),
                    RELEASE,
                ],
                id="names an unknown step when no step failed",
            ),
            pytest.param(
                make_run_finish(check=SPEC_RUN, implement_result="failure"),
                FailedStep(f"implement{SEP}Run the AFK agent session"),
                [
                    BLOCK,
                    make_failure_report(
                        "The AFK run failed on child ticket #14",
                        f"`implement{SEP}Run the AFK agent session` failed.",
                    ),
                    RELEASE,
                ],
                id="names the spec's child ticket",
            ),
        ],
    )
    def test_reports_a_failed_job_then_releases(
        self, failed: RunFinish, step: FailedStep | None, effects: list[Effect]
    ) -> None:
        assert plan(RUN, failed, step) == effects

    def test_files_nothing_from_an_invalid_output_and_releases_the_ticket(self) -> None:
        follow_up = {
            "title": "",
            "type": "bug",
            "components": ["camera"],
            "body": "It breaks.",
        }
        output = {**make_output(), "follow_ups": [follow_up]}
        context = make_needs_context(
            "implement", agent={"agent-output": json.dumps(output)}
        )
        context["publish"]["result"] = "failure"
        step = FailedStep("publish", errors=("Refused to publish: No title.",))

        assert plan(RUN, RunFinish.parse(context), step) == [
            BLOCK,
            make_failure_report(
                "The AFK run failed",
                "`publish` failed. Its job reported:\n\n"
                "> Refused to publish: No title.",
            ),
            RELEASE,
        ]

    def test_reports_a_cancelled_check_job(self) -> None:
        cancelled = make_run_finish(
            check_result="cancelled", implement_result="skipped"
        )

        assert plan(RUN, cancelled, FailedStep("check")) == [
            BLOCK,
            make_failure_report("The AFK run failed", "`check` failed."),
            RELEASE,
        ]

    def test_queues_the_spec_with_the_afk_command_in_a_marker(self) -> None:
        queued = make_run_finish(check={"queue": "true"}, implement_result="skipped")

        assert plan(
            replace(RUN, comment_id=555, eyes_reaction_id=31), queued, None
        ) == [
            EditLabels(number=12, add=("afk:queued",)),
            Comment(
                number=12,
                body="Queued (`afk:queued`) until one of its child tickets is "
                "unblocked.\n\n<!-- afk-command: 555 -->",
            ),
            RELEASE,
        ]

    @pytest.mark.parametrize(
        ("comment_id", "inputs"),
        [
            pytest.param(
                555,
                {"number": "12", "comment-id": "555"},
                id="passing on the AFK command",
            ),
            pytest.param(None, {"number": "12"}, id="without an AFK command"),
        ],
    )
    def test_dispatches_the_spec_s_next_run_and_keeps_it_in_progress(
        self, comment_id: int | None, inputs: dict[str, str]
    ) -> None:
        continued = make_run_finish(
            check={**SPEC_RUN, "last-run": "false"}, publish=DONE
        )

        run = replace(RUN, comment_id=comment_id, eyes_reaction_id=31)

        assert plan(run, continued, None) == [
            CloseIssue(number=14, comment="Implemented in abc123"),
            UNBLOCK,
            DispatchWorkflow(workflow="afk-run.yml", inputs=inputs),
        ]


class TestRunFinish:
    class TestParse:
        def test_reads_the_outcome_the_pr_and_the_head_from_the_publish_job(
            self,
        ) -> None:
            context = make_needs_context(
                "implement",
                publish={
                    "outcome": "done",
                    "pr-url": "https://github.com/owner/repo/pull/40",
                    "sha": "abc123",
                    "needs-car-reason": "",
                },
            )

            parsed = RunFinish.parse(context)

            assert (parsed.outcome, parsed.pr_url, parsed.sha) == (
                "done",
                "https://github.com/owner/repo/pull/40",
                "abc123",
            )


class TestPlanFailure:
    def test_reports_the_failed_write_then_releases_the_ticket(self) -> None:
        effects = plan_failure(
            replace(RUN, comment_id=555), make_run_finish(publish=DONE), "CloseIssue"
        )

        assert effects == [
            BLOCK,
            make_failure_report(
                "The AFK run failed", f"`finish{SEP}CloseIssue` failed."
            ),
            RELEASE,
            CONFUSED,
        ]

    def test_removes_the_app_s_eyes_after_reacting_confused(self) -> None:
        effects = plan_failure(
            replace(RUN, comment_id=555, eyes_reaction_id=31),
            make_run_finish(publish=DONE),
            "CloseIssue",
        )

        assert effects == [
            BLOCK,
            make_failure_report(
                "The AFK run failed", f"`finish{SEP}CloseIssue` failed."
            ),
            RELEASE,
            CONFUSED,
            UNREACT_EYES,
        ]

    def test_names_the_spec_s_child_ticket_and_the_agent_s_error(self) -> None:
        failed = make_run_finish(
            check=SPEC_RUN, implement={"agent-error": "Oops."}, publish=DONE
        )

        assert plan_failure(RUN, failed, "CloseIssue") == [
            BLOCK,
            make_failure_report(
                "The AFK run failed on child ticket #14",
                f"`finish{SEP}CloseIssue` failed. The agent reported: Oops.",
            ),
            RELEASE,
        ]


FAILED_STEP_READ = (
    "api",
    "repos/owner/repo/actions/runs/99/attempts/1/jobs?per_page=100",
)
JOB_ERRORS_READ = ("api", "repos/owner/repo/check-runs/7/annotations?per_page=100")
ENV = {
    "AFK_APP_TOKEN": "app-token",
    "AFK_WORKFLOW_TOKEN": "workflow-token",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
    "GITHUB_RUN_ATTEMPT": "1",
    "AFK_TICKET": "12",
    "AFK_COMMENT_ID": "",
    "AFK_BOT_ID": "900",
}
EYES_READ = (
    "api",
    "repos/owner/repo/issues/comments/555/reactions?content=eyes&per_page=100",
)


UNBLOCK_JSON = {
    "type": "EditLabels",
    "number": 12,
    "add": [],
    "remove": ["afk:blocked"],
}
RELEASE_JSON = {
    "type": "EditLabels",
    "number": 12,
    "add": [],
    "remove": ["afk:in-progress"],
}


def make_env(finished: dict[str, Any], *, dry_run: bool = False) -> dict[str, str]:
    return {
        **ENV,
        "AFK_NEEDS": json.dumps(finished),
        "AFK_DRY_RUN": "true" if dry_run else "false",
    }


def written(effects: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = json.loads(effects)
    return result


def make_gh_call(*args: str) -> GhCall:
    return GhCall(list(args), "app-token", "owner/repo")


def make_failed_job() -> dict[str, Any]:
    return {
        "id": 7,
        "name": "implement",
        "conclusion": "failure",
        "steps": [{"name": "Agent", "conclusion": "failure"}],
    }


class TestRun:
    def test_reports_the_plan_in_a_dry_run_and_reads_nothing(
        self, tmp_path: Path
    ) -> None:
        gh, git = GhSpy(), GitSpy()
        env = make_env(make_needs_context("implement", publish=DONE), dry_run=True)
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        run_finish.run(gh, env, writer)
        writer.report()

        assert (gh.calls, written(read_outputs(output)["effects"])) == (
            [],
            [UNBLOCK_JSON, RELEASE_JSON],
        )

    def test_reads_the_failed_step_and_its_job_s_errors_with_the_workflow_token(
        self, tmp_path: Path
    ) -> None:
        annotations = [
            {"annotation_level": "failure", "message": "Add the bot."},
            {
                "annotation_level": "failure",
                "message": "Process completed with exit code 1.",
            },
        ]
        gh = GhSpy(
            {
                FAILED_STEP_READ: json.dumps({"jobs": [make_failed_job()]}),
                JOB_ERRORS_READ: json.dumps(annotations),
            }
        )
        git = GitSpy()
        env = make_env(
            make_needs_context("implement", agent_result="failure"), dry_run=True
        )
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        run_finish.run(gh, env, writer)
        writer.report()

        report = make_failure_report(
            "The AFK run failed",
            f"`implement{SEP}Agent` failed. Its job reported:\n\n> Add the bot.",
        )
        assert (
            {call.token for call in gh.calls},
            written(read_outputs(output)["effects"]),
        ) == (
            {"workflow-token"},
            [
                {
                    "type": "EditLabels",
                    "number": 12,
                    "add": ["afk:blocked"],
                    "remove": [],
                },
                {
                    "type": "Comment",
                    "number": 12,
                    "body": make_posted_body(report),
                },
                RELEASE_JSON,
            ],
        )

    def test_reads_the_app_s_eyes_on_the_afk_command_with_the_app_s_token(
        self, tmp_path: Path
    ) -> None:
        eyes = [{"id": 30, "user": {"id": 1}}, {"id": 31, "user": {"id": 900}}]
        gh, git = GhSpy({EYES_READ: json.dumps(eyes)}), GitSpy()
        env = {
            **make_env(make_needs_context("implement", publish=DONE), dry_run=True),
            "AFK_COMMENT_ID": "555",
        }
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        run_finish.run(gh, env, writer)
        writer.report()

        assert (
            {call.token for call in gh.calls},
            written(read_outputs(output)["effects"]),
        ) == (
            {"app-token"},
            [
                UNBLOCK_JSON,
                RELEASE_JSON,
                {"type": "React", "comment_id": 555, "content": "rocket"},
                {"type": "Unreact", "comment_id": 555, "reaction_id": 31},
            ],
        )

    def test_reports_and_releases_after_a_failed_write_then_fails(
        self, tmp_path: Path
    ) -> None:
        close = (
            "issue",
            "close",
            "14",
            "--comment",
            f"Implemented in abc123{RUN_LINE}",
        )
        gh, git = GhSpy(failing=close), GitSpy()
        env = make_env(
            make_needs_context(
                "implement", check={**SPEC_RUN, "last-run": "true"}, publish=DONE
            )
        )

        with pytest.raises(subprocess.CalledProcessError):
            run_finish.run(gh, env, Writer(gh, git, env, tmp_path / "output"))

        assert gh.calls == [
            make_gh_call(*close),
            make_gh_call("issue", "edit", "12", "--add-label", "afk:blocked"),
            make_gh_call(
                "issue",
                "comment",
                "12",
                "--body",
                make_posted_body(
                    make_failure_report(
                        "The AFK run failed on child ticket #14",
                        f"`finish{SEP}CloseIssue` failed.",
                    )
                ),
            ),
            make_gh_call("issue", "edit", "12", "--remove-label", "afk:in-progress"),
        ]

    def test_reports_and_releases_after_a_failed_read_then_fails(
        self, tmp_path: Path
    ) -> None:
        gh, git = GhSpy(failing=("api",)), GitSpy()
        env = make_env(
            make_needs_context("implement", agent_result="failure"), dry_run=True
        )
        output = tmp_path / "output"
        writer = Writer(gh, git, env, output)

        with pytest.raises(subprocess.CalledProcessError):
            run_finish.run(gh, env, writer)
        writer.report()

        report = make_failure_report(
            "The AFK run failed", f"`finish{SEP}Read the failed step` failed."
        )
        assert written(read_outputs(output)["effects"]) == [
            {"type": "EditLabels", "number": 12, "add": ["afk:blocked"], "remove": []},
            {"type": "Comment", "number": 12, "body": make_posted_body(report)},
            RELEASE_JSON,
        ]
