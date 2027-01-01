"""Guards how a car agent session gives a needs-car PR its DUT run on the car."""

import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from subprocess import CalledProcessError
from typing import Any

import pytest

from afk.car_agent import AgentInputs
from afk.car_agent_session import (
    Plan,
    SessionTools,
    WorkedPullRequest,
    plan,
    run,
)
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
from tests.test_doubles import GhSpy, GitSpy, read_outputs

HEAD = "1" * 40
TIP = "2" * 40
FIX = "3" * 40
REWRITTEN = "4" * 40
REPOSITORY = "ltowarek/dust-mite"
INSTALLATION = ("api", f"repos/{REPOSITORY}/installation")
ACCESS_TOKENS = ("api", "--method", "POST", "app/installations/42/access_tokens")
VIEW = ("pr", "view", "7")
NEEDS_CAR = "needs-car:copper"
PASS = {"suite": "car", "result": "pass", "output": ""}
FAIL = {"suite": "car", "result": "fail", "output": "boom"}
RETRY = "Remove `afk:blocked` for a car agent session to take this PR again."
BLOCKED = EditLabels(number=7, add=("afk:blocked",))
IN_PROGRESS = EditLabels(number=7, add=("afk:in-progress",))
RELEASE = EditLabels(number=7, remove=("afk:in-progress",))
MISMATCH = "The agent's structured output does not match its schema at"
NOT_PASSED = "The car agent session could not make this PR pass its DUT run."
PUSH_FIX = PushBranch(repository=REPOSITORY, branch="afk/issue-7", lease=HEAD)


def make_dut_run(commit: str, *suites: Mapping[str, str]) -> dict[str, Any]:
    return {"commit": commit, "suites": list(suites)}


def make_output(outcome: str, *runs: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "dut_runs": list(runs),
        "follow_ups": [],
        "already_covered": [],
    }


def make_passed_output(*runs: Mapping[str, Any]) -> dict[str, Any]:
    return make_output("passed", *runs)


def make_blocked_output(*runs: Mapping[str, Any]) -> dict[str, Any]:
    reason = "The motor never spins."
    return {**make_output("blocked", *runs), "reason": reason}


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
    """Record each prompt, and hand over the output and, if committed, a bundle."""

    output: Mapping[str, Any] | str | None
    committed: bool = False
    exit_status: int = 0
    interrupted: bool = False
    prompts: list[str] = field(default_factory=list)

    def __call__(self, _: Mapping[str, str], agent: AgentInputs) -> int:
        self.prompts.append(agent.prompt)
        if self.interrupted:
            raise KeyboardInterrupt
        if self.output is not None:
            text = (
                self.output if isinstance(self.output, str) else json.dumps(self.output)
            )
            (agent.drop / "agent-output.json").write_text(text)
        if self.committed:
            (agent.drop / "agent.bundle").write_bytes(b"bundle")
        return self.exit_status


def make_view(**changes: object) -> dict[str, Any]:
    """Return PR #7 as `gh pr view --json` reads it, with `changes`."""
    return {
        "number": 7,
        "state": "OPEN",
        "url": "https://github.com/ltowarek/dust-mite/pull/7",
        "isCrossRepository": False,
        "autoMergeRequest": None,
        "headRefName": "afk/issue-7",
        "headRefOid": HEAD,
        "labels": [{"name": NEEDS_CAR}],
        "title": "Spin the motor",
        "body": "Closes #6.",
        "comments": [],
        "reviews": [],
        **changes,
    }


@dataclass(frozen=True)
class Car:
    """What a session finds: the PR as `gh pr view` reads it, the agent, and `git`."""

    agent: AgentLauncherSpy
    view: Mapping[str, Any] = field(default_factory=make_view)
    git_reads: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    git_failing: tuple[str, ...] | None = None
    gh_failing: tuple[str, ...] | None = None
    dry_run: bool = True


@dataclass(frozen=True)
class Session:
    """A session's planned writes, the spies it ran with, and how it ended."""

    effects: list[dict[str, Any]]
    gh: GhSpy
    git: GitSpy
    ended: BaseException | None


def run_session(tmp_path: Path, car_key: CarKey, car: Car) -> Session:
    """Run a session on `car`; return its writes and how it ended."""
    gh = GhSpy(
        {
            INSTALLATION: '{"id": 42}',
            ACCESS_TOKENS: '{"token": "ghs_minted"}',
            VIEW: json.dumps(car.view),
        },
        car.gh_failing,
    )
    reads: dict[tuple[str, ...], str] = {
        ("rev-parse", "HEAD"): f"{TIP if car.agent.committed else HEAD}\n",
        ("rev-list", "--count"): "0\n",
        ("rev-list", f"{HEAD}..{TIP}"): f"{TIP}\n",
    }
    git = GitSpy({**reads, **car.git_reads}, car.git_failing)
    env = {
        "GH_REPO": REPOSITORY,
        "AFK_PR": "7",
        "AFK_APP_CLIENT_ID": "Iv23client",
        "AFK_APP_KEY_FILE": str(car_key.file),
        "AFK_DRY_RUN": "true" if car.dry_run else "false",
    }
    output = tmp_path / "output"
    writer = Writer(gh, git, env, output)

    def git_in(_: Path) -> Runner:
        return git

    ended: BaseException | None = None
    try:
        run(SessionTools(gh, git_in, car.agent), env, writer)
    except (KeyboardInterrupt, SystemExit, CalledProcessError) as error:
        ended = error
    writer.report()
    effects = json.loads(read_outputs(output).get("effects", "[]"))
    return Session(effects, gh, git, ended)


def mints(session: Session) -> list[list[str]]:
    """Return the permissions that each token mint requested, sorted."""
    return [
        sorted(arg for arg in call.args if arg.startswith("permissions["))
        for call in session.gh.calls
        if tuple(call.args[: len(ACCESS_TOKENS)]) == ACCESS_TOKENS
    ]


def writes(session: Session) -> list[list[str]]:
    """Return the `gh` calls that wrote, leaving out the token mints and the read."""
    reads = (INSTALLATION, ACCESS_TOKENS, VIEW)
    return [
        call.args
        for call in session.gh.calls
        if not any(tuple(call.args[: len(read)]) == read for read in reads)
    ]


def make_worked(
    tip: str = HEAD, added: frozenset[str] = frozenset()
) -> WorkedPullRequest:
    pr = PullRequest(7, "afk/issue-7", HEAD)
    return WorkedPullRequest(pr, REPOSITORY, tip, added)


class TestPlan:
    def test_hands_a_passing_pr_to_review(self) -> None:
        output = make_passed_output(make_dut_run(HEAD, PASS))

        assert plan(make_worked(), output) == Plan(
            None, [PASSED_ON_HEAD, *make_ready_effects(7)]
        )

    def test_pushes_a_passing_fix_and_reports_each_dut_run_on_github(self) -> None:
        output = make_passed_output(
            make_dut_run(HEAD, FAIL),
            make_dut_run(FIX, FAIL),
            make_dut_run(REWRITTEN, FAIL),
            make_dut_run(TIP, FAIL),
            make_dut_run(TIP, PASS),
        )

        assert plan(make_worked(TIP, frozenset({TIP, FIX})), output) == Plan(
            PUSH_FIX,
            [
                make_failed_check_run(HEAD),
                make_failed_check_run(FIX),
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
        assert plan(make_worked(), output) == Plan(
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

        assert plan(make_worked(tip), output) == Plan(
            None, [*check_runs, BLOCKED, make_blocked_comment(NOT_PASSED, reason)]
        )

    def test_posts_a_spec_gap_on_the_pr_and_blocks_it(self) -> None:
        gaps = "## What the run established\n\n- Facts.\n\n## Spec gaps\n\n1. **Q**"
        output = {"outcome": "spec_gap", "spec_gaps": gaps}

        summary = "Spec gap found by an AFK agent session while working this PR."
        comment = Comment(number=7, body=f"{summary}\n\n{gaps}")
        assert plan(make_worked(), output) == Plan(None, [BLOCKED, comment])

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
        assert plan(make_worked(), reported) == Plan(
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
                ("### car\n\n```\n" + "\n".join(["x" * 2000] * 50))[:65535],
                id="keeps the check run's text within GitHub's limit",
            ),
        ],
    )
    def test_trims_a_failing_suite_s_output(self, output: str, text: str) -> None:
        failing = {"suite": "car", "result": "fail", "output": output}

        check_run = make_check_run(HEAD, "failure", "1 failed", "| car | fail |", text)
        comment = make_blocked_comment(NOT_PASSED, "The motor never spins.")
        assert plan(
            make_worked(), make_blocked_output(make_dut_run(HEAD, failing))
        ) == Plan(None, [check_run, BLOCKED, comment])


class TestRun:
    def test_marks_the_pr_in_progress_for_its_dut_run_then_releases_it(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(make_passed_output(make_dut_run(HEAD, PASS)))

        session = run_session(tmp_path, car_key, Car(agent))

        assert session.effects == as_json(
            [IN_PROGRESS, PASSED_ON_HEAD, *make_ready_effects(7), RELEASE]
        )

    @pytest.mark.parametrize(
        ("view", "refusal"),
        [
            pytest.param(
                make_view(state="MERGED"),
                "Refused to run: this PR is merged.",
                id="a PR that is not open",
            ),
            pytest.param(
                make_view(isCrossRepository=True),
                "Refused to run: this PR's branch is in a fork, and an AFK run never "
                "runs a fork's code with the repository's secrets.",
                id="a PR from a fork",
            ),
            pytest.param(
                make_view(labels=[]),
                f"Refused to run: this PR is not labelled `{NEEDS_CAR}`.",
                id="a PR without needs-car",
            ),
            pytest.param(
                make_view(labels=[{"name": NEEDS_CAR}, {"name": "afk:blocked"}]),
                "Refused to run: this PR is labelled `afk:blocked`.",
                id="a blocked PR",
            ),
            pytest.param(
                make_view(labels=[{"name": NEEDS_CAR}, {"name": "afk:in-progress"}]),
                "Refused to run: this PR is labelled `afk:in-progress`.",
                id="a PR in progress",
            ),
        ],
    )
    def test_refuses_without_a_write_or_an_agent(
        self, tmp_path: Path, car_key: CarKey, view: dict[str, Any], refusal: str
    ) -> None:
        agent = AgentLauncherSpy(None)

        session = run_session(tmp_path, car_key, Car(agent, view))

        ended = session.ended
        assert isinstance(ended, SystemExit)
        assert (str(ended.code), session.effects, agent.prompts) == (refusal, [], [])

    def test_pushes_a_passing_fix_with_its_commits_on_github(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        output = make_passed_output(
            make_dut_run(FIX, FAIL),
            make_dut_run(REWRITTEN, FAIL),
            make_dut_run(TIP, PASS),
        )
        agent = AgentLauncherSpy(output, committed=True)
        pushed: dict[tuple[str, ...], str] = {
            ("rev-list", f"{HEAD}..{TIP}"): f"{TIP}\n{FIX}\n"
        }

        session = run_session(tmp_path, car_key, Car(agent, git_reads=pushed))

        published = [make_failed_check_run(FIX), PASSED_ON_TIP]
        assert session.effects == as_json(
            [IN_PROGRESS, PUSH_FIX, *published, *make_ready_effects(7), RELEASE]
        )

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
            pytest.param(
                "not json",
                0,
                "The agent's structured output is not JSON.",
                id="names an output that is not JSON",
            ),
            pytest.param(
                make_output("done"),
                0,
                f"{MISMATCH} `$.outcome`.",
                id="names an unknown outcome",
            ),
            pytest.param(
                make_output("blocked"),
                0,
                f"{MISMATCH} `$`.",
                id="names a blocked output without a reason",
            ),
            pytest.param(
                make_passed_output(make_dut_run(HEAD)),
                0,
                f"{MISMATCH} `$.dut_runs[0].suites`.",
                id="names a DUT run without a suite",
            ),
            pytest.param(
                make_passed_output(make_dut_run(HEAD, {"suite": "car"})),
                0,
                f"{MISMATCH} `$.dut_runs[0].suites[0]`.",
                id="names a suite without a result",
            ),
            pytest.param(
                {**make_passed_output(), "already_covered": [{"problem": "Slow."}]},
                0,
                f"{MISMATCH} `$.already_covered[0]`.",
                id="names a covered follow-up without its ticket",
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
        agent = AgentLauncherSpy(output, exit_status=exit_status)

        session = run_session(tmp_path, car_key, Car(agent))

        summary = "The car agent session's agent failed on this PR."
        assert session.effects == as_json(
            [IN_PROGRESS, BLOCKED, make_blocked_comment(summary, reason), RELEASE]
        )

    def test_blocks_a_refused_hand_over_with_its_refusal_alone(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(
            make_passed_output(make_dut_run(TIP, PASS)), committed=True
        )
        protected: dict[tuple[str, ...], str] = {
            ("--no-replace-objects", "log"): "tools/x.py\0"
        }

        session = run_session(tmp_path, car_key, Car(agent, git_reads=protected))

        body = (
            "The car agent session refused its agent's hand-over.\n\n"
            "**Reason:** Refused to publish: the agent's commits change tools/x.py. "
            "Code under .github/ and tools/ runs with the AFK App's write token, "
            "so only a human changes it."
        )
        assert session.effects == as_json(
            [IN_PROGRESS, BLOCKED, Comment(number=7, body=body), RELEASE]
        )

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
        agent = AgentLauncherSpy(output, committed=True)
        remote: dict[tuple[str, ...], str] = {
            ("ls-remote",): f"{remote_head}\trefs/heads/afk/issue-7\n"
        }
        push = ("-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "push")
        car = Car(agent, git_reads=remote, git_failing=push, dry_run=False)

        session = run_session(tmp_path, car_key, car)

        body = (
            "The car agent session could not push its fix to this PR.\n\n"
            f"**Reason:** {reason}\n\n{RETRY}"
        )
        assert writes(session) == [
            ["issue", "edit", "7", "--add-label", "afk:in-progress"],
            ["issue", "edit", "7", "--add-label", "afk:blocked"],
            ["issue", "comment", "7", "--body", body],
            ["issue", "edit", "7", "--remove-label", "afk:in-progress"],
        ]

    @pytest.mark.parametrize(
        ("dry_run", "access"),
        [
            pytest.param(False, "write", id="mints write tokens"),
            pytest.param(True, "read", id="mints read tokens for a dry run"),
        ],
    )
    def test_mints_a_token_at_the_start_and_another_after_the_agent(
        self, tmp_path: Path, car_key: CarKey, *, dry_run: bool, access: str
    ) -> None:
        agent = AgentLauncherSpy(make_passed_output(make_dut_run(HEAD, PASS)))

        session = run_session(tmp_path, car_key, Car(agent, dry_run=dry_run))

        token = [
            f"permissions[checks]={access}",
            f"permissions[contents]={access}",
            f"permissions[issues]={access}",
            "permissions[metadata]=read",
            f"permissions[pull_requests]={access}",
        ]
        assert mints(session) == [token, token]

    @pytest.mark.parametrize(
        ("car", "error"),
        [
            pytest.param(
                Car(AgentLauncherSpy(None, interrupted=True)),
                KeyboardInterrupt,
                id="at Ctrl-C",
            ),
            pytest.param(
                Car(AgentLauncherSpy(None), git_failing=("clone",)),
                CalledProcessError,
                id="when a command of the session fails",
            ),
        ],
    )
    def test_releases_the_pr_alone_and_raises_the_error(
        self, tmp_path: Path, car_key: CarKey, car: Car, error: type[BaseException]
    ) -> None:
        session = run_session(tmp_path, car_key, car)

        assert (type(session.ended), session.effects) == (
            error,
            as_json([IN_PROGRESS, RELEASE]),
        )

    def test_releases_the_pr_when_marking_it_in_progress_fails(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        add = ("issue", "edit", "7", "--add-label")
        car = Car(AgentLauncherSpy(None), gh_failing=add, dry_run=False)

        session = run_session(tmp_path, car_key, car)

        assert writes(session) == [
            ["issue", "edit", "7", "--add-label", "afk:in-progress"],
            ["issue", "edit", "7", "--remove-label", "afk:in-progress"],
        ]

    def test_prompts_the_agent_with_its_pr_and_its_output_schema(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        agent = AgentLauncherSpy(make_passed_output(make_dut_run(HEAD, PASS)))
        view = make_view(
            comments=[{"author": {"login": "ltowarek"}, "body": "Costs $5."}],
            reviews=[
                {"author": None, "state": "COMMENTED", "body": "Looks slow."},
                {"author": {"login": "ltowarek"}, "state": "APPROVED", "body": ""},
            ],
        )

        run_session(tmp_path, car_key, Car(agent, view))

        package = Path(__file__).parents[1] / "src/afk/car_agent_session"
        expected = (package / "prompt.md").read_text()
        for name, value in {
            "$schema": (package / "output.schema.json").read_text().strip(),
            "$python": sys.executable,
            "$number": "7",
            "$repository": REPOSITORY,
            "$branch": "afk/issue-7",
            "$head": HEAD,
            "$$": "$",
            "$pull_request": "### Spin the motor\n\nCloses #6.\n\n"
            "### Comment by ltowarek\n\nCosts $5.\n\n"
            "### Review by ghost: COMMENTED\n\nLooks slow.",
        }.items():
            expected = expected.replace(name, value)
        assert agent.prompts == [expected]
