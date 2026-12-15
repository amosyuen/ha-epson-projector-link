"""ESC/VP.net CONNECT and configuration regression tests."""

import asyncio

import pytest

from custom_components.epson_projector_link import create_projector
from custom_components.epson_projector_link.config_flow import _create_options_schema
from custom_components.epson_projector_link.projector.auth import AuthenticationError
from custom_components.epson_projector_link.projector.auth import connect_packet

BASE = b"ESC/VP.net" + bytes([16, 3, 0, 0, 0, 0])


def test_legacy_and_password_headers():
    assert connect_packet() == BASE
    assert connect_packet("demo") == BASE[:-1] + bytes([1, 1, 1]) + b"demo" + bytes(12)
    assert connect_packet("x" * 16).endswith(b"x" * 16)


@pytest.mark.parametrize("bad", ["x" * 17, "bad\0value", "é", "a\rb"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        connect_packet(bad)


def test_forms():
    for initial in [True, False]:
        schema = _create_options_schema({"password": "example"}, initial)
        assert "example" not in repr(schema)
        data = {"name": "demo", "host": "localhost"} if initial else {}
        assert "password" not in schema(data.copy())
        assert schema(dict(data, password="demo"))["password"] == "demo"


@pytest.mark.parametrize("status", [32, 65, 67])
def test_fragmented_reply(status):
    async def run():
        packets = []

        async def handler(reader, writer):
            try:
                packets.append(await reader.readexactly(34))
                writer.write(BASE[:8])
                await writer.drain()
                await asyncio.sleep(0.01)
                writer.write(BASE[8:14] + bytes([status, 0]))
                await writer.drain()
            finally:
                writer.close()

        async with await asyncio.start_server(handler, "127.0.0.1", 0) as server:
            projector = create_projector({"host": "127.0.0.1", "password": "demo"})
            projector._port = server.sockets[0].getsockname()[1]
            for _ in range(2):
                if status == 32:
                    _, writer = await projector._open_connection()
                    writer.close()
                else:
                    with pytest.raises(AuthenticationError):
                        await projector._open_connection()
            assert packets == [connect_packet("demo")] * 2
            await projector.async_close()

    asyncio.run(run())


def test_color_confirmation():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from unittest.mock import patch

    from homeassistant.exceptions import HomeAssistantError

    from custom_components.epson_projector_link.media_player import (
        EpsonProjectorMediaPlayer,
    )

    async def verify():
        projector = AsyncMock()
        player = SimpleNamespace(_projector=projector)
        select = EpsonProjectorMediaPlayer.select_color_mode
        with patch("asyncio.sleep", new_callable=AsyncMock):
            projector.get_property.side_effect = ["Dynamic", "Cinema"]
            await select(player, "Cinema")
            assert projector.set_property.await_count == 2
            projector.set_property.assert_awaited_with("CMODE", "15")
            projector.get_property.side_effect = ["Cinema"] * 3
            with pytest.raises(HomeAssistantError):
                await select(player, "Dynamic")
            assert projector.set_property.await_count == 5

    asyncio.run(verify())


@pytest.mark.parametrize("timeout", [True, False])
def test_new_session_after_standby_or_timeout(timeout):
    from unittest.mock import patch

    async def run():
        packets = []

        async def handler(reader, writer):
            try:
                packets.append(await reader.readexactly(34))
                writer.write(BASE[:14] + bytes([32, 0]))
                command = await reader.readuntil(b"\r")
                if len(packets) == 1:
                    if not timeout:
                        assert command == b"PWR OFF\r"
                        writer.write(b":")
                else:
                    assert command == b"PWR?\r"
                    writer.write(b"PWR=04\r:")
                await reader.read()
            finally:
                writer.close()

        async with await asyncio.start_server(handler, "127.0.0.1", 0) as server:
            projector = create_projector({"host": "127.0.0.1", "password": "demo"})
            projector._port = server.sockets[0].getsockname()[1]
            try:
                if timeout:
                    with patch(
                        "custom_components.epson_projector_link.projector.projector.TIMEOUT_REQUEST",
                        0.1,
                    ):
                        with pytest.raises(TimeoutError):
                            await projector.get_property("PWR")
                else:
                    await projector.set_property("PWR", "OFF")
                    assert projector._resume_at > asyncio.get_running_loop().time()
                    projector._resume_at = 0
                assert not projector._is_open
                assert await projector.get_property("PWR") == "off"
                assert packets == [connect_packet("demo")] * 2
            finally:
                await projector.async_close()

    asyncio.run(run())
