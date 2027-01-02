# Contributing to dust-mite

Contributions are welcome.
This repository is an experimental platform, and contributions that improve technical clarity, learning value, and iteration speed are prioritized.

## Ground rules

- Keep changes focused and easy to review.
  Focused means one concern per commit, not the smallest diff.
- Land a redesign to the [idiomatic form](CODING_STANDARDS.md#general-code) as its own refactor commit before the change that needs it.
- Prefer small pull requests over large rewrites.
- Preserve existing style and tooling unless a change explicitly updates them.
- Open or reference a GitHub Issue for bugs, tasks, and larger proposals.

The code rules are in [CODING_STANDARDS.md](CODING_STANDARDS.md).

## Issue labels

Every issue should carry one type label and at least one component label.

- **Type** — `bug`, `enhancement`, `documentation`.
- **Component** — `web`, `camera`, `telemetry`, `infrastructure`, `observability`, `drive`, `teleop`.
  Each names a functional subsystem, not a root directory, so a subsystem can move between [car/](car/) and [controller/](controller/) across variants without invalidating its label.

An issue or pull request that waits for a car agent session also carries `needs-car:<variant>`.
A `needs-car` label exists only for a variant whose firmware is in the repository, which today is `needs-car:copper`.
A label created for another variant also needs the variant added to the `dut_run` enum in [run.schema.json](tools/afk/src/afk/agent_output/run.schema.json), [run_pr.schema.json](tools/afk/src/afk/agent_output/run_pr.schema.json) and [update_branch.schema.json](tools/afk/src/afk/agent_output/update_branch.schema.json), and to the `car_variant` enum in the first.
The car agent session works only `CAR_VARIANT` in [tools/afk/src/afk/labels.py](tools/afk/src/afk/labels.py), so a second variant also gives [scripts/run_car_agent_session.sh](scripts/run_car_agent_session.sh) a variant argument.
[DUT run](#dut-run) describes how a DUT run of such an item starts.

See each label's description on the [GitHub labels page](https://github.com/ltowarek/dust-mite/labels) for what it covers.

Don't add a new label without a recurring, evidenced need — an unused label is noise.

## DUT run

A DUT run of an issue or pull request labelled `needs-car:<variant>` starts with one command on the host, with the car connected, from the main checkout:

```bash
./scripts/run_dut_tests.sh
```

The script runs every DUT-gated test, each suite through its area's own test runner, in this order: the car's tests in a one-off C++ devcontainer, the controller's DUT integration tests in a one-off Python devcontainer, the full-stack tests in the headless stack's `test-runner`, after `npm ci` there installs the web's packages, and the observability E2E tests in a one-off Observability devcontainer.
It starts the headless stack after the controller's tests, stops at the first failing suite with a non-zero exit status, and, once it has started the headless stack, always stops it on exit.
The one-off containers run under the project name `dust-mite-dut`, rebuild their images first, and publish no ports, so they leave the editor's devcontainers untouched.
The car's tests leave the debug build flashed.

A DUT run does not work from a git worktree.
A worktree's `.git` file points to a host path that the containers do not mount, so the controller's version, the streamer's image and the car's firmware version cannot read the git metadata.
Only one car is connected, so only one DUT run happens at a time; check out the branch under test in the main checkout instead.

A [car agent session](docs/development/afk.md#running-a-car-agent-session) gives one `needs-car:copper` pull request its DUT run, or finds and fixes one `needs-car:copper` ticket on the car, with `./scripts/run_car_agent_session.sh <number>`.

## Prerequisites

- Docker
- VS Code with Dev Containers support

## Initial setup

From repository root:

```bash
./scripts/install_git_hooks.sh
./scripts/link_devcontainer_env.sh
```

`install_git_hooks.sh` installs a Git pre-commit hook that can run project checks.
The hook delegates to container-specific pre-commit scripts via `PRE_COMMIT_SCRIPT` configured in each devcontainer.

`link_devcontainer_env.sh` links each devcontainer's `.env` to the root `.env` (see [Development environment](#development-environment)).

[.claude/settings.json](.claude/settings.json) enables Matt Pocock's skills plugin for Claude Code, but enabling a plugin does not download it.
Install it once per clone:

```bash
claude plugin install mattpocock-skills@claude-plugins-official --scope project
```

To update the plugin, run:

```bash
claude plugin update mattpocock-skills@claude-plugins-official --scope project
```

Restart Claude Code, then bring [docs/agents/](docs/agents/) in line with the new version's seed templates by running this in Claude Code:

```text
/setup-matt-pocock-skills Don't change the issue tracker, the labels or the domain layout. Check docs/agents/ against the current seed templates and report the drift. Take the template text wherever it changed, keep this repo's own additions, and show me the diff before writing.
```

## Development environment

This project is designed to be developed in VS Code Dev Containers.
Use devcontainers as the default workflow for all contributions.
Define shared default VS Code settings in the relevant devcontainer configuration instead of local `.vscode/settings.json` files.

Available environments:

- [.devcontainer/python/](.devcontainer/python/) for [controller/](controller/) work (controller app and Raspberry Pi camera service code quality checks)
- [.devcontainer/cpp/](.devcontainer/cpp/) for [car/](car/) firmware work
- [.devcontainer/js/](.devcontainer/js/) for [web/](web/) frontend work (bundler, linter, formatter, local dev server)
- [.devcontainer/observability/](.devcontainer/observability/) for [observability/](observability/) work (datasource/pipeline config, synthetic and real-data pipeline tests)
- [.devcontainer/docs/](.devcontainer/docs/) for [docs/](docs/) updates (diagrams and image processing)
- [.devcontainer/infrastructure/](.devcontainer/infrastructure/) for GitHub Actions workflows and repository-level scripts (see [Infrastructure](docs/development/infrastructure.md#infrastructure))

Each devcontainer reads the root `.env` through its `.devcontainer/<name>/.env` symlink, so VS Code builds and runs every devcontainer except `docs` as the host uid.
[scripts/link_devcontainer_env.sh](scripts/link_devcontainer_env.sh) creates these symlinks in each clone, and git ignores them.
The script holds the list of devcontainers, so a new devcontainer must be added to that list.
Without the symlinks, each devcontainer falls back to uid `1050`.

There is currently no dedicated Raspberry Pi devcontainer profile.
Use the Python devcontainer for shared lint/type/test workflows, and run Raspberry Pi camera runtime validation directly on Raspberry Pi OS.

### Devcontainer ports alongside the headless stack

The Python and JS devcontainers use different host ports than the headless `python`/`js` services, so both can run at the same time:

| Service | Devcontainer (manual) | Main / headless |
|---|---|---|
| Python streamer, WebSocket | `ws://localhost:8767` | `ws://localhost:8765` |
| Python streamer, Camera stream | `http://localhost:8768/camera` | `http://localhost:8766/camera` |
| JS dev server | `http://localhost:5174` | `http://localhost:5173` |

Container-internal ports (`python:8765`, `python:8766`, `js:5173`) are unchanged.
To point a host browser at the Python devcontainer's streamer directly, override `VITE_WS_URL=ws://localhost:8767` and `VITE_CAMERA_URL=http://localhost:8768/camera` — `.env` defaults to `8765` and `8766` for the headless/byobu workflows.
The C++ devcontainer publishes no ports, so it has no conflict.

### Open the correct workspace in container

1. Open the repository in VS Code.
2. From repository root, generate [.env](.env):

   ```bash
   ./scripts/dump_env.sh
   ```

3. Edit [.env](.env) and provide correct values for your setup (for example Wi-Fi SSID/password and other required variables).
4. Open the target locally first in VS Code:
   - For [python.code-workspace](python.code-workspace), [cpp.code-workspace](cpp.code-workspace), [js.code-workspace](js.code-workspace), or [observability.code-workspace](observability.code-workspace):
     1. Run `File: Open Workspace from File...`.
     2. Choose [python.code-workspace](python.code-workspace) for [controller/](controller/) work, [cpp.code-workspace](cpp.code-workspace) for [car/](car/) work, [js.code-workspace](js.code-workspace) for [web/](web/) work, or [observability.code-workspace](observability.code-workspace) for [observability/](observability/) work.
   - For docs or infrastructure work: no additional action is required; continue with the repository root opened in step 1.
5. If you need hardware passthrough:
   - For the controller's `hidraw` device, manually uncomment the `devices:` entry in [.devcontainer/python/docker-compose.yml](.devcontainer/python/docker-compose.yml).
   - To flash the car from VS Code, add `../../docker-compose.car.yml` to `dockerComposeFile` in [.devcontainer/cpp/devcontainer.json](.devcontainer/cpp/devcontainer.json).
     See [The car's serial port](#the-cars-serial-port).
6. Run `Dev Containers: Reopen in Container` and choose the matching devcontainer (`Python`, `C++`, `JavaScript`, `Observability`, `Docs`, or `Infrastructure`).

The container image includes project dependencies and VS Code extensions required for that stack.
On first open, the devcontainer installs the controller package into the virtual environment via `postCreateCommand`.

#### Rationale for VS Code workspace files

- A plain single-root workspace is not suitable for this repository layout when using the ESP-IDF extension.
  The extension expects the workspace root to match an ESP-IDF project structure (see the [ESP-IDF example project layout](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-guides/build-system.html#example-project)).
- Pointing `workspaceFolder` directly to [car/](car/) enables reliable ESP-IDF tooling, but editing files at repository root (for example docs or devcontainer config) becomes terminal-only and inefficient.
- Using [cpp.code-workspace](cpp.code-workspace) keeps [car/](car/) as the active project while still exposing the repository root in the same VS Code session.
- Keep workspace files (for example [cpp.code-workspace](cpp.code-workspace) and [python.code-workspace](python.code-workspace)) at repository root.
  If a `.code-workspace` file is stored in a subfolder, Dev Containers cannot resolve that subfolder's parent as the shared directory.

## Full stack development session

[docker-compose.yml](docker-compose.yml) at the repository root combines all devcontainer and observability services into a single compose project using [extends](https://docs.docker.com/compose/how-tos/multiple-compose-files/extends/).

### The car's serial port

The car's serial port is set once, as `CAR_SERIAL_PORT` in `.env`, with the default `/dev/ttyACM0`.
The port has the same path on the host and inside every container.
The overlay [docker-compose.car.yml](docker-compose.car.yml) passes it to the `cpp` service as a device, and applies both to the root compose project and to the C++ devcontainer.

- The headless stack and the byobu session take the overlay, so both need the car connected.
  The headless serial monitor connects without resetting the car.
- The DUT run's one-off C++ container takes the overlay.
- The VS Code C++ devcontainer does not take the overlay, so it starts without the car.
  To flash from VS Code, add the overlay to its `dockerComposeFile`.
  `idf.port` reads `CAR_SERIAL_PORT`.

### Byobu session

[scripts/start_byobu.sh](scripts/start_byobu.sh) starts all containers and opens a terminal session with four panes in a 2×2 grid:

| C++ serial monitor | Python streamer |
|---|---|
| JS dev server (`http://localhost:5173`) | OTel Collector logs |

From the repository root:

```bash
./scripts/start_byobu.sh
```

Each pane runs its workload in the corresponding container via `docker compose exec`.
Press `Ctrl-C` to cancel a running command; the pane drops into an interactive shell in the same container.
The C++ pane is an exception: `idf_monitor.py` runs in raw terminal mode and forwards `Ctrl-C` to the ESP32 as a break signal.
Use `Ctrl-]` to exit the monitor; the pane then drops into an interactive shell.

Build and flash are performed separately in the C++ devcontainer.
Use the byobu C++ pane to observe ESP32 serial output during a full-stack session.

Basic byobu navigation:

| Key | Action |
|---|---|
| `F12 :kill-session` | Kill session and stop all containers |
| `F6` | Detach from session (containers keep running); reattach with `byobu attach-session -t dust-mite` |
| `F12` + arrow | Move between panes |
| `F12 z` | Zoom current pane to full screen (repeat to unzoom) |

See the [byobu documentation](https://www.byobu.org/documentation) for the full key reference.

## Variants

Variants use code names based on chemical elements (for example `Copper`, `Iron`).

Each new variant must include:

- A dedicated logo in [docs/images/logos/](docs/images/logos/).
- Variant photos in [docs/images/](docs/images/).
- Variant documentation in [docs/variants/](docs/variants/).
- An entry in [docs/variants.md](docs/variants.md).

## Repository map

- [car/](car/) - ESP-IDF firmware for the RC car platform.
- [controller/](controller/) - Python controller, stream/telemetry integration, and Raspberry Pi camera service source under [controller/src/controller/rpi/camera.py](controller/src/controller/rpi/camera.py).
- [web/](web/) - JavaScript web frontend (camera stream display, telemetry dashboard).
- [observability/](observability/) - observability stack configuration and its pipeline tests.
- [docs/](docs/) - project documentation.
- [scripts/](scripts/) - repository-level helper scripts.
- [tools/](tools/) - repository tooling, such as the `afk` package under [tools/afk/](tools/afk/).

## Development guides

Each guide holds the full development workflow for one area.
The entries below give each guide's devcontainer and its check and test commands.

- **Controller** ([controller/](controller/)): Python devcontainer, workspace `/workspaces/dust-mite/controller`.
  Checks: `./scripts/run_checks.sh`.
  Tests: `./scripts/run_tests.sh`.
  Guide: [docs/development/controller.md](docs/development/controller.md).
- **Web** ([web/](web/)): JavaScript devcontainer, workspace `/workspaces/dust-mite/web`.
  Checks: `./scripts/run_checks.sh`.
  Tests: `./scripts/run_tests.sh`.
  Guide: [docs/development/web.md](docs/development/web.md).
- **Car** ([car/](car/)): C++ devcontainer, workspace `/workspaces/dust-mite/car`.
  Checks: `./scripts/run_checks.sh`.
  Tests: `./scripts/run_tests.sh`.
  Guide: [docs/development/car.md](docs/development/car.md).
- **Observability** ([observability/](observability/)): Observability devcontainer, workspace `/workspaces/dust-mite/observability`.
  Checks: `./scripts/run_checks.sh`.
  Tests: `./scripts/run_tests.sh`.
  Guide: [docs/development/observability.md](docs/development/observability.md).
- **Infrastructure** ([.github/workflows/](.github/workflows/), repository scripts and Dockerfiles): Infrastructure devcontainer, workspace `/workspaces/dust-mite`.
  Checks: `./scripts/run_infrastructure_checks.sh`.
  Tests: `./scripts/run_tests.sh` from [tools/afk/](tools/afk/), which the check script also runs.
  Guide: [docs/development/infrastructure.md](docs/development/infrastructure.md).
- **AFK** ([tools/afk/](tools/afk/)): Infrastructure devcontainer, workspace `/workspaces/dust-mite/tools/afk`.
  Checks: `./scripts/run_checks.sh`.
  Tests: `./scripts/run_tests.sh`.
  Guide: [docs/development/afk.md](docs/development/afk.md).

## Python dependencies

Every Python project is a [uv](https://docs.astral.sh/uv/) project ([ADR 0009](docs/adr/0009-manage-python-dependencies-with-uv.md)): [controller/](controller/), [observability/](observability/), [tools/afk/](tools/afk/), [car/](car/) for the car's QEMU and DUT test requirements, and [.devcontainer/infrastructure/](.devcontainer/infrastructure/) for yamllint and zizmor.
Each project declares its runtime dependencies under `[project] dependencies` in its `pyproject.toml` and its development tools in a dependency group, pins its interpreter in a `.python-version` file, and commits one universal `uv.lock` that covers every group, platform and allowed Python version.
Edit `pyproject.toml` and regenerate `uv.lock`; never edit `uv.lock` by hand.

The controller, observability and `afk` projects run uv through their scripts, from the project's folder in its devcontainer:

| Script | Runs | Purpose |
|---|---|---|
| `./scripts/update_requirements.sh` | `uv lock` | Relocks after an edit to `pyproject.toml`, keeping every locked version that still satisfies it |
| `./scripts/upgrade_requirements.sh` | `uv lock --upgrade` | Upgrades every locked dependency |
| `./scripts/upgrade_package.sh <name>` | `uv lock --upgrade-package <name>` | Upgrades one locked dependency |
| `./scripts/run_requirements_checks.sh` | `uv lock --check` | Fails when `uv.lock` no longer matches `pyproject.toml` |
| `./scripts/create_venv.sh` | `uv sync --locked` | Builds the project's environment from the lock |

The linter, formatter, type-check and test scripts run their tool with `uv run --locked`, so a stale lock fails them instead of being relocked.
The car and the infrastructure tools have no scripts: relock them with `uv lock` from their folder, in the C++ and infrastructure devcontainers respectively.
Their devcontainer images fail to build from a stale lock.

A devcontainer installs its project's dependencies into the image, so rebuild the devcontainer after a lock changes.
[uv in images and CI](docs/development/infrastructure.md#uv-in-images-and-ci) describes where each image installs them and where uv itself is pinned.

## Documentation

Use the `Docs` devcontainer for documentation updates that require Graphviz/ImageMagick tooling.

Open repository root in the `Docs` devcontainer and run documentation scripts from repository root.

Documentation content should use formal technical language and avoid conversational phrasing.

Each CI area, and each tool under `tools/`, has one development guide in `docs/development/`.

### Line breaks

Write every Markdown file with one sentence per line.
Start each new sentence on a new line, and do not wrap a sentence at a fixed column.
A list item that holds several sentences continues on lines indented to the item's text.
Markdown renders a single line break as a space, so the rendered page is unchanged.
A diff then shows only the sentences that changed, rather than the whole paragraph.

Tables, headings, and code blocks keep their own line structure.

### Diagrams

Documentation diagrams are written in Mermaid and embedded directly in the relevant markdown files.
GitHub renders them natively.

### Images

Documentation images should be optimized and branded consistently before they are committed.

When adding new documentation images:

1. Put the image under [docs/images/](docs/images/).
2. Optimize it with the script for its kind of image.
   Each script overwrites the image it is given.
   - For a photo, `optimize_photo.sh` scales the image to fill 1920×1440 and crops it from the centre, so every photo has the same size:

     ```bash
     ./scripts/optimize_photo.sh <path_to_photo.jpg>
     ```

   - For a screenshot, `optimize_screenshot.sh` only shrinks the image when it is larger than 1920×1440 and never crops it, so none of its content is cut off:

     ```bash
     ./scripts/optimize_screenshot.sh <path_to_screenshot.png>
     ```

3. Apply logo overlay (available under [docs/images/logos/](docs/images/logos/)):

   ```bash
   ./scripts/apply_logo.sh <path_to_logo.svg> <path_to_image.jpg>
   ```

## CI/CD

GitHub Actions workflows are defined in [.github/workflows/](.github/workflows/).
The entry workflow `CI` calls each CI area's checks and tests workflows and the two image workflows; the entry workflow `Publish` calls the same workflows except the checks workflows ([ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md)).

| Workflow | Trigger | Purpose |
|---|---|---|
| [ci.yml](.github/workflows/ci.yml) | `pull_request` | The `CI` entry workflow: runs the CI areas that the pull request changes, as [Change detection](#change-detection) describes, and reports them in the required `ci-status` check |
| [publish.yml](.github/workflows/publish.yml) | `push` to `main` | The `Publish` entry workflow: runs every tests workflow, publishes each production image once its area's tests pass, and writes the layer caches |
| [devcontainer-image.yml](.github/workflows/devcontainer-image.yml) | `workflow_call` | Builds one devcontainer image, pushes it to GHCR when its `push` input is set, and outputs it by digest |
| [production-image.yml](.github/workflows/production-image.yml) | `workflow_call` | Builds one production image, and publishes it to GHCR when its `push` input is set |
| [cpp-car-checks.yml](.github/workflows/cpp-car-checks.yml) | `workflow_call` | Runs the car's clang-format and clang-tidy checks and builds the car and its component test apps |
| [cpp-car-tests.yml](.github/workflows/cpp-car-tests.yml) | `workflow_call` | Runs the car's QEMU, UBSan and coverage tests |
| [python-controller-checks.yml](.github/workflows/python-controller-checks.yml) | `workflow_call` | Runs the controller's lint, format check, type checks and requirements checks |
| [python-controller-tests.yml](.github/workflows/python-controller-tests.yml) | `workflow_call` | Runs the controller's tests |
| [js-web-checks.yml](.github/workflows/js-web-checks.yml) | `workflow_call` | Runs the web frontend's lint and format check, and its production build |
| [js-web-tests.yml](.github/workflows/js-web-tests.yml) | `workflow_call` | Runs the web frontend's tests |
| [infrastructure-checks.yml](.github/workflows/infrastructure-checks.yml) | `workflow_call` | Runs the infrastructure checks, the `afk` package's checks, the [AFK action tests](docs/development/afk.md#afk-action-tests), the [AFK workflow tests](docs/development/afk.md#afk-workflow-tests) and the [actions lockfile](#actions-lockfile) verification |
| [infrastructure-tests.yml](.github/workflows/infrastructure-tests.yml) | `workflow_call` | Runs the `afk` package's unit tests |
| [observability-checks.yml](.github/workflows/observability-checks.yml) | `workflow_call` | Runs the observability checks |
| [observability-tests.yml](.github/workflows/observability-tests.yml) | `workflow_call` | Runs the synthetic pipeline tests against the observability stack |
| [pr-metadata.yml](.github/workflows/pr-metadata.yml) | `pull_request`, including title edits | Checks the pull request title in the required `ci-status-pr-metadata` check, as [Pull request titles](#pull-request-titles) describes |
| [dependabot-auto-merge.yml](.github/workflows/dependabot-auto-merge.yml) | `pull_request` | Enables auto-merge on a Dependabot pull request and approves it, as [Dependency updates](#dependency-updates) describes |
| [afk-dispatch.yml](.github/workflows/afk-dispatch.yml) | `issue_comment` | Refuses, queues or dispatches an [AFK command](docs/development/afk.md#afk-commands) |
| [afk-run.yml](.github/workflows/afk-run.yml) | `workflow_dispatch`, `workflow_call` | Runs an AFK run on a ticket, or on the next child ticket of a spec |
| [afk-run-pr.yml](.github/workflows/afk-run-pr.yml) | `workflow_dispatch`, `workflow_call` | Runs an AFK run on a pull request's unresolved conversation |
| [afk-update-branch.yml](.github/workflows/afk-update-branch.yml) | `workflow_dispatch`, `workflow_call` | Runs an AFK run that merges `main` into a pull request's branch |
| [afk-promote-queued.yml](.github/workflows/afk-promote-queued.yml) | `issues` closed | Starts the AFK run of a queued ticket or spec when its last open blocking ticket closes |
| [claude.yml](.github/workflows/claude.yml) | `issue_comment`, `pull_request_review_comment`, `pull_request_review`, `issues` | Runs `claude-code-action` on an `@claude` mention in a comment, review or issue that the repository owner wrote |

Before opening a pull request, run the relevant local checks in the matching devcontainer to reduce CI failures.

### Change detection

On a pull request, `CI` runs a CI area only when the pull request changes a file that the area depends on ([ADR 0013](docs/adr/0013-gate-ci-areas-by-changed-paths-in-the-entry-workflow.md)).
Its first job, `changes`, runs [`dorny/paths-filter`](https://github.com/dorny/paths-filter) with one inline filter per CI area and outputs one boolean per area.
The job reads the pull request's changed files through the API, so it checks out nothing and its `GITHUB_TOKEN` has only `pull-requests: read`.
The API lists at most 3000 files, so the job fails on a pull request that changes more; split such a change into smaller pull requests.

Every job of a CI area, its devcontainer image build, checks, tests and production image build, needs `changes` and has an explicit `if:` on the area's output.
`ci-status` fails when any job that it needs, `changes` included, fails or is cancelled, and passes when one is skipped.
A failed `changes` job therefore skips every area and fails `ci-status`.
`Publish` is not gated by changed paths, and a push to `main` builds every image that it publishes and runs every tests workflow, but no checks workflow ([ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md)).

| CI area | Depends on |
|---|---|
| every area except `infrastructure` | [ci.yml](.github/workflows/ci.yml) |
| `cpp-car` | `car/**`, `.gitmodules`, `.devcontainer/cpp/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), [production-image.yml](.github/workflows/production-image.yml) |
| `python-controller` | `controller/**`, `.devcontainer/python/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), [production-image.yml](.github/workflows/production-image.yml) |
| `js-web` | `web/**`, `.devcontainer/js/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), [production-image.yml](.github/workflows/production-image.yml) |
| `observability` | `observability/**`, `.devcontainer/observability/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml) |
| `docs` | `.devcontainer/docs/**`, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml) |
| `infrastructure` | `.github/**`, `.devcontainer/infrastructure/**`, `scripts/**`, `tools/**`, `**/*.sh`, `**/*.yml`, `**/*.yaml`, `**/Dockerfile`, `.editorconfig`, `.hadolint.yaml`, `.yamllint.yaml`, `.claude/**`, `AGENTS.md`, `CLAUDE.md`, `docs/agents/**` |

The `infrastructure` globs match what its linters check, the `afk` package, and the instructions and settings that the AFK workflow tests' agent reads.
Files that no area tests run only the linters that cover them: [publish.yml](.github/workflows/publish.yml) and the root compose files run only `infrastructure`.
The `docs` filter is not a CI area of its own: it only gates the build of the docs devcontainer.
The `observability` area's checks and tests run outside its devcontainer.
No CI job runs in these two images, so `CI` builds them without publishing them or using a layer cache, and `Publish` does not build them.
The rest of `docs/**` and of Markdown, the root `package.json` and its lockfile, the commitlint configuration and the code workspaces run no area.

An area's filter must list every path that the area reads.
A path that an area reads but its filter omits lets a pull request that changes the path merge without running the area.
`Publish` runs every tests workflow on `main`, so a gap that breaks an area's tests turns `main` red after the merge.
A gap that breaks only an area's checks goes unreported until a pull request that the filter matches runs the area.
When a change makes an area read a new path, such as a Dockerfile that copies a file from another directory, add that path to the area's filter in the same change.

### Actions lockfile

Every action that a workflow uses, including the dependencies of composite actions, is locked to a verified commit in [.github/workflows/actions.lock](.github/workflows/actions.lock) ([ADR 0005](docs/adr/0005-lock-workflow-actions-in-a-lockfile.md)).
The lockfile is generated by the [`github/gh-actions-lock`](https://github.com/github/gh-actions-lock) extension and must not be edited by hand.

After adding a workflow or editing a `uses:` line, regenerate the lockfile and commit it with the change:

```bash
./scripts/lock_github_actions.sh
```

The script installs the extension at the version that CI uses and passes its arguments to `gh actions-lock`.
It runs on the host, because it needs an authenticated `gh`.
A partial tag, such as `v4`, is narrowed to the full tag on the same commit.

The `actions-lock` job of the `infrastructure` area runs the script with `--verify`.
It fails when a workflow uses an action that the lockfile does not pin, or when a locked commit cannot be traced to the action's upstream repository.
To run the same check locally:

```bash
./scripts/lock_github_actions.sh --verify
```

The verification reports one expected warning: the container image of the CI jobs is chosen at runtime, so the lockfile cannot check it.
The warning does not fail verification and must not be suppressed; [ADR 0005](docs/adr/0005-lock-workflow-actions-in-a-lockfile.md) explains why.

### Dependency updates

[Dependabot](.github/dependabot.yml) checks the following ecosystems weekly and opens a pull request for each outdated dependency:

| Ecosystem | Covers | Pull request title prefix |
|---|---|---|
| `docker` | The base images of every Dockerfile, by tag and digest; an image that several Dockerfiles share (`espressif/idf`, `node` or `python`) has a group, so that one pull request updates every copy | `build(deps)` |
| `docker-compose` | The images that [observability/docker-compose.yml](observability/docker-compose.yml) names, by tag and digest | `build(deps)` |
| `npm` | The root [package.json](package.json) | `build(deps)` or `build(deps-dev)` |
| `pip` | Its entry for [.devcontainer/infrastructure/](.devcontainer/infrastructure/) has no `requirements.txt` left to update, because yamllint and zizmor moved to a uv lock; [#373](https://github.com/ltowarek/dust-mite/issues/373) replaces it with `uv` entries for the infrastructure tools and the car | `build(deps)` |
| `uv` | The locks of the controller, observability and `afk`; Dependabot groups a dependency's version updates into one pull request for every area that declares it, except security updates and areas with incompatible constraints, which get separate ones | `build(deps)` or `build(deps-dev)` |
| `github-actions` | Every action in [.github/workflows/](.github/workflows/), one pull request per action | `ci(deps)` |

Every ecosystem has a cooldown of 7 days: Dependabot proposes a release only after it has been public for 7 days, so that a compromised release can be detected first.
A new Dockerfile's directory must be added to the `docker` entry, and a base image that it is the second to use needs a group there.
An image's publisher can move a tag to a newer Debian release, which arrives as a digest update whose title does not name the release.
A `docker` pull request that moves a base image to another Python minor version fails until a person updates the matching `.python-version` files on it, because Dependabot does not edit them.
When an upgrade of an image fails CI and cannot be fixed soon, add an `ignore` for only that version to the image's entry in [.github/dependabot.yml](.github/dependabot.yml), with a comment that gives the reason and the ticket that tracks it.
Without the `ignore`, Dependabot keeps proposing the blocked version and stops updating the digest of the current one.
A pull request that updates an action also regenerates the action's entry in the [actions lockfile](#actions-lockfile).

[dependabot-auto-merge.yml](.github/workflows/dependabot-auto-merge.yml) enables auto-merge on Dependabot pull requests of all six ecosystems, for every update type including major versions, and approves them as `github-actions[bot]`.
Both steps run only when `dependabot/fetch-metadata` reports one of the six ecosystems.
The **Require review** ruleset requires one approval of the most recent push, which the bot's approval satisfies, and the `ci-status` and `ci-status-pr-metadata` checks that **Protect main** requires gate the merge, so a pull request with a failing check stays open.
The approval requires the repository setting "Allow GitHub Actions to create and approve pull requests".

### Rulesets and auto-merge

Two rulesets protect `main`:

- **Protect main** requires the `ci-status` and `ci-status-pr-metadata` checks on a branch that is up to date with `main`, and blocks force-pushes and deletion of `main`.
  [ADR 0010](docs/adr/0010-main-runs-no-checks-after-a-merge.md), [ADR 0013](docs/adr/0013-gate-ci-areas-by-changed-paths-in-the-entry-workflow.md) and [ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md) depend on the up-to-date rule.
  The Repository admin role can bypass this ruleset as an emergency route; auto-merge never uses a bypass.
- **Require review** requires one approval of the most recent push and allows squash merges only.
  The Repository admin role is exempt, so the maintainer's pull requests need no approval, including those that the maintainer auto-merges.

The [AFK GitHub App](docs/development/afk.md#afk-github-app) is not exempt from **Require review**, so it can never merge a pull request.
An AFK push to one of the maintainer's pull requests stays unmerged until the maintainer merges it.

Enabling auto-merge on a pull request approves whatever the pull request holds when it merges, including every push made after auto-merge was enabled.
[afk-run-pr.yml](.github/workflows/afk-run-pr.yml) and [afk-update-branch.yml](.github/workflows/afk-update-branch.yml) therefore refuse a pull request that has auto-merge on, because their push would merge without review.
To run either on such a pull request, turn auto-merge off and send the AFK command again.
A run reads the auto-merge state only when it starts: if auto-merge is enabled during a run, the run's push merges once its checks pass.

When `main` moves, a pull request that is behind `main` cannot merge until its branch is updated.
Press "Update branch" on each such pull request; auto-merge then merges it once its checks pass on the new head.

Auto-merge honours the Repository admin exemption: [#416](https://github.com/ltowarek/dust-mite/pull/416) merged by auto-merge with no reviews, while its review decision was still `REVIEW_REQUIRED`.
GitHub records the maintainer as the merger, because the maintainer enabled auto-merge.
The maintainer's pull requests therefore need no approval workflow.

## Pull request titles

Pull request titles follow [Conventional Commits v1.0.0](https://www.conventionalcommits.org/en/v1.0.0/).
`main` accepts only squash merges, and the squash commit title is the pull request title, so the title becomes the commit title on `main`.
Commits on a branch are not checked and may use any message; they form the body of the squash commit.

The `ci-status-pr-metadata` check in [pr-metadata.yml](.github/workflows/pr-metadata.yml) runs [commitlint](https://commitlint.js.org/) with [`@commitlint/config-conventional`](https://github.com/conventional-changelog/commitlint/tree/master/%40commitlint/config-conventional) and the scope list from [commitlint.config.mjs](commitlint.config.mjs).
The check runs only in CI.
To correct a failing title, edit the title; the check runs again without a new push.

A title has the form `type(scope)!: description`, in which the scope and `!` are optional, for example `fix(car): brake when the Drive command times out`.

Types:

| Type | Use for |
|---|---|
| `feat` | Behavior that a Driver, a Viewer or someone running the stack can notice. |
| `fix` | A bug fix. |
| `perf` | A faster implementation with unchanged behavior. |
| `refactor` | A code change that neither fixes a bug nor changes behavior. |
| `test` | Tests only. |
| `docs` | Documentation only, including agent guidance such as [AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md) and skills. |
| `build` | The build system, Dockerfiles or dependencies. |
| `ci` | CI workflows. |
| `style` | Formatting only. |
| `chore` | Other maintenance. |
| `revert` | A revert of an earlier change. |

Scopes:

- The scope is one of the values in the `scope-enum` rule of [commitlint.config.mjs](commitlint.config.mjs).
  Dependabot sets `deps` or `deps-dev` on its dependency bumps.
- Omit the scope for a change that spans several areas.

Description:

- Start the description with a lowercase letter and do not end it with a full stop.
  Glossary terms keep their capitals after the first word, for example `feat: show the Telemetry message age`.
- Keep the whole title within 100 characters.

Breaking changes:

- Add `!` before the colon for a breaking change, for example `feat(car)!: rename the Drive command fields`.
  Do not use a `BREAKING CHANGE` footer.
- A change is breaking when it changes the format exchanged between the car, the streamer and the browser (a Drive command, a Telemetry message or an endpoint path), or when it renames or removes an environment variable declared in [scripts/dump_env.sh](scripts/dump_env.sh).

GitHub's Revert button opens a pull request titled `Revert "…"`.
Rename it to `revert: …` before merging.

## Pull request checklist

- Reference the related GitHub Issue (or explain why none is needed).
- Write the description in three sections: **Summary** (the smallest diagram, diff sketch or tree that shows the change), **Evidence** (before and after: output, test runs or screenshots) and **Merge Danger** (one-way or two-way door, and blast radius).
  An agent session writes it with the `mattpocock-skills:pr` skill.
  An AFK run fills the same sections through its output schema.
- Run relevant checks/tests for the component you changed.
- Update docs ([README.md](README.md), [docs/](docs/)) when behavior or workflows change.

## AGENTS.md

[AGENTS.md](AGENTS.md) is a table-of-contents style index for coding agents.
It links to authoritative guidance in [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CODING_STANDARDS.md](CODING_STANDARDS.md), and [docs/](docs/) instead of duplicating procedures.

When documentation structure or workflows change, keep [AGENTS.md](AGENTS.md) in sync in the same pull request so agent navigation remains accurate.
