"""End an AFK run on a ticket, and queue or continue its spec."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk import finish
from afk.comment import CommentBody
from afk.effects import (
    CloseIssue,
    Comment,
    CommentPullRequest,
    DispatchWorkflow,
    EditLabels,
    Effect,
)
from afk.finish import AfkRun, Needs
from afk.labels import Label
from afk.runner import Runner
from afk.writer import Writer


@dataclass(frozen=True)
class RunFinish:
    """The afk-run workflow's part of the finish phase, for a ticket or spec."""

    needs: Needs
    block: bool
    queue: bool
    spec: bool
    child_ticket: int | None
    branch: str
    last_run: bool
    outcome: str
    needs_car_reason: str
    pr_url: str
    sha: str
    command = "/afk implement"

    @classmethod
    def parse(cls, needs: Mapping[str, Any]) -> "RunFinish":
        """Read the finish job's `needs` context; its `implement` job runs the agent."""
        check = needs["check"]["outputs"]
        publish = needs["publish"]["outputs"]
        child_ticket = check.get("child-ticket")
        return cls(
            needs=Needs.parse(needs, "implement"),
            block=check.get("block") == "true",
            queue=check.get("queue") == "true",
            spec=check.get("spec") == "true",
            child_ticket=int(child_ticket) if child_ticket else None,
            branch=check.get("branch", ""),
            last_run=check.get("last-run") == "true",
            outcome=publish.get("outcome", ""),
            needs_car_reason=publish.get("needs-car-reason", ""),
            pr_url=publish.get("pr-url", ""),
            sha=publish.get("sha", ""),
        )

    def worked(self, run: AfkRun) -> int:
        """Return the spec's child ticket, or the ticket itself."""
        return self.child_ticket or run.number

    def refused(self, run: AfkRun) -> list[Effect]:
        """Refuse the run, labelling a ticket or spec that the check job blocks."""
        refusal = finish.refuse(run, self.needs)
        if not (refusal and self.block):
            return refusal
        return [EditLabels(number=run.number, add=(Label.BLOCKED,)), *refusal]

    def failure(self, run: AfkRun) -> str:
        """Return the sentence that opens the run's failure report."""
        if self.spec:
            return f"The AFK run failed on child ticket #{self.worked(run)}"
        return "The AFK run failed"

    def published(self, run: AfkRun) -> list[Effect]:
        """Comment the follow-ups already covered on the PR; close a child ticket."""
        effects: list[Effect] = []
        body = finish.covered_follow_ups(self.needs)
        if body and self.pr_url:
            effects.append(CommentPullRequest(branch=self.branch, body=body))
        if self.spec and self.sha:
            text = CommentBody(summary=f"Implemented in {self.sha}").render()
            effects.append(CloseIssue(number=self.worked(run), comment=text))
        return effects

    def ended(self, run: AfkRun) -> list[Effect]:
        """Stop, queue or continue a spec; a queued or continued spec reacts later."""
        effects = self._stop_spec(run)
        if self.queue:
            return [*effects, *self._queue(run), *finish.release(run)]
        if self.spec and self.sha and not self.last_run:
            return [*effects, self._dispatch_next_run(run)]
        done = self.needs.done and self.outcome == "done"
        return [*effects, *finish.end(run, done=done)]

    def _stop_spec(self, run: AfkRun) -> list[Effect]:
        if not (self.spec and self.needs.implemented and not self.sha):
            return []
        if self.outcome == "needs_car":
            reason = f"Finding the fix needs the car: {self.needs_car_reason}"
        else:
            reason = "It has a spec gap, whose questions are on it."
        return finish.stop(
            run.number,
            f"AFK spec implementation stopped at child ticket #{self.worked(run)}",
            reason,
            f"Comment `{self.command}` to resume it.",
        )

    @staticmethod
    def _queue(run: AfkRun) -> list[Effect]:
        # The marker carries the AFK command to the run that promote-queued dispatches.
        marker = f"<!-- afk-command: {run.comment_id or ''} -->"
        return [
            EditLabels(number=run.number, add=(Label.QUEUED,)),
            Comment(
                number=run.number,
                body=CommentBody(
                    summary=f"Queued (`{Label.QUEUED}`) until one of its child "
                    "tickets is unblocked.",
                    marker=marker,
                ).render(),
            ),
        ]

    @staticmethod
    def _dispatch_next_run(run: AfkRun) -> DispatchWorkflow:
        inputs = {"number": str(run.number)}
        if run.comment_id is not None:
            inputs["comment-id"] = str(run.comment_id)
        return DispatchWorkflow(workflow="afk-run.yml", inputs=inputs)


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Make the run's last writes; after a failed one, report and release the ticket."""
    finish.run(gh, env, writer, RunFinish.parse)
