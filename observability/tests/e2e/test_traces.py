import pytest

from tests.helpers.query import TEMPO_UID, has_traces, query, traceql_query

# Excludes GET /stream / GET /camera / ws.telemetry.connection /
# streamer.server_handler / ws.connection: these are long-lived, connection-scoped
# spans that only export when their socket closes, making "a recent trace exists"
# an unreliable check.
CASES = [
    ("dust-mite-car", "camera.frame.send"),
    ("dust-mite-car", "ws.telemetry.send"),
    ("dust-mite-car", "ws.command.receive"),
    ("dust-mite-streamer", "streamer.handle_camera_frame"),
    ("dust-mite-streamer", "streamer.process_camera_frame"),
    ("dust-mite-streamer", "streamer.handle_telemetry"),
    ("dust-mite-streamer", "streamer.handle_drive_command"),
    ("dust-mite-streamer", "streamer.send_camera_frame"),
]


class TestTracePipeline:
    @pytest.mark.dut
    @pytest.mark.parametrize(("service_name", "span_name"), CASES)
    def test_service_has_recent_trace(self, service_name: str, span_name: str) -> None:
        assert has_traces(
            query(
                TEMPO_UID,
                "tempo",
                traceql_query(service_name, span_name),
                time_range="now-1h",
            )
        )
