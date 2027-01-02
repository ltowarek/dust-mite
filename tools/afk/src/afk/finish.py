"""End an AFK run: report how it ended, then release its ticket or PR."""

import json
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol

from afk.agent import already_covered, follow_up_issues
from afk.agent_output import AgentOutput, InvalidOutput, OutputKind, ReportedFollowUps
from afk.comment import CommentBody
from afk.effects import (
    CloseIssue,
    Comment,
    EditLabels,
    Effect,
    React,
    Reaction,
    Unreact,
)
from afk.github import Token, read_own_reaction, run_gh, run_url, text
from afk.labels import Label
from afk.runner import Runner
from afk.writer import Writer

_STOPPED = {"failure", "cancelled"}
_STEP_SEPARATOR = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "
# The runner adds it to every failed step, so it names no cause.
_EXIT_CODE = re.compile(r"Process completed with exit code \d+\.")


@dataclass(frozen=True)
class AfkRun:
    """The AFK run that ends."""

    number: int
    comment_id: int | None
    url: str
    eyes_reaction_id: int | None = None


def _reported_follow_ups(kind: OutputKind[AgentOutput], text: str) -> ReportedFollowUps:
    """Return the follow-ups in an agent's output, or none when it is invalid."""
    match kind.parse(text):
        case InvalidOutput():
            return ReportedFollowUps()
        case output:
            return output.reported_follow_ups


@dataclass(frozen=True)
class Needs:
    """How the run's check, agent and publish jobs ended, and what every run reads."""

    check_result: str
    refusal: str
    agent_result: str
    publish_result: str
    reported_follow_ups: ReportedFollowUps
    agent_error: str

    @classmethod
    def parse(
        cls, needs: Mapping[str, Any], agent_job: str, kind: OutputKind[AgentOutput]
    ) -> "Needs":
        """Read the finish job's `needs` context, whose `agent_job` runs the agent."""
        check = needs["check"]["outputs"]
        agent = needs[agent_job]["outputs"]
        return cls(
            check_result=needs["check"]["result"],
            refusal=check.get("refusal", ""),
            agent_result=needs[agent_job]["result"],
            publish_result=needs["publish"]["result"],
            reported_follow_ups=_reported_follow_ups(
                kind, agent.get("agent-output") or ""
            ),
            agent_error=agent.get("agent-error", ""),
        )

    @property
    def failed(self) -> bool:
        """Whether the check, agent or publish job failed or was cancelled."""
        results = (self.check_result, self.agent_result, self.publish_result)
        return any(result in _STOPPED for result in results)

    @property
    def implemented(self) -> bool:
        """Whether the publish job succeeded."""
        return self.publish_result == "success"

    @property
    def done(self) -> bool:
        """Whether the run published its work without a refusal."""
        return not self.refusal and self.implemented


class WorkflowFinish(Protocol):
    """One AFK run workflow's part of the finish phase: its needs and its own writes."""

    @property
    def needs(self) -> Needs:
        """What every run's jobs output."""
        ...

    @property
    def command(self) -> str:
        """The AFK command that retries the run."""
        ...

    def worked(self, run: AfkRun, /) -> int:
        """Return the ticket or PR that the run worked on."""
        ...

    def refused(self, run: AfkRun, /) -> list[Effect]:
        """Return the writes that refuse the run, empty when the check job did not."""
        ...

    def failure(self, run: AfkRun, /) -> str:
        """Return the sentence that opens the run's failure report."""
        ...

    def published(self, run: AfkRun, /) -> list[Effect]:
        """Return the writes after the follow-up tickets, before afk:blocked clears."""
        ...

    def ended(self, run: AfkRun, /) -> list[Effect]:
        """Return the writes that end the run, after any failure report."""
        ...


@dataclass(frozen=True)
class FailedStep:
    """A run's failed step, named after its job, and the errors its job reported."""

    name: str
    job_id: int | None = None
    errors: tuple[str, ...] = ()


def failed_step(response: Mapping[str, Any]) -> FailedStep | None:
    """Return the first failed or cancelled job of a run attempt, with its step."""
    for job in response["jobs"]:
        steps = job.get("steps") or []
        stopped = [s["name"] for s in steps if s["conclusion"] in _STOPPED]
        if job["conclusion"] in _STOPPED or any(
            s["conclusion"] == "failure" for s in steps
        ):
            name = _STEP_SEPARATOR.join([job["name"], *stopped[:1]])
            return FailedStep(name=name, job_id=job["id"])
    return None


def job_errors(annotations: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """Return the messages of a job's failure annotations that name a cause."""
    return tuple(
        text(a["message"])
        for a in annotations
        if a["annotation_level"] == "failure" and not _EXIT_CODE.fullmatch(a["message"])
    )


def stop(number: int, text: str, reason: str, then: str) -> list[Effect]:
    """Return the writes that block a ticket or PR and say why its work stopped."""
    body = CommentBody(summary=f"{text}.", reason=reason, next_step=then).render()
    return [
        EditLabels(number=number, add=(Label.BLOCKED,)),
        Comment(number=number, body=body),
    ]


def stop_spec(spec: int, child_ticket: int, reason: str, then: str) -> list[Effect]:
    """Return the writes that block a spec whose work stopped at a child ticket."""
    text = f"AFK spec implementation stopped at child ticket #{child_ticket}"
    return stop(spec, text, reason, then)


def close_child_ticket(number: int, sha: str) -> CloseIssue:
    """Return the write that closes a child ticket, implemented in `sha`."""
    return CloseIssue(
        number=number, comment=CommentBody(summary=f"Implemented in {sha}").render()
    )


def release(run: AfkRun) -> list[Effect]:
    """Return the write that takes the run's ticket or PR out of afk:in-progress."""
    return [EditLabels(number=run.number, remove=(Label.IN_PROGRESS,))]


def _react(run: AfkRun, content: Reaction) -> list[Effect]:
    if run.comment_id is None:
        return []
    effects: list[Effect] = [React(comment_id=run.comment_id, content=content)]
    if run.eyes_reaction_id is not None:
        effects.append(
            Unreact(comment_id=run.comment_id, reaction_id=run.eyes_reaction_id)
        )
    return effects


def end(run: AfkRun, *, done: bool) -> list[Effect]:
    """Return the writes that release the run and react to its AFK command."""
    return [*release(run), *_react(run, Reaction.ROCKET if done else Reaction.CONFUSED)]


def refuse(run: AfkRun, needs: Needs) -> list[Effect]:
    """Return the comment of the check job's refusal, if it refused the run."""
    return [Comment(number=run.number, body=needs.refusal)] if needs.refusal else []


def _follow_ups(run: AfkRun, workflow: WorkflowFinish) -> list[Effect]:
    header = (
        "> *Follow-up ticket filed by an AFK agent session while working "
        f"#{workflow.worked(run)}.* ([run]({run.url}))"
    )
    return [*follow_up_issues(workflow.needs.reported_follow_ups, header)]


def covered_follow_ups(needs: Needs) -> str:
    """Return the comment that lists the follow-ups already covered, if any."""
    covered = already_covered(needs.reported_follow_ups)
    if not covered:
        return ""
    return CommentBody(
        summary="Follow-ups this AFK run found are already covered.", covered=covered
    ).render()


def _clear_blocked(run: AfkRun, needs: Needs) -> list[Effect]:
    if not needs.implemented:
        return []
    return [EditLabels(number=run.number, remove=(Label.BLOCKED,))]


def _quote(text: str) -> str:
    return "\n".join(f"> {line}".rstrip() for line in text.splitlines())


def _report_failure(
    run: AfkRun, workflow: WorkflowFinish, step: FailedStep
) -> list[Effect]:
    agent_error = workflow.needs.agent_error
    reason = f"`{step.name}` failed."
    if agent_error:
        reason = f"{reason} The agent reported: {agent_error}"
    errors = [error for error in step.errors if error != agent_error]
    if errors:
        reason = f"{reason} Its job reported:\n\n" + "\n\n".join(map(_quote, errors))
    then = f"Comment `{workflow.command}` to retry."
    return stop(run.number, workflow.failure(run), reason, then)


def plan(
    run: AfkRun, workflow: WorkflowFinish, step: FailedStep | None
) -> list[Effect]:
    """Return the run's last writes, given the failed step when a job failed."""
    needs = workflow.needs
    effects = [
        *workflow.refused(run),
        *_follow_ups(run, workflow),
        *workflow.published(run),
        *_clear_blocked(run, needs),
    ]
    if needs.failed:
        effects += _report_failure(run, workflow, step or FailedStep("unknown step"))
    return [*effects, *workflow.ended(run)]


def plan_failure(run: AfkRun, workflow: WorkflowFinish, failed: str) -> list[Effect]:
    """Return the writes that report and release the run after `failed` failed."""
    step = FailedStep(f"finish{_STEP_SEPARATOR}{failed}")
    return [*_report_failure(run, workflow, step), *end(run, done=False)]


def _finished(env: Mapping[str, str]) -> AfkRun:
    comment_id = env.get("AFK_COMMENT_ID", "")
    return AfkRun(
        number=int(env["AFK_TICKET"]),
        comment_id=int(comment_id) if comment_id else None,
        url=run_url(env),
    )


def _read_failed_step(gh: Runner, env: Mapping[str, str]) -> FailedStep | None:
    endpoint = (
        f"repos/{env['GH_REPO']}/actions/runs/{env['GITHUB_RUN_ID']}"
        f"/attempts/{env['GITHUB_RUN_ATTEMPT']}/jobs?per_page=100"
    )
    step = failed_step(json.loads(run_gh(gh, env, Token.WORKFLOW, ["api", endpoint])))
    if step is None:
        return None
    # A job's id is its check run's id.
    annotations = (
        f"repos/{env['GH_REPO']}/check-runs/{step.job_id}/annotations?per_page=100"
    )
    errors = job_errors(
        json.loads(run_gh(gh, env, Token.WORKFLOW, ["api", annotations]))
    )
    return replace(step, errors=errors)


def run(
    gh: Runner,
    env: Mapping[str, str],
    writer: Writer,
    parse: Callable[[Mapping[str, Any]], WorkflowFinish],
) -> None:
    """Make the run's last writes; after a failed one, report and release the run."""
    finished = _finished(env)
    workflow = parse(json.loads(env["AFK_NEEDS"]))
    doing = "Read the failed step"
    try:
        step = _read_failed_step(gh, env) if workflow.needs.failed else None
        if finished.comment_id is not None:
            doing = "Read the App's eyes reaction"
            eyes_reaction_id = read_own_reaction(
                gh, env, finished.comment_id, Reaction.EYES
            )
            finished = replace(finished, eyes_reaction_id=eyes_reaction_id)
        for effect in plan(finished, workflow, step):
            doing = type(effect).__name__
            writer.write(effect)
    except subprocess.CalledProcessError:
        for effect in plan_failure(finished, workflow, doing):
            writer.write(effect)
        raise
