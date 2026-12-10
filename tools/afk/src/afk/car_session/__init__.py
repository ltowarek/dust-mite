"""Give each needs-car PR on the car its DUT run, one fresh agent per PR."""

import json
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from string import Template
from typing import Any

from afk.agent import already_covered, follow_up_issues
from afk.car_agent import (
    AGENT_TIMEOUT_MINUTES,
    MAX_TURNS,
    TIMED_OUT,
    AgentLauncher,
    AgentRun,
    AgentTools,
    mint_gh_token,
    mint_read_only_gh_token,
    start_agent,
)
from afk.comment import CommentBody
from afk.effects import (
    Comment,
    CreateCheckRun,
    EditLabels,
    Effect,
    MarkPullRequestReady,
    PushBranch,
)
from afk.finish import stop
from afk.git import read_head, run_git
from afk.github import PullRequest
from afk.labels import CAR_VARIANT, Label, needs_car
from afk.runner import Runner
from afk.sandbox_receive import receive_hand_over
from afk.writer import Writer

# Returns one item's writer, which writes with its token and pushes with its `git`.
WriterFor = Callable[[str, Runner], Writer]


@dataclass(frozen=True)
class SessionTools:
    """The programs that a session runs, and the launcher that starts each agent."""

    gh: Runner
    git_in: Callable[[Path], Runner]
    launcher: AgentLauncher


@dataclass(frozen=True)
class Item:
    """The PR that an agent worked, its hand-over's last commit, and those it adds."""

    pr: PullRequest
    repository: str
    tip: str
    added: frozenset[str]


@dataclass(frozen=True)
class Plan:
    """An item's push, if any, and the writes after it."""

    push: PushBranch | None
    writes: list[Effect]


def _check_run(commit: str, suites: list[Mapping[str, str]]) -> CreateCheckRun:
    results = [suite["result"] for suite in suites]
    counts = [
        f"{results.count(result)} {name}"
        for result, name in (
            ("pass", "passed"),
            ("fail", "failed"),
            ("not_run", "not run"),
        )
        if result in results
    ]
    rows = "\n".join(
        f"| {suite['suite']} | {suite['result'].replace('_', ' ')} |"
        for suite in suites
    )
    # The last 50 lines show where a suite failed, without its whole log.
    failing = [
        "### {}\n\n```\n{}\n```".format(
            suite["suite"], "\n".join(suite["output"].rstrip().splitlines()[-50:])
        )
        for suite in suites
        if suite["result"] == "fail"
    ]
    return CreateCheckRun(
        name="DUT run",
        commit=commit,
        conclusion="failure" if "fail" in results else "success",
        title=", ".join(counts),
        summary=f"| Suite | Result |\n|---|---|\n{rows}",
        # GitHub refuses a check run whose text is longer.
        text="\n\n".join(failing)[:65535],
    )


def _check_runs(runs: list[Mapping[str, Any]], published: set[str]) -> list[Effect]:
    """Return a check run for each DUT run whose commit is on GitHub."""
    return [
        _check_run(run["commit"], run["suites"])
        for run in runs
        if run["commit"] in published
    ]


def _pass_refusal(item: Item, runs: list[Mapping[str, Any]]) -> str:
    """Return why a reported pass does not count, or "" when it does."""
    if not runs:
        return "The agent reported a pass, but it reported no DUT run."
    last = runs[-1]
    if last["commit"] != item.tip:
        return (
            "The agent reported a pass, but its last DUT run is not on the "
            f"commit it handed over, {item.tip}."
        )
    if any(suite["result"] == "fail" for suite in last["suites"]):
        return "The agent reported a pass, but its last DUT run failed."
    return ""


def _reported(pr: PullRequest, output: Mapping[str, Any]) -> list[Effect]:
    """Return the follow-up tickets, and the comment that lists those covered."""
    worked = f"while working #{pr.number}"
    header = f"> *Follow-up ticket filed by an AFK agent session {worked}.*"
    issues: list[Effect] = [*follow_up_issues(output, header)]
    covered = already_covered(output)
    if not covered:
        return issues
    summary = "Follow-ups this car agent session found are already covered."
    body = CommentBody(summary=summary, covered=covered).render()
    return [*issues, Comment(number=pr.number, body=body)]


def _blocked(pr: PullRequest, summary: str, reason: str) -> list[Effect]:
    retry = "Remove `afk:blocked` for the next car agent session to take this PR again."
    return stop(pr.number, summary, reason, retry)


def _passed(item: Item, runs: list[Mapping[str, Any]], reported: list[Effect]) -> Plan:
    pr = item.pr
    push = PushBranch(repository=item.repository, branch=pr.branch, lease=pr.head_sha)
    return Plan(
        # A fix reaches the PR only after its DUT run passed.
        push if item.tip != pr.head_sha else None,
        [
            *_check_runs(runs, {pr.head_sha, *item.added}),
            *reported,
            EditLabels(number=pr.number, remove=(needs_car(CAR_VARIANT),)),
            MarkPullRequestReady(branch=pr.branch),
        ],
    )


def _not_passed(
    pr: PullRequest, runs: list[Mapping[str, Any]], reported: list[Effect], reason: str
) -> Plan:
    summary = "The car agent session could not make this PR pass its DUT run"
    # Only the PR's head is on GitHub: nothing of the agent's is pushed.
    return Plan(
        None,
        [
            *_check_runs(runs, {pr.head_sha}),
            *reported,
            *_blocked(pr, summary, reason),
        ],
    )


def _spec_gap(pr: PullRequest, reported: list[Effect], spec_gaps: str) -> Plan:
    summary = "Spec gap found by an AFK agent session while working this PR."
    body = CommentBody(summary=summary, details=spec_gaps).render()
    # Unlike a ticket's, a PR's spec gap keeps needs-car for after the answer.
    return Plan(
        None,
        [
            *reported,
            EditLabels(number=pr.number, add=(Label.BLOCKED,)),
            Comment(number=pr.number, body=body),
        ],
    )


def plan(item: Item, output: Mapping[str, Any]) -> Plan:
    """Return the writes that end an item, from its agent's structured output."""
    reported = _reported(item.pr, output)
    if output["outcome"] == "spec_gap":
        return _spec_gap(item.pr, reported, output["spec_gaps"])
    runs = output.get("dut_runs") or []
    if output["outcome"] == "blocked":
        return _not_passed(item.pr, runs, reported, output["reason"])
    refusal = _pass_refusal(item, runs)
    if refusal:
        return _not_passed(item.pr, runs, reported, refusal)
    return _passed(item, runs, reported)


def _agent_failure(run: AgentRun) -> tuple[str, Mapping[str, Any]]:
    """Return why the agent failed and "", or "" and its structured output."""
    if run.exit_status == TIMED_OUT:
        minutes = AGENT_TIMEOUT_MINUTES
        return f"The agent ran out of its {minutes} minutes and was stopped.", {}
    if run.exit_status != 0:
        # Claude Code exits with an error status at its --max-turns cap, too.
        cause = f"from an error or at its {MAX_TURNS}-turn cap"
        return f"The agent exited with status {run.exit_status}, {cause}.", {}
    path = run.drop / "agent-output.json"
    if not path.exists():
        return "The agent handed over no structured output.", {}
    output = _read_output(path)
    if output is None:
        unread = (
            "The agent's structured output is not one that a car agent session reads."
        )
        return unread, {}
    return "", output


def _read_output(path: Path) -> Mapping[str, Any] | None:
    """Return the output at `path` if it holds every field that planning reads."""
    texts = {"passed": (), "blocked": ("reason",), "spec_gap": ("spec_gaps",)}
    try:
        output = json.loads(path.read_text())
        runs = output.get("dut_runs") or []
        suites = [suite for run in runs for suite in run["suites"]]
        strings = [
            *(output[name] for name in texts[output["outcome"]]),
            *(run["commit"] for run in runs),
            *(suite[key] for suite in suites for key in ("suite", "output")),
            *(
                follow_up[key]
                for follow_up in output.get("follow_ups") or []
                for key in ("title", "body", "type")
            ),
            *(item["problem"] for item in output.get("already_covered") or []),
        ]
        results = {suite["result"] for suite in suites}
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None
    readable = all(isinstance(text, str) for text in strings)
    if not readable or not results <= {"pass", "fail", "not_run"}:
        return None
    return dict(output)


def prompt(pr: PullRequest, repository: str) -> str:
    """Return the agent's prompt for `pr`, read from this package."""
    files = resources.files(__package__)
    template = Template(files.joinpath("prompt.md").read_text())
    return template.substitute(
        number=pr.number,
        repository=repository,
        branch=pr.branch,
        head=pr.head_sha,
        # The package that the desk script runs from also writes the hand-over.
        python=sys.executable,
        schema=files.joinpath("output.schema.json").read_text().strip(),
    )


def _mint_write_token(gh: Runner, env: Mapping[str, str]) -> str:
    """Return the item's write token; a dry run's has read permissions only."""
    access = "read" if env.get("AFK_DRY_RUN") == "true" else "write"
    writes = ("contents", "pull_requests", "issues", "checks")
    return mint_gh_token(gh, env, {**dict.fromkeys(writes, access), "metadata": "read"})


def _read_queue(gh: Runner, env: Mapping[str, str]) -> list[PullRequest]:
    """Return the open needs-car PRs that a session may take, oldest first."""
    label = needs_car(CAR_VARIANT)
    fields = "number,headRefName,headRefOid,createdAt,labels"
    args = ["pr", "list", "--state", "open", "--label", label, "--json", fields]
    token = mint_read_only_gh_token(gh, env)
    listed = json.loads(gh([*args, "--limit", "100"], {**env, "GH_TOKEN": token}))
    # A blocked PR waits for the maintainer; an AFK run is changing one in progress.
    skipped = {Label.BLOCKED, Label.IN_PROGRESS}
    return [
        PullRequest(pr["number"], pr["headRefName"], pr["headRefOid"])
        for pr in sorted(listed, key=lambda pr: pr["createdAt"])
        if not skipped & {label["name"] for label in pr["labels"]}
    ]


@dataclass(frozen=True)
class _Session:
    tools: SessionTools
    env: Mapping[str, str]
    writer_for: WriterFor
    workdir: Path

    def work(self, pr: PullRequest) -> None:
        """Give `pr` its DUT run, and make the writes that end it."""
        git = self.tools.git_in(self.workdir / "clone")
        # The script's clone starts on the PR's head, which the hand-over builds on.
        run_git(git, self.env, ["fetch", "--quiet", "origin", pr.head_sha])
        run_git(git, self.env, ["update-ref", "--no-deref", "HEAD", pr.head_sha])
        parent = self.workdir / f"pr-{pr.number}"
        try:
            self._run_agent(git, pr, parent)
        except KeyboardInterrupt:
            # Drops the item's unpublished commits; the next session starts it over.
            run_git(git, self.env, ["update-ref", "--no-deref", "HEAD", pr.head_sha])
            raise
        finally:
            # The DUT run's containers may leave files that only root can delete.
            shutil.rmtree(parent, ignore_errors=True)

    def _run_agent(self, git: Runner, pr: PullRequest, parent: Path) -> None:
        tools, env = self.tools, self.env
        agent_tools = AgentTools(tools.gh, tools.git_in(self.workdir), tools.launcher)
        run = start_agent(agent_tools, env, pr, parent, prompt(pr, env["GH_REPO"]))
        writer = self.writer_for(_mint_write_token(tools.gh, env), git)
        failure, output = _agent_failure(run)
        receive_env = {**env, "AFK_AGENT_WORK_PATH": str(run.drop)}
        if failure:
            summary = "The car agent session's agent failed on this PR"
            for effect in _blocked(pr, summary, failure):
                writer.write(effect)
        elif receive_hand_over(git, receive_env, writer, pr.head_sha, pr.number):
            # Without a bundle the agent made no commits, and receive left HEAD alone.
            committed = (run.drop / "agent.bundle").exists()
            tip = read_head(git, env) if committed else pr.head_sha
            between = run_git(git, env, ["rev-list", f"{pr.head_sha}..{tip}"])
            item = Item(pr, env["GH_REPO"], tip, frozenset(between.split()))
            self._write(git, writer, pr, plan(item, output))
        writer.report()

    def _write(self, git: Runner, writer: Writer, pr: PullRequest, plan: Plan) -> None:
        """Push, then write the rest; a failed push blocks the PR instead."""
        if plan.push is not None:
            try:
                writer.write(plan.push)
            except subprocess.CalledProcessError:
                remote = ["ls-remote", "origin", f"refs/heads/{pr.branch}"]
                remote_head = run_git(git, self.env, remote).split("\t")[0]
                summary = "The car agent session could not push its fix to this PR"
                reason = (
                    f"The push failed with the PR's head still at {pr.head_sha}."
                    if remote_head == pr.head_sha
                    else f"The PR's head moved from {pr.head_sha} to {remote_head} "
                    "during the DUT run."
                )
                for effect in _blocked(pr, summary, reason):
                    writer.write(effect)
                return
        for effect in plan.writes:
            writer.write(effect)


def run_session(
    tools: SessionTools, env: Mapping[str, str], writer_for: WriterFor, workdir: Path
) -> None:
    """Give each needs-car PR on the car its DUT run, oldest first, once each."""
    url = f"https://github.com/{env['GH_REPO']}.git"
    clone = ["clone", "--quiet", url, str(workdir / "clone")]
    run_git(tools.git_in(workdir), env, clone)
    session = _Session(tools, env, writer_for, workdir)
    done: set[int] = set()
    # Read again after each item, so a PR labelled meanwhile is still taken.
    while queue := [pr for pr in _read_queue(tools.gh, env) if pr.number not in done]:
        done.add(queue[0].number)
        session.work(queue[0])
