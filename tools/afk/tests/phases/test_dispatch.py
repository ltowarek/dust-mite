"""Guards how an AFK command is refused, queued or dispatched, and released."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from afk.effects import (
    Comment,
    DispatchWorkflow,
    EditLabels,
    Effect,
    React,
    Unreact,
)
from afk.phases import dispatch
from afk.phases.dispatch import (
    Accept,
    CommandRefusal,
    CommandTarget,
    Issue,
    Kind,
    Queue,
    State,
    Verb,
    decide,
    issue,
    open_blockers,
    parse,
    plan,
    refusal,
    release,
)
from afk.writer import Writer
from tests.test_doubles import GhSpy, GitSpy, read_outputs


class TestParse:
    @pytest.mark.parametrize(
        ("body", "verb"),
        [
            pytest.param("/afk implement", Verb.IMPLEMENT, id="reads implement"),
            pytest.param(
                "/afk update-branch", Verb.UPDATE_BRANCH, id="reads update-branch"
            ),
            pytest.param(
                "/afk implement \t\r\nPlease hurry.",
                Verb.IMPLEMENT,
                id="reads only the first line without its trailing whitespace",
            ),
            pytest.param("/afk", Verb.UNKNOWN, id="reads a bare /afk as unknown"),
            pytest.param(
                "/afk deploy", Verb.UNKNOWN, id="reads another verb as unknown"
            ),
            pytest.param(
                " /afk implement", None, id="ignores a command after leading space"
            ),
            pytest.param("/afkimplement", None, id="ignores /afk without a space"),
            pytest.param(
                "Thanks!\n/afk implement", None, id="ignores a command on a later line"
            ),
        ],
    )
    def test_reads_the_command_from_the_first_line(
        self, body: str, verb: Verb | None
    ) -> None:
        assert parse(body) == verb


HEAD_SHA = "a409d695e7b5cf239464dc91706ee9585251231f"


class TestDecide:
    @pytest.mark.parametrize(
        ("verb", "kind", "state", "decision"),
        [
            pytest.param(
                Verb.IMPLEMENT,
                Kind.ISSUE,
                State(open_blockers=(4, 9)),
                Queue(blockers=(4, 9)),
                id="queues a ticket with open blockers",
            ),
            pytest.param(
                Verb.IMPLEMENT,
                Kind.ISSUE,
                State(),
                Accept(workflow="afk-run.yml", head_sha=None),
                id="runs an issue's implementation",
            ),
            pytest.param(
                Verb.IMPLEMENT,
                Kind.PR,
                State(head_sha=HEAD_SHA),
                Accept(workflow="afk-run-pr.yml", head_sha=HEAD_SHA),
                id="runs a PR's implementation at its head",
            ),
            pytest.param(
                Verb.UPDATE_BRANCH,
                Kind.PR,
                State(head_sha=HEAD_SHA),
                Accept(workflow="afk-update-branch.yml", head_sha=HEAD_SHA),
                id="updates a PR's branch at its head",
            ),
            pytest.param(
                Verb.UPDATE_BRANCH,
                Kind.ISSUE,
                State(),
                Accept(workflow="afk-update-branch.yml", head_sha=None),
                id="updates an issue's branch",
            ),
        ],
    )
    def test_decides_what_a_command_does(
        self, verb: Verb, kind: Kind, state: State, decision: Queue | Accept
    ) -> None:
        assert decide(verb, kind, state) == decision


class TestRefusal:
    @pytest.mark.parametrize(
        ("labels", "decision"),
        [
            pytest.param(
                {"afk:in-progress", "afk:queued"},
                CommandRefusal(
                    "Refused: an AFK run is already queued or running here "
                    "(`afk:in-progress`)."
                ),
                id="refuses a target in progress before a queued one",
            ),
            pytest.param(
                {"afk:queued"},
                CommandRefusal(
                    "Refused: this ticket is waiting (`afk:queued`) and starts when "
                    "it is unblocked."
                ),
                id="refuses a queued target",
            ),
            pytest.param(
                {"afk:blocked", "ready-for-agent"}, None, id="refuses no other target"
            ),
        ],
    )
    def test_refuses_a_target_by_its_labels(
        self, labels: set[str], decision: CommandRefusal | None
    ) -> None:
        assert refusal(frozenset(labels)) == decision


TARGET = CommandTarget(number=7, comment_id=555)


class TestPlan:
    @pytest.mark.parametrize(
        ("decision", "effects"),
        [
            pytest.param(
                CommandRefusal("Refused."),
                [
                    Comment(number=7, body="Refused."),
                    React(comment_id=555, content="confused"),
                ],
                id="plans a refusal as a reply and a confused reaction",
            ),
            pytest.param(
                Queue(blockers=(4, 9)),
                [
                    React(comment_id=555, content="eyes"),
                    EditLabels(number=7, add=("afk:queued",), remove=("afk:blocked",)),
                    Comment(
                        number=7,
                        body="Queued (`afk:queued`) until its blocking tickets close: "
                        "#4, #9. The AFK run starts when the last one closes.\n\n"
                        "<!-- afk-command: 555 -->",
                    ),
                ],
                id="plans a queue with a reply that carries the command",
            ),
            pytest.param(
                Accept(workflow="afk-run.yml", head_sha=None),
                [
                    React(comment_id=555, content="eyes"),
                    EditLabels(
                        number=7, add=("afk:in-progress",), remove=("afk:blocked",)
                    ),
                    DispatchWorkflow(
                        workflow="afk-run.yml",
                        inputs={"number": "7", "comment-id": "555"},
                    ),
                ],
                id="plans an acceptance as in progress before the dispatch",
            ),
            pytest.param(
                Accept(workflow="afk-run-pr.yml", head_sha=HEAD_SHA),
                [
                    React(comment_id=555, content="eyes"),
                    EditLabels(
                        number=7, add=("afk:in-progress",), remove=("afk:blocked",)
                    ),
                    DispatchWorkflow(
                        workflow="afk-run-pr.yml",
                        inputs={
                            "number": "7",
                            "comment-id": "555",
                            "head-sha": HEAD_SHA,
                        },
                    ),
                ],
                id="plans a dispatch at the head it read",
            ),
        ],
    )
    def test_plans_the_writes_of_a_decision(
        self, decision: CommandRefusal | Queue | Accept, effects: list[Effect]
    ) -> None:
        assert plan(TARGET, decision) == effects


class TestRelease:
    @pytest.mark.parametrize(
        ("accepted", "effects"),
        [
            pytest.param(
                True,
                [
                    EditLabels(number=7, remove=("afk:in-progress",)),
                    React(comment_id=555, content="confused"),
                ],
                id="releases an accepted target and reacts confused",
            ),
            pytest.param(
                False,
                [React(comment_id=555, content="confused")],
                id="leaves the labels of a target it did not accept",
            ),
        ],
    )
    def test_plans_the_writes_of_a_release(
        self, *, accepted: bool, effects: list[Effect]
    ) -> None:
        assert release(TARGET, accepted=accepted, eyes_reaction_id=None) == effects

    def test_removes_the_app_s_eyes_after_reacting_confused(self) -> None:
        assert release(TARGET, accepted=False, eyes_reaction_id=31) == [
            React(comment_id=555, content="confused"),
            Unreact(comment_id=555, reaction_id=31),
        ]


class TestIssue:
    @pytest.mark.parametrize(
        ("response", "expected"),
        [
            pytest.param(
                {"labels": [{"name": "afk:blocked"}, {"name": "bug"}]},
                Issue(kind=Kind.ISSUE, labels=frozenset({"afk:blocked", "bug"})),
                id="reads an issue and its labels",
            ),
            pytest.param(
                {
                    "labels": [],
                    "pull_request": {"url": "https://api.github.com/repos/o/r/pulls/7"},
                },
                Issue(kind=Kind.PR, labels=frozenset()),
                id="reads a pull request from its pull_request key",
            ),
        ],
    )
    def test_reads_the_kind_and_labels(
        self, response: dict[str, object], expected: Issue
    ) -> None:
        assert issue(response) == expected


class TestOpenBlockers:
    def test_keeps_the_open_blocking_tickets_in_order(self) -> None:
        nodes = [
            {"number": 9, "state": "OPEN"},
            {"number": 5, "state": "CLOSED"},
            {"number": 4, "state": "OPEN"},
        ]
        response = {"data": {"repository": {"issue": {"blockedBy": {"nodes": nodes}}}}}

        assert open_blockers(response) == (9, 4)


ENV = {
    "AFK_APP_TOKEN": "app-token",
    "AFK_WORKFLOW_TOKEN": "workflow-token",
    "AFK_NUMBER": "7",
    "AFK_COMMENT_ID": "555",
    "AFK_BODY": "/afk implement",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
    "AFK_BOT_ID": "900",
}
ISSUE_READ = ("api", "repos/owner/repo/issues/7")
EYES_READ = (
    "api",
    "repos/owner/repo/issues/comments/555/reactions?content=eyes&per_page=100",
)


class TestRun:
    def test_refuses_an_unknown_command_with_the_commands_to_use(
        self, tmp_path: Path
    ) -> None:
        gh = GhSpy({})
        env = {**ENV, "AFK_BODY": "/afk frobnicate", "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        dispatch.run(gh, env, writer)
        writer.report()

        assert json.loads(read_outputs(output)["effects"]) == [
            {
                "type": "Comment",
                "number": 7,
                "body": "Unknown AFK command.\n\nComment again with "
                "`/afk implement` or `/afk update-branch` as the first line."
                "\n\n**Run:** https://github.com/owner/repo/actions/runs/99",
            },
            {"type": "React", "comment_id": 555, "content": "confused"},
        ]

    def test_refuses_a_target_by_its_labels_alone(self, tmp_path: Path) -> None:
        # Only the labels are answered, so a read of the target's state would fail.
        gh = GhSpy({ISSUE_READ: json.dumps({"labels": [{"name": "afk:in-progress"}]})})
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        dispatch.run(gh, env, writer)
        writer.report()

        assert json.loads(read_outputs(output)["effects"]) == [
            {
                "type": "Comment",
                "number": 7,
                "body": "Refused: an AFK run is already queued or running here "
                "(`afk:in-progress`).\n\n"
                "**Run:** https://github.com/owner/repo/actions/runs/99",
            },
            {"type": "React", "comment_id": 555, "content": "confused"},
        ]

    def test_sets_accepted_before_a_dispatch_that_fails(self, tmp_path: Path) -> None:
        gh = GhSpy(
            {
                ISSUE_READ: json.dumps({"labels": []}),
                ("api", "graphql"): json.dumps(
                    {"data": {"repository": {"issue": {"blockedBy": {"nodes": []}}}}}
                ),
            },
            failing=("workflow", "run"),
        )
        output = tmp_path / "output"

        with pytest.raises(subprocess.CalledProcessError):
            dispatch.run(gh, ENV, Writer(gh, GitSpy(), ENV, output))

        assert read_outputs(output) == {"accepted": "true"}


class TestRunRelease:
    @pytest.mark.parametrize(
        ("eyes", "effects"),
        [
            pytest.param(
                [{"id": 30, "user": {"id": 1}}, {"id": 31, "user": {"id": 900}}],
                [
                    {"type": "React", "comment_id": 555, "content": "confused"},
                    {"type": "Unreact", "comment_id": 555, "reaction_id": 31},
                ],
                id="removes only the App's eyes",
            ),
            pytest.param(
                [{"id": 30, "user": {"id": 1}}],
                [{"type": "React", "comment_id": 555, "content": "confused"}],
                id="removes nothing without the App's eyes",
            ),
        ],
    )
    def test_reads_the_app_s_eyes_with_the_app_s_token(
        self, tmp_path: Path, eyes: list[dict[str, Any]], effects: list[Any]
    ) -> None:
        gh = GhSpy({EYES_READ: json.dumps(eyes)})
        env = {**ENV, "AFK_ACCEPTED": "", "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        dispatch.run_release(gh, env, writer)
        writer.report()

        assert (
            {call.token for call in gh.calls},
            json.loads(read_outputs(output)["effects"]),
        ) == ({"app-token"}, effects)
