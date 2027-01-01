# The Python areas share one lock in a uv workspace

[ADR 0009](0009-manage-python-dependencies-with-uv.md) gave the controller, observability and `afk` a `uv.lock` each, so every tool that they share was pinned three times and nothing kept the three versions equal ([#445](https://github.com/ltowarek/dust-mite/issues/445)).
mypy drifted to 1.12.0 and 2.4.1 before ty replaced it, and pytest to 9.1.1 and 9.2.0.

The three areas are therefore members of one uv workspace.
The root `pyproject.toml` declares only the members, and the root `uv.lock` is the only pin of every Python package that they use.
Each member keeps its own `pyproject.toml`, `dev` group, `.python-version`, and ruff and ty configuration, and lists its development tools without a version.

This reverses ADR 0009's rejection of a workspace, whose two reasons are gone: the ruff and mypy pins no longer clash, and `afk` moves from Python 3.11 to 3.12, so every member meets the workspace's one `requires-python`.
Where [ADR 0016](0016-type-check-python-with-ty-and-every-stable-rule.md) says that ty is locked at the same version in each area's `uv.lock`, that lock is now the shared one.

The car and the infrastructure tools stay separate projects with their own locks.
uv reads ESP-IDF's constraints on the car only from a workspace root, where they would limit every member, and the car's `websockets==14.1` would downgrade the controller's.
The infrastructure tools share no tool with the other areas and need an environment of their own.

## Considered Options

- **Three locks that Dependabot updates together, with `group-by: dependency-name`.**
  Rejected: it groups the bumps, but nothing stops a manual relock from making the locks drift again.
- **One workspace.**
  Chosen: one lock cannot hold the drift, so no check of the repository's own has to look for it.
- **A separate project that holds only the shared tools.**
  Rejected: pytest and the type stubs must be installed beside each area's own dependencies, so the areas' locks would still pin them.

## Consequences

- A change to the lock runs the `infrastructure`, `observability` and `python-controller` CI areas, and a bump merges only when all three pass.
- The update and upgrade scripts of any area act on the shared lock, so an upgrade run from one area changes the versions of all three.
- A package that two areas share, directly or not, has one version, so one area's requirement can move another's: `afk`'s `cryptography` needs cffi 2, which moved the controller's cffi, used by `pydualsense`, from 1.17.1 to 2.1.1.
- Syncing a member installs only that member's dependencies, so an undeclared import still fails.
- The development tools cannot move to a dependency group at the root, because syncing a member does not install the root's groups.
- A full relock builds the controller's metadata, whose version comes from Git, so it needs the repository's Git directory from any area.
- The infrastructure image is based on `python:3.12-bookworm`, because it runs `afk`'s checks on its own Python, and the infrastructure tools move to Python 3.12 with it.
  A bump of a base image to another Python minor version fails until a person updates the `.python-version` files on its pull request, because Dependabot does not edit them.
- Dependabot can mistake a workspace's members for PyPI packages ([dependabot-core#14004](https://github.com/dependabot/dependabot-core/issues/14004)); the reported case has a root that depends on a member, which this workspace does not have, so `dependabot.yml` has no workaround.
  If it happens anyway, add an `ignore` entry for the three member names.
