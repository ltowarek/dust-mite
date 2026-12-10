"""Decides which drive commands reach the car."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator, Callable

from opentelemetry import trace
from opentelemetry.semconv.attributes.network_attributes import NETWORK_PROTOCOL_NAME

from .car import prepare_drive_command
from .collision_monitor import CollisionMonitor
from .command import Command
from .metrics import record_command_blocked, record_command_sent
from .outbox import Broadcast, Inbox
from .tracing import extract_trace_context, inject_trace_context
from .websocket_message import WebSocketMessage

logger = logging.getLogger(__name__)

tracer = trace.get_tracer(__name__)


DRIVER_ALREADY_CONNECTED = "another driver is connected"


class DriverAlreadyConnectedError(Exception):
    """Another driver already holds the CommandArbiter."""


class CommandArbiter:
    """Decides which drive commands reach the car.

    One driver at a time may claim it; another is refused until the first
    releases it. Every command goes through `collision_monitor` first and is
    then published on `commands`. While a driver holds the claim, the arbiter
    feeds `collision_monitor` every Telemetry message, since its hysteresis
    depends on each reading.
    `collision_state` carries whether the monitor is stopping the car.
    It is confined to one thread, the event loop's.
    """

    def __init__(
        self,
        commands: Broadcast[WebSocketMessage],
        telemetry: Broadcast[WebSocketMessage],
        collision_monitor: CollisionMonitor,
    ) -> None:
        """Initialize the object."""
        self._commands = commands
        self._telemetry = telemetry
        self._collision_monitor = collision_monitor
        self._claimed = False
        # Race: only changes are published, so a client that connects after
        # the latest change sees no collision state until the next one.
        self.collision_state: Broadcast[WebSocketMessage] = Broadcast()

    @contextlib.asynccontextmanager
    async def claim(self) -> AsyncGenerator[Callable[[WebSocketMessage], None], None]:
        """Hold the arbiter for the context; yield a function that sends commands.

        Raises `DriverAlreadyConnectedError` if another driver holds it.
        """
        if self._claimed:
            raise DriverAlreadyConnectedError(DRIVER_ALREADY_CONNECTED)
        self._claimed = True
        try:
            async with Inbox(self._telemetry) as telemetry:
                reader = asyncio.create_task(self._read_telemetry(telemetry))
                try:
                    yield self._submit
                finally:
                    reader.cancel()
                    await asyncio.wait([reader])
        finally:
            if self._collision_monitor.stopping:
                self._collision_monitor.reset()
                self._publish_collision_state()
            self._claimed = False

    def _submit(self, drive_command: WebSocketMessage) -> None:
        driver_context = extract_trace_context(drive_command)
        with tracer.start_as_current_span(
            "streamer.handle_drive_command", context=driver_context
        ) as span:
            requested = Command(drive_command["command"])
            drive_command = self._collision_monitor.filter(drive_command)
            command = Command(drive_command["command"])
            span.set_attribute(NETWORK_PROTOCOL_NAME, "websocket")
            span.set_attribute("requested_command_name", requested.name)
            span.set_attribute("command_name", command.name)
            span.set_attribute(
                "collision_monitor.stopping", self._collision_monitor.stopping
            )
            if command != requested:
                record_command_blocked(requested)
            self._commands.publish(prepare_drive_command(drive_command))
            record_command_sent(command)

    async def _read_telemetry(self, telemetry: Inbox[WebSocketMessage]) -> None:
        async for message in telemetry:
            # Only cancellation may end the reader: claim() never awaits its result.
            try:
                if self._collision_monitor.update(message["data"]["distance_ahead"]):
                    self._publish_collision_state()
            except Exception:
                logger.exception("Dropping a Telemetry message that failed to apply")

    def _publish_collision_state(self) -> None:
        self.collision_state.publish(
            inject_trace_context(
                {
                    "type": "collision_monitor",
                    "stopping": self._collision_monitor.stopping,
                }
            )
        )
