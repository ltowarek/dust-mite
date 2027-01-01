"""Guards what publishes an agent's work on a ticket, or hands the ticket on."""

from dataclasses import replace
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
from afk.ticket_publish import PublishedAfkRun, open_pull_request, plan
from tests.agent_output import PR_BODY, RENDERED_PR_BODY, make_output

RUN = PublishedAfkRun(
    repository="owner/repo",
    ticket=7,
    worked_ticket=8,
    branch="afk/issue-7-100",
    last_run=True,
    url="https://github.com/owner/repo/actions/runs/100",
)


RUN_LINK = "[AFK run](https://github.com/owner/repo/actions/runs/100)\n"
PUSH = PushBranch(repository="owner/repo", branch="afk/issue-7-100")
PR_TEXT = f"Closes #7\n\n{RENDERED_PR_BODY}\n\n{RUN_LINK}"
CREATE_PR = CreatePullRequest(
    branch="afk/issue-7-100", title="feat: add a thing", body=PR_TEXT
)
READY = MarkPullRequestReady(branch="afk/issue-7-100")
TRIAGE = EditLabels(number=8, add=("needs-triage",), remove=("ready-for-agent",))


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
                "already_covered": [{"problem": "The log is noisy.", "covered_by": 12}],
            }

            assert plan(output, RUN, open_pr=None) == [
                EditLabels(number=8, add=("needs-car:copper",)),
                Comment(
                    number=8,
                    body="Finding the fix needs the car, so this AFK run pushed "
                    "nothing.\n\n**Reason:** The motor stalls only on the car.\n\n"
                    "## Follow-ups already covered\n\n"
                    "- The log is noisy. Covered by #12.",
                ),
            ]

        def test_comments_no_reason_when_the_agent_gives_none(self) -> None:
            output = {"outcome": "needs_car", "needs_dut_run": False}

            assert plan(output, RUN, open_pr=None) == [
                EditLabels(number=8, add=("needs-car:",)),
                Comment(
                    number=8,
                    body="Finding the fix needs the car, so this AFK run pushed "
                    "nothing.",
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
                    body="Spec gap found by an AFK agent session while working "
                    "this ticket.\n\nWhich port?",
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
                    body="Spec gap found by an AFK agent session while working "
                    "this ticket.",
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
                    body="Spec gap found by an AFK agent session while working "
                    "this ticket.\n\nWhich port?\n\n## Follow-ups already covered\n\n"
                    "- The log is noisy. Covered by #12.\n"
                    "- The test is slow. Covered by #13.",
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
