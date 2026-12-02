# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Connect WSL loopback to Windows loopback through the Windows CLI."""
import asyncio
from pathlib import Path
import sys

CONNECT = """
const socket = require('node:net').connect(Number(process.argv[1]), '127.0.0.1');
socket.on('error', () => process.exit(1));
socket.on('close', () => process.stdin.pause());
process.stdin.pipe(socket);
socket.pipe(process.stdout);
"""

async def forward(reader, writer):
    try:
        while block := await reader.read(8192):
            writer.write(block)
            await writer.drain()
        writer.write_eof()
    except (OSError, RuntimeError):
        writer.close()


async def main(port, ready):
    async def bridge(reader, writer):
        peer = await asyncio.create_subprocess_exec(
            "node.exe", "-e", CONNECT, port,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        )
        try:
            await asyncio.gather(forward(reader, peer.stdin), forward(peer.stdout, writer))
        finally:
            writer.close()
            peer.stdin.close()
            await peer.wait()

    server = await asyncio.start_server(bridge, "127.0.0.1", 0)
    async with server:
        Path(ready).write_text(str(server.sockets[0].getsockname()[1]))
        await server.serve_forever()


asyncio.run(main(*sys.argv[1:]))
