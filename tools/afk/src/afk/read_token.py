"""Print a new read-only GitHub token: `python3 -m afk.read_token`."""

import os
import subprocess
import sys
from collections.abc import Mapping

from afk.car_agent import mint_read_token
from afk.runner import Runner, runner


def main(gh: Runner, env: Mapping[str, str]) -> None:
    """Print a new read-only token, or exit with an error if GitHub refuses one."""
    try:
        token = mint_read_token(gh, env)
    except subprocess.CalledProcessError:
        # Its traceback would show the App's JWT.
        sys.exit("Could not get a read-only GitHub token.")
    sys.stdout.write(token)


if __name__ == "__main__":
    main(runner("gh"), os.environ)
