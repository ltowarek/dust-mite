import pytest

from tests.helpers.query import (
    TEMPO_UID,
    has_traces,
    query,
    traceql_attribute_query,
    traceql_query,
)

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
            query(TEMPO_UID, "tempo", traceql_query(service_name, span_name))
        )

    @pytest.mark.dut
    # GET /stream and ws.telemetry.connection are left out for the reason CASES gives.
    @pytest.mark.parametrize(
        ("span_name", "url_path"),
        [
            pytest.param(
                "ws.command.receive", "/", id="command receive carries the drive path"
            ),
            pytest.param(
                "ws.telemetry.send",
                "/telemetry",
                id="telemetry send carries the telemetry path",
            ),
        ],
    )
    def test_car_span_has_connection_attributes(
        self, span_name: str, url_path: str
    ) -> None:
        assert has_traces(
            query(
                TEMPO_UID,
                "tempo",
                traceql_attribute_query(
                    "dust-mite-car", span_name, "url.path", url_path
                ),
            )
        )
