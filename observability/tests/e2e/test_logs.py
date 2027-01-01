import pytest

from tests.helpers.query import (
    LOKI_UID,
    TEMPO_UID,
    Poll,
    has_logs,
    has_traces,
    log_label_values,
    logql_attribute_query,
    logql_query,
    logql_severity_query,
    query,
    trace_id_query,
    wait_for_traces,
)

# The car's boot logs predate the stack, so its case logs when the streamer connects.
CASES: list[tuple[str, str]] = [
    ("dust-mite-streamer", "Starting server"),
    ("dust-mite-web", "dust-mite-web logging initialized"),
    ("dust-mite-car", "Camera started"),
]


class TestLogPipeline:
    @pytest.mark.dut
    @pytest.mark.parametrize(("service_name", "log_body"), CASES)
    def test_service_has_recent_log(self, service_name: str, log_body: str) -> None:
        assert has_logs(
            query(
                LOKI_UID,
                "loki",
                logql_query(service_name, log_body),
                time_range="now-1h",
            )
        )

    @pytest.mark.dut
    def test_car_log_has_correct_severity(self) -> None:
        """Confirms car's logs reach Loki with severity intact, not just the body
        text."""
        result = query(
            LOKI_UID,
            "loki",
            logql_severity_query("dust-mite-car", "Camera started", "INFO"),
            time_range="now-1h",
        )
        assert has_logs(result)

    @pytest.mark.dut
    def test_car_log_has_source_link_attribute(self) -> None:
        """Confirms car's logs carry the GitHub source-linking resource attribute."""
        result = query(
            LOKI_UID,
            "loki",
            logql_attribute_query(
                "dust-mite-car",
                "vcs_repository_url_full",
                "https://github.com/ltowarek/dust-mite",
            ),
            time_range="now-1h",
        )
        assert has_logs(result)


class TestTraceToLogCorrelation:
    @pytest.mark.dut
    def test_streamer_server_handler_log_resolves_to_a_real_trace(self) -> None:
        """Proves the correlation mechanism (see tests/integration/test_logs.py's
        synthetic version) holds for a real call site, not just synthetic data."""
        log_result = query(
            LOKI_UID,
            "loki",
            logql_query("dust-mite-streamer", "Server connection from"),
            time_range="now-1h",
        )
        trace_ids = log_label_values(log_result, "trace_id")
        assert trace_ids, (
            "no streamer.server_handler connection logged in the last hour"
        )

        resolved = next(
            (
                trace_id
                for trace_id in trace_ids
                if has_traces(
                    wait_for_traces(
                        TEMPO_UID,
                        "tempo",
                        trace_id_query(trace_id),
                        Poll(time_range="now-1h", timeout=10.0),
                    )
                )
            ),
            None,
        )
        assert resolved is not None, (
            f"none of {len(trace_ids)} candidate connection(s) had a closed "
            "streamer.server_handler span in Tempo"
        )
