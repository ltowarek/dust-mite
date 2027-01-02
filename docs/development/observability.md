# Observability

```mermaid
flowchart LR
    subgraph car ["ESP32"]
        FW["dust-mite-car"]
    end
    subgraph python ["Python"]
        STR["dust-mite-streamer"]
    end
    subgraph browser ["Browser"]
        WEB["dust-mite-web"]
    end
    subgraph observability ["Observability"]
        OC["OTel Collector\n4317 gRPC / 4318 HTTP"]
        TEMPO["Tempo"]
        MIMIR["Mimir\nlocalhost:8080"]
        PYRO["Pyroscope\n4040"]
        LOKI["Loki\nlocalhost:3100"]
        GRAF["Grafana\nlocalhost:3000"]
    end

    FW -- "MJPEG over HTTP, WebSocket + traceparent" --> STR
    STR -- "MJPEG over HTTP, WebSocket + traceparent" --> WEB
    FW -- "OTLP/HTTP traces" --> OC
    FW -- "OTLP/HTTP metrics" --> MIMIR
    STR -- "OTLP/HTTP traces" --> OC
    STR -- "OTLP/HTTP metrics" --> MIMIR
    STR -- "OTLP/HTTP profiles" --> OC
    WEB -- "OTLP/HTTP traces" --> OC
    OC -- "OTLP/gRPC" --> TEMPO
    OC -- "OTLP/HTTP profiles" --> PYRO
    OC -- "OTLP/HTTP logs" --> LOKI
    GRAF -- "TraceQL" --> TEMPO
    GRAF -- "PromQL" --> MIMIR
    GRAF -- "profiles" --> PYRO
    GRAF -- "LogQL" --> LOKI
```

The observability stack covers distributed tracing, real-time metrics, continuous profiling, and logs.
It comprises six tiers:

- **OTel Collector** (`otel/opentelemetry-collector-contrib`) — OTLP receiver on 4317 (gRPC) and 4318 (HTTP).
  Routes traces to Tempo, forwards profiles to Pyroscope, and forwards logs to Loki.
  Configuration: [observability/otelcol.yml](../../observability/otelcol.yml).
- **Grafana Tempo** — trace storage and query backend.
  Configuration: [observability/tempo.yml](../../observability/tempo.yml).
- **Grafana Mimir** (single-tenant) — metrics storage, exposing a Prometheus-compatible query API under `http://localhost:8080/prometheus`.
  Configuration: [observability/mimir.yml](../../observability/mimir.yml).
- **Grafana Pyroscope** (v2 architecture) — continuous profiling storage and query backend, exposed at `http://localhost:4040`.
  Configuration: [observability/pyroscope.yml](../../observability/pyroscope.yml).
  See [Profiling (firmware CPU)](#profiling-firmware-cpu) and [Profiling (Python streamer CPU)](#profiling-python-streamer-cpu) below.
  Ingestion is asynchronous — newly received profiles can take up to ~30-40 s to become queryable, unlike traces/metrics.
- **Grafana Loki** (single-tenant) — log storage, ingesting via its native OTLP endpoint at `http://loki:3100/otlp`.
  Resource attributes become index labels using Loki's default OTLP mapping (e.g. `service.name` → `service_name`), matching the label naming already used for Tempo/Mimir/Pyroscope.
  Configuration: [observability/loki.yml](../../observability/loki.yml).
- **Grafana** — visualization UI at `http://localhost:3000`.
  Tempo (default), Mimir, Pyroscope, and Loki datasources are auto-provisioned.
  A pre-built dashboard is available under **Dashboards → dust-mite**.
  Configuration: [observability/grafana/provisioning/](../../observability/grafana/provisioning/).

[observability/Dockerfile](../../observability/Dockerfile) adds a health check to the official Tempo, Mimir, Pyroscope and Loki images, with one target per service.

## Instrumented services

All three services export traces via OTLP/HTTP to the OTel Collector; the firmware and the streamer also export metrics directly to Mimir:

| Service | Name in Tempo | Traces endpoint | Metrics endpoint |
|---|---|---|---|
| ESP32 firmware | `dust-mite-car` | `CAR_OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (default `http://$CAR_OTLP_HOST:4318/v1/traces`) | `CAR_OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` (default `http://$CAR_OTLP_HOST:8080/otlp/v1/metrics`) |
| Python streamer | `dust-mite-streamer` | `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, else `OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/traces` (default `http://otel-collector:4318/v1/traces`) | `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` (default `http://mimir:8080/otlp/v1/metrics`) |
| Web browser | `dust-mite-web` | `VITE_OTLP_ENDPOINT` (default `http://localhost:4318`) | none |

The ESP32 cannot resolve the observability stack's Docker DNS names (e.g. `otel-collector`), so its endpoints must be the host machine's LAN IP rather than a container service name.
Set that IP as `CAR_OTLP_HOST` when [scripts/dump_env.sh](../../scripts/dump_env.sh) generates `.env`.
The script derives `CAR_OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `CAR_OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`, `CAR_OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` and `CAR_OTEL_EXPORTER_OTLP_PROFILES_ENDPOINT` from it.
Each is a full URL, like the streamer's `OTEL_EXPORTER_OTLP_*_ENDPOINT`.
The C++ devcontainer passes the four URLs to the firmware build, which [car/main/main.cpp](../../car/main/main.cpp) uses for its exporters, in the same way that `WIFI_SSID` reaches the firmware.
The build reads these URLs when CMake configures, so after changing `CAR_OTLP_HOST` run `idf.py reconfigure` or `idf.py fullclean` before the next build.

The firmware's logs endpoint reuses the same collector URL as traces, not the metrics bypass-to-Mimir pattern — see [Logs](#logs) below.

## Metrics

The set of emitted metrics is variant-specific.
See the variant documentation in [docs/variants/](../variants/) for the full list.
When adding or removing a metric, update the metrics table in the relevant variant document.
Metric names use underscores (`dust_mite_rssi`), not dots — Mimir's OTLP ingestion normalizes dots to underscores at write time, and its PromQL grammar rejects dotted names outright at query time, so instrumentation, dashboards, and tests all use the underscore form to match what's actually queryable.

To verify the metrics pipeline is working:

```bash
# Query Mimir (populated once metrics are being emitted); Mimir's Prometheus-
# compatible API is mounted under /prometheus:
curl -s 'http://localhost:8080/prometheus/api/v1/query?query=up' | python3 -m json.tool

# Check a specific firmware metric:
curl -s 'http://localhost:8080/prometheus/api/v1/query?query=dust_mite_task_cpu_usage' | python3 -m json.tool
```

## Logs

The Python controller package bridges its existing standard-library `logging` output into OTel rather than introducing a separate structured logging vocabulary.
`configure_logging(endpoint, resource)` in [controller/src/controller/logging.py](../../controller/src/controller/logging.py) attaches an `opentelemetry-instrumentation-logging` `LoggingHandler` to the root logger, so every existing `logging.getLogger(...)` call site is bridged with no change to call sites.
Both `controller.py` (the Terminal app) and `streamer.py` (always-on service) set it up, with every other signal, through `configure_observability`.
Log records share the resource tracing uses, and route through the same collector as traces, at `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`, else `OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/logs` (not the metrics bypass-to-Mimir pattern).
The `LoggingHandler` is constructed with `log_code_attributes=True`, which is off by default: without it records reach Loki with no `code.*` attributes, so nothing there says which call site produced a line.

Logging is configured once, in `configure_logging`, before the other signals.
It sets the `controller` package logger to `DEBUG` and attaches a console handler named `console` to the root logger, whether or not a logs endpoint is set.
The Terminal app finds that handler with `logging.getHandlerByName("console")` for its curses console logging.
Modules only call `logging.getLogger(__name__)`; none sets its own level or calls `basicConfig()`.
The root logger stays at `WARNING`, so third-party libraries such as `websockets` and `aiohttp` send only `WARNING` and above.
The exception is the Terminal app: importing `pydualsense` sets the root logger to `INFO` and attaches its own console handler.
The Raspberry Pi camera service runs without OpenTelemetry and calls `logging.basicConfig(level=logging.DEBUG)` in its `__main__` block instead.

The web frontend has no existing logging to bridge, so `setupLogging()` in [web/src/logging.js](../../web/src/logging.js) initializes a `LoggerProvider` directly, matching the resource-attribute pattern of the existing `WebTracerProvider`/`MeterProvider` and routing through the OTel Collector like traces.
It emits a `DEBUG` handshake record on every page load as a steady-state signal, plus two purposeful call sites: a global uncaught-error handler and the WebSocket connection logic's abnormal-close handler.
The WebSocket `error` event isn't logged on its own, since the `close` event that always follows it carries the actual diagnostic detail.

The ESP32 firmware bridges its existing `ESP_LOG` call sites the same way the Python controller bridges `logging`: no change to call-site text or levels.
`esp_log_otel.h`, from the [esp-opentelemetry-cpp](https://github.com/ltowarek/esp-opentelemetry-cpp) fork ([car/components/esp-opentelemetry-cpp](../../car/components/esp-opentelemetry-cpp)), redefines `ESP_LOGE`/`W`/`I` to also feed the OTel logger `esp_opentelemetry_logs_setup()` installs in [car/main/main.cpp](../../car/main/main.cpp); it's included by each firmware `.cpp` that has call sites to ship ([camera.cpp](../../car/components/camera/camera.cpp), [web_server.cpp](../../car/components/web_server/web_server.cpp), [motor.cpp](../../car/components/motor/motor.cpp), [wifi.cpp](../../car/components/wifi/wifi.cpp), [telemetry.cpp](../../car/components/telemetry/telemetry.cpp)).
`ESP_LOGD`/`V` are not wrapped — they're already compiled out of this build (`CONFIG_LOG_MAXIMUM_LEVEL` follows the default `Info` level), matching what the fork's macro deliberately excludes.
Reuses the same `vcs.*` resource attributes tracing/metrics already build in `main.cpp`, routed to the same collector endpoint as tracing (`CAR_OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`).

One structural gap: `esp_opentelemetry_logs_setup()` must run after `sync_time()` (SNTP) or every record is stamped 1970 and Loki drops it — but `wifi_setup()`'s own `ESP_LOGI(TAG, "wifi_init_sta finished.")` and `telemetry.cpp`'s SNTP call sites necessarily run *before* both, so those specific lines are never exported, only ever seen on the serial console.
Every call site reached once Wi-Fi/time are up (which is nearly all of them) ships normally.

Batch sizing (`CONFIG_ESP_OPENTELEMETRY_LOGS_BATCH_MAX_QUEUE_SIZE` / `..._SCHEDULE_DELAY_MS`) is left at the fork's defaults (128 / 5000 ms), consistent with how tracing/metrics are configured in `car/sdkconfig.defaults` — neither overrides its own batch settings either.
A sustained burst of INFO logs (e.g. continuous driving, which logs once per received command in both `web_server.cpp` and `motor.cpp`) can exceed that and drop excess records; the drop is silent and non-blocking by design, not a correctness bug.

## Cross-service trace propagation

W3C `traceparent` is embedded as a field in every JSON WebSocket message, linking spans across the firmware → streamer → browser path:

- Firmware: `tracing_inject()` / `tracing_extract()` in [car/components/tracing/include/tracing.hpp](../../car/components/tracing/include/tracing.hpp).
- Streamer: `inject_trace_context()` / `extract_trace_context()` in [controller/src/controller/tracing.py](../../controller/src/controller/tracing.py).
- Browser: `@opentelemetry/api` propagation via W3C `TraceContextPropagator` in [web/src/index.js](../../web/src/index.js).

## Adding spans

The rules for spans and trace context are in [CODING_STANDARDS.md#tracing](../../CODING_STANDARDS.md#tracing).

**ESP32 firmware (C++)** — use `esp_opentelemetry_tracer()` from `car/components/tracing/tracing.hpp`:

```cpp
// Simple span
auto span = esp_opentelemetry_tracer()->StartSpan("my.operation");
span->SetAttribute("key", "value");
span->End();

// Span linked to a parent extracted from an incoming JSON WebSocket message
auto parent_ctx = tracing_extract(*json_obj);
opentelemetry::trace::StartSpanOptions opts;
opts.parent = opentelemetry::trace::GetSpan(parent_ctx)->GetContext();
auto span = esp_opentelemetry_tracer()->StartSpan(
    "my.operation", {{"attr", value}}, opts);
auto scope = opentelemetry::trace::Scope(span);
// ... work ...
span->End();
```

**Python streamer** — use the module's own `tracer`, as in `streamer.py`, `command_arbiter.py` and `vision.py`, and the helpers from `controller/src/controller/tracing.py`:

```python
# Decorator — span wraps the entire function
@tracer.start_as_current_span("my.operation")
def my_function():
    span = trace.get_current_span()
    span.set_attribute("key", "value")

# Span linked to a parent extracted from an incoming JSON WebSocket message
message: dict = json.loads(raw_message)
parent_ctx = extract_trace_context(message)  # reads W3C traceparent from the dict
with tracer.start_as_current_span("my.operation", context=parent_ctx) as span:
    span.set_attribute("key", "value")
```

**Web browser (JavaScript)** — use the module-level `tracer` and `propagation` from `web/src/index.js`:

```js
// Span linked to a parent extracted from an incoming JSON WebSocket message
const carrier = { traceparent: message.traceparent, tracestate: message.tracestate };
const parentContext = propagation.extract(context.active(), carrier);
const span = tracer.startSpan("my.operation", {
    attributes: { "key": "value" },
}, parentContext);
try {
    // ... work ...
} finally {
    span.end();
}
```

## Viewing metrics

Open Grafana at `http://localhost:3000` → **Dashboards** → **dust-mite**.
The dashboard shows all sensor readings and pipeline counters at 1 s resolution.

## Viewing traces

Open Grafana at `http://localhost:3000` → **Explore** → select the **Tempo** datasource → run a TraceQL query:

- `{}` — all traces
- `{resource.service.name="dust-mite-car"}` — firmware spans only
- `{resource.service.name="dust-mite-streamer"}` — streamer spans only

## Viewing logs

Open Grafana at `http://localhost:3000` → **Explore** → select the **Loki** datasource → run a LogQL query.
Unlike Tempo's `resource.service.name`, Loki's stream label is `service_name` (dots already normalized to underscores):

- `{service_name="dust-mite-car"}` — firmware logs only
- `{service_name="dust-mite-streamer"}` — streamer logs only
- `{service_name="dust-mite-controller"}` — Terminal app logs only
- `{service_name="dust-mite-web"}` — browser logs only

In a Tempo trace view, a span carries a **Logs for this span** link that jumps straight to the matching Loki lines by `trace_id`.

## Profiling (firmware CPU)

Spans and metrics tell you *which component* is slow; the statistical profiler tells you *which code* is burning CPU on the ESP32-S3, so you can decide between optimising the code, changing FreeRTOS scheduling (core/priority), or accepting a hardware limit.
It is a sampling profiler exported as the OpenTelemetry **profiles** signal and viewed as Grafana **Pyroscope** flame graphs.

For how the sampler, exporter, and symbolizer work internally, see the [esp-opentelemetry-cpp README](https://github.com/ltowarek/esp-opentelemetry-cpp/blob/main/README.md#esp-specific-integrations).

To profile a build:

1. Bring up the stack (`./scripts/start_headless.sh`) — it includes `pyroscope` and `profiling-symbolizer`.
2. Build the firmware with the debug overlay (enables the sampler, the span→profile task slot, and the symbolizer endpoint; see [car/sdkconfig.defaults.debug](../../car/sdkconfig.defaults.debug)), then flash it: `./scripts/run_build.sh --debug . && idf.py flash` Symbols need no publishing step: the symbolizer mounts `car/` and finds the matching ELF by hash (the profile `build_id` equals the ELF's sha256) in `build/` or any `build_<overlay>/`, for the firmware and the component test apps.
3. Open Grafana → **Explore** → **Pyroscope** datasource.
   Filter by `{service_name="dust-mite-car"}`, optionally split by `thread_name` (FreeRTOS task).
   Idle task dominance means the workload is not CPU-bound (hardware/scheduling limited); a specific application or esp-idf frame dominating means there is code to optimise.

QEMU is not used to read profiles — its Xtensa core is not cycle-accurate, so durations would be fictional.
The sampler/span-link/exporter mechanics are covered by [esp-opentelemetry-cpp](https://github.com/ltowarek/esp-opentelemetry-cpp/blob/main/README.md#esp-specific-integrations)'s own CI (QEMU), including a regression test for the profile export starving the tasks around it of internal RAM, the only memory FreeRTOS objects, lwIP sockets and DMA buffers can use. dust-mite's CI builds the car with the debug overlay (`main-debug`), and the smoke test (see [Car test types](car.md#car-test-types)) runs it on the car.
Flame graphs themselves are validated on real hardware only.

### Span profiles (trace → flame graph)

Profiles are linked to traces the same way Go/Python do it; see `esp_task_span_slot.cpp` in the [esp-opentelemetry-cpp README](https://github.com/ltowarek/esp-opentelemetry-cpp/blob/main/README.md#esp-specific-integrations) for the mechanism.
No changes are needed at span call sites.

In a Tempo trace view, spans carry a **Profiles for this span** link/flame-graph tab (provisioned via `tracesToProfiles` on the Tempo datasource) showing the CPU sampled while that exact span was active.
Spans are also stamped with the `pyroscope.profile.id` attribute Grafana uses to enable the embedded flame graph.

Expectations: at 100 Hz/core a 5 ms span catches at most one sample — per-span flame graphs are meaningful for spans of tens of milliseconds or when aggregated across many span instances.
Raise `CONFIG_ESP_OPENTELEMETRY_PROFILING_SAMPLE_HZ` for a session if finer coverage is needed.

## Profiling (Python streamer CPU)

Same rationale as the firmware section above: spans and metrics tell you *which component* is slow, the profiler tells you *which code*.
Unlike the firmware, this goes through the [OpenTelemetry profiles signal](https://opentelemetry.io/docs/concepts/signals/profiles/) end to end — a real in-process sampler and OTLP profiles exporter posting directly to the same OTel Collector `profiles` pipeline the firmware uses (no symbolizer hop needed: Python function names/line numbers are already human-readable at sample time).

The generic sampler/aggregator/exporter live in `controller/src/otlp_profiler/` (no dust-mite imports, so it can move into its own package later with no code changes); the dust-mite wiring — deciding whether to start it and which source-linking attributes to attach — is `controller/src/controller/profiling.py`, called from `configure_observability` in `controller/src/controller/observability.py` with the rest of the signals.

Exports as real protobuf (not JSON) directly to the collector's OTLP receiver — the observability stack's collector/Pyroscope versions are pinned specifically so `opentelemetry-proto`'s generated classes are wire-compatible.
Its `sample_type`/`period_type` are both `samples`/`count`, matching the ESP32 firmware's own choice, so both languages share one Pyroscope profile type (`samples:samples:count:samples:count`) and one `tracesToProfiles` datasource config.
By default it exports every 500 ms and, when the process exits, once more for the window still open.

The sampler filters samples to threads Linux reports as **running** (`R` state) at sample time, read from `/proc/<tid>/stat` — a thread parked in `socket.recv()` between messages is excluded, rather than counted on every tick it's blocked.
It's a Linux-only mechanism, which matches this project's deployment (`controller/Dockerfile` is a Debian-based `python` image) — there's no non-Linux code path to preserve.
It's still a point-in-time state check read a few microseconds after the stack snapshot, not a computed CPU-time delta, and it doesn't factor in GIL ownership — a thread contending for the GIL is typically in `S` state and gets filtered out even though it's using CPU.
See `controller/src/otlp_profiler/sampler.py`'s module docstring for the full detail.

Profiling is on whenever the profiles endpoint is set, like tracing and logs.
Profiles go to `OTEL_EXPORTER_OTLP_PROFILES_ENDPOINT`, else `OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1development/profiles`: the profiles signal is still in development, so the pinned collector serves it under the development version rather than `v1`.
The headless stack's streamer therefore always profiles ([ADR 0012](../adr/0012-streamer-always-profiles-car-profiles-in-debug-build.md)).

To profile a run:

1. Bring up the stack (`./scripts/start_headless.sh`).
2. Open Grafana → **Explore** → **Pyroscope** datasource.
   Filter by `{service_name="dust-mite-streamer"}`, optionally split by `thread_name`.
   Splitting by thread name separates the event loop, which serves every connection, from worker threads such as those processing Camera frames; it does not separate one connection from another.

### Span profiles (trace → flame graph)

Every span (not just the root span of a trace) is stamped with a `pyroscope.profile.id` attribute, so any streamer span in Tempo's trace view can show a **Profiles for this span** flame graph scoped to exactly that span's duration — including nested spans.
On an asyncio event loop, a sample is linked to the span of the task the loop was running; a sample taken during a plain loop callback, outside any task, is not linked to a span.

Same sample-rate physics as the firmware: at 100 Hz a span of only a few milliseconds will catch zero or one sample.
Per-span flame graphs are meaningful for spans of tens of milliseconds or longer, or aggregated across many instances of the same span — an empty flame graph on a very short span is an expected consequence of the sampling interval.

## Source-code linking (GitHub)

Pyroscope's [source-code integration](https://grafana.com/docs/pyroscope/latest/view-and-analyze-profile-data/line-by-line/) shows the actual GitHub source line next to a sampled frame in a flame graph's Function Details panel, instead of just a function name.
It requires two things: profiling data tagged with three resource attributes, and a self-hosted Pyroscope server configured with a GitHub OAuth App.

**Resource attributes.**
`service_repository` and `service_git_ref` are mandatory; `service_root_path` is optional (the subtree within the repository where a given service's code lives).

- **Python streamer**: `service_repository` comes from the `SERVICE_REPOSITORY` env var, catalogued in `scripts/dump_env.sh`; `service_root_path` is fixed to `controller` in [controller/src/controller/profiling.py](../../controller/src/controller/profiling.py).
  `service_git_ref` comes from the installed `controller` package's own version (`setuptools_scm`, derived from git when the image installs the package) rather than an env var, so it can't go stale relative to `.env`.
  `controller/Dockerfile` bind-mounts `.git` for that one install step only, via `additional_contexts: {root: .}` in `docker-compose.yml`.
- **Car firmware**: `service_repository`/`service_root_path` are static Kconfig options, set in `car/sdkconfig.defaults`.
  `service_git_ref` comes from ESP-IDF's own `esp_app_desc_t.version` (`git describe` at build time), read via `esp_git_ref.cpp`.
  Confirmed working on real hardware.

**Path mapping.**
Frames carry the absolute path baked in at build time (the container's install or build path), not a repo-relative one, so per-line source display additionally needs a `.pyroscope.yaml` translating one to the other.
`controller/.pyroscope.yaml` and `car/.pyroscope.yaml` do this; Pyroscope fetches them from the pushed GitHub ref, so they take effect only once committed and pushed, not from a local checkout.

`.pyroscope.yaml`'s `language` field only documents `go`/`java`/`python`/`javascript`; there's no documented value for C++, so `car/.pyroscope.yaml` uses `cpp`, which is unconfirmed.

**GitHub App setup (manual, one-time).**
Pyroscope's self-hosted GitHub integration still requires a GitHub OAuth App even for a public repository — the "Connect to GitHub" flow in the Function Details panel runs regardless of repository visibility.
The only simplification a public repo gets is that the App needs no extra permissions (no Contents/Metadata read scopes).

1. GitHub → **Settings** → **Developer settings** → **GitHub Apps** → **New GitHub App**.
   Callback URL: `http://localhost:3000/a/grafana-pyroscope-app/github/callback` (adjust the host if Grafana is reached differently than this repo's documented `http://localhost:3000`).
2. Generate a client secret for the App.
3. Set the three secrets and regenerate `.env`, preserving existing values:

   ```bash
   source scripts/load_env.sh && GITHUB_CLIENT_ID=<id> GITHUB_CLIENT_SECRET=<secret> \
     GITHUB_SESSION_SECRET=$(openssl rand -hex 32) ./scripts/dump_env.sh
   ```

   `GITHUB_SESSION_SECRET` has no auto-generated default in `dump_env.sh` for the same reason `service_git_ref` avoids `.env`: a computed default would silently mint a fresh secret — and invalidate every existing Pyroscope OAuth session — on any unrelated `dump_env.sh` run.

**Verification.**
Grafana → **Explore** → **Pyroscope** → `{service_name="dust-mite-streamer"}` → open a flame graph → click a frame → **Function Details** should show the GitHub source line inline.

## Observability tests

In the Observability devcontainer, the workspace opens at `/workspaces/dust-mite/observability`.

```bash
./scripts/run_checks.sh
./scripts/run_tests.sh
```

Two test tiers:

- **[observability/tests/integration/](../../observability/tests/integration/)** — pushes synthetic data through the pipeline and confirms it's queryable.
  No hardware needed, so it runs in CI.
  Proves the pipeline works, not that the real system produces correct data — `tests/e2e/` covers that.
- **[observability/tests/e2e/](../../observability/tests/e2e/)** — confirms metrics, traces, and profiles for all three real services are produced and queryable from live traffic.
  DUT-gated, not run in CI.
  Prerequisites for `tests/e2e/`: real device traffic for metrics/traces; the debug firmware overlay for the car profile tests — see [Profiling (firmware CPU)](#profiling-firmware-cpu) and [Profiling (Python streamer CPU)](#profiling-python-streamer-cpu) above.

```bash
./scripts/start_headless.sh
```

Run from the Observability devcontainer with `--dut`:

```bash
./scripts/run_tests.sh -- tests/e2e --dut
```

`tests/e2e/test_camera_stream.py` watches the Camera stream through the streamer (`STREAMER_CAMERA_URI`) for a minute, then checks the viewer's frame rate, the car's send latency, and the stream task's stack headroom.
It needs the car built with `sdkconfig.defaults.debug`.
Each test records its figures as JUnit properties in `results.xml`.

The tests' dependencies are declared in the `dev` group of [pyproject.toml](../../observability/pyproject.toml), a project without a package, and locked in [uv.lock](../../observability/uv.lock), as [Python dependencies](../../CONTRIBUTING.md#python-dependencies) describes: edit `pyproject.toml`, then run `./scripts/update_requirements.sh` (or `upgrade_requirements.sh`/`upgrade_package.sh <name>`).
