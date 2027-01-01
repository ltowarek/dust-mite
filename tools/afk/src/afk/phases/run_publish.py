"""Publish an AFK run's work from the agent's structured output."""

import json
from collections.abc import Mapping

from afk.git import read_head
from afk.github import run_url
from afk.runner import Runner
from afk.ticket_publish import PublishedAfkRun, plan, read_open_pull_request
from afk.writer import Writer


def _published(env: Mapping[str, str]) -> PublishedAfkRun:
    return PublishedAfkRun(
        repository=env["GH_REPO"],
        ticket=int(env["AFK_TICKET"]),
        worked_ticket=int(env["AFK_WORKED_TICKET"]),
        branch=env["AFK_BRANCH"],
        last_run=env["AFK_LAST_RUN"] == "true",
        url=run_url(env),
    )


def run(gh: Runner, git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Publish the agent's work, which the receive phase took in, or hand it on."""
    output = json.loads(env["AFK_AGENT_OUTPUT"])
    published = _published(env)
    done = output["outcome"] == "done"
    open_pr = read_open_pull_request(gh, env, published.branch) if done else None
    writer.set_output("outcome", output["outcome"])
    writer.set_output("needs-car-reason", output.get("needs_car_reason", ""))
    for effect in plan(output, published, open_pr):
        writer.write(effect)
    if done:
        pr_url = read_open_pull_request(gh, env, published.branch)
        writer.set_output("pr-url", pr_url or "")
        writer.set_output("sha", read_head(git, env))
