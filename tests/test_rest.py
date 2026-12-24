"""The REST client against a real local server."""

import asyncio

from custom_components.samsung_tizen.tizenapi import TizenRest


async def test_command_right_after_a_read_when_the_tv_hangs_up_after_each_answer(socket_enabled):
    """The TV serves one request per connection and does not announce that it closes it."""
    handlers = []
    seen = []

    async def serve(reader, writer):
        handlers.append(asyncio.current_task())
        head = await reader.readuntil(b"\r\n\r\n")
        method = head.split(b" ")[0].decode()
        seen.append(method)
        body = b'{"id": "1", "running": true, "visible": true}\n' if method == "GET" else b"true\n"
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: %d\r\n\r\n" % len(body) + body)
        await writer.drain()
        await asyncio.sleep(0.02)  # it hangs up a moment later, so a pooled connection looks open
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    try:
        rest = TizenRest("127.0.0.1", port=server.sockets[0].getsockname()[1])
        for _ in range(5):
            status = await rest.app_status("1")
            assert status is not None and status.visible
            assert await rest.close_app("1")
            assert await rest.launch_app("1")
        assert seen == ["GET", "DELETE", "POST"] * 5
    finally:
        server.close()
        await asyncio.gather(*handlers)
