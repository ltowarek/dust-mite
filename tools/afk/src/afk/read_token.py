"""Print a new read-only GitHub token: `python3 -m afk.read_token`."""

import os
import subprocess
import sys

from afk.car_agent import mint_read_token
from afk.runner import runner

if __name__ == "__main__":
    try:
        token = mint_read_token(runner("gh"), os.environ)
    except subprocess.CalledProcessError:
        # Its traceback would show the App's JWT.
        sys.exit("Could not get a read-only GitHub token.")
    sys.stdout.write(token)
