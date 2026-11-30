"""Guards what an AFK run publishes from the agent's structured output."""

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from afk.effects import (
    Comment,
    CreatePullRequest,
    EditLabels,
    EditPullRequest,
    EditPullRequestLabels,
    Effect,
    MarkPullRequestReady,
    PushBranch,
)
from afk.phases import run_publish
from afk.phases.run_publish import PublishedAfkRun, open_pull_request, plan
from afk.writer import Writer
from tests.test_doubles import GhSpy, GitSpy, read_outputs

RUN = PublishedAfkRun(
    repository="owner/repo",
    ticket=7,
    worked_ticket=8,
    branch="afk/issue-7-100",
    last_run=True,
    url="https://github.com/owner/repo/actions/runs/100",
)


PR_BODY = {
    "summary": "Adds a thing.",
    "evidence": {"before": "No thing.", "after": "A thing."},
    "merge_danger": {"door": "two-way", "blast_radius": "tiny"},
}

RENDERED_PR_BODY = (
    "## Summary\n\nAdds a thing.\n\n"
    "## Evidence\n\n**Before:** No thing.\n\n**After:** A thing.\n\n"
    "## Merge Danger\n\n**Door:** two-way\n\n**Blast Radius:** tiny"
)


RUN_LINK = "[AFK run](https://github.com/owner/repo/actions/runs/100)\n"
PUSH = PushBranch(repository="owner/repo", branch="afk/issue-7-100")
PR_TEXT = f"Closes #7\n\n{RENDERED_PR_BODY}\n\n{RUN_LINK}"
CREATE_PR = CreatePullRequest(
    branch="afk/issue-7-100", title="feat: add a thing", body=PR_TEXT
)
READY = MarkPullRequestReady(branch="afk/issue-7-100")
TRIAGE = EditLabels(number=8, add=("needs-triage",), remove=("ready-for-agent",))


def make_output(**fields: object) -> dict[str, Any]:
    return {
        "outcome": "done",
        "pr_title": "feat: add a thing",
        "pr_body": PR_BODY,
        "needs_dut_run": False,
        **fields,
    }


class TestPlan:
    class TestDone:
        def test_pushes_the_branch_and_opens_a_draft_pr_that_closes_the_ticket(
            self,
        ) -> None:
            effects = plan(make_output(), RUN, open_pr=None)

            assert effects == [PUSH, CREATE_PR, READY]

        def test_gives_an_open_pr_the_agent_s_title_and_body_on_the_last_run(
            self,
        ) -> None:
            effects = plan(
                make_output(), RUN, open_pr="https://github.com/owner/repo/pull/9"
            )

            assert effects == [
                PUSH,
                EditPullRequest(
                    branch="afk/issue-7-100", title="feat: add a thing", body=PR_TEXT
                ),
                READY,
            ]

        def test_writes_each_merge_danger_note_under_its_line(self) -> None:
            merge_danger = {
                "door": "one-way",
                "door_note": "Drops a table.",
                "blast_radius": "data",
                "blast_radius_note": "Old rows are lost.",
            }
            output = make_output(pr_body={**PR_BODY, "merge_danger": merge_danger})

            effects = plan(output, RUN, open_pr=None)

            assert effects == [
                PUSH,
                CreatePullRequest(
                    branch="afk/issue-7-100",
                    title="feat: add a thing",
                    body="Closes #7\n\n## Summary\n\nAdds a thing.\n\n"
                    "## Evidence\n\n**Before:** No thing.\n\n**After:** A thing.\n\n"
                    "## Merge Danger\n\n**Door:** one-way\n\nDrops a table.\n\n"
                    f"**Blast Radius:** data\n\nOld rows are lost.\n\n{RUN_LINK}",
                ),
                READY,
            ]

        def test_leaves_an_open_pr_as_it_is_before_the_last_run(self) -> None:
            effects = plan(
                make_output(),
                replace(RUN, last_run=False),
                open_pr="https://github.com/owner/repo/pull/9",
            )

            assert effects == [PUSH]

        @pytest.mark.parametrize(
            ("output", "last"),
            [
                pytest.param(
                    make_output(),
                    READY,
                    id="marks the PR ready when it needs no DUT run",
                ),
                pytest.param(
                    make_output(needs_dut_run=True, car_variant="copper"),
                    EditPullRequestLabels(
                        branch="afk/issue-7-100", add=("needs-car:copper",)
                    ),
                    id="labels the PR for the car when it needs a DUT run",
                ),
            ],
        )
        def test_hands_the_pr_on_after_the_last_run(
            self, output: dict[str, Any], last: Effect
        ) -> None:
            assert plan(output, RUN, open_pr=None) == [PUSH, CREATE_PR, last]

        def test_leaves_a_new_pr_a_draft_before_the_last_run(self) -> None:
            effects = plan(make_output(), replace(RUN, last_run=False), open_pr=None)

            assert effects == [PUSH, CREATE_PR]

    class TestNeedsCar:
        def test_labels_the_worked_ticket_for_the_car_and_comments_the_reason(
            self,
        ) -> None:
            output = {
                "outcome": "needs_car",
                "needs_dut_run": False,
                "car_variant": "copper",
                "needs_car_reason": "The motor stalls only on the car.",
            }

            assert plan(output, RUN, open_pr=None) == [
                EditLabels(number=8, add=("needs-car:copper",)),
                Comment(
                    number=8,
                    body="Finding the fix needs the car, so this AFK run pushed "
                    "nothing.\n\n**Reason:** The motor stalls only on the car."
                    "\n\n**Run:** https://github.com/owner/repo/actions/runs/100\n",
                ),
            ]

        def test_comments_an_empty_reason_when_the_agent_gives_none(self) -> None:
            output = {"outcome": "needs_car", "needs_dut_run": False}

            assert plan(output, RUN, open_pr=None) == [
                EditLabels(number=8, add=("needs-car:",)),
                Comment(
                    number=8,
                    body="Finding the fix needs the car, so this AFK run pushed "
                    "nothing.\n\n**Reason:** \n\n"
                    "**Run:** https://github.com/owner/repo/actions/runs/100\n",
                ),
            ]

    class TestSpecGap:
        def test_hands_the_worked_ticket_back_to_triage_with_the_gaps(self) -> None:
            output = {
                "outcome": "spec_gap",
                "needs_dut_run": False,
                "spec_gaps": "Which port?",
            }

            assert plan(output, RUN, open_pr=None) == [
                TRIAGE,
                Comment(
                    number=8,
                    body="> *Spec gap found by an AFK agent session while working "
                    "this ticket.* ([run](https://github.com/owner/repo/actions/runs"
                    "/100))\n\nWhich port?\n",
                ),
            ]

        def test_hands_back_without_gaps_or_follow_ups_when_the_agent_gives_none(
            self,
        ) -> None:
            output = {
                "outcome": "spec_gap",
                "needs_dut_run": False,
                "already_covered": None,
            }

            assert plan(output, RUN, open_pr=None) == [
                TRIAGE,
                Comment(
                    number=8,
                    body="> *Spec gap found by an AFK agent session while working "
                    "this ticket.* ([run](https://github.com/owner/repo/actions/runs"
                    "/100))\n\n\n",
                ),
            ]

        def test_lists_the_follow_ups_already_covered_on_one_line_each(
            self,
        ) -> None:
            output = {
                "outcome": "spec_gap",
                "needs_dut_run": False,
                "spec_gaps": "Which port?",
                "already_covered": [
                    {"problem": "The log\n   is noisy.", "covered_by": 12},
                    {"problem": "The test is slow.", "covered_by": 13},
                ],
            }

            assert plan(output, RUN, open_pr=None) == [
                TRIAGE,
                Comment(
                    number=8,
                    body="> *Spec gap found by an AFK agent session while working "
                    "this ticket.* ([run](https://github.com/owner/repo/actions/runs"
                    "/100))\n\nWhich port?\n\n## Follow-ups already covered\n\n"
                    "- The log is noisy. Covered by #12.\n"
                    "- The test is slow. Covered by #13.\n",
                ),
            ]


PR_URL = "https://github.com/owner/repo/pull/9"


class TestOpenPullRequest:
    @pytest.mark.parametrize(
        ("response", "expected"),
        [
            pytest.param([{"url": PR_URL}], PR_URL, id="reads the open PR's URL"),
            pytest.param([], None, id="reads no PR when the branch has none"),
        ],
    )
    def test_reads_the_branch_s_open_pr(
        self, response: list[dict[str, Any]], expected: str | None
    ) -> None:
        assert open_pull_request(response) == expected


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
