"""Judge the DUT runs that an agent reports, and render them as check runs."""

from collections.abc import Collection, Mapping
from typing import Any

from afk.effects import CreateCheckRun, Effect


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


def check_runs(
    runs: list[Mapping[str, Any]], published: Collection[str]
) -> list[Effect]:
    """Return a check run for each DUT run whose commit is on GitHub."""
    return [
        _check_run(run["commit"], run["suites"])
        for run in runs
        if run["commit"] in published
    ]


def failing_suites(runs: list[Mapping[str, Any]]) -> list[str]:
    """Return the suites that failed in the last DUT run, if there was one."""
    last = runs[-1]["suites"] if runs else []
    return [suite["suite"] for suite in last if suite["result"] == "fail"]


def pass_refusal(tip: str, runs: list[Mapping[str, Any]]) -> str | None:
    """Return why a reported pass does not count, if it does not."""
    if not runs:
        return "The agent reported a pass, but it reported no DUT run."
    last = runs[-1]
    if last["commit"] != tip:
        return (
            "The agent reported a pass, but its last DUT run is not on the "
            f"commit it handed over, {tip}."
        )
    if failing_suites(runs):
        return "The agent reported a pass, but its last DUT run failed."
    return None
