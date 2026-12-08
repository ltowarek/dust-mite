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
A label created for another variant also needs the variant added to the `car_variant` enum in [afk-run-output.schema.json](.github/afk-run-output.schema.json), [afk-run-pr-output.schema.json](.github/afk-run-pr-output.schema.json) and [afk-update-branch-output.schema.json](.github/afk-update-branch-output.schema.json).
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
2. Optimize it:

   ```bash
   ./scripts/optimize_image.sh <path_to_image.jpg>
   ```

3. Apply logo overlay (available under [docs/images/logos/](docs/images/logos/)):

   ```bash
   ./scripts/apply_logo.sh <path_to_logo.svg> <path_to_image.jpg>
   ```

## CI/CD

GitHub Actions workflows are defined in [.github/workflows/](.github/workflows/).

- [ci.yml](.github/workflows/ci.yml)
  - The `CI` entry workflow; triggers on pull requests only, including drafts
  - Runs only the CI areas that the pull request changes, as [Change detection](#change-detection) describes; the jobs of the other areas show as skipped
  - Builds each area's devcontainer image once through [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), in a job named `<area>-image`, without writing the layer cache
  - Calls each area's checks and tests workflows below, in jobs named after the file, so that the jobs appear as, for example, `cpp-car-checks / build`; each needs only its own area's image, so an area's checks and tests start together as soon as that image is built
  - Builds each production image through [production-image.yml](.github/workflows/production-image.yml) without publishing, in a job named `<area>-production-image` after the area that owns the image's directory: `cpp-car-production-image`, `js-web-production-image` and `python-controller-production-image`, in parallel with the devcontainer image builds
  - Grants each call only the `GITHUB_TOKEN` permissions its jobs use, and passes `CODECOV_TOKEN` only to the tests workflows
  - Aggregates every job, `changes` included, in the `ci-status` job, which fails when one fails or is cancelled and passes when one is skipped; the **Protect main** ruleset requires this check
  - Cancels a pull request's previous run when a new commit is pushed to it, so the outdated commit shows a failed `ci-status`
- [publish.yml](.github/workflows/publish.yml)
  - The `Publish` entry workflow; triggers on pushes to `main`
  - Runs no checks; [ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md) records why, since the AFK workflow tests cannot run on a push, and [ADR 0010](docs/adr/0010-main-runs-no-checks-after-a-merge.md) records why this is safe and why `ci.yml` does not call `Publish`
  - Calls every devcontainer image build, tests workflow and production image build that `ci.yml` calls, not gated by changed paths, with the layer cache writes and the production image publish on; a failed run notifies the user who triggered it, through GitHub's notifications for failed workflow runs; Dependabot's merges start no `Publish` run yet ([#497](https://github.com/ltowarek/dust-mite/issues/497))
  - Publishes each production image only after its own area's tests pass, as [ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md) describes: `cpp-car-production-image`, `js-web-production-image` and `python-controller-production-image` each need their area's tests job and no other area's; a failed test skips the area's publish, so the area's newest image in GHCR stays that of the last commit whose tests passed
  - A pull request runs the same reusable workflows for the CI areas that it changes, with both writes off, except that the production image builds write their layer cache to the GitHub Actions cache on every run; a pull request that changes `ci.yml` runs them for every area
  - Queues its runs in a concurrency group of the workflow name and the ref without cancelling the run in progress, so that two quick merges publish in order; the group holds one pending run, so a third merge before the first run ends cancels the second merge's pending run, and the third run then tests and publishes both merges together
- Areas, each split into a checks workflow, which `ci.yml` calls, and a tests workflow, which both entry workflows call; both build no image themselves, and those whose jobs run in a container take the area's devcontainer image as the `image` input:
  - A tests workflow holds every job that runs tests, and each of its jobs uploads coverage, test results, or both to Codecov; a checks workflow holds the static checks and the build-only jobs.
    A new job therefore goes in the tests workflow when it runs tests, so that a push to `main` runs it, and otherwise in the checks workflow
  - [python-controller-checks.yml](.github/workflows/python-controller-checks.yml) and [python-controller-tests.yml](.github/workflows/python-controller-tests.yml)
    - Run the controller's lint, format check, type checks and requirements checks in the `lint` job, and its tests in the `tests` job, in the Python devcontainer image from [.devcontainer/python/Dockerfile](.devcontainer/python/Dockerfile)
  - [js-web-checks.yml](.github/workflows/js-web-checks.yml) and [js-web-tests.yml](.github/workflows/js-web-tests.yml)
    - Run the web frontend's lint, format check and production build in the `lint` job, and its tests in the `tests` job, in the JavaScript devcontainer image from [.devcontainer/js/Dockerfile](.devcontainer/js/Dockerfile)
  - [cpp-car-checks.yml](.github/workflows/cpp-car-checks.yml) and [cpp-car-tests.yml](.github/workflows/cpp-car-tests.yml)
    - Run clang-format, clang-tidy, and the build of [car/](car/) and of each component test app without QEMU tests in the `build` job, in the C++ devcontainer image from [.devcontainer/cpp/Dockerfile](.devcontainer/cpp/Dockerfile)
    - Run the QEMU tests in the `qemu` job, and the `ubsan` and `coverage` jobs, as the tests
  - [infrastructure-checks.yml](.github/workflows/infrastructure-checks.yml) and [infrastructure-tests.yml](.github/workflows/infrastructure-tests.yml)
    - Run the infrastructure checks in the infrastructure devcontainer image from [.devcontainer/infrastructure/Dockerfile](.devcontainer/infrastructure/Dockerfile), as described in [Infrastructure](docs/development/infrastructure.md#infrastructure), and the `afk` package's checks in the `afk-lint` job; the tests workflow runs the `afk` package's unit tests in the `afk-tests` job, which uploads their coverage and results to Codecov under the `afk` flag
    - Run each AFK action on GitHub in an AFK action test, as described in [AFK action tests](docs/development/afk.md#afk-action-tests), and the pull request's own [afk-run.yml](.github/workflows/afk-run.yml) and [afk-run-pr.yml](.github/workflows/afk-run-pr.yml) in the [AFK workflow tests](docs/development/afk.md#afk-workflow-tests), as checks, so that a push to `main` runs none of them, because `claude-code-action` rejects the `push` event; `ci.yml` grants the checks `actions: write`, `issues: read` and `pull-requests: read` and passes them the AFK App's private key and `CLAUDE_CODE_OAUTH_TOKEN`, and the pull request's branch as the `branch` input, on which the dispatched AFK workflow tests run
    - Verify the actions lockfile on the runner in the `actions-lock` job, as described in [Actions lockfile](#actions-lockfile)
  - [observability-checks.yml](.github/workflows/observability-checks.yml) and [observability-tests.yml](.github/workflows/observability-tests.yml)
    - Run the observability checks on the runner, and the synthetic pipeline tests against the observability stack on the runner
- [production-image.yml](.github/workflows/production-image.yml)
  - Reusable workflow that builds one production image, called once per image in a job named after the area that owns the image's directory
  - Takes the build context and the image name as input, and publishes the image to GHCR when its `push` input is set, and otherwise only validates the build
  - Passes its `fetch-depth` and `submodules` inputs to `actions/checkout` and its `build-contexts` input to `docker/build-push-action`, under the same names; the defaults check out only the commit under build, without submodules, and add no build context
  - Reads and writes its layer cache in the GitHub Actions cache in a scope named after its `image` input, so that each production image keeps its own cache entry and the builds do not overwrite each other's
  - The car's build sets `submodules: recursive`.
    The controller's build sets `fetch-depth: 0` and `build-contexts: root=.`, because setuptools-scm reads the full history from the `.git` directory that [controller/Dockerfile](controller/Dockerfile) bind-mounts from the `root` context
  - Published images: `ghcr.io/ltowarek/dust-mite-car`, `ghcr.io/ltowarek/dust-mite-controller`, `ghcr.io/ltowarek/dust-mite-web`
  - Tags each image `sha-<short SHA>` of the commit it is built from, which on a pull request is the test merge commit, and adds the default OCI labels, which link the image to the repository and the commit
  - No package carries a `latest` tag until a release process decides otherwise; old image versions are not deleted ([ADR 0004](docs/adr/0004-ci-jobs-pin-devcontainer-image-by-digest.md))
- [devcontainer-image.yml](.github/workflows/devcontainer-image.yml)
  - Reusable workflow that builds and publishes one devcontainer image
  - Takes the Dockerfile path and the image name as input and outputs the pushed image by digest; every container job of the area runs in that image ([ADR 0004](docs/adr/0004-ci-jobs-pin-devcontainer-image-by-digest.md))
  - Tags each image `sha-<short SHA>` of the commit it is built from, which on a pull request is the test merge commit
  - Reads a layer cache from each package's `buildcache` tag on every run and writes it only when its `write-cache` input is set
- [pr-metadata.yml](.github/workflows/pr-metadata.yml)
  - Triggers on pull requests, including drafts and title edits; it stays outside the entry workflow, so a title edit reruns only the `ci-status-pr-metadata` check
  - Checks the pull request title against the rules in [Pull request titles](#pull-request-titles)
- [dependabot-auto-merge.yml](.github/workflows/dependabot-auto-merge.yml)
  - Triggers on pull requests opened by Dependabot
  - Enables auto-merge and approves the pull request as described in [Dependency updates](#dependency-updates)
  - Is the only workflow whose `GITHUB_TOKEN` has `pull-requests: write`
- [afk-dispatch.yml](.github/workflows/afk-dispatch.yml)
  - Is an entry workflow: one job mints the App's write token and passes the comment and its target to the [afk-dispatch](.github/actions/afk-dispatch/action.yml) action, which runs `python -m afk dispatch` from the same commit
  - Triggers on each new issue or pull request conversation comment, and acts only on an [AFK command](docs/development/afk.md#afk-commands) whose author's account id is the repository owner's; it ignores every other comment without a reply or a reaction
  - Triggers on `issue_comment`, which runs on a pull request that conflicts with `main`, with a `zizmor: ignore[dangerous-triggers]` comment whose reason [ADR 0007](docs/adr/0007-start-afk-runs-by-comment-command.md) gives
  - Handles one command at a time in the `afk-dispatch` concurrency group with `queue: max`, so that two commands posted together cannot both pass the `afk:in-progress` check
  - Replies and reacts 😕 to an unknown verb, and to a command on a target labelled `afk:in-progress` or `afk:queued`; the reply to an unknown verb gives the known commands as its Next step
  - Labels a ticket or spec with open blocking tickets `afk:queued` for `/afk implement`, replies with a Summary that names the blocking tickets and a Marker that holds the command's id, and reacts 👀
  - Otherwise reacts 👀, replaces `afk:blocked` with `afk:in-progress`, and dispatches [afk-run.yml](.github/workflows/afk-run.yml) for `/afk implement` on an issue, [afk-run-pr.yml](.github/workflows/afk-run-pr.yml) for `/afk implement` on a pull request, or [afk-update-branch.yml](.github/workflows/afk-update-branch.yml) for `/afk update-branch`, with the comment's id and, on a pull request, its head commit
  - When the job fails, reacts 😕 in place of the App's 👀 through the [afk-dispatch-release](.github/actions/afk-dispatch-release/action.yml) action, which also removes `afk:in-progress` if the command was accepted; the afk-dispatch action sets its `accepted` output before its first write, so that a failed write still releases the target
  - Labels, reacts and replies as the [AFK GitHub App](docs/development/afk.md#afk-github-app); only the dispatch uses its own `GITHUB_TOKEN`, which has `actions: write`
  - Times out after 5 minutes
- [afk-run.yml](.github/workflows/afk-run.yml)
  - Runs an AFK run on a ticket or on a spec, which is an issue with child tickets
  - Triggers on `workflow_dispatch`, with the inputs `number`, the ticket or spec, and `comment-id`, the AFK command, which is empty when the run starts from the Actions tab, plus `dry-run`, `model` and `effort` for the [AFK workflow tests](docs/development/afk.md#afk-workflow-tests), which default to a real run on `claude-opus-5-5` at `medium`; the run is named `afk implement #<number>`, with ` (dry run)` appended in a dry run
  - Also triggers on `workflow_call`, for the [AFK workflow tests](docs/development/afk.md#afk-workflow-tests), with the same inputs; it then takes the AFK App's private key and `CLAUDE_CODE_OAUTH_TOKEN` as secrets and returns its publish and finish phases' `effects` as the `publish-effects` and `finish-effects` outputs
  - Expects the `afk:in-progress`, `afk:queued`, `afk:blocked` and `source:follow-up` labels to exist in the repository
  - Queues every AFK run in one concurrency group, `afk-run`, with `queue: max`, so that runs go one at a time in the order that they were requested and no run is cancelled; a dry run uses its own group, `afk-run-dry-run-<run id>`, so that CI never waits behind, or holds up, a real AFK run
  - Adds `afk:in-progress` when it starts, so that a run started from the Actions tab is labelled as well
  - Makes that label and the refuse, queue or go-ahead decision below in its `check` job, which mints the App's write token and passes it and the ticket's number to the [afk-run-check](.github/actions/afk-run-check/action.yml) action, which runs `python -m afk run-check` from the same commit
  - Refuses, with a comment, a child ticket, which it also labels `afk:blocked`, a ticket or spec that has an open blocking ticket, a ticket that an open pull request is linked to close, as its Development sidebar shows, and a spec whose child tickets are all closed; the refusals are checked when the run starts, so that a run that waited in the queue acts on the current state
  - Implements a spec one child ticket per run, as an AFK spec implementation:
    - Each run implements the first child ticket of the spec's frontier, the open child tickets with no open blocking ticket, in sub-issue order, on the spec's branch `agent/prd-<spec>-<slug>`, which keeps the commits of the earlier child tickets
    - When the frontier is empty, the run labels the spec `afk:queued` and comments with the AFK command's id in a hidden marker, so that [afk-promote-queued.yml](.github/workflows/afk-promote-queued.yml) resumes it; when the open child tickets block only each other, it refuses the spec with a comment and labels it `afk:blocked`
    - The first run opens the spec's draft pull request, which closes the spec; the run on the last child ticket replaces its title and body with the agent's, written for the branch's whole change
    - After the push, the run closes the child ticket with `Implemented in <sha>` and dispatches the next run with its `GITHUB_TOKEN`, passing on the AFK command's id; the spec keeps `afk:in-progress` until its implementation ends
    - Only the run on the last child ticket marks the pull request ready or labels it `needs-car:<variant>`, so that an incomplete spec never reaches review or a car agent session
    - A run that fails, finds a spec gap or needs the car to find the fix labels the spec `afk:blocked`, comments on it and starts no further run; the spec gap or the car hand-off lands on the child ticket as for a ticket
  - Runs Matt Pocock's `implement` skill on the ticket through `claude-code-action`, which holds the job's read-only `GITHUB_TOKEN` and makes its commits as the [AFK GitHub App](docs/development/afk.md#afk-github-app)'s bot
  - Validates the agent's structured output against [afk-run-output.schema.json](.github/afk-run-output.schema.json)
  - Runs the agent in its `implement` job, which mints no write token, and publishes the agent's work from its `publish` job, as [AFK publish job](docs/development/afk.md#afk-publish-job) describes
  - Refuses to publish, and fails the run, when any of the agent's own commits changes a file under `.github/` or `tools/`, because code there runs with the App's write token in later runs ([ADR 0008](docs/adr/0008-complex-automation-logic-in-tested-python.md)); the agent's own commits are those after the commit that the run's branch held before the agent step, which is the branch's head when the branch exists and the workflow's commit otherwise
  - Then mints one write token of the App in the `publish` job, and passes it and the agent's structured output to the [afk-run-publish](.github/actions/afk-run-publish/action.yml) action, which runs `python -m afk run-publish` from the workflow's commit
  - Otherwise pushes the run's `afk/issue-<ticket>-<run id>` branch, or a spec's branch, and opens a draft pull request as the App's bot, so that CI runs on it; the run renders the body from the agent's `pr_body` fields as the template of Matt Pocock's `pr` skill, with `Closes #<ticket>` before it and the run link after it
  - Grants its own `GITHUB_TOKEN` no write permission, except `actions: write` in its last job, which dispatches a spec's next run
  - Marks the pull request ready for review when the agent judges that the change needs no DUT run; otherwise labels it `needs-car:<variant>` and leaves it as a draft
  - Pushes nothing when the agent reports a spec gap, as described in [docs/agents/spec-gaps.md](docs/agents/spec-gaps.md); instead, as the App, it:
    - Replaces the ticket's `ready-for-agent` label with `needs-triage`
    - Posts the gaps as a comment on the ticket, with the follow-ups already covered under their own heading
  - Pushes nothing when the agent reports that finding the fix needs the car; instead, as the App, it labels the ticket `needs-car:<variant>` and comments the agent's reason on it, with the follow-ups already covered under their own heading
  - Files the follow-up tickets that the agent lists, whether or not the run opens a pull request, as [docs/agents/follow-up-tickets.md](docs/agents/follow-up-tickets.md) describes, and posts the follow-ups already covered as one comment on the pull request
  - Removes `afk:in-progress` when the run ends, unless it has dispatched the spec's next run; after a failure, including a failed write in its last job, labels the ticket or spec `afk:blocked` and comments the failed step, the agent's error when it reports one, the errors that the failed job's annotations report and the command that retries
  - Reacts 🚀 to the AFK command in place of the App's 👀 when the run, or a spec's whole implementation, implements its work, and 😕 when it fails, is refused, or stops at a spec gap or because finding the fix needs the car; a run that dispatches the spec's next run or queues the spec does not react, and keeps the 👀
  - Makes these last writes in its `finish` job, which mints the App's write token and passes it and the `needs` context to the [afk-run-finish](.github/actions/afk-run-finish/action.yml) action, which runs `python -m afk run-finish` from the same commit: the refusal, the follow-up tickets, the follow-ups already covered, closing a child ticket, stopping, queueing or continuing a spec, the labels, the failure report and the reaction; it reads the agent's error and output from the `implement` job, and the outcome, the pull request and the pushed commit from the `publish` job; a failed write stops the rest, as in every other phase, and the action then labels the ticket or spec `afk:blocked`, comments the failed write, removes `afk:in-progress`, reacts 😕 and fails
  - Times out after 180 minutes
- [afk-promote-queued.yml](.github/workflows/afk-promote-queued.yml)
  - Is an entry workflow: one job mints the App's write token and passes the closed ticket's number to the [afk-promote-queued](.github/actions/afk-promote-queued/action.yml) action, which runs `python -m afk promote-queued` from the same commit
  - Starts an AFK run on a ticket labelled `afk:queued`, when its last open blocking ticket closes, and on a spec that [afk-run.yml](.github/workflows/afk-run.yml) labelled `afk:queued`, when the last open blocking ticket of one of its child tickets closes
  - Expects the `afk:queued`, `afk:in-progress` and `afk:blocked` labels to exist in the repository
  - Counts a blocking ticket closed for any reason, including as not planned, as no longer blocking
  - Dispatches [afk-run.yml](.github/workflows/afk-run.yml) with its `GITHUB_TOKEN`, which has `actions: write`, passing the AFK command's id from the hidden marker in the App's latest queued comment, so that the run reacts to the command that queued the ticket or spec
  - Then replaces `afk:queued` with `afk:in-progress` as the [AFK GitHub App](docs/development/afk.md#afk-github-app) and comments the blocking ticket that unblocked the ticket or spec
  - Refuses a child ticket with a comment whose Next step is to comment `/afk implement` on its spec; it replaces the child ticket's `afk:queued` label with `afk:blocked`, and replaces the App's 👀 reaction on the AFK command that queued the ticket with 😕
  - Skips a ticket or spec that still has `afk:in-progress`
  - Runs one promotion at a time, so that two blocking tickets closing together promote a ticket or spec once
  - Times out after 5 minutes
- [afk-run-pr.yml](.github/workflows/afk-run-pr.yml)
  - Runs an AFK run on an open pull request whose branch is in this repository
  - Triggers on `workflow_dispatch`, with the inputs `number`, `comment-id` and `head-sha`, the pull request's head when the AFK command was accepted, plus `dry-run`, `model` and `effort`, as [afk-run.yml](.github/workflows/afk-run.yml) does; without `head-sha`, the run reads the current head; the run is named as [afk-run.yml](.github/workflows/afk-run.yml) names its runs
  - Also triggers on `workflow_call`, for the [AFK workflow tests](docs/development/afk.md#afk-workflow-tests), with the same inputs, and returns its publish and finish phases' `effects` as the `publish-effects` and `finish-effects` outputs
  - Shares the `afk-run` concurrency group with [afk-run.yml](.github/workflows/afk-run.yml), so that ticket and pull request runs go one at a time in the order that they were requested; a dry run uses its own group, `afk-run-pr-dry-run-<run id>`
  - Adds `afk:in-progress` when it starts
  - Refuses, with a comment, a closed pull request, a pull request that has auto-merge on, as [Rulesets and auto-merge](#rulesets-and-auto-merge) describes, a pull request whose branch is in a fork, and one with no unresolved review threads, review summaries or top-level comments other than AFK commands
  - Makes that label and refusal, and reads the unresolved conversation, in its `check` job, which mints the App's write token and passes it, the pull request's number and `head-sha` to the [afk-run-pr-check](.github/actions/afk-run-pr-check/action.yml) action, which runs `python -m afk run-pr-check` from the same commit
  - Runs Matt Pocock's `implement-pr` prompt on the unresolved conversation through `claude-code-action`, with the job's read-only `GITHUB_TOKEN`; the agent changes code, replies, or neither, per comment, replies in every thread whose request it changed code for, and never resolves a thread
  - Validates the agent's structured output against [afk-run-pr-output.schema.json](.github/afk-run-pr-output.schema.json)
  - Runs the agent in its `implement` job and publishes from its `publish` job, as [afk-run.yml](.github/workflows/afk-run.yml) does
  - Refuses to publish, and fails the run, when any of the agent's own commits, those after `head-sha`, changes a file under `.github/` or `tools/`, as [afk-run.yml](.github/workflows/afk-run.yml) does, and when the agent neither commits nor comments
  - Then mints one write token of the App in the `publish` job, and passes it and the agent's structured output to the [afk-run-pr-publish](.github/actions/afk-run-pr-publish/action.yml) action, which runs `python -m afk run-pr-publish` from the workflow's commit
  - Otherwise pushes the agent's commits to the pull request's branch with a lease on `head-sha`, and posts the agent's thread replies, inline comments and top-level comments, in that order, each with the agent's text as its Details and no Summary; the run fails at the first write that fails, such as an inline comment that GitHub rejects because its line is outside the pull request's diff, after the earlier writes are made
  - Labels the pull request `needs-car:<variant>` when the agent judges that its commits need a DUT run, and leaves the draft or ready state untouched
  - Files follow-up tickets and comments the follow-ups already covered, as [afk-run.yml](.github/workflows/afk-run.yml) does
  - Removes `afk:in-progress` when the run ends; after a failure, labels the pull request `afk:blocked` and comments the failed step, the agent's error when it reports one, the errors that the failed job's annotations report and the command that retries
  - Reacts 🚀 to the AFK command in place of the App's 👀 when the run succeeds, and 😕 when it fails or is refused
  - Makes these last writes in its `finish` job, which passes the `needs` context to the [afk-run-pr-finish](.github/actions/afk-run-pr-finish/action.yml) action, which runs `python -m afk run-pr-finish`, as [afk-run.yml](.github/workflows/afk-run.yml) does; after a failed write, the action labels the pull request `afk:blocked`, comments the failed write, removes `afk:in-progress`, reacts 😕 and fails
- [afk-update-branch.yml](.github/workflows/afk-update-branch.yml)
  - Runs an AFK run that merges `main` into an open pull request's branch
  - Triggers on `workflow_dispatch`, with the inputs `number`, `comment-id` and `head-sha`, as [afk-run-pr.yml](.github/workflows/afk-run-pr.yml) does; the run is named `afk update-branch #<number>`
  - Also triggers on `workflow_call`, for the [AFK workflow tests](docs/development/afk.md#afk-workflow-tests), with the same inputs plus `dry-run`, `model` and `effort`, as [afk-run-pr.yml](.github/workflows/afk-run-pr.yml) does, and returns its publish and finish phases' `effects` as the `publish-effects` and `finish-effects` outputs
  - Expects the `afk:in-progress`, `afk:blocked` and `source:follow-up` labels to exist in the repository
  - Queues in the same concurrency group as [afk-run.yml](.github/workflows/afk-run.yml), so that ticket and pull request runs go one at a time in the order that they were requested; a dry run uses its own group, `afk-update-branch-dry-run-<run id>`
  - Adds `afk:in-progress` when it starts
  - Refuses, with a comment, an issue, a closed pull request, a pull request that has auto-merge on, as [Rulesets and auto-merge](#rulesets-and-auto-merge) describes, and a pull request whose branch is in a fork
  - Makes that label and refusal, and reads the pull request, in its `check` job, which mints the App's write token and passes it, the pull request's number and `head-sha` to the [afk-update-branch-check](.github/actions/afk-update-branch-check/action.yml) action, which runs `python -m afk update-branch-check` from the workflow's commit
  - Merges `origin/main` into `head-sha` as the [AFK GitHub App](docs/development/afk.md#afk-github-app)'s bot, through the [afk-update-branch-merge](.github/actions/afk-update-branch-merge/action.yml) action, which runs `python -m afk update-branch-merge` from the workflow's commit; it pushes nothing when the branch already contains `main`, and pushes a merge without conflicts without running the agent
  - On conflicts, runs `claude-code-action` with the job's read-only `GITHUB_TOKEN`; the agent resolves each conflict keeping both intents, or the intent that best matches the pull request's goal when they are incompatible, and commits the merge
  - Validates the agent's structured output against [afk-update-branch-output.schema.json](.github/afk-update-branch-output.schema.json)
  - Merges and runs the agent in its `update-branch` job, and publishes the merge from its `publish` job, as [afk-run.yml](.github/workflows/afk-run.yml) does; the `publish` job also refuses a merged `main` commit that `main` does not hold, and fails when the agent's commits leave out `head-sha`, because the agent rewrote the branch's existing commits, or leave out the merged `main` commit, because the agent did not commit the merge; changes that the agent leaves uncommitted after the merge commit are dropped, as in the other run workflows
  - Refuses to publish, and fails the run, when any of the agent's own commits, those in `HEAD` but in neither `head-sha` nor `main`, changes a file under `.github/` or `tools/`, as [afk-run.yml](.github/workflows/afk-run.yml) does; it lists them with `git log --diff-merges=remerge`, so the merge commit shows only what differs from git's own re-merge of its parents, and files that the merge brings in from `main` are not refused; a conflict in a file under `.github/` or `tools/` is therefore always refused, so a human updates such a pull request
  - Then mints one write token of the App in the `publish` job, and passes it, the merge result and the agent's structured output to the [afk-update-branch-publish](.github/actions/afk-update-branch-publish/action.yml) action, which runs `python -m afk update-branch-publish` from the workflow's commit
  - Otherwise pushes to the pull request's branch with a lease on `head-sha`
  - Comments the merge on the pull request; after conflicts, the comment's Summary names the merged `main` commit, its Details are the agent's explanation of each resolution, and the follow-ups already covered follow them
  - Labels the pull request `needs-car:<variant>` when the agent judges that its resolutions need a DUT run, and leaves its draft or ready state unchanged
  - Files the follow-up tickets that the agent lists, as [docs/agents/follow-up-tickets.md](docs/agents/follow-up-tickets.md) describes
  - Grants its own `GITHUB_TOKEN` no write permission
  - Removes `afk:in-progress` when the run ends; after a failure, labels the pull request `afk:blocked` and comments the failed step, the agent's error when it reports one, the errors that the failed job's annotations report and the command that retries
  - Reacts 🚀 to the AFK command in place of the App's 👀 when the run succeeds, and 😕 when it fails or is refused
  - Makes these last writes in its `finish` job, which passes the `needs` context to the [afk-update-branch-finish](.github/actions/afk-update-branch-finish/action.yml) action, which runs `python -m afk update-branch-finish`, as [afk-run-pr.yml](.github/workflows/afk-run-pr.yml) does; the action reads the agent's error and output from the `update-branch` job, and leaves the follow-ups already covered to the merge comment; after a failed write, the action labels the pull request `afk:blocked`, comments the failed write, removes `afk:in-progress`, reacts 😕 and fails
  - Times out after 180 minutes
- [claude.yml](.github/workflows/claude.yml)
  - Runs `claude-code-action` when a comment, review or issue mentions `@claude`, only if the repository owner wrote it

Before opening a pull request, run the relevant local checks in the matching devcontainer to reduce CI failures.

### Change detection

On a pull request, `CI` runs a CI area only when the pull request changes a file that the area depends on ([ADR 0013](docs/adr/0013-gate-ci-areas-by-changed-paths-in-the-entry-workflow.md)).
Its first job, `changes`, runs [`dorny/paths-filter`](https://github.com/dorny/paths-filter) with one inline filter per CI area and outputs one boolean per area.
The job reads the pull request's changed files through the API, so it checks out nothing and its `GITHUB_TOKEN` has only `pull-requests: read`.
The API lists at most 3000 files, so the job fails on a pull request that changes more; split such a change into smaller pull requests.

Every job of a CI area, its devcontainer image build, checks, tests and production image build, needs `changes` and has an explicit `if:` on the area's output.
`ci-status` fails when any job that it needs, `changes` included, fails or is cancelled, and passes when one is skipped.
A failed `changes` job therefore skips every area and fails `ci-status`.
`Publish` is not gated by changed paths, and a push to `main` runs every image build and every tests workflow, but no checks workflow ([ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md)).

| CI area | Depends on |
|---|---|
| every area except `infrastructure` | [ci.yml](.github/workflows/ci.yml) |
| `cpp-car` | `car/**`, `.gitmodules`, `.devcontainer/cpp/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), [production-image.yml](.github/workflows/production-image.yml) |
| `python-controller` | `controller/**`, `.devcontainer/python/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), [production-image.yml](.github/workflows/production-image.yml) |
| `js-web` | `web/**`, `.devcontainer/js/**`, its checks and tests workflows, [devcontainer-image.yml](.github/workflows/devcontainer-image.yml), [production-image.yml](.github/workflows/production-image.yml) |
| `observability` | `observability/**`, its checks and tests workflows |
| `infrastructure` | `.github/**`, `.devcontainer/infrastructure/**`, `scripts/**`, `tools/**`, `**/*.sh`, `**/*.yml`, `**/*.yaml`, `**/Dockerfile`, `.editorconfig`, `.hadolint.yaml`, `.yamllint.yaml`, `.claude/**`, `AGENTS.md`, `CLAUDE.md`, `docs/agents/**` |

The `infrastructure` globs match what its linters check, the `afk` package, and the instructions and settings that the AFK workflow tests' agent reads.
Files that no area tests run only the linters that cover them: [publish.yml](.github/workflows/publish.yml), the root compose files and the observability and docs devcontainers run only `infrastructure`.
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
| `docker` | Base images of the C++ and infrastructure devcontainers and the car production image; an `espressif/idf` bump updates the C++ devcontainer and the car production image in one pull request | `build(deps)` |
| `npm` | The root [package.json](package.json) | `build(deps)` or `build(deps-dev)` |
| `pip` | yamllint and zizmor in the infrastructure devcontainer's [requirements.txt](.devcontainer/infrastructure/requirements.txt) | `build(deps)` |
| `github-actions` | Every action in [.github/workflows/](.github/workflows/), one pull request per action | `ci(deps)` |

Every ecosystem has a cooldown of 7 days: Dependabot proposes a release only after it has been public for 7 days, so that a compromised release can be detected first.
A pull request that updates an action also regenerates the action's entry in the [actions lockfile](#actions-lockfile).

[dependabot-auto-merge.yml](.github/workflows/dependabot-auto-merge.yml) enables auto-merge on Dependabot pull requests of all four ecosystems, for every update type including major versions, and approves them as `github-actions[bot]`.
Both steps run only when `dependabot/fetch-metadata` reports one of the four ecosystems.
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
