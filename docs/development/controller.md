# Controller development ([controller/](../../controller/))

In the Python devcontainer, the workspace opens at `/workspaces/dust-mite/controller`.

## Run quality checks

```bash
./scripts/run_checks.sh
```

If checks fail, apply automatic fixes:

```bash
./scripts/fix_checks.sh
```

## Run tests

```bash
./scripts/run_tests.sh
```

## Controller test types

- Unit tests: validate individual controller modules and functions in isolation using focused test doubles where needed; implemented in [controller/tests/unit/](../../controller/tests/unit/).
- Integration tests: validate interactions across controller boundaries (for example websocket communication and message flow) using multi-component test scenarios; implemented in [controller/tests/integration/](../../controller/tests/integration/).
  Some require a real, connected device and are marked `@pytest.mark.dut` — skipped by default, run with `./scripts/run_tests.sh -- tests/integration --dut`, never run in CI.
- E2E tests: validate full user-level control flows across the complete stack (controller input to observable car behavior and outputs) in realistic deployment conditions; not implemented yet.

Run specific suites:

```bash
./scripts/run_tests.sh -- tests/unit
./scripts/run_tests.sh -- tests/integration
```

## Raspberry Pi camera service ([controller/src/controller/rpi/camera.py](../../controller/src/controller/rpi/camera.py))

Camera service code is developed with the same formatter/linter/type-checker settings as the rest of Python code in [controller/](../../controller/).

For Raspberry Pi provisioning, runtime requirements, and camera service execution workflow, use [docs/hw/rpi.md](../hw/rpi.md).

## Dependency management

Dependencies are managed with [pip-compile-multi](https://pypi.org/project/pip-compile-multi/).

The controller uses three requirement sets:

- `requirements/base.in` → `requirements/base.txt`: main controller runtime dependencies.
- `requirements/dev.in` → `requirements/dev.txt`: development tooling and test dependencies.
- `requirements/rpi.in` → `requirements/rpi.txt`: Raspberry Pi camera runtime dependencies.

Edit `.in` files only.
Generated `.txt` files are pinned dependencies and should be updated via scripts.

### Update and verify dependencies

```bash
./scripts/update_requirements.sh
./scripts/upgrade_requirements.sh
./scripts/upgrade_package.sh <package_name>
./scripts/run_requirements_checks.sh
```
