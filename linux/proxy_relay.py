#!/usr/bin/python3 -I
"""Only app-veth -> local FlClash. No HTTP rewriting, DNS or remote fallback."""
import argparse
import asyncio
import ipaddress
import json
import pathlib
import sys
sys.path.insert(0, '/opt/claude-portable')
import wait_proxy


async def open_local_upstream(ports):
    try:
        state = json.loads(pathlib.Path('/etc/claude-portable/relay.json').read_text())
        owned = wait_proxy.active_port(state, controller=state['controller'])
    except (OSError, ValueError, KeyError, TypeError):
        raise ConnectionRefusedError('upstream_identity_unavailable') from None
    if owned is None or owned not in ports:
        raise ConnectionRefusedError('owned_upstream_unavailable')
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection('127.0.0.1', owned), timeout=2.5)
    # Reject ownership changes during connect before forwarding application bytes.
    if wait_proxy.active_port(state, controller=state['controller']) != owned:
        writer.close()
        await writer.wait_closed()
        raise ConnectionRefusedError('upstream_ownership_changed')
    return reader, writer


async def serve(address, app, port, upstream_port, fallback_port=None):
    slots = asyncio.Semaphore(64)
    ports = [upstream_port]
    if fallback_port and fallback_port not in ports:
        ports.append(fallback_port)

    async def connection(reader, writer):
        peer = writer.get_extra_info('peername')
        if not peer or peer[0] != app or slots.locked():
            writer.close()
            await writer.wait_closed()
            return
        async with slots:
            remote = None
            tasks = []
            try:
                upstream, remote = await open_local_upstream(ports)

                async def pump(source, destination):
                    while True:
                        chunk = await source.read(65536)
                        if not chunk:
                            if destination.can_write_eof():
                                destination.write_eof()
                            return
                        destination.write(chunk)
                        await destination.drain()

                tasks = [asyncio.create_task(pump(reader, remote)),
                         asyncio.create_task(pump(upstream, writer))]
                await asyncio.gather(*tasks)
            except (OSError, asyncio.TimeoutError, ConnectionError):
                pass  # Never log traffic, URLs or proxy credentials.
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                for stream in (remote, writer):
                    if stream:
                        stream.close()
                        try:
                            await stream.wait_closed()
                        except OSError:
                            pass

    listener = await asyncio.start_server(connection, address, port, family=2,
                                         backlog=64, limit=65536)
    async with listener:
        await listener.serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('address', type=ipaddress.IPv4Address)
    parser.add_argument('app', type=ipaddress.IPv4Address)
    parser.add_argument('port', type=int)
    parser.add_argument('upstream_port', type=int)
    parser.add_argument('fallback_port', nargs='?', type=int, default=None)
    args = parser.parse_args()
    check_ports = [args.port, args.upstream_port] + ([args.fallback_port] if args.fallback_port else [])
    if not all(1024 <= value <= 65535 for value in check_ports):
        raise SystemExit('invalid_port')
    # Ports come from the root-owned instance topology, never browser parameters.
    asyncio.run(serve(str(args.address), str(args.app), args.port, args.upstream_port, args.fallback_port))
