# Web frontend development ([web/](../../web/))

In the JavaScript devcontainer, the workspace opens at `/workspaces/dust-mite/web`.

## Run quality checks

```bash
./scripts/run_checks.sh
```

If checks fail, apply automatic fixes:

```bash
./scripts/fix_checks.sh
```

## Start development server

```bash
./scripts/run_dev_server.sh
```

## Build for production

```bash
./scripts/run_build.sh
```

## Run tests

```bash
./scripts/run_tests.sh
```

## Web frontend test types

- Unit tests: validate individual modules and functions in isolation; implemented in [web/tests/unit/](../../web/tests/unit/).
- Integration tests: validate interactions across component boundaries; implemented in [web/tests/integration/](../../web/tests/integration/).
- E2E tests: validate full user-level flows in a browser; implemented in [web/tests/e2e/](../../web/tests/e2e/).
  Two variants:
  - Streamer-spy-based: runs against an in-process WebSocket server standing in for the streamer; runs in CI.
  - Full-stack (`tests/e2e/full_stack.test.js`): runs against the real running stack; on-demand only, not run in CI.

`run_tests.sh` runs everything CI runs: `run_vitest.sh`, then `run_e2e_tests.sh`.
It takes no arguments.

Run one test tool on its own, with the tool's own arguments passed through:

| Script | Runs |
|---|---|
| `run_vitest.sh` | Vitest with coverage: the unit and integration tests |
| `run_e2e_tests.sh` | Playwright's `firefox` project: the streamer-spy-based E2E tests |
| `run_full_stack_tests.sh` | Playwright's `full_stack` project: the full-stack E2E tests, which need the running headless stack |

```bash
./scripts/run_vitest.sh tests/unit
./scripts/run_vitest.sh tests/integration
./scripts/run_e2e_tests.sh
./scripts/run_e2e_tests.sh tests/e2e/index.test.js
./scripts/run_full_stack_tests.sh
```

## Full-stack E2E tests

`tests/e2e/full_stack.test.js` runs Playwright against the real running stack.
The `js` service bakes Docker-network service names into the served JavaScript, so the browser connects directly to the Python streamer and Mimir without any URL patching.

Some tests require the car to be connected and active.
Prerequisites: start the headless stack first.

```bash
./scripts/start_headless.sh
```

The headless stack includes the `test-runner` service (built from the JS devcontainer image, with Playwright and Firefox) running in standby.
Execute tests inside it:

```bash
docker compose -f docker-compose.yml -f docker-compose.headless.yml exec test-runner npm ci
docker compose -f docker-compose.yml -f docker-compose.headless.yml exec test-runner scripts/run_full_stack_tests.sh
```

The test-runner connects to the `js` and `mimir` containers over the Docker network; no port forwarding to the host is required.

The Vite dev server on port 5173 is provided by the `js` service.
For visual inspection, open `http://localhost:5173` directly in a host browser.
