"""The AFK loop's state labels."""

from enum import StrEnum


class Label(StrEnum):
    """The AFK loop's state labels."""

    QUEUED = "afk:queued"
    IN_PROGRESS = "afk:in-progress"
    BLOCKED = "afk:blocked"


# The only variant with firmware in the repository; a second one adds an argument.
CAR_VARIANT = "copper"


def needs_car(variant: str) -> str:
    """Return the label that hands a change to a car agent session on `variant`."""
    return f"needs-car:{variant}"
