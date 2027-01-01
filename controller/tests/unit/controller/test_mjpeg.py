import asyncio

import aiohttp
import pytest
import yarl
from aiohttp.base_protocol import BaseProtocol
from multidict import CIMultiDict, CIMultiDictProxy

from controller.mjpeg import (
    CameraStreamPart,
    format_part,
    is_retryable,
    read_part,
    read_stream,
)

_JPEG = b"\xff\xd8\xff\xd9"
_TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


def _part(jpeg: bytes = _JPEG) -> bytes:
    return (
        b"\r\n--frame\r\nContent-Type: image/jpeg\r\n"
        + f"Content-Length: {len(jpeg)}\r\ntraceparent: {_TRACEPARENT}\r\n\r\n".encode()
        + jpeg
    )


def _stream(data: bytes, *, ended: bool = True) -> aiohttp.StreamReader:
    loop = asyncio.get_running_loop()
    stream = aiohttp.StreamReader(BaseProtocol(loop), 2**16, loop=loop)
    stream.feed_data(data)
    if ended:
        stream.feed_eof()
    return stream


class TestReadPart:
    @pytest.mark.asyncio
    async def test_reads_the_jpeg_of_a_part(self) -> None:
        assert (await read_part(_stream(_part()))).jpeg == _JPEG

    @pytest.mark.asyncio
    async def test_reads_the_headers_of_a_part_by_lowercase_name(self) -> None:
        assert (await read_part(_stream(_part()))).headers[
            "traceparent"
        ] == _TRACEPARENT

    @pytest.mark.asyncio
    async def test_reads_parts_in_order(self) -> None:
        stream = _stream(_part(b"first") + _part(b"second"))
        await read_part(stream)

        assert (await read_part(stream)).jpeg == b"second"

    @pytest.mark.asyncio
    async def test_reads_a_part_before_the_next_boundary_arrives(self) -> None:
        stream = _stream(_part(), ended=False)

        assert (await asyncio.wait_for(read_part(stream), timeout=1)).jpeg == _JPEG

    @pytest.mark.asyncio
    async def test_reads_the_jpeg_by_its_content_length_not_by_the_boundary(
        self,
    ) -> None:
        jpeg = b"\xff\xd8\r\n--frame\r\n\xff\xd9"

        assert (await read_part(_stream(_part(jpeg)))).jpeg == jpeg

    @pytest.mark.parametrize(
        "stream",
        [
            pytest.param(b"", id="empty"),
            pytest.param(_part()[:6], id="in-boundary"),
            pytest.param(_part()[:20], id="in-headers"),
            pytest.param(_part()[:-1], id="in-jpeg"),
        ],
    )
    @pytest.mark.asyncio
    async def test_a_stream_that_ends_mid_part_raises_eof(self, stream: bytes) -> None:
        with pytest.raises(EOFError):
            await read_part(_stream(stream))


class TestFormatPart:
    def test_formats_a_part_with_its_boundary_and_headers(self) -> None:
        part = CameraStreamPart(
            {
                "Content-Type": "image/jpeg",
                "Content-Length": str(len(_JPEG)),
                "traceparent": _TRACEPARENT,
            },
            _JPEG,
        )

        assert format_part(part) == _part()


def _status_error(status: int) -> aiohttp.ClientResponseError:
    url = yarl.URL("http://car.invalid/stream")
    request = aiohttp.RequestInfo(url, "GET", CIMultiDictProxy(CIMultiDict()), url)
    return aiohttp.ClientResponseError(request, (), status=status)


class TestIsRetryable:
    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(_status_error(503), id="busy"),
            pytest.param(_status_error(404), id="not-found"),
            pytest.param(aiohttp.ServerDisconnectedError(), id="disconnected"),
            pytest.param(aiohttp.SocketTimeoutError(), id="no-response"),
            pytest.param(ConnectionRefusedError(), id="refused"),
            pytest.param(TimeoutError(), id="timed-out"),
        ],
    )
    def test_retries_after_an_error_that_can_pass(self, error: Exception) -> None:
        assert is_retryable(error) is True

    @pytest.mark.parametrize(
        "error",
        [
            pytest.param(aiohttp.InvalidUrlClientError("car.invalid"), id="invalid"),
            pytest.param(
                aiohttp.NonHttpUrlClientError("ws://car.invalid"), id="non-http"
            ),
        ],
    )
    def test_gives_up_on_an_invalid_uri(self, error: Exception) -> None:
        assert is_retryable(error) is False


class TestReadStream:
    @pytest.mark.asyncio
    async def test_stops_reconnecting_to_an_invalid_uri(self) -> None:
        def publish_dummy(_: CameraStreamPart) -> None:
            pass

        with pytest.raises(aiohttp.InvalidURL):
            await read_stream("car.invalid", publish_dummy)
