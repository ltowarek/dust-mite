"""Structured outputs that agents hand over, that several test modules share."""

import json
from collections.abc import Mapping
from typing import Any, TypeVar

from afk.agent_output import AgentOutput, InvalidOutput, OutputKind

__test__ = False

PR_BODY = {
    "summary": "Adds a thing.",
    "evidence": {"before": "No thing.", "after": "A thing."},
    "merge_danger": {"door": "two-way", "blast_radius": "tiny"},
}

RENDERED_PR_BODY = (
    "## Summary\n\nAdds a thing.\n\n"
    "## Evidence\n\n**Before:** No thing.\n\n**After:** A thing.\n\n"
    "## Merge Danger\n\n**Door:** two-way\n\n**Blast Radius:** tiny"
)

Output = TypeVar("Output", bound=AgentOutput)


def make_outcome_output(name: str, **fields: object) -> dict[str, Any]:
    """Return an output whose outcome `name` holds `fields`, without follow-ups."""
    return {"outcome": {name: fields}, "follow_ups": [], "already_covered": []}


def make_output(**fields: object) -> dict[str, Any]:
    """Return an AFK run's output for finished work, with `fields` of its outcome."""
    done = {"pr_title": "feat: add a thing", "pr_body": PR_BODY, "dut_run": "none"}
    return make_outcome_output("done", **{**done, **fields})


def make_pr_run_output(**fields: object) -> dict[str, Any]:
    """Return the output of an AFK run on a PR that did nothing, with `fields`."""
    return {
        "thread_replies": [],
        "inline_comments": [],
        "top_level_comments": [],
        "dut_run": "none",
        "follow_ups": [],
        "already_covered": [],
        **fields,
    }


def make_update_branch_output(**fields: object) -> dict[str, Any]:
    """Return an update-branch run's output after a conflict, with `fields`."""
    return {
        "conflict_summary": "Kept both lines.",
        "dut_run": "none",
        "follow_ups": [],
        "already_covered": [],
        **fields,
    }


def parse_valid(kind: OutputKind[Output], output: Mapping[str, Any]) -> Output:
    """Return `output` as `kind` parses it, failing when it is invalid."""
    match kind.parse(json.dumps(output)):
        case InvalidOutput(reason=reason):
            raise AssertionError(reason)
        case parsed:
            return parsed
