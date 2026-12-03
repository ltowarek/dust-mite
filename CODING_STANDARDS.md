# Coding standards

This file holds every code rule in the repository, grouped by concern. A rule that applies to more than one language is stated once, with its Python, JavaScript or C++ form inline as an example. Contributor workflow is in [CONTRIBUTING.md](CONTRIBUTING.md).

## General code

- Write the **idiomatic** form: the one the library's own docs and examples use, or the standard library's. Prefer the plain, vendor-maintained setup to tricks or copies that the repository maintains. When the surrounding code is built around another pattern, redesign it to the idiomatic one, however much that touches.
- Define a module-level constant only for a value that more than one place uses. Write a value that only one place uses where it is used. Two kinds of value stay at module level even when only one place uses them: a multi-line query string, such as a GraphQL document, and a compiled regular expression.
- Outside tests, use `isinstance` only on a value whose type the code does not own, such as parsed input, a third-party object or a caught exception. For the repository's own types, give the type a field or method that answers the question, or, over a closed union, use an exhaustive `match` that ends in `assert_never`, which mypy checks.
- All environment variables used anywhere in the project must be declared in [scripts/dump_env.sh](scripts/dump_env.sh) with a sensible default. A container sees a variable only when its compose service lists it under `environment:`.

## Comments

- Keep comments and docstrings **terse**: one line by default, saying only what the code can't, such as an invariant, a constraint or an ordering rule. Each reason lives in one place: when a repository document, a docstring or a nearby comment already gives it, add nothing. Write the fact itself, not how it was found ("measured", "confirmed this session"), and leave imports and includes unannotated.
- Put an ordering rule at the call site that must keep the order, not at the definition of the function it calls.
- A call whose name says what it does gets no comment.
- A module or test docstring states in one sentence what it guards.

## Tests

- Write functional core, imperative shell. Put decisions in pure functions and unit-test them with real values and no test doubles. Keep the shell, which reads and writes the outside world, thin, and cover it with a few integration tests with real collaborators.
- Classical TDD follows from that split: prefer real collaborators in tests. Where a real collaborator is impractical, use a hand-written stub, spy, or fake as described in [Test doubles](#test-doubles). Never use mocks or monkeypatching.
- A test checks one thing, so that a failing test names one broken behavior.
- Prefer one parametrized test for tests that share their steps and differ only in their data, and give each case an id that reads like a test name. In pytest, use `@pytest.mark.parametrize` with a `pytest.param(…, id="…")` per case, such as `id="skips a closed ticket"`. In Vitest, use `test.each` with a name that interpolates the case, such as `test.each(cases)("D-pad $direction sends its command", …)`. ESP-IDF Unity has no parametrized form, so each case on the car is its own `TEST_CASE`. A test that sets up or checks something different keeps its own test.
- Take a test's expected values from outside the code under test: a literal, or a named constant from a library or a standard. Never import an expected value from the code under test.
- In pytest, prefer one `Test<Unit>` class per function or class under test, for example `TestSelect` for `select()`. Use nested classes wherever they help, for example one per method of a class under test, such as `TestWriter.TestOutputs` for `Writer.outputs()`, or one per Streamer endpoint in an integration test. A test with no single unit under test, such as one that spans several endpoints, may stay at module level. Shared constants, builders, and doubles stay at module level. Name a builder, a function that returns test data, `make_<what it returns>`, for example `make_ticket()`.
- A test of a function that plans effects compares the whole list it returns with `==`. It never checks only that one effect is present or absent, for example with `not any(isinstance(effect, React) for effect in effects)`, because such a check passes when the plan holds an unexpected write.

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

- Name a double after its role, with the role as a suffix: `…Stub`, `…Spy`, `…Fake`, or `…Dummy`. Functions and C++ identifiers use `_stub`, `_spy`, `_fake`, or `_dummy`. A double that both returns canned answers and records calls is a spy.
- A double may subclass the real type when the interface is untyped or C-backed. Name it by the role it plays.
- Doubles that only tests use live under `tests/`, not `src/`. Put a double in `src/` only if it is a product feature, such as a car simulator.
- Doubles shared by several test modules live in a `test_doubles.py` next to those tests, with `__test__ = False` at module level so that pytest does not collect it.
- Use hand-written doubles only: no `unittest.mock`, `pytest` `monkeypatch`, `vi.mock`, `vi.spyOn`, `vi.stubGlobal`, `vi.stubEnv`, gmock, or CMock. Inject the collaborator, setting, or environment mapping instead.
- Names from third-party APIs, such as Vitest `vi.useFakeTimers` and OpenTelemetry `InMemoryMetricReader`, are exempt from the naming rule.

## Findings and suppressions

- Fix every linter, formatter, and type-checker finding in the code instead of silencing it. Do not add inline suppressions (`# noqa`, `# type: ignore`, `// oxlint-disable…`, `// NOLINT`, `# shellcheck …`, `# zizmor: ignore[…]`, `# hadolint ignore=…`), new per-file or global ignores in tool configuration, or skip checks (`git commit --no-verify`, disabling or skipping a CI step).
- Do not restructure code only to dodge a finding, such as wrapping a value in a one-field class to avoid `global`. Such a workaround hides the finding without fixing it.
- A suppression is acceptable only when the finding cannot be fixed because the code must match an interface outside the repository, such as a C extension's signature or a server that must bind to all interfaces. In that case, suppress the single rule on the single line and state the reason after it, for example `# noqa: S104 - the streamer must accept connections from all interfaces`, and list the suppression in the pull request description. actionlint has no inline form, so its suppression is a per-file `ignore:` pattern in [.github/actionlint.yaml](.github/actionlint.yaml) that matches only the one error, with the reason in a comment above it.
- The only rule ignored for the whole repository in tool configuration is hadolint's DL3008, which asks for pinned apt package versions; [ADR 0006](docs/adr/0006-leave-apt-package-versions-unpinned.md) explains why.

## Scripts and tooling

- A script under `scripts/` is a bare command sequence with a name that says what it does, such as `run_dut_tests.sh`. Keep workflow steps thin in the same way: they run tools in sequence. Once a script or step decides something, by branching or looping on data it reads, or passes about 100 lines, move its logic into tested Python in the area that owns it, or in `tools/<name>/` for repository tooling, and keep a thin entry point in `scripts/`. Scripts in `scripts/wizards/`, which the `/wizard` skill generates, are exempt. [ADR 0008](docs/adr/0008-complex-automation-logic-in-tested-python.md) explains why.
- Pin each development tool's version, in exactly one place. apt packages are the one exception and stay unpinned ([ADR 0006](docs/adr/0006-leave-apt-package-versions-unpinned.md)).

## Tracing

- A domain function may open spans with its module's `tracer` and set attributes on the current span, but takes and returns no OpenTelemetry object, such as a span, a context or a carrier.
- Only the tracing adapters expose OpenTelemetry objects: the controller's [tracing module](controller/src/controller/tracing.py), the car's [tracing component](car/components/tracing/), and the web's propagation setup in [web/src/index.js](web/src/index.js).
- Extract trace context at the site that opens the span; never pass a parent context down a call chain. Each Python module has its own `tracer = trace.get_tracer(__name__)`.

[Adding spans](CONTRIBUTING.md#adding-spans) shows each form.

## Firmware

- Control off-by-default behavior with a Kconfig option (`default n`) in the relevant component's `Kconfig.projbuild`, with help text explaining what the flag does and why it defaults off.
- Build and test every feature flag in CI, regardless of its default. Set each off-by-default flag in a `car/sdkconfig.defaults.<overlay>` that CI builds on top of `sdkconfig.defaults`, so every flag-guarded code path compiles even though the default config never builds it.
- ESP-IDF's `malloc` aligns allocations to only 4 bytes ([espressif/esp-idf#18685](https://github.com/espressif/esp-idf/issues/18685)), so a `cJSON` node, which holds a `double` and needs 8-byte alignment, is often misaligned. Pass `cJSON` objects by pointer, as cJSON's own API does, never by reference: binding a reference to a misaligned object is undefined behaviour, and UBSan aborts on it.
- When a test app supports both QEMU and hardware, prefer excluding hardware-only test files at the CMake level over scattering `#ifdef` guards inside test cases. This keeps each test file clean (no environment-awareness) and makes the QEMU vs hardware split explicit in one place. `app_main` may still need a single `#ifndef CONFIG_FOO_TEST_QEMU_MODE` guard to skip hardware peripheral initialisation that would abort on QEMU.

## AFK tooling

- Only an entry workflow reads the triggering event; an action takes plain inputs, and passes untrusted values to the package only through environment variables.
- A phase that more than one run workflow has, such as check, receive or finish, has one action and one `python -m afk` subcommand per workflow, for example `afk-run-finish` and `run-finish`, each of which takes only its own workflow's inputs; they share the phase's core module, such as `finish`, which takes no input that only one of them sets.
- Each subcommand runs one module in `afk.phases`, named after its subcommand, such as `afk.phases.run_finish`; the modules that the phases share sit directly in `afk` and never import from `afk.phases`. The tests mirror this layout under [tools/afk/tests/](tools/afk/tests/).
- Each mint sets every permission that it requests to `read` or `write`, never to an empty value, because a token that requests no permission gets every permission of the App's installation.
- A test of a phase's `run` uses the `GhSpy` and `GitSpy` doubles from [tools/afk/tests/test_doubles.py](tools/afk/tests/test_doubles.py) and runs the phase as a dry run. It checks the reads, and the token of each read, in the spies' calls, and the writes in the `effects` output.
- Only [tools/afk/tests/test_writer.py](tools/afk/tests/test_writer.py) checks the `gh` or `git` command that each effect becomes.
- The hand-over and receive phases make no writes; their tests run real `git` in temporary repositories from [tools/afk/tests/git_repository.py](tools/afk/tests/git_repository.py), because what they guard is how `git` treats a bundle and its base.
- Three kinds of test run without a dry run and check the spies' calls instead: a failed write, because a dry run makes no write that can fail; the order of a write and a read, such as a check phase that labels its target `afk:in-progress` before its reads; and a phase that must make no call at all.
- Each behaviour is one matrix case, named after the behaviour, that runs the action against a real closed ticket and checks the action's outputs, such as its `effects`, with one `jq -e` assertion; a case for a refusal, which fails the action, checks the step's outcome instead. A failing case names the behaviour that broke, and its log shows the outputs.
