'''The NATS clients the publisher starts, and the startup retry.

The reconnect loop (PR #3676) was tested with stand-in clients. Against the
REAL nats-py client on a loopback socket it left one client too many behind
after every NATS restart: the loop opened a fresh client while the old one was
still retrying on its own inside nats-py, and nothing ever closed the old one.
Measured 2026-12-26 before the fix, with a stand-in server: two live
connections after one drop and return, and one of them still open after
``publisher.close()``.

Pinned here:

  * every client the publisher stops using is closed, before a new one is
    opened, including a client whose connect failed, timed out or was cut short;
  * against the real client, a drop and return ends with exactly one
    connection, and none outlives ``publisher.close()``;
  * the lifespan retries a startup connect that failed, so a service that
    starts while NATS is down recovers without being restarted.
'''

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.asyncio

LOGGER = 'github-runner-ctl'
SERVICE_DIR = Path(__file__).resolve().parents[1]
#: Runs OUTSIDE the pytest session: see TestAgainstTheRealNatsClient.
PROBE = Path(__file__).with_name('nats_reconnect_probe.py')
PROBE_TIMEOUT = 60


def _messages(caplog):
    return [record.getMessage() for record in caplog.records]


class _ClosingClient:
    '''A nats-py client stand-in that records whether, and when, it was closed.'''

    def __init__(self, behaviour=None, on_close=None):
        self._behaviour = behaviour
        self._on_close = on_close
        self.is_connected = False
        self.closed = 0

    async def connect(self, url):
        if self._behaviour is not None:
            await self._behaviour(self)

    async def close(self):
        self.closed += 1
        if self._on_close is not None:
            self._on_close(self)


def _recording_publisher(ghrc, monkeypatch, behaviour):
    '''A publisher whose clients run *behaviour*; returns it and an event log.

    The event log holds ``dial N`` when client N is about to connect and
    ``close N`` when it is closed, in order.
    '''
    pub_mod = ghrc['nats_publisher']
    made, events = [], []

    async def dial(client):
        events.append('dial %d' % (made.index(client) + 1))
        if behaviour is not None:
            await behaviour(client)

    def factory():
        client = _ClosingClient(
            dial,
            on_close=lambda closed: events.append(
                'close %d' % (made.index(closed) + 1)
            ),
        )
        made.append(client)
        return client

    monkeypatch.setattr(pub_mod, 'NATS', factory)
    return pub_mod.NATSPublisher('nats://nats:4222'), made, events


class TestEverySpentClientIsClosed:
    async def test_a_client_that_lost_nats_is_closed_before_a_new_one_is_opened(
        self, ghrc, monkeypatch
    ):
        async def fine(client):
            client.is_connected = True

        publisher, made, events = _recording_publisher(ghrc, monkeypatch, fine)
        assert await publisher.connect(retry=False) is True
        made[0].is_connected = False  # NATS restarts: client 1 retries on its own

        assert await publisher.connect(retry=False) is True  # what keep_nats_connected does

        assert events == ['dial 1', 'close 1', 'dial 2'], 'the old client was not closed first'
        assert [client.closed for client in made] == [1, 0], 'the new client must stay open'
        assert publisher.is_connected is True
        assert publisher._nc is made[1]

    async def test_a_client_whose_connect_failed_is_closed(self, ghrc, monkeypatch):
        async def refused(client):
            raise OSError('connection refused')

        publisher, made, events = _recording_publisher(ghrc, monkeypatch, refused)

        assert await publisher.connect(retry=False) is False

        assert events == ['dial 1', 'close 1'], 'a failed connect left its client open'
        assert made[0].closed == 1
        assert publisher.is_connected is False
        assert publisher._nc is None

    async def test_a_client_that_never_answers_is_closed_after_the_timeout(
        self, ghrc, monkeypatch
    ):
        async def stuck(client):
            await asyncio.Event().wait()  # the server says nothing, ever

        publisher, made, events = _recording_publisher(ghrc, monkeypatch, stuck)
        publisher.CONNECT_TIMEOUT = 0.05

        assert await publisher.connect(retry=False) is False

        assert events == ['dial 1', 'close 1'], 'a timed-out connect left its client open'
        assert made[0].closed == 1
        assert publisher._nc is None

    async def test_a_client_that_fails_to_close_does_not_stop_the_next_attempt(
        self, ghrc, monkeypatch, caplog
    ):
        pub_mod = ghrc['nats_publisher']

        class Stubborn(_ClosingClient):
            async def close(self):
                raise RuntimeError('close failed')

        async def fine(client):
            client.is_connected = True

        monkeypatch.setattr(pub_mod, 'NATS', lambda: Stubborn(fine))
        publisher = pub_mod.NATSPublisher('nats://nats:4222')
        assert await publisher.connect(retry=False) is True
        publisher._nc.is_connected = False  # NATS restarts

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            assert await publisher.connect(retry=False) is True

        assert publisher.is_connected is True, 'a failed close blocked the reconnect'
        assert any(
            'Error closing NATS connection: RuntimeError' in message
            for message in _messages(caplog)
        ), 'a failed close must be reported, not swallowed'

    async def test_a_connect_cut_short_by_the_caller_closes_its_client(
        self, ghrc, monkeypatch
    ):
        dialled = asyncio.Event()

        async def waiting(client):
            dialled.set()
            await asyncio.Event().wait()

        publisher, made, events = _recording_publisher(ghrc, monkeypatch, waiting)
        attempt = asyncio.create_task(publisher.connect(retry=False))
        await asyncio.wait_for(dialled.wait(), 5)

        attempt.cancel()  # what the startup timeout and the shutdown both do
        with pytest.raises(asyncio.CancelledError):
            await attempt

        assert events == ['dial 1', 'close 1'], 'a cut-short connect left its client open'
        assert made[0].closed == 1
        assert publisher._nc is None
        assert publisher.is_connected is False

    async def test_close_reports_the_publisher_closed_even_if_the_client_refuses(
        self, ghrc, monkeypatch
    ):
        pub_mod = ghrc['nats_publisher']

        class Stubborn(_ClosingClient):
            async def close(self):
                raise RuntimeError('close failed')

        async def fine(client):
            client.is_connected = True

        monkeypatch.setattr(pub_mod, 'NATS', lambda: Stubborn(fine))
        publisher = pub_mod.NATSPublisher('nats://nats:4222')
        assert await publisher.connect(retry=False) is True

        await publisher.close()

        assert publisher.is_connected is False, 'a failed close left the publisher connected'
        assert publisher._nc is None


class TestFailedStartupConnectIsRetried:
    async def test_the_lifespan_keeps_retrying_a_startup_connect_that_failed(
        self, ghrc, monkeypatch, caplog
    ):
        app = ghrc['app']
        state = {'nats_up': False, 'attempts': 0}

        class Publisher:
            def __init__(self, url):
                self.connected = False

            @property
            def is_connected(self):
                return self.connected

            async def connect(self, retry=True):
                state['attempts'] += 1
                self.connected = state['nats_up']
                return self.connected

            async def close(self):
                self.connected = False

        monkeypatch.setattr(app, 'NATSPublisher', Publisher)
        monkeypatch.setattr(app, 'load_runner_configs', lambda path: {})
        monkeypatch.setattr(app, 'NATS_WATCH_INTERVAL', 0.01)
        monkeypatch.setattr(app, 'github_client', None)
        monkeypatch.setattr(app, 'nats_publisher', None)
        monkeypatch.setattr(app, '_nats_task', None)
        monkeypatch.setattr(app, '_refresh_task', None)
        monkeypatch.setattr(app, 'runner_monitor', None)
        monkeypatch.delenv('GITHUB_REPOSITORIES', raising=False)

        async def drive():
            async with app.lifespan(app.app):
                for _ in range(5):
                    await asyncio.sleep(0)  # let the reconnect loop take its first turn
                publisher = app.nats_publisher
                assert publisher is not None, 'a failed startup connect discarded the publisher'
                assert publisher.is_connected is False, 'the test expects NATS to be down at startup'
                assert app._nats_task is not None and not app._nats_task.done()
                startup_attempts = state['attempts']

                state['nats_up'] = True  # NATS comes back while the service is running
                deadline = time.monotonic() + 10
                while not publisher.is_connected and time.monotonic() < deadline:
                    await asyncio.sleep(0.05)
                return publisher.is_connected, state['attempts'] - startup_attempts

        with caplog.at_level(logging.INFO, logger=LOGGER):
            connected, later_attempts = await drive()

        assert connected is True, 'a failed startup connect was never retried'
        assert later_attempts >= 1, 'nothing retried the connection after startup'
        messages = _messages(caplog)
        assert any('will retry in background' in message for message in messages), (
            'the startup log line must say what the service is going to do'
        )
        assert not any('continuing without NATS' in message for message in messages), (
            'the service did not continue without NATS, so it must not say so'
        )


    async def test_a_publisher_that_cannot_be_created_says_so_instead_of_promising_a_retry(
        self, ghrc, monkeypatch, caplog
    ):
        app = ghrc['app']

        def cannot_create(url):
            raise RuntimeError('no NATS client library')

        monkeypatch.setattr(app, 'NATSPublisher', cannot_create)
        monkeypatch.setattr(app, 'load_runner_configs', lambda path: {})
        monkeypatch.setattr(app, 'nats_publisher', None)
        monkeypatch.setattr(app, '_nats_task', None)
        monkeypatch.setattr(app, '_refresh_task', None)
        monkeypatch.setattr(app, 'runner_monitor', None)
        monkeypatch.delenv('GITHUB_REPOSITORIES', raising=False)

        async def drive():
            async with app.lifespan(app.app):
                await asyncio.sleep(0.01)
                return app.nats_publisher, app._nats_task

        with caplog.at_level(logging.WARNING, logger=LOGGER):
            publisher, task = await drive()
        messages = _messages(caplog)

        assert publisher is None, 'a publisher that failed to create must not be half-initialised'
        assert task is None, 'nothing can retry without a publisher'
        assert any('could not be created' in message for message in messages)
        assert not any('will retry in background' in message for message in messages), (
            'no retry is scheduled, so the log must not promise one'
        )


def _run_probe():
    """Run the real-client probe; skip when a dependency is missing here."""
    completed = subprocess.run(
        [sys.executable, str(PROBE), str(SERVICE_DIR)],
        capture_output=True,
        text=True,
        timeout=PROBE_TIMEOUT,
    )
    lines = [line for line in completed.stdout.splitlines() if line.startswith('{')]
    payload = json.loads(lines[-1]) if lines else {}
    if completed.returncode == 3:
        pytest.skip(payload.get('skipped', 'the probe reported a missing dependency'))
    assert completed.returncode == 0, 'probe exit %d: %s %s' % (
        completed.returncode, completed.stdout[-800:], completed.stderr[-800:]
    )
    return payload


class TestAgainstTheRealNatsClient:
    '''The drop and return against the real nats-py client, on loopback.'''

    '''pmoves/tests/conftest.py replaces ``nats`` with a stand-in for the whole
    pytest session, and that stand-in's ``close()`` does nothing, so no test
    inside the session can see an unclosed client. The probe therefore runs in
    a process of its own, started with the interpreter pytest runs under; it
    skips when nats-py is not installed in that interpreter.
    '''

    async def test_a_drop_and_return_ends_with_exactly_one_connection(self):
        result = await asyncio.to_thread(_run_probe)

        assert result['client_class'] == 'nats.aio.client.Client', result
        assert result['connected_at_startup'] is True, result
        assert result['connections_after_startup'] == 1, result

        assert result['connected_while_down'] is False, result
        assert result['dial_while_down'] is False, result

        assert result['reconnected'] is True, result
        assert result['accepted_during_recovery'] == 1, result
        assert result['connections_after_recovery'] == 1, result
        assert result['connected_after_recovery'] is True, result

        assert result['connections_after_close'] == 0, result
