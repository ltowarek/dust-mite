"""A real git repository that the hand-over and receive tests share."""

import os
from dataclasses import dataclass
from pathlib import Path

from afk.git import run_git
from afk.runner import runner

__test__ = False

GIT = runner("git")


def _base_env(home: Path) -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "afk-test",
        "GIT_AUTHOR_EMAIL": "afk-test@users.noreply.github.com",
        "GIT_COMMITTER_NAME": "afk-test",
        "GIT_COMMITTER_EMAIL": "afk-test@users.noreply.github.com",
    }


@dataclass(frozen=True)
class Repository:
    """A repository whose `env` points `git` at it, as a job's checkout does."""

    path: Path
    home: Path

    @property
    def env(self) -> dict[str, str]:
        """The environment that runs `git` in this repository."""
        return {
            **_base_env(self.home),
            "GIT_DIR": str(self.path / ".git"),
            "GIT_WORK_TREE": str(self.path),
        }

    def git(self, *args: str) -> str:
        """Run `git` in this repository and return its output."""
        return run_git(GIT, self.env, args)

    def commit(self, *paths: str, text: str = "line\n") -> str:
        """Append `text` to each of `paths`, commit them, and return the commit."""
        for path in paths:
            file = self.path / path
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("a") as handle:
                handle.write(text)
        self.git("add", *paths)
        self.git("commit", "--quiet", "-m", f"docs: change {' '.join(paths)}")
        return self.head()

    def head(self) -> str:
        """Return the commit that HEAD points at."""
        return self.git("rev-parse", "HEAD").strip()

    def clone(self, name: str) -> "Repository":
        """Clone this repository with every branch, as a full-depth checkout does."""
        path = self.home / name
        run_git(
            GIT, _base_env(self.home), ["clone", "--quiet", str(self.path), str(path)]
        )
        return Repository(path, self.home)


def make_origin(tmp_path: Path) -> Repository:
    """Return a repository whose `main` holds one commit."""
    path = tmp_path / "origin"
    run_git(GIT, _base_env(tmp_path), ["init", "--quiet", "-b", "main", str(path)])
    origin = Repository(path, tmp_path)
    origin.commit("docs/a.md")
    return origin
