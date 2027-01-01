import asyncio
import contextlib
import os
import socket

from padbridge import control
from padbridge.platform import try_lock


async def answer(port, first_line):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(first_line + b"\nhello\n")
    data = await asyncio.wait_for(reader.read(), 5)
    writer.close()
    return data


async def test_the_windows_control_port_answers_only_with_the_token(tmp_path, monkeypatch):
    monkeypatch.setattr(control, "WINDOWS", True)
    seen = []

    class Server(control.ControlServer):
        async def _pair(self, reader, writer):
            seen.append(await reader.readline())
            writer.write(b"ok")

    path = tmp_path / "control.sock"
    server = Server(None, None, path)
    await server.start()
    try:
        port, token = path.read_text().split()
        with contextlib.suppress(ConnectionError):  # closed with data unread: also a refusal
            assert await answer(int(port), b"wrong") == b""
        assert seen == []
        assert await answer(int(port), token.encode()) == b"ok"
        client = await asyncio.to_thread(control.PairingClient, path)
        assert client._socket.family == socket.AF_INET
        client.close()
    finally:
        await server.close()


def test_a_lock_is_held_once(tmp_path):
    path = tmp_path / "host.lock"
    first, second = (os.open(path, os.O_RDWR | os.O_CREAT) for _ in range(2))
    assert try_lock(first)
    assert not try_lock(second)
    os.close(first)
    assert try_lock(second)
    os.close(second)
