"""An agent's structured output for finished work, that several test modules share."""

from typing import Any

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


def make_output(**fields: object) -> dict[str, Any]:
    return {
        "outcome": "done",
        "pr_title": "feat: add a thing",
        "pr_body": PR_BODY,
        "needs_dut_run": False,
        **fields,
    }
