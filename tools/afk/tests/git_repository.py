"""A real git repository, and its hand-over and receive, that their tests share."""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from afk.git import run_git
from afk.phases import hand_over as hand_over_phase
from afk.runner import Runner, runner
from afk.writer import Writer
from tests.test_doubles import GhSpy, read_outputs

__test__ = False

GIT = runner("git")

Receive = Callable[[Runner, Mapping[str, str], Writer], None]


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
        "GH_REPO": "owner/repo",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_RUN_ID": "99",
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


def hand_over_from(agent: Repository, tmp_path: Path, output: str = "") -> Path:
    """Hand over the agent's commits and `output`, and return its work folder."""
    work = tmp_path / "agent-work"
    env = {
        **agent.env,
        "AFK_AGENT_OUTCOME": "success",
        "AFK_AGENT_OUTPUT": output,
        "AFK_AGENT_WORK_PATH": str(work),
    }
    hand_over_phase.run(GIT, env, Writer(GhSpy(), GIT, env, tmp_path / "hand-over"))
    return work


@dataclass(frozen=True)
class HandOver:
    """The agent's repository, and the structured output that it hands over."""

    agent: Repository
    output: str


def receive_in(
    receive: Receive,
    publish: Repository,
    hand_over: HandOver,
    tmp_path: Path,
    **env: str,
) -> dict[str, str]:
    """Hand over, run `receive` in `publish`, and return its outputs."""
    work = hand_over_from(hand_over.agent, tmp_path, hand_over.output)
    merged_env = {**publish.env, "AFK_AGENT_WORK_PATH": str(work), **env}
    output = tmp_path / "output"
    receive(GIT, merged_env, Writer(GhSpy(), GIT, merged_env, output))
    return read_outputs(output)
