"""Guards how a car agent session finds and fixes a needs-car ticket on the car."""

import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from afk.car_agent_session.target import Plan, Received
from afk.car_agent_session.ticket import WorkedTicket, choose, plan
from afk.effects import (
    CloseIssue,
    Comment,
    CommentPullRequest,
    CreateIssue,
    CreatePullRequest,
    EditLabels,
    EditPullRequest,
    EditPullRequestLabels,
    Effect,
    MarkPullRequestReady,
    PushBranch,
)
from afk.pr_check import Refusal
from afk.ticket_check import Ticket, TicketReads
from tests.agent_output import PR_BODY, RENDERED_PR_BODY
from tests.car_agent_session_context import (
    FAIL,
    FIX,
    HEAD,
    ISSUE,
    NEEDS_CAR,
    NOW,
    PASS,
    REPOSITORY,
    TIP,
    Car,
    as_json,
    make_check_run,
    make_dut_run,
    make_failed_check_run,
    run_session,
    writes,
)
from tests.car_key import CarKey
from tests.test_doubles import AgentLauncherSpy
from tests.tickets import (
    PR_URL,
    URL,
    make_closing_response,
    make_issue,
    make_ticket,
)

READY_LABELS = frozenset({NEEDS_CAR, "ready-for-agent"})
NEW_BRANCH = "car-agent/issue-7-20270102-030405"
SPEC_BRANCH = "agent/prd-3-fix-the-thing"
STANDALONE = WorkedTicket(REPOSITORY, 7, NEW_BRANCH)
CHILD = WorkedTicket(REPOSITORY, 7, SPEC_BRANCH, spec=3, last_run=False)
LAST_CHILD = replace(CHILD, last_run=True)
FIXED = Received(TIP, frozenset({TIP, FIX}))
UNFIXED = Received(HEAD, frozenset())
TITLE = "fix: spin the motor"
RETRY = "Remove `afk:blocked` for a car agent session to take this ticket again."
NOT_FIXED = "The car agent session could not fix this ticket."
PASSED_ON_TIP = make_check_run(TIP, "success", "1 passed", "| car | pass |")
GAPS = "## What the run established\n\n- Facts.\n\n## Spec gaps\n\n1. **Q**"
TRIAGE: list[Effect] = [
    EditLabels(number=7, add=("needs-triage",), remove=("ready-for-agent",)),
    Comment(
        number=7,
        body="Spec gap found by an AFK agent session while working this ticket."
        f"\n\n{GAPS}",
    ),
]


def make_output(
    outcome: str, *runs: Mapping[str, Any], **fields: object
) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "dut_runs": list(runs),
        "follow_ups": [],
        "already_covered": [],
        **fields,
    }


def make_done_output(*runs: Mapping[str, Any]) -> dict[str, Any]:
    return make_output("done", *runs, pr_title=TITLE, pr_body=PR_BODY)


DONE = make_done_output(make_dut_run(TIP, PASS))
BLOCKED = make_output("blocked", reason="The motor never spins.")


def make_pr_body(number: int) -> str:
    return f"Closes #{number}\n\n{RENDERED_PR_BODY}\n"


def make_blocked_effects(summary: str, reason: str) -> list[Effect]:
    """Return the writes that block standalone ticket #7."""
    return [
        EditLabels(number=7, add=("afk:blocked",)),
        Comment(number=7, body=f"{summary}\n\n**Reason:** {reason}\n\n{RETRY}"),
    ]


def make_stopped_effects(
    reason: str, then: str = "Start a car agent session on #7 to resume it."
) -> list[Effect]:
    """Return the writes that stop spec #3 at child ticket #7."""
    return [
        EditLabels(number=3, add=("afk:blocked",)),
        Comment(
            number=3,
            body="AFK spec implementation stopped at child ticket #7.\n\n"
            f"**Reason:** {reason}\n\n{then}",
        ),
    ]


def make_ready_ticket(*extra_labels: str) -> Ticket:
    """Return ticket #7 as a session takes it, with `extra_labels`."""
    return replace(make_ticket(), labels=READY_LABELS | set(extra_labels))


def make_spec(*children: Ticket, labels: Sequence[str] = ()) -> TicketReads:
    return TicketReads(replace(make_ticket(3), labels=frozenset(labels)), children)


CHILD_TICKET_READS = TicketReads(replace(make_ready_ticket(), parent=3))


class TestChoose:
    @pytest.mark.parametrize(
        ("reads", "spec", "reason"),
        [
            pytest.param(
                TicketReads(replace(make_ready_ticket(), open=False)),
                None,
                "this ticket is closed.",
                id="a closed ticket",
            ),
            pytest.param(
                TicketReads(make_ready_ticket(), [make_ticket(8)]),
                None,
                "this ticket is a spec. Name its next child ticket instead.",
                id="a spec",
            ),
            pytest.param(
                TicketReads(
                    replace(make_ticket(), labels=frozenset({"ready-for-agent"}))
                ),
                None,
                "this ticket is not labelled `needs-car:copper`.",
                id="a ticket without needs-car",
            ),
            pytest.param(
                TicketReads(replace(make_ticket(), labels=frozenset({NEEDS_CAR}))),
                None,
                "this ticket is not labelled `ready-for-agent`.",
                id="a ticket without ready-for-agent",
            ),
            pytest.param(
                TicketReads(make_ready_ticket("afk:blocked")),
                None,
                "this ticket is labelled `afk:blocked`.",
                id="a blocked ticket",
            ),
            pytest.param(
                TicketReads(make_ready_ticket("afk:in-progress")),
                None,
                "this ticket is labelled `afk:in-progress`.",
                id="a ticket in progress",
            ),
            pytest.param(
                TicketReads(make_ready_ticket("afk:queued")),
                None,
                "this ticket is labelled `afk:queued`.",
                id="a queued ticket",
            ),
            pytest.param(
                TicketReads(replace(make_ready_ticket(), open_blocking_tickets=1)),
                None,
                "this ticket has an open blocking ticket.",
                id="a ticket with an open blocking ticket",
            ),
            pytest.param(
                TicketReads(
                    make_ready_ticket(), closing_pull_requests=[f"{PR_URL}/20"]
                ),
                None,
                f"PR {PR_URL}/20 already targets this ticket.",
                id="a ticket that an open PR closes",
            ),
            pytest.param(
                CHILD_TICKET_READS,
                make_spec(make_ticket(7), labels=["afk:in-progress"]),
                "its spec #3 is labelled `afk:in-progress`.",
                id="a child ticket of a spec in progress",
            ),
            pytest.param(
                CHILD_TICKET_READS,
                make_spec(make_ticket(7), labels=["afk:queued"]),
                "its spec #3 is labelled `afk:queued`.",
                id="a child ticket of a queued spec",
            ),
            pytest.param(
                CHILD_TICKET_READS,
                make_spec(make_ticket(6), make_ticket(7)),
                "#6 is the next child ticket of its spec #3.",
                id="a child ticket that is not next",
            ),
            pytest.param(
                CHILD_TICKET_READS,
                TicketReads(make_ticket(3, blocked_by=1), [make_ticket(7)]),
                "an AFK run on its spec #3 would be refused.\n\n"
                "Refused to run: this ticket has an open blocking ticket.\n\n"
                "Comment `/afk implement` to queue it until its last blocking "
                "ticket closes.",
                id="a child ticket whose spec an AFK run refuses",
            ),
        ],
    )
    def test_refuses(
        self, reads: TicketReads, spec: TicketReads | None, reason: str
    ) -> None:
        assert choose(REPOSITORY, reads, spec, NOW) == Refusal(reason)

    @pytest.mark.parametrize(
        ("reads", "spec", "ticket"),
        [
            pytest.param(
                TicketReads(make_ready_ticket()),
                None,
                STANDALONE,
                id="a standalone ticket on a new branch named after the time",
            ),
            pytest.param(
                CHILD_TICKET_READS,
                make_spec(
                    make_ticket(6, is_open=False), make_ticket(7), make_ticket(8)
                ),
                CHILD,
                id="a spec's next child ticket on the spec's branch",
            ),
            pytest.param(
                CHILD_TICKET_READS,
                make_spec(make_ticket(7), labels=["afk:blocked"]),
                LAST_CHILD,
                id="the last child ticket of a spec that stopped for the car",
            ),
        ],
    )
    def test_takes(
        self, reads: TicketReads, spec: TicketReads | None, ticket: WorkedTicket
    ) -> None:
        assert choose(REPOSITORY, reads, spec, NOW) == ticket


FOLLOW_UP = CreateIssue(
    title="Flaky motor test",
    body="> *Follow-up ticket filed by an AFK agent session while working #7.*\n\n"
    "It flakes.\n",
    labels=("needs-triage", "source:follow-up", "bug", "drive"),
)
COVERED = (
    "Follow-ups this car agent session found are already covered.\n\n"
    "## Follow-ups already covered\n\n- The LED blinks. Covered by #12."
)


class TestPlan:
    def test_opens_a_ready_pr_that_closes_the_ticket_with_its_dut_runs(self) -> None:
        output = make_done_output(
            make_dut_run(HEAD, FAIL), make_dut_run(FIX, FAIL), make_dut_run(TIP, PASS)
        )

        assert plan(STANDALONE, FIXED, output, None) == Plan(
            PushBranch(repository=REPOSITORY, branch=NEW_BRANCH),
            [
                make_failed_check_run(FIX),
                PASSED_ON_TIP,
                CreatePullRequest(branch=NEW_BRANCH, title=TITLE, body=make_pr_body(7)),
                MarkPullRequestReady(branch=NEW_BRANCH),
            ],
        )

    @pytest.mark.parametrize(
        ("open_pr", "opened"),
        [
            pytest.param(
                None,
                [
                    CreatePullRequest(
                        branch=SPEC_BRANCH, title=TITLE, body=make_pr_body(3)
                    )
                ],
                id="opening the spec's draft PR when it has none",
            ),
            pytest.param(f"{PR_URL}/20", [], id="leaving the spec's open PR as it is"),
        ],
    )
    def test_ends_a_child_ticket_and_asks_to_continue_its_spec(
        self, open_pr: str | None, opened: list[Effect]
    ) -> None:
        assert plan(CHILD, FIXED, DONE, open_pr) == Plan(
            PushBranch(repository=REPOSITORY, branch=SPEC_BRANCH),
            [
                PASSED_ON_TIP,
                *opened,
                CloseIssue(number=7, comment=f"Implemented in {TIP}"),
                EditLabels(number=3, remove=("afk:blocked",)),
                Comment(
                    number=3,
                    body="A car agent session implemented child ticket #7.\n\n"
                    "Comment `/afk implement` to continue with the next child "
                    "ticket.",
                ),
            ],
        )

    def test_finishes_the_spec_s_pr_after_its_last_child_ticket(self) -> None:
        assert plan(LAST_CHILD, FIXED, DONE, f"{PR_URL}/20") == Plan(
            PushBranch(repository=REPOSITORY, branch=SPEC_BRANCH),
            [
                PASSED_ON_TIP,
                EditPullRequestLabels(branch=SPEC_BRANCH, remove=(NEEDS_CAR,)),
                EditPullRequest(branch=SPEC_BRANCH, title=TITLE, body=make_pr_body(3)),
                MarkPullRequestReady(branch=SPEC_BRANCH),
                CloseIssue(number=7, comment=f"Implemented in {TIP}"),
                EditLabels(number=3, remove=("afk:blocked",)),
            ],
        )

    @pytest.mark.parametrize(
        ("received", "output", "reason"),
        [
            pytest.param(
                UNFIXED,
                BLOCKED,
                "The motor never spins.",
                id="gives the agent's reason",
            ),
            pytest.param(
                FIXED,
                {**BLOCKED, "dut_runs": [make_dut_run(HEAD, FAIL)]},
                "The motor never spins. Suites that failed in the last DUT run: car.",
                id="names the suites that failed in the last DUT run",
            ),
            pytest.param(
                UNFIXED,
                make_done_output(make_dut_run(HEAD, PASS)),
                "The agent reported a fix, but it committed nothing.",
                id="refuses a pass without a commit",
            ),
            pytest.param(
                FIXED,
                make_done_output(make_dut_run(FIX, PASS)),
                "The agent reported a pass, but its last DUT run is not on the "
                f"commit it handed over, {TIP}.",
                id="refuses a pass whose last DUT run is not on the tip",
            ),
        ],
    )
    def test_blocks_a_ticket_that_is_not_fixed_without_a_push_or_check_run(
        self, received: Received, output: dict[str, Any], reason: str
    ) -> None:
        assert plan(STANDALONE, received, output, None) == Plan(
            None, make_blocked_effects(NOT_FIXED, reason)
        )

    @pytest.mark.parametrize(
        ("output", "writes", "stopped"),
        [
            pytest.param(
                BLOCKED,
                [],
                make_stopped_effects("The motor never spins."),
                id="that is not fixed",
            ),
            pytest.param(
                make_output("spec_gap", spec_gaps=GAPS),
                TRIAGE,
                make_stopped_effects(
                    "It has a spec gap, whose questions are on it.",
                    "Triage #7, then start a car agent session on it to resume it.",
                ),
                id="that has a spec gap",
            ),
        ],
    )
    def test_stops_the_spec_at_a_child_ticket(
        self, output: dict[str, Any], writes: list[Effect], stopped: list[Effect]
    ) -> None:
        assert plan(CHILD, UNFIXED, output, None) == Plan(None, [*writes, *stopped])

    def test_hands_a_ticket_with_a_spec_gap_to_triage_and_keeps_needs_car(
        self,
    ) -> None:
        output = make_output("spec_gap", spec_gaps=GAPS)

        assert plan(STANDALONE, UNFIXED, output, None) == Plan(None, TRIAGE)

    @pytest.mark.parametrize(
        ("received", "output", "expected"),
        [
            pytest.param(
                FIXED,
                DONE,
                Plan(
                    PushBranch(repository=REPOSITORY, branch=NEW_BRANCH),
                    [
                        PASSED_ON_TIP,
                        CreatePullRequest(
                            branch=NEW_BRANCH, title=TITLE, body=make_pr_body(7)
                        ),
                        MarkPullRequestReady(branch=NEW_BRANCH),
                        FOLLOW_UP,
                        CommentPullRequest(branch=NEW_BRANCH, body=COVERED),
                    ],
                ),
                id="on the PR of a fixed ticket",
            ),
            pytest.param(
                UNFIXED,
                BLOCKED,
                Plan(
                    None,
                    [
                        FOLLOW_UP,
                        Comment(number=7, body=COVERED),
                        *make_blocked_effects(NOT_FIXED, "The motor never spins."),
                    ],
                ),
                id="on a ticket that is not fixed",
            ),
        ],
    )
    def test_files_follow_ups_and_lists_those_covered(
        self, received: Received, output: dict[str, Any], expected: Plan
    ) -> None:
        follow_up = {
            "title": "Flaky motor test",
            "type": "bug",
            "components": ["drive"],
            "body": "It flakes.",
        }
        covered = {"problem": "The LED blinks.", "covered_by": 12}
        reported = {**output, "follow_ups": [follow_up], "already_covered": [covered]}

        assert plan(STANDALONE, received, reported, None) == expected


def make_ref(branch: str, commit: str) -> dict[str, Any]:
    return {"ref": f"refs/heads/{branch}", "object": {"sha": commit}}


def make_refs_read(branch: str) -> tuple[str, ...]:
    return ("api", f"repos/{REPOSITORY}/git/matching-refs/heads/{branch}")


def make_ticket_reads(
    number: int, issue: Mapping[str, Any], children: Sequence[Mapping[str, Any]] = ()
) -> dict[tuple[str, ...], str]:
    """Return what `gh` answers about an issue, its child tickets and its text."""
    endpoint = f"repos/{REPOSITORY}/issues/{number}"
    view = {"title": f"Title {number}", "body": f"Body {number}.", "comments": []}
    return {
        ("api", endpoint): json.dumps(issue),
        ("api", f"{endpoint}/sub_issues?per_page=100"): json.dumps(children),
        ("issue", "view", str(number)): json.dumps(view),
    }


STANDALONE_READS = {
    **make_ticket_reads(7, make_issue(7, labels=sorted(READY_LABELS))),
    ("api", "graphql"): json.dumps(make_closing_response()),
    make_refs_read("main"): json.dumps([make_ref("main", HEAD)]),
    make_refs_read(NEW_BRANCH): "[]",
    ("pr", "list"): "[]",
}
CHILD_READS = {
    **STANDALONE_READS,
    **make_ticket_reads(
        7,
        {
            **make_issue(7, labels=sorted(READY_LABELS)),
            "parent_issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/3",
        },
    ),
    **make_ticket_reads(
        3, make_issue(3, labels=["afk:blocked"]), [make_issue(7), make_issue(8)]
    ),
    make_refs_read(SPEC_BRANCH): json.dumps(
        [make_ref(f"{SPEC_BRANCH}-2", FIX), make_ref(SPEC_BRANCH, HEAD)]
    ),
}


class TestRun:
    def test_works_a_standalone_ticket_between_its_in_progress_labels(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(DONE, committed=True)

        session = run_session(tmp_path, car_key, Car(agent, STANDALONE_READS))

        assert session.effects == as_json(
            [
                EditLabels(number=7, add=("afk:in-progress",)),
                PushBranch(repository=REPOSITORY, branch=NEW_BRANCH),
                PASSED_ON_TIP,
                CreatePullRequest(branch=NEW_BRANCH, title=TITLE, body=make_pr_body(7)),
                MarkPullRequestReady(branch=NEW_BRANCH),
                EditLabels(number=7, remove=("afk:in-progress",)),
            ]
        )

    def test_marks_the_spec_in_progress_while_it_works_a_child_ticket(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(BLOCKED)

        session = run_session(tmp_path, car_key, Car(agent, CHILD_READS))

        assert session.effects == as_json(
            [
                EditLabels(number=3, add=("afk:in-progress",)),
                *make_stopped_effects("The motor never spins."),
                EditLabels(number=3, remove=("afk:in-progress",)),
            ]
        )

    @pytest.mark.parametrize(
        ("reads", "checkout"),
        [
            pytest.param(
                STANDALONE_READS,
                ["main", HEAD, NEW_BRANCH],
                id="on a new branch from main for a standalone ticket",
            ),
            pytest.param(
                CHILD_READS,
                [SPEC_BRANCH, HEAD],
                id="on the spec's branch for a child ticket",
            ),
            pytest.param(
                {**CHILD_READS, make_refs_read(SPEC_BRANCH): "[]"},
                ["main", HEAD, SPEC_BRANCH],
                id="on the spec's new branch from main for its first child ticket",
            ),
        ],
    )
    def test_starts_the_agent(
        self,
        tmp_path: Path,
        car_key: CarKey,
        reads: dict[tuple[str, ...], str],
        checkout: list[str],
    ) -> None:
        session = run_session(tmp_path, car_key, Car(AgentLauncherSpy(BLOCKED), reads))

        workspace = [
            call.args
            for call in session.git.calls
            if any(arg.endswith("/workspace") for arg in call.args)
        ]
        started = [
            workspace[0][workspace[0].index("--branch") + 1],
            workspace[2][-1],
            *(args[-1] for args in workspace[3:]),
        ]
        assert started == checkout

    def test_refuses_without_a_write_or_an_agent(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(None)
        reads = {**STANDALONE_READS, ISSUE: json.dumps(make_issue(7))}

        session = run_session(tmp_path, car_key, Car(agent, reads))

        ended = session.ended
        assert isinstance(ended, SystemExit)
        assert (str(ended.code), session.effects, agent.prompts) == (
            f"Refused to run: this ticket is not labelled `{NEEDS_CAR}`.",
            [],
            [],
        )

    def test_refuses_without_a_write_when_the_skills_are_not_installed(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(None)

        session = run_session(
            tmp_path, car_key, Car(agent, STANDALONE_READS, plugins="[]")
        )

        assert (type(session.ended), session.effects, agent.prompts) == (
            SystemExit,
            [],
            [],
        )

    @pytest.mark.parametrize(
        ("reads", "number", "stopped"),
        [
            pytest.param(
                STANDALONE_READS,
                7,
                make_blocked_effects(
                    "The car agent session's agent failed on this ticket.",
                    "The agent handed over no structured output.",
                ),
                id="a standalone ticket",
            ),
            pytest.param(
                CHILD_READS,
                3,
                make_stopped_effects("The agent handed over no structured output."),
                id="a child ticket's spec",
            ),
        ],
    )
    def test_blocks_after_a_failed_agent(
        self,
        tmp_path: Path,
        car_key: CarKey,
        reads: dict[tuple[str, ...], str],
        number: int,
        stopped: list[Effect],
    ) -> None:
        session = run_session(tmp_path, car_key, Car(AgentLauncherSpy(None), reads))

        assert session.effects == as_json(
            [
                EditLabels(number=number, add=("afk:in-progress",)),
                *stopped,
                EditLabels(number=number, remove=("afk:in-progress",)),
            ]
        )

    def test_stops_the_spec_after_a_refused_hand_over(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        protected: dict[tuple[str, ...], str] = {
            ("--no-replace-objects", "log"): "tools/x.py\0"
        }
        car = Car(
            AgentLauncherSpy(DONE, committed=True), CHILD_READS, git_reads=protected
        )

        session = run_session(tmp_path, car_key, car)

        reason = (
            "Refused to publish: the agent's commits change tools/x.py. Code under "
            ".github/ and tools/ runs with the AFK App's write token, so only a human "
            "changes it."
        )
        assert session.effects == as_json(
            [
                EditLabels(number=3, add=("afk:in-progress",)),
                *make_stopped_effects(reason),
                EditLabels(number=3, remove=("afk:in-progress",)),
            ]
        )

    def test_blocks_a_ticket_whose_new_branch_it_could_not_push(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        push = ("-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "push")
        car = Car(
            AgentLauncherSpy(DONE, committed=True),
            STANDALONE_READS,
            git_failing=push,
            dry_run=False,
        )

        session = run_session(tmp_path, car_key, car)

        body = (
            "The car agent session could not push its fix to this ticket.\n\n"
            f"**Reason:** The push of the new branch `{NEW_BRANCH}` failed.\n\n{RETRY}"
        )
        assert writes(session) == [
            ["issue", "edit", "7", "--add-label", "afk:in-progress"],
            ["issue", "edit", "7", "--add-label", "afk:blocked"],
            ["issue", "comment", "7", "--body", body],
            ["issue", "edit", "7", "--remove-label", "afk:in-progress"],
        ]

    def test_prompts_the_agent_with_its_ticket_its_spec_and_its_output_schema(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(BLOCKED)

        run_session(tmp_path, car_key, Car(agent, CHILD_READS))

        package = Path(__file__).parents[1] / "src/afk/car_agent_session"
        expected = (package / "ticket_prompt.md").read_text().strip()
        for name, value in {
            "$hand_over": (package / "hand_over_prompt.md").read_text().strip(),
            "$schema": (package / "ticket_output.schema.json").read_text().strip(),
            "$python": sys.executable,
            "$url": f"{URL}/7",
            "$number": "7",
            "$repository": REPOSITORY,
            "$branch": SPEC_BRANCH,
            "$commit": HEAD,
            "$$": "$",
            "$ticket": "### Title 7\n\nBody 7.",
            "$spec\n": (package / "spec_prompt.md").read_text(),
            "$spec": "3",
            "$conversation": "### Title 3\n\nBody 3.",
        }.items():
            expected = expected.replace(name, value)
        assert agent.prompts == [expected]


class TestOutputSchema:
    def test_shares_its_fields_with_the_afk_run_s_schema(self) -> None:
        project = Path(__file__).parents[1]
        package = project / "src/afk/car_agent_session"
        github = project / "../../.github"
        own = json.loads((package / "ticket_output.schema.json").read_text())
        remote = json.loads((github / "afk-run-output.schema.json").read_text())

        # A session has its own outcomes: it never hands a ticket on to the car.
        names = own["properties"].keys() & remote["properties"].keys() - {"outcome"}
        assert {name: own["properties"][name] for name in names} == {
            name: remote["properties"][name]
            for name in (
                "pr_title",
                "pr_body",
                "spec_gaps",
                "follow_ups",
                "already_covered",
            )
        }
