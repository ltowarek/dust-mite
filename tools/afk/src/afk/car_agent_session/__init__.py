"""Give one needs-car PR its DUT run on the car, with one fresh agent."""

import functools
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from string import Template
from typing import Any, assert_never

import jsonschema

from afk import pr_check
from afk.agent import already_covered, follow_up_issues
from afk.car_agent import (
    AGENT_TIMEOUT_MINUTES,
    MAX_TURNS,
    TIMED_OUT,
    AgentLauncher,
    AgentRun,
    AgentTools,
    clone_at_head,
    launch_on_host,
    mint_gh_token,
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
from afk.github import PullRequest, Token, run_gh
from afk.labels import CAR_VARIANT, Label, needs_car
from afk.pr_check import Refusal, Target
from afk.runner import Runner, capped_runner, runner
from afk.sandbox_receive import receive_hand_over
from afk.writer import Writer


@dataclass(frozen=True)
class WorkedPullRequest:
    """The PR that the agent worked, its last commit, and the commits that it added."""

    pr: PullRequest
    repository: str
    tip: str
    added: frozenset[str]


@dataclass(frozen=True)
class Plan:
    """The push of the agent's fix, if any, and the writes after it."""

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


def _pass_refusal(
    worked: WorkedPullRequest, runs: list[Mapping[str, Any]]
) -> str | None:
    """Return why a reported pass does not count, if it does not."""
    if not runs:
        return "The agent reported a pass, but it reported no DUT run."
    last = runs[-1]
    if last["commit"] != worked.tip:
        return (
            "The agent reported a pass, but its last DUT run is not on the "
            f"commit it handed over, {worked.tip}."
        )
    if any(suite["result"] == "fail" for suite in last["suites"]):
        return "The agent reported a pass, but its last DUT run failed."
    return None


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
    retry = "Remove `afk:blocked` for a car agent session to take this PR again."
    return stop(pr.number, summary, reason, retry)


def _passed(
    worked: WorkedPullRequest, runs: list[Mapping[str, Any]], reported: list[Effect]
) -> Plan:
    pr = worked.pr
    push = PushBranch(repository=worked.repository, branch=pr.branch, lease=pr.head_sha)
    return Plan(
        # A fix reaches the PR only after its DUT run passed.
        push if worked.tip != pr.head_sha else None,
        [
            *_check_runs(runs, {pr.head_sha, *worked.added}),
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


def plan(worked: WorkedPullRequest, output: Mapping[str, Any]) -> Plan:
    """Return the writes that end the PR's work, from the agent's structured output."""
    reported = _reported(worked.pr, output)
    if output["outcome"] == "spec_gap":
        return _spec_gap(worked.pr, reported, output["spec_gaps"])
    runs = output["dut_runs"]
    if output["outcome"] == "blocked":
        return _not_passed(worked.pr, runs, reported, output["reason"])
    refusal = _pass_refusal(worked, runs)
    if refusal is not None:
        return _not_passed(worked.pr, runs, reported, refusal)
    return _passed(worked, runs, reported)


@dataclass(frozen=True)
class AgentFailure:
    """Why an agent left nothing that the session can act on."""

    reason: str


def _agent_output(agent_run: AgentRun) -> Mapping[str, Any] | AgentFailure:
    """Return the structured output that the agent handed over, or its failure."""
    if agent_run.exit_status == TIMED_OUT:
        minutes = AGENT_TIMEOUT_MINUTES
        return AgentFailure(
            f"The agent ran out of its {minutes} minutes and was stopped."
        )
    if agent_run.exit_status != 0:
        # Claude Code exits with an error status at its --max-turns cap, too.
        cause = f"from an error or at its {MAX_TURNS}-turn cap"
        status = agent_run.exit_status
        return AgentFailure(f"The agent exited with status {status}, {cause}.")
    path = agent_run.drop / "agent-output.json"
    if not path.exists():
        return AgentFailure("The agent handed over no structured output.")
    try:
        output: dict[str, Any] = json.loads(path.read_text())
        jsonschema.validate(output, json.loads(_read_schema()))
    except ValueError:
        return AgentFailure("The agent's structured output is not JSON.")
    except jsonschema.ValidationError as error:
        return AgentFailure(
            "The agent's structured output does not match its schema at "
            f"`{error.json_path}`."
        )
    return output


def _read_schema() -> str:
    return resources.files(__package__).joinpath("output.schema.json").read_text()


def _author(entry: Mapping[str, Any]) -> str:
    # GitHub returns no author for a deleted account.
    return (entry.get("author") or {}).get("login") or "ghost"


def _pull_request_text(view: Mapping[str, Any]) -> str:
    """Return the PR's title, body, comments and reviews, as the agent reads them."""
    parts = [f"### {view['title']}", view["body"]]
    parts += [
        f"### Comment by {_author(comment)}\n\n{comment['body']}"
        for comment in view["comments"]
    ]
    parts += [
        f"### Review by {_author(review)}: {review['state']}\n\n{review['body']}"
        for review in view["reviews"]
        if review["body"]
    ]
    return "\n\n".join(parts)


def prompt(pr: PullRequest, repository: str, view: Mapping[str, Any]) -> str:
    """Return the agent's prompt for `pr`, read from this package."""
    template = Template(resources.files(__package__).joinpath("prompt.md").read_text())
    return template.substitute(
        number=pr.number,
        repository=repository,
        branch=pr.branch,
        head=pr.head_sha,
        pull_request=_pull_request_text(view),
        # The package that the session runs from also writes the hand-over.
        python=sys.executable,
        schema=_read_schema().strip(),
    )


def _with_token(gh: Runner, env: Mapping[str, str]) -> dict[str, str]:
    """Return `env` with a new write token; a dry run's has read permissions only."""
    access = "read" if env.get("AFK_DRY_RUN") == "true" else "write"
    writes = ("contents", "pull_requests", "issues", "checks")
    permissions = {**dict.fromkeys(writes, access), "metadata": "read"}
    return {**env, Token.APP: mint_gh_token(gh, env, permissions)}


def _target(view: Mapping[str, Any]) -> PullRequest:
    """Return the PR that `gh pr view` read, or exit with why the session refuses it."""
    labels = {label["name"] for label in view["labels"]}
    # A blocked PR waits for the maintainer; an AFK run is changing one in progress.
    stops = [label for label in (Label.BLOCKED, Label.IN_PROGRESS) if label in labels]
    decision = pr_check.check(view, "")
    match decision:
        case Refusal(body=refusal):
            pass
        case Target() if needs_car(CAR_VARIANT) not in labels:
            label = needs_car(CAR_VARIANT)
            refusal = f"Refused to run: this PR is not labelled `{label}`."
        case Target() if stops:
            refusal = f"Refused to run: this PR is labelled `{stops[0]}`."
        case Target(pull_request=pr):
            return pr
        case _:
            assert_never(decision)
    raise SystemExit(refusal)


@dataclass(frozen=True)
class SessionTools:
    """The programs that a session runs, and the launcher that starts its agent."""

    gh: Runner
    git_in: Callable[[Path], Runner]
    launcher: AgentLauncher


def on_host(gh: Runner) -> SessionTools:
    """Return the tools that run a session on this host, with the agent on it too."""

    def git_in(cwd: Path) -> Runner:
        return runner("git", cwd)

    def claude_in(cwd: Path) -> Runner:
        return capped_runner("claude", cwd, AGENT_TIMEOUT_MINUTES * 60)

    return SessionTools(gh, git_in, functools.partial(launch_on_host, claude_in))


@dataclass(frozen=True)
class _Clone:
    """The session's clone of `pr`, which takes in the agent's commits."""

    git: Runner
    env: Mapping[str, str]
    pr: PullRequest


def _received(clone: _Clone, agent_run: AgentRun) -> WorkedPullRequest:
    """Return the PR with the commits that the session's clone took in."""
    git, env, pr = clone.git, clone.env, clone.pr
    # Without a bundle the agent made no commits, and receive left HEAD alone.
    committed = (agent_run.drop / "agent.bundle").exists()
    tip = read_head(git, env) if committed else pr.head_sha
    added = run_git(git, env, ["rev-list", f"{pr.head_sha}..{tip}"]).split()
    return WorkedPullRequest(pr, env["GH_REPO"], tip, frozenset(added))


def _push_failed(clone: _Clone) -> list[Effect]:
    """Return the writes that block a PR whose fix could not be pushed, and say why."""
    pr = clone.pr
    remote = ["ls-remote", "origin", f"refs/heads/{pr.branch}"]
    remote_head = run_git(clone.git, clone.env, remote).split("\t")[0]
    if remote_head == pr.head_sha:
        reason = f"The push failed with the PR's head still at {pr.head_sha}."
    else:
        moved = f"from {pr.head_sha} to {remote_head}"
        reason = f"The PR's head moved {moved} during the DUT run."
    summary = "The car agent session could not push its fix to this PR"
    return _blocked(pr, summary, reason)


def _write_all(writer: Writer, effects: list[Effect]) -> None:
    for effect in effects:
        writer.write(effect)


def _publish(clone: _Clone, writer: Writer, agent_run: AgentRun) -> None:
    """Take in the agent's hand-over, and make the writes that it leads to."""
    pr = clone.pr
    match _agent_output(agent_run):
        case AgentFailure(reason=reason):
            summary = "The car agent session's agent failed on this PR"
            _write_all(writer, _blocked(pr, summary, reason))
            return
        case output:
            pass
    receive_env = {**clone.env, "AFK_AGENT_WORK_PATH": str(agent_run.drop)}
    if not receive_hand_over(clone.git, receive_env, writer, pr.head_sha, pr.number):
        return
    planned = plan(_received(clone, agent_run), output)
    if planned.push is not None:
        try:
            writer.write(planned.push)
        except subprocess.CalledProcessError:
            _write_all(writer, _push_failed(clone))
            return
    _write_all(writer, planned.writes)


def _read_view(tools: SessionTools, env: Mapping[str, str]) -> dict[str, Any]:
    """Return what the session needs to refuse the PR or to prompt its agent."""
    prompted = ("labels", "title", "body", "comments", "reviews")
    fields = ",".join((*pr_check.VIEW_FIELDS, *prompted))
    args = ["pr", "view", env["AFK_PR"], "--json", fields]
    return dict(json.loads(run_gh(tools.gh, env, Token.APP, args)))


def run(tools: SessionTools, env: Mapping[str, str], writer: Writer) -> None:
    """Give the needs-car PR `AFK_PR` its DUT run, or refuse it without a write."""
    started = _with_token(tools.gh, env)
    view = _read_view(tools, started)
    pr = _target(view)
    release = EditLabels(number=pr.number, remove=(Label.IN_PROGRESS,))
    # The DUT run's containers may leave files that only root can delete.
    with tempfile.TemporaryDirectory(
        prefix="car-agent-session-", ignore_cleanup_errors=True
    ) as folder:
        workdir = Path(folder)
        git = tools.git_in(workdir)
        try:
            # As an AFK run does, so that no other run takes the PR meanwhile.
            in_progress = EditLabels(number=pr.number, add=(Label.IN_PROGRESS,))
            writer.using(git, started).write(in_progress)
            clone_at_head(git, env, pr, workdir / "clone")
            agent_run = start_agent(
                AgentTools(git, tools.launcher),
                env,
                pr,
                workdir / "agent",
                prompt(pr, env["GH_REPO"], view),
            )
            clone = _Clone(tools.git_in(workdir / "clone"), env, pr)
            # Minted after the agent, which may outlast a token's hour.
            ended = writer.using(clone.git, _with_token(tools.gh, env))
            _publish(clone, ended, agent_run)
            ended.write(release)
        except BaseException:  # Ctrl-C too
            # Drops the agent's unpublished commits with the folder; writes made stay.
            writer.using(git, _with_token(tools.gh, env)).write(release)
            raise
