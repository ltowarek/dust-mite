"""Keep a read-only GitHub token for an agent's `gh` in a config folder."""

import contextlib
import logging
import subprocess
import threading
from collections.abc import Callable, Generator
from pathlib import Path

logger = logging.getLogger(__name__)

# An App installation token lasts an hour, which leaves time to retry one renewal.
_RENEWAL_S = 25 * 60


def _write_token(folder: Path, token: str) -> None:
    """Replace the token in one step, so that no `gh` call reads half a file."""
    written = folder / "hosts.yml.new"
    written.touch(mode=0o600)
    written.write_text(f"github.com:\n    oauth_token: {token}\n")
    written.replace(folder / "hosts.yml")


@contextlib.contextmanager
def renewed_gh_config(
    mint: Callable[[], str], folder: Path, renewal_s: float = _RENEWAL_S
) -> Generator[None]:
    """Hold a token from `mint` in the `gh` config `folder`, and renew it meanwhile."""
    folder.mkdir(exist_ok=True)
    _write_token(folder, mint())
    ended = threading.Event()

    def renew() -> None:
        while not ended.wait(renewal_s):
            try:
                _write_token(folder, mint())
            except subprocess.CalledProcessError:
                logger.warning("Could not renew the agent's read-only GitHub token.")

    renewal = threading.Thread(target=renew, daemon=True)
    renewal.start()
    try:
        yield
    finally:
        ended.set()
        renewal.join()
