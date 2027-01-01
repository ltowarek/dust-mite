"""Run one AFK phase: `python3 -m afk <phase>`."""

import argparse
import functools
import logging
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from afk import car_agent_session
from afk.phases import (
    dispatch,
    hand_over,
    promote_queued,
    run_check,
    run_finish,
    run_pr_check,
    run_pr_finish,
    run_pr_publish,
    run_pr_receive,
    run_publish,
    run_receive,
    update_branch_check,
    update_branch_finish,
    update_branch_merge,
    update_branch_publish,
    update_branch_receive,
)
from afk.runner import Runner, runner
from afk.writer import Writer

Phase = Callable[[Mapping[str, str], Writer], None]


def _phases(gh: Runner, git: Runner) -> dict[str, Phase]:
    """Bind each phase to the runners it uses."""
    return {
        "car-agent-session": functools.partial(
            car_agent_session.run, car_agent_session.on_host(gh)
        ),
        "dispatch": functools.partial(dispatch.run, gh),
        "dispatch-release": functools.partial(dispatch.run_release, gh),
        "hand-over": functools.partial(hand_over.run, git),
        "promote-queued": functools.partial(promote_queued.run, gh),
        "run-check": functools.partial(run_check.run, gh),
        "run-finish": functools.partial(run_finish.run, gh),
        "run-pr-check": functools.partial(run_pr_check.run, gh),
        "run-pr-finish": functools.partial(run_pr_finish.run, gh),
        "run-pr-publish": functools.partial(run_pr_publish.run, git),
        "run-pr-receive": functools.partial(run_pr_receive.run, git),
        "run-publish": functools.partial(run_publish.run, gh, git),
        "run-receive": functools.partial(run_receive.run, git),
        "update-branch-check": functools.partial(update_branch_check.run, gh),
        "update-branch-finish": functools.partial(update_branch_finish.run, gh),
        "update-branch-merge": functools.partial(update_branch_merge.run, git),
        "update-branch-publish": update_branch_publish.run,
        "update-branch-receive": functools.partial(update_branch_receive.run, git),
    }


def _report_refusal(refusal: SystemExit) -> None:
    """Annotate the job with `refusal`, for its finish job to quote."""
    message = str(refusal.code)
    # A workflow command ends at a line break, and GitHub decodes these three.
    for character, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
        message = message.replace(character, code)
    sys.stdout.write(f"::error::{message}\n")


gh = runner("gh")
git = runner("git")


def main(argv: Sequence[str], gh: Runner, git: Runner, env: Mapping[str, str]) -> None:
    """Run the phase that `argv` names, with its outputs going to `$GITHUB_OUTPUT`."""
    phases = _phases(gh, git)
    parser = argparse.ArgumentParser(prog="afk")
    subparsers = parser.add_subparsers(dest="phase", required=True)
    commands = {name: subparsers.add_parser(name) for name in sorted(phases)}
    session = commands["car-agent-session"]
    session.add_argument("number", help="the ticket's or pull request's number")
    session.add_argument("--dry-run", action="store_true", help="print the writes")
    args = parser.parse_args(argv)
    if args.phase == "car-agent-session":
        dry_run = "true" if args.dry_run else "false"
        env = {**env, "AFK_NUMBER": str(args.number), "AFK_DRY_RUN": dry_run}
    writer = Writer(gh, git, env, Path(env["GITHUB_OUTPUT"]))
    try:
        phases[args.phase](env, writer)
    except SystemExit as refusal:
        if env.get("GITHUB_ACTIONS") == "true":
            _report_refusal(refusal)
        raise
    writer.report()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main(sys.argv[1:], gh, git, os.environ)
