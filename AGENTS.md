# AGENTS

This file is a lightweight navigation guide for coding agents.

- Source-of-truth guidance lives in existing project docs.
- This file intentionally avoids duplicating procedural details.

## Table of Contents

1. [Start Here](#start-here)
2. [Where to Find Things](#where-to-find-things)
3. [Running the Full Stack (Headless)](#running-the-full-stack-headless)
4. [Working Rules for Agents](#working-rules-for-agents)
5. [Validation by Area](#validation-by-area)
6. [Docs and Generated Artifacts](#docs-and-generated-artifacts)
7. [Agent Skills](#agent-skills)

## Start Here

- Read [README.md](README.md) for project orientation and high-level context.
- Read [CONTRIBUTING.md](CONTRIBUTING.md) for development workflow, checks, and CI expectations.
- Use [docs/](docs/) for architecture, variant notes, and hardware documentation.

## Where to Find Things

- Repository layout and contribution flow: [CONTRIBUTING.md](CONTRIBUTING.md)
- Firmware code and components: [car/](car/)
- Controller code, tests, and Raspberry Pi camera service: [controller/](controller/)
- Web frontend code: [web/](web/)
- Documentation and variant material: [docs/](docs/)
- Development guides, one per CI area and tool (checks, tests, and area workflow): [docs/development/](docs/development/)
  - Controller: [docs/development/controller.md](docs/development/controller.md)
  - Web: [docs/development/web.md](docs/development/web.md)
  - Car: [docs/development/car.md](docs/development/car.md)
  - Observability: [docs/development/observability.md](docs/development/observability.md)
  - Infrastructure: [docs/development/infrastructure.md](docs/development/infrastructure.md)
  - AFK: [docs/development/afk.md](docs/development/afk.md)
- Repo-level automation and helper scripts: [scripts/](scripts/)
- Observability stack, tracing architecture, service names, and pipeline tests (synthetic + real-data): [docs/development/observability.md](docs/development/observability.md#observability)
- GitHub issue label taxonomy (type and component labels): [CONTRIBUTING.md](CONTRIBUTING.md#issue-labels)

## Running the Full Stack (Headless)

Run `./scripts/start_headless.sh` to build and start all services in the background.
The stack needs the car connected, because the script passes `docker-compose.car.yml`, which gives `cpp` the car's serial port.
Run `./scripts/stop_headless.sh` to stop and remove all containers.
Run `./scripts/run_dut_tests.sh` on the host, with the car connected, from the main checkout (not a git worktree), to run every DUT-gated test; a DUT run of an issue or pull request labelled `needs-car:<variant>` starts with it ([CONTRIBUTING.md#dut-run](CONTRIBUTING.md#dut-run)).

Docker Compose services: `cpp`, `python`, `js`, `otel-collector`, `tempo`, `mimir`, `loki`, `pyroscope`, `profiling-symbolizer`, `grafana`.
Use standard docker compose commands to manage them:

- Logs: `docker compose -f docker-compose.yml -f docker-compose.headless.yml logs [-f] <service>`
- Restart: `docker compose -f docker-compose.yml -f docker-compose.headless.yml restart <service>`

Grafana is available at `http://localhost:3000` for trace exploration.

**Compose file roles:** `docker-compose.yml` is the base configuration and is the entry point for host-browser interactions (devcontainer workflow).
`docker-compose.headless.yml` is an overlay for fully containerised operation — all service-to-service addresses in that file use Docker-internal hostnames and are not intended to be resolved from the host.
Docker containers are the only supported runtime environment; there is no native-host run path.

## Environment Variables

[scripts/dump_env.sh](scripts/dump_env.sh) regenerates the root `.env` file; it is the single source of truth for the variable catalogue.
[CODING_STANDARDS.md](CODING_STANDARDS.md#general-code) says how to declare a variable.

Each variable falls back to `${VAR:-default}` from the *current shell environment*, not from the existing `.env` file.
Running the script in a fresh shell silently resets every previously-set value (e.g. real `WIFI_SSID`/`WIFI_PASSWORD`) back to its placeholder default.
Load the existing `.env` first with [scripts/load_env.sh](scripts/load_env.sh) so already-defined values survive the regeneration:

```bash
source scripts/load_env.sh && ./scripts/dump_env.sh
```

## Working Rules for Agents

- Treat [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CODING_STANDARDS.md](CODING_STANDARDS.md), and [docs/](docs/) as authoritative.
- Read [CODING_STANDARDS.md](CODING_STANDARDS.md) before writing or reviewing code.
- Run all commands inside the appropriate devcontainer, not on the host.
  See [CONTRIBUTING.md](CONTRIBUTING.md) for available environments.
  The exception is `gh` and its extensions, including the actions lockfile script, which run on the host, where `gh` is authenticated.
- For the C++ devcontainer: the image is built from [.devcontainer/cpp/Dockerfile](.devcontainer/cpp/Dockerfile).
  Find the running container with `docker ps` (service name `cpp`) and run commands via `docker exec <name> bash -c "source /opt/esp/idf/export.sh && <command>"`.
  ESP-IDF lives at `/opt/esp/idf/`; QEMU (`qemu-system-xtensa`) is installed in the container.
  The linux IDF target is not available.
  Always build and flash firmware from this devcontainer — never from the host or the headless `cpp` production container.
  Build firmware that will be flashed from the main checkout, not a git worktree; see [CONTRIBUTING.md](CONTRIBUTING.md).
- Prefer location-based discovery over hard-coded assumptions when looking for commands or procedures.
- Keep changes focused and update relevant docs when behavior or workflow changes.
  When adding or removing a metric, update the metrics table in the relevant variant document under [docs/variants/](docs/variants/).
- For documentation updates, follow the formal technical writing rules in [CONTRIBUTING.md](CONTRIBUTING.md).
- Hardware-affecting actions are manual-only unless explicitly requested by the user.
- When implementation hits behaviour the spec or ticket does not decide, stop and ask the user; never guess.
  After the user decides, amend the spec and any affected tickets before continuing.
  An AFK agent session follows [docs/agents/spec-gaps.md](docs/agents/spec-gaps.md) instead.
- Title every pull request as [CONTRIBUTING.md#pull-request-titles](CONTRIBUTING.md#pull-request-titles) describes.
- Write every pull request body with the `mattpocock-skills:pr` skill, loaded before `gh pr create` or `gh pr edit --body`.
- Open every pull request as a draft.
  CI runs on drafts too.

## Validation by Area

- Run minimal validation relevant to the touched area.
- For controller changes, use scripts under [controller/scripts/](controller/scripts/).
- For web frontend changes, use scripts under [web/scripts/](web/scripts/).
- For car firmware changes, use scripts and build flow under [car/scripts/](car/scripts/) and [docs/development/car.md](docs/development/car.md).
- For observability changes, use scripts under [observability/scripts/](observability/scripts/).
  `observability/tests/integration/` (synthetic data) always runs, including in CI; `observability/tests/e2e/` (real data, requires headless stack running) is DUT-gated and on-demand only.
  See [docs/development/observability.md#observability-tests](docs/development/observability.md#observability-tests).
- For repo-wide checks/hooks, use [scripts/](scripts/).
- For workflow changes, regenerate and verify the actions lockfile: see [CONTRIBUTING.md#actions-lockfile](CONTRIBUTING.md#actions-lockfile).
- For full-stack E2E tests (requires headless stack running), exec into the `test-runner` container, first `docker compose -f docker-compose.yml -f docker-compose.headless.yml exec test-runner npm ci` to install the web's packages, then `docker compose -f docker-compose.yml -f docker-compose.headless.yml exec test-runner scripts/run_full_stack_tests.sh`.
  The test-runner starts with the headless stack in standby mode; no separate devcontainer session is needed.
  These on-demand tests do not run in CI.

## Starting Devcontainers

For VS Code Dev Container workflow see [CONTRIBUTING.md#development-environment](CONTRIBUTING.md#development-environment).
For headless/agent use, the devcontainer images are not started by default.
Start them on demand:

```bash
docker compose -f .devcontainer/cpp/docker-compose.yml up -d --build cpp
docker compose -f .devcontainer/python/docker-compose.yml up -d --build python
docker compose -f .devcontainer/js/docker-compose.yml up -d --build js
docker compose -f .devcontainer/observability/docker-compose.yml up -d --build observability
docker compose -f .devcontainer/infrastructure/docker-compose.yml up -d --build infrastructure
```

When the car is needed, add `-f docker-compose.car.yml` to the C++ bring-up, which passes the car's serial port `CAR_SERIAL_PORT` through to the container.

Each devcontainer reads the root `.env` through its `.devcontainer/<name>/.env` symlink, which [scripts/link_devcontainer_env.sh](scripts/link_devcontainer_env.sh) creates once per clone, and falls back to uid `1050` without one.

In a git worktree, git fails inside the infrastructure devcontainer unless the worktree has its own `.env` and the bring-up adds the overlay [docker-compose.worktree.yml](docker-compose.worktree.yml).
Run these commands on the host from the worktree's root, before the first build:

```bash
./scripts/dump_env.sh
./scripts/link_devcontainer_env.sh
docker compose -f .devcontainer/infrastructure/docker-compose.yml -f docker-compose.worktree.yml up -d --build infrastructure
```

Git commands that write, such as `git commit`, still fail in that container, so commit from the host.
[docs/development/infrastructure.md](docs/development/infrastructure.md#git-worktrees) explains the overlay.

**Isolation from VS Code:** all five are the same containers VS Code's Dev Containers extension attaches to (e.g. `cpp-cpp-1`, `python-python-1`, `js-js-1`, `observability-observability-1`, `infrastructure-infrastructure-1`).
Recreating/rebuilding one, or installing packages into it, drops an attached VS Code window's remote connection and can leave the workspace owned by a different uid until it reconnects.
Give agent runs their own instance instead of reusing a container a human may be attached to, by adding a distinct `-p` project name to any of the bring-up commands above, e.g.:

```bash
docker compose -p dust-mite-agent -f .devcontainer/python/docker-compose.yml up -d --build python
```

This builds and starts a second, independent container from the same image (e.g. `dust-mite-agent-python-1`) that agent work can freely stop, rebuild, or install packages into.
Tear it down with the same `-p dust-mite-agent` flag, replacing `up -d --build` with `down`, when finished — dropping `-p` targets the shared container instead.

## Running Pre-commit Checks

- **Python:** `docker exec -w /workspaces/dust-mite/controller <container> ./scripts/run_checks.sh`
- **JS:** `docker exec -w /workspaces/dust-mite/web <container> ./scripts/run_checks.sh`
- **C++:** `docker exec -w /workspaces/dust-mite/car <container> ./scripts/pre-commit.sh`
- **Observability:** `docker exec -w /workspaces/dust-mite/observability <container> ./scripts/run_checks.sh`
- **Infrastructure:** `docker exec -w /workspaces/dust-mite <container> ./scripts/run_infrastructure_checks.sh`

## Docs and Generated Artifacts

- Documentation sources live under [docs/](docs/).
- Diagrams are written in Mermaid and embedded directly in the relevant documentation files; no separate generation step is needed.
- Use repository docs tooling from [scripts/](scripts/) to regenerate image artifacts (logos, optimized images) when needed.
- Prefer editing source files and regenerating derived outputs; avoid manual edits to generated files unless explicitly requested.

## Firmware Flashing and Serial Monitoring

Always use `idf.py flash` and `idf.py monitor` (via ESP-IDF) for flashing and serial capture.
Do NOT use pyserial, esptool directly, or any custom Python serial code.

`idf.py monitor` requires both stdin and stdout to be a TTY.
In non-interactive shells `ESP_IDF_MONITOR_TEST=1` is not sufficient — wrap the command with `script -q -c "..." /tmp/out.txt` to provide a pseudo-TTY, then read the output file.

Example (inside the C++ devcontainer):
```bash
script -q -c "idf.py -p \"$CAR_SERIAL_PORT\" monitor" /tmp/monitor.txt
# wait for desired output, then Ctrl-C
cat /tmp/monitor.txt
```

When rebuilding after a `sdkconfig.defaults` or Kconfig change, delete only `sdkconfig` (not the whole `build/` directory) — IDF detects the stale config and reconfigures automatically, avoiding a full rebuild.

## Agent Skills

### Issue tracker

Issues live in [ltowarek/dust-mite GitHub Issues](https://github.com/ltowarek/dust-mite/issues); skills use the `gh` CLI.
See [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).

### Triage labels

The five canonical triage roles, using the role names as-is (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) — a separate axis from this repo's type/component labels ([CONTRIBUTING.md#issue-labels](CONTRIBUTING.md#issue-labels)).
See [docs/agents/triage-labels.md](docs/agents/triage-labels.md).

### Follow-up tickets

AFK agent sessions file follow-up tickets for problems in code their PR did not change.
See [docs/agents/follow-up-tickets.md](docs/agents/follow-up-tickets.md).

### Domain docs

Single-context: one [GLOSSARY.md](GLOSSARY.md) + [docs/adr/](docs/adr/) at the repo root.
See [docs/agents/domain.md](docs/agents/domain.md).

### Spec gaps

What an AFK agent session does at a spec gap, and the ticket comment it leaves.
See [docs/agents/spec-gaps.md](docs/agents/spec-gaps.md).
