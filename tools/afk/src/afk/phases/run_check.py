"""Mark an AFK run's ticket in progress, and set what its later jobs need."""

from collections.abc import Mapping
from dataclasses import fields

from afk.effects import EditLabels
from afk.labels import Label
from afk.runner import Runner
from afk.ticket_check import CheckResult, check, read_ticket_reads
from afk.writer import Writer


def outputs(result: CheckResult) -> dict[str, str]:
    """Return the check job's step outputs; a false or unset field sets none."""
    return {
        f.name.replace("_", "-"): "true" if value is True else str(value)
        for f in fields(result)
        if (value := getattr(result, f.name)) is not None and value is not False
    }


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Mark the ticket in progress, then decide whether its AFK run goes ahead."""
    number = int(env["AFK_TICKET"])
    writer.write(EditLabels(number=number, add=(Label.IN_PROGRESS,)))
    result = check(env["GITHUB_RUN_ID"], read_ticket_reads(gh, env, number))
    for name, value in outputs(result).items():
        writer.set_output(name, value)
