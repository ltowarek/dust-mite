# Car firmware development ([car/](../../car/))

[car/](../../car/) is an ESP-IDF project.
In the C++ devcontainer, the ESP-IDF environment is already configured.
The C++ devcontainer opens at `/workspaces/dust-mite/car`.
Every container started from its Compose file, such as the one-off container of a [DUT run](../../CONTRIBUTING.md#dut-run), shares one ccache in the `dust-mite-cpp-ccache` volume, so a new container or clone does not compile unchanged files again.

The firmware depends on vendored submodules (for example the OpenTelemetry C++ SDK under [car/components/esp-opentelemetry-cpp/third_party/](../../car/components/esp-opentelemetry-cpp/third_party/)).
After cloning the repository, initialize submodules recursively:

```bash
git submodule update --init --recursive
```

Typical loop:

```bash
idf.py build
idf.py flash
idf.py monitor
```

Build firmware that will be flashed from the main checkout, not a git worktree.
In a worktree, ESP-IDF cannot read the git metadata inside the container, so the firmware records the version `1` instead of its commit, and Grafana cannot link its profiles to the source.

## Run quality checks

```bash
./scripts/run_checks.sh
```

If checks fail, apply automatic fixes (only reformats lines you've already staged with `git add`):

```bash
./scripts/fix_checks.sh
```

### clang-format

`run_checks.sh` runs `run_clang_format.sh`, which checks formatting with [clang-format](https://clang.llvm.org/docs/ClangFormat.html) against the style defined in [car/.clang-format](../../car/.clang-format).
Like `run_clang_tidy.sh`, it sources `$IDF_PATH/export.sh` itself so it always resolves to the `esp-clang`-bundled `clang-format`/`git-clang-format`, regardless of caller context — there is no separate apt `clang-format` package, which would otherwise drift in version from `esp-clang`'s.
The `lint` CI job runs it before clang-tidy and is blocking (part of `ci-status`).

### clang-tidy

`run_checks.sh` also runs `run_clang_tidy.sh`, which performs static analysis with [clang-tidy](https://clang.llvm.org/extra/clang-tidy/) against the checks defined in [car/.clang-tidy](../../car/.clang-tidy), via ESP-IDF's `idf.py clang-check`, using the Xtensa-aware `esp-clang` toolchain bundled with ESP-IDF rather than the distro's `clang-tidy` package (which has no Xtensa backend).
Building `car/` with `IDF_TOOLCHAIN=clang` is still [experimental in ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-guides/tools/idf-clang-tidy.html) and is known to fail at the final link step for this project due to TLS-relocation issues in vendored dependencies (protobuf/abseil/opentelemetry-cpp).
`run_clang_tidy.sh` tolerates that link failure and only requires `compile_commands.json` to be generated.
The `lint` CI job runs it after clang-format passes and is blocking (part of `ci-status`); since `WarningsAsErrors` is empty, it only fails on a genuine clang-tidy tool error, not on findings.
The enabled check set includes `misc-include-cleaner`, which flags headers included but not used directly and symbols sourced only through transitive includes — the Xtensa-aware equivalent of [IWYU](https://include-what-you-use.org/).

### UndefinedBehaviorSanitizer (UBSan)

A QEMU test app can opt in to building its component under test with [UndefinedBehaviorSanitizer](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-guides/fatal-errors.html#undefined-behavior-sanitizer-ubsan-checks).
Enable it by adding a `CONFIG_<COMPONENT>_TEST_UBSAN` Kconfig boolean (default `n`) to the test app's `main/Kconfig.projbuild`, a matching `sdkconfig.defaults.ubsan` overlay that sets it to `y`, and guarding the sanitizer flags in the test app's `CMakeLists.txt`:

```cmake
if(CONFIG_<COMPONENT>_TEST_UBSAN)
    idf_component_get_property(<component>_lib <component> COMPONENT_LIB)
    target_compile_options(${<component>_lib} PRIVATE "-fsanitize=undefined" "-fno-sanitize=shift-base")
endif()
```

Scoping the flags to just the component under test (rather than the whole app) follows ESP-IDF's documented pattern — enabling UBSan project-wide grows code/data size too much to fit on-target, which is also why it is never enabled for the production firmware build.
A dedicated `ubsan` CI job builds and runs each opted-in test app with `sdkconfig.defaults.ubsan` layered on top of `sdkconfig.defaults.qemu`, using its own matrix (separate from the `build` and `qemu` jobs' matrices) so the default test apps keep building without the sanitizer.
The `ubsan` CI job uploads its test results to Codecov under the flag `cpp-ubsan`, separately from the `qemu` job's `cpp` test results, because both jobs report the same test names.
The job is blocking (part of `ci-status`).

### GCC Coverage (gcov)

A QEMU test app can opt in to building its component under test with GCC coverage instrumentation.
Enable it by adding a `CONFIG_<COMPONENT>_TEST_COVERAGE` Kconfig boolean (default `n`) to the test app's `main/Kconfig.projbuild`, a matching `sdkconfig.defaults.coverage` overlay that sets it to `y`, and guarding the coverage flags in the test app's `CMakeLists.txt`:

```cmake
if(CONFIG_<COMPONENT>_TEST_COVERAGE)
    idf_component_get_property(<component>_lib <component> COMPONENT_LIB)
    target_compile_options(${<component>_lib} PRIVATE "--coverage")
    target_link_options(${CMAKE_PROJECT_NAME}.elf PRIVATE "--coverage")
endif()
```

The test app's `main/idf_component.yml` declares `espressif/esp_gcov` as a dependency so the component manager fetches it automatically:

```yaml
dependencies:
  idf: ">=6.0.3"
  espressif/esp_gcov: "^1"
```

The test app's `main.cpp` calls `esp_gcov_dump()` from Unity's `tearDown()`, after every test case.
This streams `.gcda` data to the host via the AppTrace JTAG protocol, which the patched esp-qemu emulates:

```cpp
#ifdef CONFIG_<COMPONENT>_TEST_COVERAGE
extern "C" {
#include "esp_gcov.h"
}
#endif
...
void tearDown(void) {
#ifdef CONFIG_<COMPONENT>_TEST_COVERAGE
  esp_gcov_dump();
#endif
}
```

The `sdkconfig.defaults.coverage` overlay enables AppTrace transport and the `esp_gcov` driver in addition to the coverage Kconfig flag:

```
CONFIG_<COMPONENT>_TEST_COVERAGE=y
CONFIG_ESP_TRACE_TRANSPORT_APPTRACE=y
CONFIG_APPTRACE_DEST_JTAG=y
CONFIG_ESP_GCOV_ENABLE=y
```

QEMU is launched with `-apptrace file_io`, which causes the patched esp-qemu to emulate the AppTrace JTAG host: it sets `HOST_CONNECT` so the firmware unblocks, processes each file I/O command block (open/write/close), and writes `.gcda` files directly to the build host filesystem.
No OpenOCD connection or separate decode step is needed.

Dumping from `tearDown()` works whether the test cases run in a single boot, as in the telemetry test app, or each in its own boot, as in the web server test app (see [WebSocket tests](#websocket-tests)):

- Unity prints a case's result, and the final summary, only after `tearDown()` returns. pytest waits for that output, so QEMU is never torn down before AppTrace file I/O completes.
- `esp_gcov` resets the counters after each dump, and each dump is merged into the `.gcda` files already in the build directory, so counts add up across dumps and boots without being counted twice.

`run_coverage.sh` requires the patched QEMU binary via the `QEMU_PROG_PATH` environment variable.
The devcontainer image builds the patched esp-qemu (`ltowarek/espressif-qemu@apptrace`, pinned by `ESPRESSIF_QEMU_COMMIT` in [.devcontainer/cpp/Dockerfile](../../.devcontainer/cpp/Dockerfile)) and sets `QEMU_PROG_PATH` automatically, so no manual export is needed inside the devcontainer.

Scoping coverage flags to just the component under test mirrors the UBSan pattern and keeps binary size manageable.
A dedicated `coverage` CI job builds each opted-in test app with `sdkconfig.defaults;sdkconfig.defaults.qemu;sdkconfig.defaults.coverage`, runs the standard QEMU pytest with `-apptrace file_io`, and uploads coverage data to Codecov.
The `coverage` CI job is blocking (part of `ci-status`).

To run locally (from the `car/` directory in the C++ devcontainer):

```bash
./scripts/run_coverage.sh components/telemetry/test_apps pytest_telemetry_qemu.py
./scripts/run_coverage.sh components/web_server/test_apps pytest_web_server.py
```

## Car test types

Test scope and execution environment are independent choices.
Scope determines what is under test; environment determines where it runs.

### Scope

- **Component tests**: validate a single component's public API and behavior in isolation.
  Each component has a standalone ESP-IDF test application under its `test_apps/` directory:
  - [car/components/tracing/test_apps/](../../car/components/tracing/test_apps/)
  - [car/components/camera/test_apps/](../../car/components/camera/test_apps/)
  - [car/components/motor/test_apps/](../../car/components/motor/test_apps/)
  - [car/components/telemetry/test_apps/](../../car/components/telemetry/test_apps/)
  - [car/components/web_server/test_apps/](../../car/components/web_server/test_apps/)
- **Integration tests**: validate interactions between multiple car components (for example command handling, telemetry pipeline, and web server) in target-like runtime conditions.
  Integration test apps live under [car/test_apps/integration/](../../car/test_apps/integration/).
- **E2E tests**: validate complete end-to-end driving flows (input/control path to observable car behavior and outputs) in realistic deployment conditions.
  E2E tests are Python-only and run against the production firmware binary; they live under [car/test_apps/e2e/](../../car/test_apps/e2e/).

Directory naming follows the upstream ESP-IDF convention:

- `test_apps/` — standalone ESP-IDF test application with a project-level `CMakeLists.txt`, a `main/` subdirectory containing Unity test cases, and a co-located `pytest_*.py` for pytest-embedded orchestration.
  This is what dust-mite uses.
- `test/` — C-only Unity test case files compiled into a central test app; no standalone project or `pytest_*.py`.
  Not currently used in dust-mite.

Test cases use the [Unity](https://www.throwtheswitch.org/unity) framework (`TEST_CASE` macros in C).
Each `test_apps/` application includes a `pytest_*.py` script using [pytest-embedded](https://github.com/espressif/pytest-embedded) to automate build, flash, and serial output parsing on target and QEMU.
Host-based tests run directly without pytest-embedded.
pytest-embedded and the tests' other Python requirements are declared in the `test` group of [car/pyproject.toml](../../car/pyproject.toml) and locked in [car/uv.lock](../../car/uv.lock), as [Python dependencies](../../CONTRIBUTING.md#python-dependencies) describes.
The C++ devcontainer image installs them into ESP-IDF's own venv, so `idf.py` and pytest-embedded share one interpreter.

### Execution environment

Each test scope can target a different execution environment.
Choose based on what the test exercises and whether hardware is available.

**Target (hardware)**: the authoritative environment.
Runs the firmware binary on a physical ESP32; orchestrated by pytest-embedded.

- Use for: components that exercise real hardware peripherals (I2C, PWM, UART, camera); integration and E2E validation.
- Pros: real hardware behavior, accurate timing, catches peripheral-specific bugs.
- Cons: requires a connected device; incompatible with standard CI runners without hardware; slower iteration (build, flash, run).

**QEMU**: runs the firmware binary in Espressif's ESP32 emulator via `idf.py qemu`; orchestrated by pytest-embedded.

- Use for: logic-heavy components that do not exercise real peripherals; boot sequence validation; security feature experimentation (eFuse, secure boot — irreversible on real hardware).
- Pros: no device required; runs the actual firmware binary; supports GDB debugging via `idf.py qemu gdb`; safe for irreversible hardware operations.
- Cons: incomplete peripheral emulation; does not replace target testing for hardware-dependent components; requires the Espressif QEMU fork.

**Host — POSIX/Linux simulator**: runs the component under the FreeRTOS POSIX/Linux simulator, which maps FreeRTOS tasks to pthreads and uses POSIX signals for scheduling; run directly without pytest-embedded.

- Use for: code that uses FreeRTOS primitives (tasks, queues, semaphores) but has no real hardware dependency.
- Pros: exercises actual FreeRTOS task interactions without hardware or emulator; runs in standard CI.
- Cons: async-signal-safe constraint prohibits many standard C library calls (including `printf`) from arbitrary task contexts; FreeRTOS primitives cannot be called from non-FreeRTOS threads; does not replicate real-time or interrupt timing behavior.

### Choosing an environment

| Validation target | Environment |
|---|---|
| FreeRTOS task interactions, no hardware dependency | Host — POSIX/Linux simulator |
| Firmware behavior without real peripherals | QEMU |
| Security features (eFuse, secure boot) | QEMU |
| Component with hardware peripheral interactions | Target (hardware) |
| Inter-component interactions or full system flows | Target (hardware) |

Target testing is the authoritative environment.
Host and QEMU environments accelerate iteration and expand CI coverage; they do not replace on-target validation.

### Excluding test files in QEMU mode

[CODING_STANDARDS.md](../../CODING_STANDARDS.md#firmware) says how a test app that supports both QEMU and hardware leaves out its hardware-only test files.
Use a Kconfig boolean (for example `CONFIG_FOO_TEST_QEMU_MODE`) defined in `main/Kconfig.projbuild`, set it in `sdkconfig.defaults.qemu`, and conditionalize the file list in `main/CMakeLists.txt`:

```cmake
set(srcs "main.cpp" "test_foo_pure_logic.cpp")
if(NOT CONFIG_FOO_TEST_QEMU_MODE)
    list(APPEND srcs "test_foo_hardware.cpp")
endif()
idf_component_register(SRCS ${srcs} ...)
```

### WebSocket tests

The web server test app splits its WebSocket tests by what they need:

- Unity cases in `main/test_web_server.cpp` connect to the real server from the same chip, over the loopback interface, with `espressif/esp_websocket_client`.
  They run in QEMU and on the car.
  Client and server sockets share the chip, so the test app raises `CONFIG_LWIP_MAX_SOCKETS`.
- `pytest_web_server.py` covers what the chip cannot test itself: a smoke test that the endpoints accept the Python `websockets` client the controller uses, and tests that need a client on another machine that reads slowly or stops reading.

`app_main` starts the Unity menu, and `pytest_web_server.py` runs each case after a reset (`dut.run_all_single_board_cases(reset=True)`), so no case inherits a connection that an earlier case is still closing.

The runner selects each case by writing to the Unity menu.
On the car, the test app therefore uses USB Serial/JTAG as its primary console: as the secondary console that port is output-only, so the menu would never read the runner's input.
The QEMU overlay keeps UART0 as the primary console.

In QEMU mode the app:

- brings the network up on QEMU's emulated OpenCores Ethernet MAC (`CONFIG_ETH_USE_OPENETH`) instead of Wi-Fi;
- starts the real web server;
- feeds it synthetic camera frames and Telemetry readings from `main/qemu_peripherals.cpp`.

The test app's `conftest.py` starts QEMU with 4 MB of PSRAM and user-mode networking, and forwards one free local port to each endpoint's server port (80, 81 and 82).
The pytest tests take the endpoints' addresses from the `car` fixture, which returns the forwarded ports under QEMU and the car's IP address with the endpoints' own ports on hardware.

QEMU's user-mode network buffers whatever the client does not read, so it never throttles the car's sends.
Tests that depend on a slow or stalled client are marked `@pytest.mark.dut` and skipped under QEMU.

Build, flash, and run all component test apps in sequence:

```bash
./scripts/run_tests.sh
```

Two Unity cases measure the Camera's frame rate on the car.
The camera test app's `performance` reads frames alone; the web server test app's `stream_keeps_the_camera_rate` reads the Camera stream over loopback: the camera in the car's capture mode, the stream task and the car's metrics, without Wi-Fi.
The script also runs the latter through [pytest_web_server_debug.py](../../car/components/web_server/test_apps/pytest_web_server_debug.py), on the test app built with its `sdkconfig.defaults.debug` overlay into `build_debug/`, so a debug metric that costs frames fails there before the observability e2e test.

The script ends with a smoke test, [car/test_apps/e2e/pytest_smoke.py](../../car/test_apps/e2e/pytest_smoke.py).
CI builds the debug overlay (`sdkconfig.defaults.debug`) but never runs it, so the script builds the production firmware once without an overlay (`build/`) and once per `car/sdkconfig.defaults.<overlay>` (`build_<overlay>/`), and the test flashes each one, streams the Camera endpoint for a minute, and fails when the frames stop for more than a few seconds.
Run it before merging a firmware change that touches an overlay or the observability setup.
The debug build is still flashed when the script ends, so in a [DUT run](../../CONTRIBUTING.md#dut-run) the [observability E2E tests](observability.md#observability-tests) that follow check that its profiles reached Pyroscope.

## Feature flags

The rules for feature flags are in [CODING_STANDARDS.md#firmware](../../CODING_STANDARDS.md#firmware).
[car/sdkconfig.defaults.debug](../../car/sdkconfig.defaults.debug) holds the debugging tools, the debug metrics and the profiler; set a new debugging flag there, or add an overlay and its CI matrix entry for another concern.
The debug overlay doubles as a ready-made profile for flashing real hardware while debugging (see its header comment).
