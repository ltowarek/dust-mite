"""Guards how a car agent session gives each needs-car PR on the car its DUT run."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pytest

from afk.car_agent import AgentInputs
from afk.car_session import Item, Plan, SessionTools, plan, run_session
from afk.effects import (
    Comment,
    CreateCheckRun,
    CreateIssue,
    EditLabels,
    Effect,
    MarkPullRequestReady,
    PushBranch,
)
from afk.github import PullRequest
from afk.runner import Runner
from afk.writer import Writer
from tests.car_key import CarKey
from tests.test_doubles import GhSpy, GitCall, GitSpy, read_outputs

HEAD = "head111"
TIP = "tip222"
REPOSITORY = "ltowarek/dust-mite"
INSTALLATION = ("api", f"repos/{REPOSITORY}/installation")
ACCESS_TOKENS = ("api", "--method", "POST", "app/installations/42/access_tokens")
QUEUE = ("pr", "list")
NEEDS_CAR = "needs-car:copper"
PASS = {"suite": "car", "result": "pass", "output": ""}
FAIL = {"suite": "car", "result": "fail", "output": "boom"}
PUSH = ("-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "push")
RETRY = "Remove `afk:blocked` for the next car agent session to take this PR again."
GITHUB_TEXT_LIMIT = 65535
BLOCKED = EditLabels(number=7, add=("afk:blocked",))
UNREAD = "The agent's structured output is not one that a car agent session reads."
NOT_PASSED = "The car agent session could not make this PR pass its DUT run."
PULL_REQUEST = PullRequest(7, "afk/issue-7", HEAD)
PUSH_FIX = PushBranch(repository=REPOSITORY, branch="afk/issue-7", lease=HEAD)


def make_pull_request(
    number: int, created: str = "2026-12-01T00:00:00Z", labels: Sequence[str] = ()
) -> dict[str, Any]:
    """Return a PR as `gh pr list --json` lists it."""
    return {
        "number": number,
        "headRefName": f"afk/issue-{number}",
        "headRefOid": HEAD,
        "createdAt": created,
        "labels": [{"name": name} for name in (NEEDS_CAR, *labels)],
    }


def make_dut_run(commit: str, *suites: Mapping[str, str]) -> dict[str, Any]:
    return {"commit": commit, "suites": list(suites)}


def make_passed_output(*runs: Mapping[str, Any]) -> dict[str, Any]:
    return {"outcome": "passed", "dut_runs": list(runs)}


def make_blocked_output(*runs: Mapping[str, Any]) -> dict[str, Any]:
    reason = "The motor never spins."
    return {"outcome": "blocked", "reason": reason, "dut_runs": list(runs)}


def make_check_run(
    commit: str, conclusion: str, title: str, rows: str, text: str = ""
) -> CreateCheckRun:
    return CreateCheckRun(
        name="DUT run",
        commit=commit,
        conclusion=conclusion,
        title=title,
        summary=f"| Suite | Result |\n|---|---|\n{rows}",
        text=text,
    )


def make_failed_check_run(commit: str) -> CreateCheckRun:
    text = "### car\n\n```\nboom\n```"
    return make_check_run(commit, "failure", "1 failed", "| car | fail |", text)


PASSED_ON_HEAD = make_check_run(HEAD, "success", "1 passed", "| car | pass |")
PASSED_ON_TIP = make_check_run(TIP, "success", "1 passed", "| car | pass |")


def make_ready_effects(number: int) -> list[Effect]:
    """Return the writes after a passing PR's check runs, which hand it to review."""
    return [
        EditLabels(number=number, remove=(NEEDS_CAR,)),
        MarkPullRequestReady(branch=f"afk/issue-{number}"),
    ]


def make_blocked_comment(summary: str, reason: str) -> Comment:
    return Comment(number=7, body=f"{summary}\n\n**Reason:** {reason}\n\n{RETRY}")


def as_json(effects: Sequence[Effect]) -> list[dict[str, Any]]:
    """Return `effects` as a dry run's `effects` output lists them."""
    listed = [{"type": type(effect).__name__, **asdict(effect)} for effect in effects]
    return list(json.loads(json.dumps(listed)))


@dataclass
class AgentLauncherSpy:
    """Record each prompt, and hand over each PR's output and, if any, a bundle."""

    outputs: Mapping[int, Mapping[str, Any] | str | None]
    committed: frozenset[int] = frozenset()
    exit_status: int = 0
    interrupted: bool = False
    prompts: list[str] = field(default_factory=list)

    def __call__(self, agent: AgentInputs) -> int:
        self.prompts.append(agent.prompt)
        if self.interrupted:
            raise KeyboardInterrupt
        number = int(agent.workspace.parent.name.removeprefix("pr-"))
        output = self.outputs[number]
        if output is not None:
            text = output if isinstance(output, str) else json.dumps(output)
            (agent.drop / "agent-output.json").write_text(text)
        if number in self.committed:
            (agent.drop / "agent.bundle").write_bytes(b"bundle")
        return self.exit_status


@dataclass(frozen=True)
class Car:
    """What a session finds: the queue's PRs, the agent, and its clone's `git`."""

    prs: Sequence[Mapping[str, Any]]
    agent: AgentLauncherSpy
    git_reads: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    git_failing: tuple[str, ...] | None = None
    dry_run: bool = True


@dataclass(frozen=True)
class Session:
    """A session's writes, item by item, the spies it ran with, and its Ctrl-C."""

    effects: list[list[dict[str, Any]]]
    gh: GhSpy
    git: GitSpy
    interrupted: bool


def work_through(tmp_path: Path, car_key: CarKey, car: Car) -> Session:
    """Run a session on `car`; return the writes that each item planned."""
    gh = GhSpy(
        {
            INSTALLATION: '{"id": 42}',
            ACCESS_TOKENS: '{"token": "ghs_minted"}',
            QUEUE: json.dumps(list(car.prs)),
        }
    )
    reads: dict[tuple[str, ...], str] = {
        ("rev-parse", "HEAD"): f"{TIP}\n",
        ("rev-list", "--count"): "0\n",
        ("rev-list", f"{HEAD}..{TIP}"): f"{TIP}\n",
    }
    git = GitSpy({**reads, **car.git_reads}, car.git_failing)
    env = {
        "GH_REPO": REPOSITORY,
        "AFK_APP_CLIENT_ID": "Iv23client",
        "AFK_APP_KEY_FILE": str(car_key.file),
        "AFK_DRY_RUN": "true" if car.dry_run else "false",
    }
    outputs: list[Path] = []

    def writer_for(token: str, clone_git: Runner) -> Writer:
        outputs.append(tmp_path / f"output-{len(outputs)}")
        return Writer(gh, clone_git, {**env, "AFK_APP_TOKEN": token}, outputs[-1])

    def git_in(_: Path) -> Runner:
        return git

    workdir = tmp_path / "session"
    workdir.mkdir()
    interrupted = False
    try:
        run_session(SessionTools(gh, git_in, car.agent), env, writer_for, workdir)
    except KeyboardInterrupt:
        interrupted = True
    effects = [
        json.loads(read_outputs(output).get("effects", "[]")) for output in outputs
    ]
    return Session(effects, gh, git, interrupted)


def mints(session: Session) -> list[list[str]]:
    """Return the permissions that each token mint requested, sorted."""
    return [
        sorted(arg for arg in call.args if arg.startswith("permissions["))
        for call in session.gh.calls
        if tuple(call.args[: len(ACCESS_TOKENS)]) == ACCESS_TOKENS
    ]


def writes(session: Session) -> list[list[str]]:
    """Return the `gh` calls that wrote, leaving out the token mints and the queue."""
    reads = (INSTALLATION, ACCESS_TOKENS, QUEUE)
    return [
        call.args
        for call in session.gh.calls
        if not any(tuple(call.args[: len(read)]) == read for read in reads)
    ]


def make_item(tip: str = HEAD, added: frozenset[str] = frozenset()) -> Item:
    return Item(PULL_REQUEST, REPOSITORY, tip, added)


class TestPlan:
    def test_hands_a_passing_pr_to_review(self) -> None:
        output = make_passed_output(make_dut_run(HEAD, PASS))

        assert plan(make_item(), output) == Plan(
            None, [PASSED_ON_HEAD, *make_ready_effects(7)]
        )

    def test_pushes_a_passing_fix_and_reports_each_dut_run_on_github(self) -> None:
        output = make_passed_output(
            make_dut_run(HEAD, FAIL),
            make_dut_run("fix333", FAIL),
            make_dut_run("rewritten444", FAIL),
            make_dut_run(TIP, FAIL),
            make_dut_run(TIP, PASS),
        )

        assert plan(make_item(TIP, frozenset({TIP, "fix333"})), output) == Plan(
            PUSH_FIX,
            [
                make_failed_check_run(HEAD),
                make_failed_check_run("fix333"),
                make_failed_check_run(TIP),
                PASSED_ON_TIP,
                *make_ready_effects(7),
            ],
        )

    def test_counts_and_lists_each_suite_s_result(self) -> None:
        not_run = {"suite": "full_stack", "result": "not_run", "output": ""}
        output = make_passed_output(make_dut_run(HEAD, PASS, PASS, not_run))

        check_run = make_check_run(
            HEAD,
            "success",
            "2 passed, 1 not run",
            "| car | pass |\n| car | pass |\n| full_stack | not run |",
        )
        assert plan(make_item(), output) == Plan(
            None, [check_run, *make_ready_effects(7)]
        )

    @pytest.mark.parametrize(
        ("output", "tip", "reason"),
        [
            pytest.param(
                make_blocked_output(make_dut_run(HEAD, FAIL)),
                HEAD,
                "The motor never spins.",
                id="gives the agent's reason when it could not fix the PR",
            ),
            pytest.param(
                make_passed_output(),
                HEAD,
                "The agent reported a pass, but it reported no DUT run.",
                id="refuses a pass without a DUT run",
            ),
            pytest.param(
                make_passed_output(make_dut_run(HEAD, FAIL)),
                TIP,
                "The agent reported a pass, but its last DUT run is not on the "
                f"commit it handed over, {TIP}.",
                id="refuses a pass whose last DUT run is not on the tip",
            ),
            pytest.param(
                make_passed_output(make_dut_run(HEAD, FAIL)),
                HEAD,
                "The agent reported a pass, but its last DUT run failed.",
                id="refuses a pass whose last DUT run failed",
            ),
        ],
    )
    def test_blocks_a_pr_that_did_not_pass_and_pushes_nothing(
        self, output: dict[str, Any], tip: str, reason: str
    ) -> None:
        check_runs = [make_failed_check_run(HEAD)] if output["dut_runs"] else []

        assert plan(make_item(tip), output) == Plan(
            None, [*check_runs, BLOCKED, make_blocked_comment(NOT_PASSED, reason)]
        )

    def test_posts_a_spec_gap_on_the_pr_and_blocks_it(self) -> None:
        gaps = "## What the run established\n\n- Facts.\n\n## Spec gaps\n\n1. **Q**"
        output = {"outcome": "spec_gap", "spec_gaps": gaps}

        summary = "Spec gap found by an AFK agent session while working this PR."
        comment = Comment(number=7, body=f"{summary}\n\n{gaps}")
        assert plan(make_item(), output) == Plan(None, [BLOCKED, comment])

    @pytest.mark.parametrize(
        ("output", "before", "after"),
        [
            pytest.param(
                make_passed_output(make_dut_run(HEAD, PASS)),
                [PASSED_ON_HEAD],
                make_ready_effects(7),
                id="after a pass",
            ),
            pytest.param(
                make_blocked_output(make_dut_run(HEAD, FAIL)),
                [make_failed_check_run(HEAD)],
                [BLOCKED, make_blocked_comment(NOT_PASSED, "The motor never spins.")],
                id="after a block",
            ),
            pytest.param(
                {"outcome": "spec_gap", "spec_gaps": "1. **Q**"},
                [],
                [
                    BLOCKED,
                    Comment(
                        number=7,
                        body="Spec gap found by an AFK agent session while "
                        "working this PR.\n\n1. **Q**",
                    ),
                ],
                id="at a spec gap",
            ),
        ],
    )
    def test_files_follow_ups_and_lists_those_covered_before_its_labels(
        self, output: dict[str, Any], before: list[Effect], after: list[Effect]
    ) -> None:
        follow_up = {
            "title": "Flaky motor test",
            "type": "bug",
            "components": ["drive"],
            "body": "It flakes.",
        }
        covered = {"problem": "The LED\nblinks.", "covered_by": 12}
        reported = {**output, "follow_ups": [follow_up], "already_covered": [covered]}

        issue = CreateIssue(
            title="Flaky motor test",
            body="> *Follow-up ticket filed by an AFK agent session while working "
            "#7.*\n\nIt flakes.\n",
            labels=("needs-triage", "source:follow-up", "bug", "drive"),
        )
        comment = Comment(
            number=7,
            body="Follow-ups this car agent session found are already covered.\n\n"
            "## Follow-ups already covered\n\n- The LED blinks. Covered by #12.",
        )
        assert plan(make_item(), reported) == Plan(
            None, [*before, issue, comment, *after]
        )

    @pytest.mark.parametrize(
        ("output", "text"),
        [
            pytest.param(
                "\n".join(f"line {n}" for n in range(1, 61)),
                "### car\n\n```\n"
                + "\n".join(f"line {n}" for n in range(11, 61))
                + "\n```",
                id="keeps the last 50 lines of a failing suite's output",
            ),
            pytest.param(
                "\n".join(["x" * 2000] * 50),
                ("### car\n\n```\n" + "\n".join(["x" * 2000] * 50))[:GITHUB_TEXT_LIMIT],
                id="keeps the check run's text within GitHub's limit",
            ),
        ],
    )
    def test_trims_a_failing_suite_s_output(self, output: str, text: str) -> None:
        failing = {"suite": "car", "result": "fail", "output": output}

        check_run = make_check_run(HEAD, "failure", "1 failed", "| car | fail |", text)
        comment = make_blocked_comment(NOT_PASSED, "The motor never spins.")
        assert plan(
            make_item(), make_blocked_output(make_dut_run(HEAD, failing))
        ) == Plan(None, [check_run, BLOCKED, comment])


class TestRunSession:
    def test_works_each_pr_once_oldest_first_skipping_blocked_and_in_progress(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        prs = [
            make_pull_request(9, "2026-12-03T00:00:00Z"),
            make_pull_request(5, "2026-12-01T00:00:00Z", ["afk:blocked"]),
            make_pull_request(6, "2026-12-01T00:00:00Z", ["afk:in-progress"]),
            make_pull_request(8, "2026-12-02T00:00:00Z"),
        ]
        output = make_passed_output(make_dut_run(HEAD, PASS))
        agent = AgentLauncherSpy({8: output, 9: output})

        session = work_through(tmp_path, car_key, Car(prs, agent))

        assert session.effects == [
            as_json([PASSED_ON_HEAD, *make_ready_effects(8)]),
            as_json([PASSED_ON_HEAD, *make_ready_effects(9)]),
        ]

    def test_pushes_a_passing_fix_with_its_commits_on_github(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        output = make_passed_output(
            make_dut_run("fix333", FAIL),
            make_dut_run("rewritten444", FAIL),
            make_dut_run(TIP, PASS),
        )
        agent = AgentLauncherSpy({7: output}, committed=frozenset({7}))
        pushed: dict[tuple[str, ...], str] = {
            ("rev-list", f"{HEAD}..{TIP}"): f"{TIP}\nfix333\n"
        }
        car = Car([make_pull_request(7)], agent, git_reads=pushed)

        session = work_through(tmp_path, car_key, car)

        published = [make_failed_check_run("fix333"), PASSED_ON_TIP]
        assert session.effects == [
            as_json([PUSH_FIX, *published, *make_ready_effects(7)])
        ]

    @pytest.mark.parametrize(
        ("output", "exit_status", "reason"),
        [
            pytest.param(
                make_passed_output(make_dut_run(HEAD, PASS)),
                1,
                "The agent exited with status 1, from an error or at its 200-turn cap.",
                id="names a non-zero exit status",
            ),
            pytest.param(
                None,
                124,
                "The agent ran out of its 180 minutes and was stopped.",
                id="names the time cap",
            ),
            pytest.param(
                None,
                0,
                "The agent handed over no structured output.",
                id="names a missing output",
            ),
            pytest.param("not json", 0, UNREAD, id="names an unreadable output"),
            pytest.param({"outcome": "done"}, 0, UNREAD, id="names an unknown outcome"),
            pytest.param(
                {**make_blocked_output(), "reason": None},
                0,
                UNREAD,
                id="names a blocked output without a reason",
            ),
            pytest.param(
                make_passed_output(make_dut_run(HEAD, {"suite": "car"})),
                0,
                UNREAD,
                id="names a suite without a result",
            ),
            pytest.param(
                {**make_passed_output(), "follow_ups": [{"title": "Flaky"}]},
                0,
                UNREAD,
                id="names a follow-up without a body",
            ),
        ],
    )
    def test_blocks_the_pr_of_a_failed_agent(
        self,
        tmp_path: Path,
        car_key: CarKey,
        output: dict[str, Any] | str | None,
        exit_status: int,
        reason: str,
    ) -> None:
        agent = AgentLauncherSpy({7: output}, exit_status=exit_status)

        session = work_through(tmp_path, car_key, Car([make_pull_request(7)], agent))

        summary = "The car agent session's agent failed on this PR."
        assert session.effects == [
            as_json([BLOCKED, make_blocked_comment(summary, reason)])
        ]

    def test_blocks_a_refused_hand_over_with_its_refusal_alone(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        output = make_passed_output(make_dut_run(TIP, PASS))
        agent = AgentLauncherSpy({7: output}, frozenset({7}))
        protected: dict[tuple[str, ...], str] = {
            ("--no-replace-objects", "log"): "tools/x.py\0"
        }
        car = Car([make_pull_request(7)], agent, protected)

        session = work_through(tmp_path, car_key, car)

        body = (
            "The car agent session refused its agent's hand-over.\n\n"
            "**Reason:** Refused to publish: the agent's commits change tools/x.py. "
            "Code under .github/ and tools/ runs with the AFK App's write token, "
            "so only a human changes it."
        )
        assert session.effects == [as_json([BLOCKED, Comment(number=7, body=body)])]

    @pytest.mark.parametrize(
        ("remote_head", "reason"),
        [
            pytest.param(
                "moved333",
                f"The PR's head moved from {HEAD} to moved333 during the DUT run.",
                id="names the head that moved during the DUT run",
            ),
            pytest.param(
                HEAD,
                f"The push failed with the PR's head still at {HEAD}.",
                id="names a failed push with the head unmoved",
            ),
        ],
    )
    def test_blocks_a_pr_whose_fix_it_could_not_push(
        self, tmp_path: Path, car_key: CarKey, remote_head: str, reason: str
    ) -> None:
        output = make_passed_output(make_dut_run(HEAD, FAIL), make_dut_run(TIP, PASS))
        agent = AgentLauncherSpy({7: output}, frozenset({7}))
        remote: dict[tuple[str, ...], str] = {
            ("ls-remote",): f"{remote_head}\trefs/heads/afk/issue-7\n"
        }
        car = Car([make_pull_request(7)], agent, remote, PUSH, dry_run=False)

        session = work_through(tmp_path, car_key, car)

        body = (
            "The car agent session could not push its fix to this PR.\n\n"
            f"**Reason:** {reason}\n\n{RETRY}"
        )
        assert writes(session) == [
            ["issue", "edit", "7", "--add-label", "afk:blocked"],
            ["issue", "comment", "7", "--body", body],
        ]

    @pytest.mark.parametrize(
        ("dry_run", "access"),
        [
            pytest.param(False, "write", id="mints the item's write token"),
            pytest.param(True, "read", id="mints a read token for a dry run's writes"),
        ],
    )
    def test_mints_a_token_for_the_item_s_writes(
        self, tmp_path: Path, car_key: CarKey, *, dry_run: bool, access: str
    ) -> None:
        agent = AgentLauncherSpy({7: make_passed_output(make_dut_run(HEAD, PASS))})
        car = Car([make_pull_request(7)], agent, dry_run=dry_run)

        session = work_through(tmp_path, car_key, car)

        read_only = [
            "permissions[actions]=read",
            "permissions[checks]=read",
            "permissions[contents]=read",
            "permissions[issues]=read",
            "permissions[metadata]=read",
            "permissions[pull_requests]=read",
        ]
        item = [
            f"permissions[checks]={access}",
            f"permissions[contents]={access}",
            f"permissions[issues]={access}",
            "permissions[metadata]=read",
            f"permissions[pull_requests]={access}",
        ]
        # The queue's, the agent's, the item's, then the queue's again.
        assert mints(session) == [read_only, read_only, item, read_only]

    def test_stops_at_ctrl_c_without_a_write_and_moves_the_clone_back(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy({}, interrupted=True)
        car = Car([make_pull_request(7), make_pull_request(8)], agent)

        session = work_through(tmp_path, car_key, car)

        back = GitCall(["update-ref", "--no-deref", "HEAD", HEAD], {})
        stopped = (
            session.interrupted,
            session.effects,
            len(agent.prompts),
            session.git.calls[-1],
            (tmp_path / "session" / "pr-7").exists(),
        )
        assert stopped == (True, [], 1, back, False)

    def test_prompts_the_agent_with_its_pr_its_rules_and_its_output_schema(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy({7: make_passed_output(make_dut_run(HEAD, PASS))})

        work_through(tmp_path, car_key, Car([make_pull_request(7)], agent))

        named = [
            "#7",
            "`afk/issue-7`",
            HEAD,
            "./scripts/run_dut_tests.sh",
            "docs/agents/spec-gaps.md",
            "docs/agents/follow-up-tickets.md",
            "-m afk hand-over",
            '"dut_runs"',
        ]
        assert [text for text in named if text not in agent.prompts[0]] == []
