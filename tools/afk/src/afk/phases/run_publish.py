"""Publish an AFK run's work from the agent's structured output."""

from collections.abc import Mapping
from typing import assert_never

from afk.agent_output import TICKET_RUN, Done, NeedsCar, SpecGap
from afk.git import read_head
from afk.github import run_url
from afk.receive import read_output
from afk.runner import Runner
from afk.ticket_publish import PublishedWork, plan, read_open_pull_request
from afk.writer import Writer


def _published(env: Mapping[str, str]) -> PublishedWork:
    return PublishedWork(
        repository=env["GH_REPO"],
        ticket=int(env["AFK_TICKET"]),
        worked_ticket=int(env["AFK_WORKED_TICKET"]),
        branch=env["AFK_BRANCH"],
        last_run=env["AFK_LAST_RUN"] == "true",
        url=run_url(env),
    )


def run(gh: Runner, git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Publish the agent's work, which the receive phase took in, or hand it on."""
    output = read_output(TICKET_RUN, env["AFK_AGENT_OUTPUT"])
    published = _published(env)
    match output.outcome:
        case Done():
            done, needs_car_reason = True, ""
        case NeedsCar(reason=reason):
            done, needs_car_reason = False, reason
        case SpecGap():
            done, needs_car_reason = False, ""
        case outcome:
            assert_never(outcome)
    open_pr = read_open_pull_request(gh, env, published.branch) if done else None
    writer.set_output("outcome", output.outcome.name)
    writer.set_output("needs-car-reason", needs_car_reason)
    for effect in plan(output, published, open_pr):
        writer.write(effect)
    if done:
        pr_url = read_open_pull_request(gh, env, published.branch)
        writer.set_output("pr-url", pr_url or "")
        writer.set_output("sha", read_head(git, env))
