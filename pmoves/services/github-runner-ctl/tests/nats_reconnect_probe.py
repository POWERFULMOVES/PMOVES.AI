#!/usr/bin/env python3
'''Drop-and-return check for github-runner-ctl's NATSPublisher against REAL nats-py.

Started as a separate process by tests/test_nats_client_lifecycle.py, which
owns the pass/fail decision. It must be a separate process: pmoves/tests/
conftest.py replaces the ``nats`` package with a stand-in for the whole pytest
session, and that stand-in's ``close()`` does nothing, so no test inside the
session can see an unclosed client. Measured 2026-12-26: the reconnect loop
passed every test in the session while leaving one orphaned client, and one
live connection, per NATS restart.

The script starts a stand-in NATS server on 127.0.0.1 (INFO and PING/PONG
only), connects the publisher, drops every connection the way a NATS restart
does, dials again while the server is still down (what keep_nats_connected()
does on its next check), brings the server back on the same port and
reconnects. It prints ONE JSON line on stdout:

    exit 0   the measurements, as an object
    exit 3   a 'skipped' object: a dependency is missing in this interpreter
    exit 1   an 'error' object: the check itself broke

usage: nats_reconnect_probe.py <path to the github-runner-ctl directory>
'''
import asyncio
import importlib.metadata
import json
import logging
import sys

CRLF = bytes((13, 10))
#: A refused connect is retried INSIDE nats-py until this budget is used up.
CONNECT_TIMEOUT = 1.0
#: nats-py waits 2 s between its own retries, so an orphaned client that is
#: going to come back does so well inside this window.
ORPHAN_WINDOW = 2.5


class StandInNats:
    '''Accepts TCP connections and answers INFO and PING like a NATS server.'''

    def __init__(self):
        self._server = None
        self.port = 0
        self._writers = set()
        self.accepted = 0

    async def start(self):
        self._server = await asyncio.start_server(self._handle, '127.0.0.1', self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        '''Every connection is closed and the port stops listening: a restart.'''
        for writer in list(self._writers):
            writer.close()
        self._writers.clear()
        self._server.close()

    @property
    def connections(self):
        return len(self._writers)

    async def _handle(self, reader, writer):
        self.accepted += 1
        self._writers.add(writer)
        info = {
            'server_id': 'STAND-IN', 'server_name': 'stand-in', 'version': '2.10.0',
            'proto': 1, 'go': 'go1', 'host': '127.0.0.1', 'port': self.port,
            'headers': True, 'max_payload': 1048576, 'client_id': self.accepted,
            'client_ip': '127.0.0.1',
        }
        try:
            writer.write(b'INFO ' + json.dumps(info).encode() + CRLF)
            await writer.drain()
            while True:
                line = await reader.readline()
                if not line:
                    break
                if line.startswith(b'PING'):
                    writer.write(b'PONG' + CRLF)
                    await writer.drain()
        except OSError:
            pass  # the client may go at any moment; the finally below accounts for it
        finally:
            self._writers.discard(writer)


async def run(publisher_module, nats_py_version):
    client_class = publisher_module.NATS
    result = {
        'nats_py_version': nats_py_version,
        'client_class': client_class.__module__ + '.' + client_class.__name__,
    }
    server = StandInNats()
    await server.start()
    publisher = publisher_module.NATSPublisher('nats://127.0.0.1:%d' % server.port)
    publisher.CONNECT_TIMEOUT = CONNECT_TIMEOUT
    try:
        result['connected_at_startup'] = await publisher.connect(retry=False)
        result['connections_after_startup'] = server.connections

        await server.stop()  # NATS goes away, as on a restart
        await asyncio.sleep(0.3)
        result['connected_while_down'] = publisher.is_connected
        # What keep_nats_connected() does on its next check while NATS is down.
        result['dial_while_down'] = await publisher.connect(retry=False)
        await asyncio.sleep(0.3)

        await server.start()  # NATS is back on the same port
        accepted_before = server.accepted
        result['reconnected'] = await publisher.connect(retry=False)
        await asyncio.sleep(ORPHAN_WINDOW)  # long enough for an orphan to come back
        result['connections_after_recovery'] = server.connections
        result['accepted_during_recovery'] = server.accepted - accepted_before
        result['connected_after_recovery'] = publisher.is_connected
    finally:
        await publisher.close()
        await asyncio.sleep(0.5)
        # Counted BEFORE stop(): stopping closes whatever is still open.
        result['connections_after_close'] = server.connections
        await server.stop()
    return result


def main():
    if len(sys.argv) != 2:
        print('usage: nats_reconnect_probe.py <path to github-runner-ctl>', file=sys.stderr)
        return 2
    try:
        import nats
        import nats.errors  # noqa: F401 -- must be the real package, not a stand-in
    except ModuleNotFoundError as error:
        print(json.dumps({'skipped': error.name + ' is not installed in ' + sys.executable}))
        return 3
    try:
        version = importlib.metadata.version('nats-py')
    except importlib.metadata.PackageNotFoundError:
        version = getattr(nats, '__version__', 'unknown')
    sys.path.insert(0, sys.argv[1])
    logging.getLogger().setLevel(logging.CRITICAL)  # the JSON line is the output
    try:
        import nats_publisher
        result = asyncio.run(run(nats_publisher, version))
    except Exception as error:
        print(json.dumps({'error': '%s: %s' % (type(error).__name__, error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
