"""Find the agent steps that a workflow runs under an event their action rejects."""

from collections.abc import Mapping
from dataclasses import dataclass

ACTION = "anthropics/claude-code-action"

# The events that claude-code-action v1.0.290 accepts: ENTITY_EVENT_NAMES and
# AUTOMATION_EVENT_NAMES in its src/github/context.ts.
# A reusable workflow runs under its caller's event.
SUPPORTED_EVENTS = frozenset(
    {
        "issues",
        "issue_comment",
        "pull_request",
        "pull_request_review",
        "pull_request_review_comment",
        "workflow_dispatch",
        "repository_dispatch",
        "schedule",
        "workflow_run",
    }
)

_LOCAL_PREFIXES = ("./", "$/")

# A parsed YAML mapping; its keys need not be strings.
Yaml = Mapping[object, object]


@dataclass(frozen=True)
class Reach:
    """A step that uses the action, reached from `entry` when `event` triggers it."""

    entry: str
    event: str
    path: tuple[str, ...]


def _mapping(value: object) -> Yaml:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _local(uses: str) -> str | None:
    """Return the repository path that a local `uses:` names, or None for any other."""
    for prefix in _LOCAL_PREFIXES:
        if uses.startswith(prefix):
            return uses.removeprefix(prefix).rstrip("/")
    return None


def triggers(workflow: Yaml) -> list[str]:
    """Return the events that start `workflow`, in the order it lists them."""
    # YAML 1.1 reads the bare key `on` as the boolean true.
    on = workflow.get("on", workflow.get(True))
    if isinstance(on, str):
        return [on]
    if isinstance(on, list):
        return [str(event) for event in on]
    return [str(event) for event in _mapping(on)]


def _steps(
    steps: object, files: Mapping[str, Yaml], path: tuple[str, ...]
) -> list[tuple[str, ...]]:
    found: list[tuple[str, ...]] = []
    for step in _list(steps):
        uses = str(_mapping(step).get("uses", ""))
        here = (*path, str(_mapping(step).get("name", uses)))
        if uses.startswith(f"{ACTION}@"):
            found.append(here)
            continue
        target = _local(uses)
        if target is not None:
            action = files.get(f"{target}/action.yml", {})
            found += _steps(_mapping(action.get("runs")).get("steps"), files, here)
    return found


def _jobs(
    workflow: str, files: Mapping[str, Yaml], path: tuple[str, ...]
) -> list[tuple[str, ...]]:
    found: list[tuple[str, ...]] = []
    for name, job in _mapping(files[workflow].get("jobs")).items():
        here = (*path, f"{workflow}:{name}")
        target = _local(str(_mapping(job).get("uses", "")))
        if target is not None:
            found += _jobs(target, files, here)
        else:
            found += _steps(_mapping(job).get("steps"), files, here)
    return found


def unsupported_reaches(files: Mapping[str, Yaml]) -> list[Reach]:
    """Return every action step that a workflow runs under an event the action rejects.

    `files` maps each workflow's and local action's repository path to its parsed YAML.
    A job's or step's `if:` does not exempt it: a step that fails when it runs
    must not be reachable at all.
    """
    return [
        Reach(entry=workflow, event=event, path=path)
        for workflow, parsed in files.items()
        if "/workflows/" in workflow
        for event in triggers(parsed)
        if event not in SUPPORTED_EVENTS and event != "workflow_call"
        for path in _jobs(workflow, files, ())
    ]
