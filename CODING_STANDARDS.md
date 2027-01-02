# Coding standards

This file holds every code rule in the repository, grouped by concern.
A rule that applies to more than one language is stated once, with its Python, JavaScript or C++ form inline as an example.
Contributor workflow is in [CONTRIBUTING.md](CONTRIBUTING.md).

## General code

- Write the **idiomatic** form: the one the library's own docs and examples use, or the standard library's.
  Prefer the plain, vendor-maintained setup to tricks or copies that the repository maintains.
  When the surrounding code is built around another pattern, redesign it to the idiomatic one, however much that touches.
- Name a value unless its meaning is clear where it is used.
- Declare a constant where the language's convention puts it.
  In C++, declare a constant that only one function or test uses inside it, as `constexpr`.
  Two kinds of C++ constant stay at file level even when only one function uses them: a table transcribed from an external spec, such as a register map or a pin assignment, and ESP-IDF's `TAG`.
  In Python and JavaScript, module level and inside the function are both fine.
- Outside tests, use `isinstance` only on a value whose type the code does not own, such as parsed input, a third-party object or a caught exception.
  For the repository's own types, give the type a field or method that answers the question, or, over a closed union, use an exhaustive `match` that ends in `assert_never`, which ty checks.
- Declare every environment variable in [scripts/dump_env.sh](scripts/dump_env.sh) with a default, and list it under `environment:` in each compose service whose container reads it, because a container sees only the variables its service lists.

## Comments

- Keep comments and docstrings **terse**: one line by default, saying only what the code can't, such as an invariant, a constraint or an ordering rule.
  Each reason lives in one place: when a repository document, a docstring or a nearby comment already gives it, add nothing.
  Write the fact itself, not how it was found ("measured", "confirmed this session"), and leave imports and includes unannotated.
- Put an ordering rule at the call site that must keep the order, not at the definition of the function it calls.
- A call whose name says what it does gets no comment.
- A module or test docstring states in one sentence what it guards.

## Tests

- Write functional core, imperative shell.
  Put decisions in pure functions and unit-test them with real values and no test doubles.
  Keep the shell, which reads and writes the outside world, thin, and cover it with a few integration tests with real collaborators.
- Classical TDD follows from that split: prefer real collaborators in tests.
  Where a real collaborator is impractical, use a hand-written stub, spy, or fake as described in [Test doubles](#test-doubles).
  Never use mocks or monkeypatching.
- A test checks one behavior, so that a failing test names what broke.
  It makes as many assertions as that behavior needs, such as the exception and the state left behind.
  An assertion that only guards the next one doesn't count as a second behavior.
  It has one act, unless the sequence is the behavior.
- A test checks what the unit leaves behind, which is its result, its writes, or the state of a real collaborator, not the calls that the unit makes.
  Check a spy's calls only when the call is the behavior: the token that a read uses, a write that a dry run cannot show, or an order that the unit must keep.
- Prefer one parametrized test for tests that share their steps and differ only in their data, and give each case an id that reads like a test name.
  In pytest, use `@pytest.mark.parametrize` with a `pytest.param(…, id="…")` per case, such as `id="skips a closed ticket"`.
  A case whose values are all strings that already name it needs no id.
  In Vitest, use `test.each` with a name that interpolates the case, such as `test.each(cases)("D-pad $direction sends its command", …)`.
  ESP-IDF Unity has no parametrized form, so each case on the car is its own `TEST_CASE`.
  A test that sets up or checks something different keeps its own test.
- Take a test's expected values from outside the code under test: a literal, or a named constant from a library or a standard.
  Never import an expected value from the code under test.
- In pytest, prefer one `Test<Unit>` class per function or class under test, for example `TestSelect` for `select()`.
  Use nested classes wherever they help, for example one per method of a class under test, such as `TestWriter.TestOutputs` for `Writer.outputs()`, or one per Streamer endpoint in an integration test.
  A test with no single unit under test, such as one that spans several endpoints, may stay at module level.
  Shared constants, builders, and doubles stay at module level.
  Name a builder, a function that returns test data, `make_<what it returns>`, for example `make_ticket()`.
- A test asserts on the whole result, never only that one element is present or absent, so that an unexpected extra element fails it.
  For example, a test of a function that plans AFK effects compares the whole list it returns with `==`, not with `not any(isinstance(effect, React) for effect in effects)`.
  When the result holds irrelevant or unstable fields, such as a timestamp, assert on each relevant field instead.

## Test doubles

Test doubles follow the taxonomy from Gerard Meszaros, *xUnit Test Patterns*, summarized in Martin Fowler's [Mocks Aren't Stubs](https://martinfowler.com/articles/mocksArentStubs.html):

| Double | What it does |
|---|---|
| Dummy | Is passed around but never used. |
| Stub | Returns canned answers to the calls the test makes. |
| Spy | A stub that also records how it was used, for the test to check afterwards. |
| Mock | Is pre-programmed with expectations and verifies them itself. Not used in this repository. |
| Fake | A working, simplified implementation, such as an in-memory database. |

Rules:

- Name a double after its role, with the role as a suffix: `…Stub`, `…Spy`, `…Fake`, or `…Dummy`.
  Functions and C++ identifiers use `_stub`, `_spy`, `_fake`, or `_dummy`.
  A double that both returns canned answers and records calls is a spy.
- A double may subclass the real type when the interface is untyped or C-backed.
  Name it by the role it plays.
- Doubles that only tests use live under `tests/`, not `src/`.
  Put a double in `src/` only if it is a product feature, such as a car simulator.
- Doubles shared by several test modules live in a `test_doubles.py` next to those tests, with `__test__ = False` at module level so that pytest does not collect it.
- Use hand-written doubles only: never generate a double or patch one in with a mocking library or the test framework.
  Inject the collaborator, setting, or environment mapping instead.
  The linter configuration lists the banned APIs.
- Names from third-party APIs, such as Vitest `vi.useFakeTimers` and OpenTelemetry `InMemoryMetricReader`, are exempt from the naming rule.

## Findings and suppressions

- Fix every linter, formatter, and type-checker finding in the code instead of silencing it.
  Do not add inline suppressions (`# noqa`, `# type: ignore`, `// oxlint-disable…`, `// NOLINT`, `# shellcheck …`, `# zizmor: ignore[…]`, `# hadolint ignore=…`), new per-file or global ignores in tool configuration, or skip checks (`git commit --no-verify`, disabling or skipping a CI step).
- Do not restructure code only to dodge a finding, such as wrapping a value in a one-field class to avoid `global`.
  Such a workaround hides the finding without fixing it.
- A suppression is acceptable only when the finding cannot be fixed because the code must match an interface outside the repository, such as a C extension's signature or a server that must bind to all interfaces.
  In that case, suppress the single rule on the single line and state the reason after it, for example `# noqa: S104 - the streamer must accept connections from all interfaces`, and list the suppression in the pull request description. actionlint has no inline form, so its suppression is a per-file `ignore:` pattern in [.github/actionlint.yaml](.github/actionlint.yaml) that matches only the one error, with the reason in a comment above it.
- The only rule ignored for the whole repository in tool configuration is hadolint's DL3008, which asks for pinned apt package versions; [ADR 0006](docs/adr/0006-leave-apt-package-versions-unpinned.md) explains why.

## Scripts and tooling

- A script under `scripts/` is a bare command sequence with a name that says what it does, such as `run_dut_tests.sh`.
  Keep workflow steps thin in the same way: they run tools in sequence.
  Once a script or step decides something, by branching or looping on data it reads, or passes about 100 lines, move its logic into tested Python in the area that owns it, or in `tools/<name>/` for repository tooling, and keep a thin entry point in `scripts/`.
  Scripts in `scripts/wizards/`, which the `/wizard` skill generates, are exempt.
  [ADR 0008](docs/adr/0008-complex-automation-logic-in-tested-python.md) explains why.
- Pin the version of each development tool that the repository installs, in exactly one place.
  In the controller, observability and `afk`, a Python tool's one place is the area's `uv.lock`, not its `pyproject.toml`.
  The rule also covers each third-party image that a Dockerfile's `FROM` line or a Compose `image:` key names, written as `<tag>@sha256:<digest>`, with no Debian codename in the tag.
  A Dockerfile has no `# syntax=` line, because Dependabot does not update the image that it names.
  A base image that several Dockerfiles share is repeated in each `FROM` line, because Dockerfiles have no shared lock, and a group in [.github/dependabot.yml](.github/dependabot.yml) keeps the copies equal.
  A project's `.python-version` is not a second pin of the image: it states what the project needs, and uv fails the build when the image's Python does not match.
  apt packages are the one exception and stay unpinned ([ADR 0006](docs/adr/0006-leave-apt-package-versions-unpinned.md)).
  The rule leaves out tools that the host or the CI runner provides, such as `gh`, Git and Docker; [ADR 0005](docs/adr/0005-lock-workflow-actions-in-a-lockfile.md) explains why for `gh`.
- A workflow or action passes untrusted values to a `run:` command only through environment variables, never by expanding them inline in `run:`, where the shell would run them as code.
- A reusable workflow runs whole on every trigger that calls it: no `if:` or input skips part of it on one trigger and runs it on another, and an entry workflow whose trigger cannot run all of it does not call it.
  Only an entry workflow reads the triggering event, and passes what a reusable workflow needs from it as an input.
  [ADR 0014](docs/adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md) explains why.

## Observability

Each Python module creates its `logger`, its `tracer` and its meter's instruments once, at module level, from the global API.
In tests, one session-wide fixture sets the global logger, tracer and meter providers, and nothing else sets them.
A test that attaches its own span processor uses a local `TracerProvider` instead.
Profiles have no global provider, so a test that starts the profiler stops the `Sampler` it gets back.

## Tracing

- A domain function may open spans with its module's `tracer` and set attributes on the current span, but takes and returns no OpenTelemetry object, such as a span, a context or a carrier.
- A message that holds trace context among its own fields or headers is not a carrier; inject the trace context where the message is published or sent.
- Only the tracing adapters expose OpenTelemetry objects: the controller's [tracing module](controller/src/controller/tracing.py), the car's [tracing component](car/components/tracing/), and the web's propagation setup in [web/src/index.js](web/src/index.js).
- Extract trace context at the site that opens the span; never pass a parent context down a call chain.

[Adding spans](docs/development/observability.md#adding-spans) shows each form.

## Firmware

- Control off-by-default behavior with a Kconfig option (`default n`) in the `Kconfig.projbuild` of the component or test app it belongs to, with help text explaining what the flag does and why it defaults off.
  This rule and the next cover every `default n` option that this repository defines, in the firmware and in the test apps.
- Build and test every feature flag in CI, regardless of its default.
  Set each off-by-default flag in a `sdkconfig.defaults.<overlay>` beside the `sdkconfig.defaults` of the project the flag belongs to, which CI builds on top of that `sdkconfig.defaults`, so every flag-guarded code path compiles even though the default config never builds it.
  The firmware's overlays sit in `car/`, and a test app's overlays sit in its `test_apps/` directory.
- Pass `cJSON` objects by pointer, never by reference, because ESP-IDF's `malloc` misaligns them ([espressif/esp-idf#18685](https://github.com/espressif/esp-idf/issues/18685)).
- Exclude a test app's hardware-only test files at the CMake level, through a Kconfig boolean set in `sdkconfig.defaults.qemu`, not with `#ifdef` guards inside test cases, so that no test file depends on its environment.
  `app_main` may keep one guard to skip hardware initialisation that would abort on QEMU.
  [Excluding test files in QEMU mode](docs/development/car.md#excluding-test-files-in-qemu-mode) shows the CMake form.

## AFK tooling

- Only an entry workflow reads the triggering event; an action takes plain inputs.
- A phase that more than one run workflow has, such as check, receive or finish, has one action, one `python -m afk` subcommand and one `afk.phases` module per workflow, each named after the subcommand, such as `afk-run-finish`, `run-finish` and `afk.phases.run_finish`.
  Each takes only its own workflow's inputs, and the phase's shared core module, such as `finish`, takes no input that only one of them sets.
- Modules that the phases share sit directly in `afk` and never import from `afk.phases`.
  The tests mirror this layout under [tools/afk/tests/](tools/afk/tests/).
- Each token mint sets every permission it requests to `read` or `write`, never to an empty value, because a token that requests no permission gets every permission of the App's installation.
- Test a phase's `run` as a dry run with the `GhSpy` and `GitSpy` doubles from [tools/afk/tests/test_doubles.py](tools/afk/tests/test_doubles.py): check the result and the writes in the `effects` output, and check a read in the spies' calls only when the read is the behaviour, such as the token that it uses.
- Only [tools/afk/tests/test_writer.py](tools/afk/tests/test_writer.py) checks the `gh` or `git` command that each effect becomes.
- Tests of the hand-over and receive phases, which make no writes, run real `git` in temporary repositories from [tools/afk/tests/git_repository.py](tools/afk/tests/git_repository.py), because they guard how `git` treats a bundle and its base.
  Tests of the update-branch merge phase run real `git` in the same way, because its writes stay in the checkout, where a dry run cannot show them, and check the state that the merge leaves there.
- Tests of `receive_hand_over`, which writes only a refusal, check its refusals in the `effects` output with `GitSpy`, and run real `git` to check where the clone's `HEAD` ends, for the same reason as the hand-over and receive phases.
- Three kinds of test run without a dry run and check the spies' calls instead: a failed write, because a dry run makes no write that can fail; the order of a write and a read, such as a check phase that labels its target `afk:in-progress` before its reads; and a phase that must make no call at all.
- Each behaviour that an AFK action test checks is one matrix case, named after the behaviour, that checks the action's outputs, such as its `effects`, with one `jq -e` assertion, so that a failing case names the broken behaviour.
  A refusal case, which fails the action, checks the step's outcome instead.
