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

from afk import pr_check
from afk.agent import already_covered, follow_up_issues
from afk.car_agent import (
    AGENT_TIMEOUT_MINUTES,
    MAX_TURNS,
    TIMED_OUT,
    AgentLauncher,
    AgentRun,
    AgentTools,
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
from afk.runner import Runner, group_runner, runner
from afk.sandbox_receive import receive_hand_over
from afk.writer import Writer

# What the session reads to refuse the PR or to prompt its agent.
VIEW_FIELDS = (*pr_check.VIEW_FIELDS, "labels", "title", "body", "comments", "reviews")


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
    retry = "Remove `afk:blocked` for a car agent session to take this PR again."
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
    files = resources.files(__package__)
    template = Template(files.joinpath("prompt.md").read_text())
    return template.substitute(
        number=pr.number,
        repository=repository,
        branch=pr.branch,
        head=pr.head_sha,
        pull_request=_pull_request_text(view),
        # The package that the session runs from also writes the hand-over.
        python=sys.executable,
        schema=files.joinpath("output.schema.json").read_text().strip(),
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
        return group_runner("claude", cwd, AGENT_TIMEOUT_MINUTES * 60)

    return SessionTools(gh, git_in, functools.partial(launch_on_host, claude_in))


def _clone_at_head(
    tools: SessionTools, env: Mapping[str, str], pr: PullRequest, clone: Path
) -> Runner:
    """Clone the repository for the session, and return `git` in it on the PR's head."""
    url = f"https://github.com/{env['GH_REPO']}.git"
    run_git(tools.git_in(clone.parent), env, ["clone", "--quiet", url, str(clone)])
    git = tools.git_in(clone)
    run_git(git, env, ["fetch", "--quiet", "origin", pr.head_sha])
    run_git(git, env, ["update-ref", "--no-deref", "HEAD", pr.head_sha])
    return git


def _received(
    git: Runner, env: Mapping[str, str], pr: PullRequest, agent_run: AgentRun
) -> Item:
    """Return the PR with the commits that the session's clone took in."""
    # Without a bundle the agent made no commits, and receive left HEAD alone.
    committed = (agent_run.drop / "agent.bundle").exists()
    tip = read_head(git, env) if committed else pr.head_sha
    added = run_git(git, env, ["rev-list", f"{pr.head_sha}..{tip}"]).split()
    return Item(pr, env["GH_REPO"], tip, frozenset(added))


def _push_failed(git: Runner, env: Mapping[str, str], pr: PullRequest) -> list[Effect]:
    """Return the writes that block a PR whose fix could not be pushed, and say why."""
    remote = ["ls-remote", "origin", f"refs/heads/{pr.branch}"]
    remote_head = run_git(git, env, remote).split("\t")[0]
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


def _publish(
    git: Runner,
    env: Mapping[str, str],
    writer: Writer,
    pr: PullRequest,
    agent_run: AgentRun,
) -> None:
    """Take in the agent's hand-over, and make the writes that it leads to."""
    failure, output = _agent_failure(agent_run)
    if failure:
        summary = "The car agent session's agent failed on this PR"
        _write_all(writer, _blocked(pr, summary, failure))
        return
    receive_env = {**env, "AFK_AGENT_WORK_PATH": str(agent_run.drop)}
    if not receive_hand_over(git, receive_env, writer, pr.head_sha, pr.number):
        return
    planned = plan(_received(git, env, pr, agent_run), output)
    if planned.push is not None:
        try:
            writer.write(planned.push)
        except subprocess.CalledProcessError:
            _write_all(writer, _push_failed(git, env, pr))
            return
    _write_all(writer, planned.writes)


def run(tools: SessionTools, env: Mapping[str, str], writer: Writer) -> None:
    """Give the needs-car PR `AFK_PR` its DUT run, or refuse it without a write."""
    started = _with_token(tools.gh, env)
    pr_view = ["pr", "view", env["AFK_PR"], "--json", ",".join(VIEW_FIELDS)]
    view = json.loads(run_gh(tools.gh, started, Token.APP, pr_view))
    pr = _target(view)
    release = EditLabels(number=pr.number, remove=(Label.IN_PROGRESS,))
    # The DUT run's containers may leave files that only root can delete.
    with tempfile.TemporaryDirectory(
        prefix="car-agent-session-", ignore_cleanup_errors=True
    ) as folder:
        workdir = Path(folder)
        git = tools.git_in(workdir)
        # As an AFK run does, so that no other run takes the PR meanwhile.
        in_progress = EditLabels(number=pr.number, add=(Label.IN_PROGRESS,))
        writer.using(git, started).write(in_progress)
        try:
            clone_git = _clone_at_head(tools, env, pr, workdir / "clone")
            agent_run = start_agent(
                AgentTools(git, tools.launcher),
                env,
                pr,
                workdir / "agent",
                prompt(pr, env["GH_REPO"], view),
            )
            # Minted after the agent, which may outlast a token's hour.
            ended = writer.using(clone_git, _with_token(tools.gh, env))
            _publish(clone_git, env, ended, pr, agent_run)
            ended.write(release)
        except BaseException:  # Ctrl-C too
            # Drops the agent's unpublished commits with the folder; writes made stay.
            writer.using(git, _with_token(tools.gh, env)).write(release)
            raise
