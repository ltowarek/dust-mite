"""Refuse the AFK agent's protected changes; read its error and covered follow-ups."""

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from afk.agent_output import ReportedFollowUps
from afk.effects import CreateIssue
from afk.git import read_changed_files, read_merged_files
from afk.runner import Runner

_LINE_BREAK = re.compile(r"\s*\n\s*")


def protected(paths: Iterable[str]) -> list[str]:
    """Return the changed files under `.github/` or `tools/`, sorted and unique."""
    # Code here runs with the AFK App's write token in later runs (ADR 0008).
    return sorted({path for path in paths if path.startswith((".github/", "tools/"))})


def agent_error(execution: list[dict[str, Any]]) -> str:
    """Return the error that the agent's last message reports, if any."""
    if not execution:
        return ""
    last = execution[-1]
    if last.get("type") != "result" or not last.get("is_error"):
        return ""
    # An agent that runs out of attempts or turns reports `errors`, and no `result`.
    return str(last.get("result") or "\n".join(last.get("errors") or []))


def already_covered(reported_follow_ups: ReportedFollowUps) -> tuple[str, ...]:
    """Return one list item per follow-up already covered, if any."""
    return tuple(
        f"- {_LINE_BREAK.sub(' ', item.problem)} Covered by #{item.covered_by}."
        for item in reported_follow_ups.already_covered
    )


def follow_up_issues(
    reported_follow_ups: ReportedFollowUps, header: str
) -> list[CreateIssue]:
    """Return a ticket for each follow-up in `reported_follow_ups`, under `header`."""
    return [
        CreateIssue(
            title=follow_up.title,
            body=f"{header}\n\n{follow_up.body}\n",
            labels=(
                "needs-triage",
                "source:follow-up",
                follow_up.type,
                *follow_up.components,
            ),
        )
        for follow_up in reported_follow_ups.follow_ups
    ]


def read_agent_error(env: Mapping[str, str]) -> str:
    """Return the error in the agent's execution file, if any."""
    execution_file = env.get("AFK_EXECUTION_FILE", "")
    execution = json.loads(Path(execution_file).read_text()) if execution_file else []
    return agent_error(execution)


def refuse_protected_changes(git: Runner, env: Mapping[str, str], base: str) -> None:
    """Fail when an agent commit after `base` changes `.github/` or `tools/`."""
    _refuse(read_changed_files(git, env, base))


def refuse_protected_merge(
    git: Runner, env: Mapping[str, str], head: str, main: str
) -> None:
    """Fail when an agent commit beyond `head` and `main` changes a protected path."""
    _refuse(read_merged_files(git, env, head, main))


def _refuse(changed: Iterable[str]) -> None:
    refused = protected(changed)
    if refused:
        msg = (
            f"Refused to publish: the agent's commits change {', '.join(refused)}. "
            "Code under .github/ and tools/ runs with the AFK App's write token, "
            "so only a human changes it."
        )
        raise SystemExit(msg)
