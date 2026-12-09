# Infrastructure

The infrastructure check lints the GitHub Actions workflows in [.github/workflows/](../../.github/workflows/) with [actionlint](https://github.com/rhysd/actionlint). actionlint also runs [ShellCheck](https://www.shellcheck.net/) on the shell in every `run:` block.
ShellCheck also checks every tracked shell script, as listed by `git ls-files '*.sh'`, at its default severity.
[shfmt](https://github.com/mvdan/sh) checks the formatting of the same scripts, with the 4-space indentation set in the root [.editorconfig](../../.editorconfig) and shfmt's defaults otherwise.
[zizmor](https://docs.zizmor.sh/) audits the workflows for security issues, such as template injection, persisted credentials, and excessive permissions.
Its configuration in [.github/zizmor.yml](../../.github/zizmor.yml) accepts the full version tags in `uses:` lines, because the [actions lockfile](../../CONTRIBUTING.md#actions-lockfile) pins their commits ([ADR 0005](../adr/0005-lock-workflow-actions-in-a-lockfile.md)).
The check also verifies that lockfile.
[yamllint](https://yamllint.readthedocs.io/) checks the style and validity of every tracked YAML file, as listed by `git ls-files '*.yml' '*.yaml'`, so it leaves out submodules and extensionless YAML such as `car/.clang-format`.
It runs with `--strict`, so a warning fails the check as an error does.
[hadolint](https://github.com/hadolint/hadolint) lints every tracked file named `Dockerfile`, as listed by `git ls-files`, so it leaves out submodules, and runs ShellCheck on the shell in every `RUN` instruction.
Every finding fails the check, info level included.
Its configuration in [.hadolint.yaml](../../.hadolint.yaml) ignores only DL3008, which asks for pinned apt package versions ([ADR 0006](../adr/0006-leave-apt-package-versions-unpinned.md)). hadolint's inline suppression is a comment on the line above the instruction, with the reason after a second `#`, for example `# hadolint ignore=DL3064 # USERNAME follows VS Code's documented devcontainer convention`.

The root [.yamllint.yaml](../../.yamllint.yaml) extends yamllint's `default` configuration with three changes:

- `truthy` does not check keys, because the workflows' `on:` key is GitHub's own syntax.
  It still checks values.
- `line-length` is disabled, because some lines cannot be wrapped, such as `# zizmor: ignore[…]` comments, which must stay on the line they apply to, and long `run:` commands.
- `document-start` is disabled, because a `---` adds nothing to a single-document file.

Open the repository root in the `Infrastructure` devcontainer and run the checks from the repository root:

```bash
./scripts/run_infrastructure_checks.sh
```

The infrastructure check also checks the [tools/afk/](../../tools/afk/) package, which holds the AFK loop's logic ([ADR 0008](../adr/0008-complex-automation-logic-in-tested-python.md)).
It runs ruff with every rule, ruff format, mypy in strict mode with `explicit-override`, `uv lock --check` and pytest, through uv on the devcontainer's Python 3.11, from the package's own `./scripts/run_checks.sh`.
The package's runtime dependencies are declared under `[project] dependencies` in [tools/afk/pyproject.toml](../../tools/afk/pyproject.toml), its development tools in its `dev` group, and both are locked in [tools/afk/uv.lock](../../tools/afk/uv.lock), as [Python dependencies](../../CONTRIBUTING.md#python-dependencies) describes.
The devcontainer syncs that lock into `/opt/afk-venv`, which `UV_PROJECT_ENVIRONMENT` names for the whole image.
The infrastructure tools have their own venv, because `uv sync` and `uv run` remove every package that their project does not lock.
To change the dependencies, edit `pyproject.toml`, run `./scripts/update_requirements.sh` from [tools/afk/](../../tools/afk/), and rebuild the devcontainer.

The script runs every infrastructure check except the lockfile verification, which needs `gh` and runs on the host, as described in [Actions lockfile](../../CONTRIBUTING.md#actions-lockfile).
Each check also has its own script, for example `./scripts/run_actionlint.sh`.
If a check fails, the script itself applies the automatic fixes, which reformat the shell scripts with shfmt, apply zizmor's safe fixes, and apply ruff's fixes and formatting to the `afk` package, so a failing run can rewrite files. yamllint has no automatic fixes.
To apply the fixes without running the checks:

```bash
./scripts/fix_infrastructure_checks.sh
```

Locally, zizmor runs offline by default and skips its online audits, such as known-vulnerable actions and impostor commits.
To run them, pass a GitHub token to the devcontainer command, for example `docker exec -e GH_TOKEN="$(gh auth token)" -w /workspaces/dust-mite <container> ./scripts/run_infrastructure_checks.sh`.

The `infrastructure` area of the [CI entry workflow](../../CONTRIBUTING.md#cicd), defined in [infrastructure-checks.yml](../../.github/workflows/infrastructure-checks.yml), runs the same scripts in the same devcontainer image, and annotates each actionlint, yamllint, and zizmor finding on the offending line of the pull request.
The `lint` job runs each check as its own step and stops at the first check that fails.
Its zizmor step runs the online audits with the workflow token.
The ShellCheck and hadolint steps show their findings in their logs, and the shfmt step shows the required changes as a diff in its log.
The `actions-lock` job is the only job outside the image: it runs directly on the runner, where `gh` is preinstalled.

The tool versions are pinned by build arguments in [.devcontainer/infrastructure/Dockerfile](../../.devcontainer/infrastructure/Dockerfile): `ACTIONLINT_VERSION`, `SHELLCHECK_VERSION`, `SHFMT_VERSION`, `HADOLINT_VERSION`, and `UV_VERSION`.
Dependabot does not update them.
To update a tool, set its build argument to the new release from the tool's GitHub releases page, rebuild the devcontainer, and run the checks.

yamllint and zizmor are installed from PyPI: they are pinned in the `dev` group of [.devcontainer/infrastructure/pyproject.toml](../../.devcontainer/infrastructure/pyproject.toml), a project without a package on the image's Python 3.11, and locked in its `uv.lock`.
The image syncs that lock into `/opt/venv`, which is on `PATH`.
To update them, edit the pins, run `uv lock` from [.devcontainer/infrastructure/](../../.devcontainer/infrastructure/), and rebuild the devcontainer.

## Production images

Production Dockerfiles are located at the root of each component directory and are separate from the devcontainer images used for development:

- [car/Dockerfile](../../car/Dockerfile) — ESP-IDF image with a serial monitor script.
  Build and flash are performed in the C++ devcontainer; this image runs `idf_monitor.py` directly against the connected ESP32.
- [controller/Dockerfile](../../controller/Dockerfile) — Python streamer image with the controller package and its runtime dependencies installed from its lock with `uv sync --frozen --no-dev`, so the image carries no development tools.
- [web/Dockerfile](../../web/Dockerfile) — Node.js image with the frontend dependencies installed.

All production images run as user `dustmite` (uid=1040).
A devcontainer runs as the host uid, or uid 1050 for `docs`, which is distinct from `dustmite`, making any file ownership cross-contamination immediately visible.
