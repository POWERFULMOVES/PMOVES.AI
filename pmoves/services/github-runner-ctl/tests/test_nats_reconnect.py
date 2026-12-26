'''NATS reconnect and the runner config, pinned by the 2026-12-26 PMOVES-SPARK outage.

The publisher got ONE connection attempt at startup. When it failed, or when
NATS restarted later, the service logged "will retry in background" and never
retried: measured 2026-12-26, NATS restarted at 17:43Z and the service answered
``nats_connected: false`` and dropped every alert until restarted by hand.

Two more things hid behind it: one connect attempt had no timeout, so a server
that accepts the socket and says nothing blocked the caller forever; and three
runner entries carried ``health_url`` values at ``*.local`` hosts that resolve
nowhere, which would raise a false "unreachable" alert every cycle.
'''

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.asyncio


def test_no_health_url_points_at_a_host_that_resolves_nowhere():
    config_path = Path(__file__).resolve().parents[1] / 'config' / 'runners.yaml'
    data = yaml.safe_load(config_path.read_text(encoding='utf-8'))
    hosts = {
        str(entry.get('health_url', '')).split('//')[-1].split(':')[0]
        for entry in data['runners'].values()
    }
    placeholders = {'ai-lab.local', 'vps.local', 'cloudstartup.local'}
    assert not hosts & placeholders, hosts
    assert all(not host.endswith('.local') for host in hosts if host), hosts


class _Client:
    def __init__(self, behaviour):
        self._behaviour = behaviour
        self.is_connected = False
        self.closed = False

    async def connect(self, url):
        await self._behaviour(self)

    async def close(self):
        self.closed = True


class TestConnectAttempt:
    async def test_one_connect_attempt_cannot_block_forever(self, ghrc, monkeypatch):
        pub_mod = ghrc['nats_publisher']

        async def stuck(client):
            await asyncio.Event().wait()  # the server says nothing, ever

        monkeypatch.setattr(pub_mod, 'NATS', lambda: _Client(stuck))
        publisher = pub_mod.NATSPublisher('nats://nowhere:4222')
        publisher.CONNECT_TIMEOUT = 0.05

        assert await publisher.connect(retry=False) is False
        assert publisher.is_connected is False

    async def test_a_failed_connect_then_a_good_one(self, ghrc, monkeypatch):
        pub_mod = ghrc['nats_publisher']
        calls = []

        async def flaky(client):
            calls.append(1)
            if len(calls) < 3:
                raise OSError('connection refused')
            client.is_connected = True

        monkeypatch.setattr(pub_mod, 'NATS', lambda: _Client(flaky))
        publisher = pub_mod.NATSPublisher('nats://nats:4222')

        assert await publisher.connect(retry=False) is False
        assert await publisher.connect(retry=False) is False
        assert await publisher.connect(retry=False) is True
        assert publisher.is_connected is True
        assert len(calls) == 3


class TestKeepConnected:
    async def test_the_loop_reconnects_on_its_own_after_nats_returns(self, ghrc, monkeypatch, caplog):
        app = ghrc['app']
        sleeps = []
        state = {'checks': 0, 'connected': False, 'attempts': 0}

        async def fake_sleep(seconds):
            sleeps.append(seconds)
            state['checks'] += 1
            if state['connected'] and state['checks'] >= 3:
                raise asyncio.CancelledError()  # end the test once reconnected

        class Loop:
            sleep = staticmethod(fake_sleep)
            CancelledError = asyncio.CancelledError

        monkeypatch.setattr(app, 'asyncio', Loop)

        class Publisher:
            CONNECT_TIMEOUT = 0.05

            @property
            def is_connected(self):
                return state['connected']

            async def connect(self, retry=False):
                state['attempts'] += 1
                if state['attempts'] < 3:  # NATS is still down for the first tries
                    return False
                state['connected'] = True
                return True

        with caplog.at_level(logging.INFO, logger='github-runner-ctl'):
            with pytest.raises(asyncio.CancelledError):
                await app.keep_nats_connected(Publisher())

        assert state['attempts'] == 3
        assert state['connected'] is True
        assert sleeps[:2] == [1.0, 2.0], 'backoff must grow 1s, 2s, .. capped at 30s'
        assert any('retrying in' in record.getMessage() for record in caplog.records)

    async def test_a_connection_dropped_later_is_reconnected(self, ghrc, monkeypatch):
        app = ghrc['app']
        state = {'connected': True, 'connects': 0, 'checks': 0}

        async def fake_sleep(seconds):
            state['checks'] += 1
            if state['checks'] == 1:
                state['connected'] = False  # NATS restarts after the first check
            if state['connects'] >= 1 and state['checks'] >= 2:
                raise asyncio.CancelledError()

        class Loop:
            sleep = staticmethod(fake_sleep)
            CancelledError = asyncio.CancelledError

        monkeypatch.setattr(app, 'asyncio', Loop)

        class Publisher:
            @property
            def is_connected(self):
                return state['connected']

            async def connect(self, retry=False):
                state['connects'] += 1
                state['connected'] = True
                return True

        with pytest.raises(asyncio.CancelledError):
            await app.keep_nats_connected(Publisher())

        assert state['connects'] == 1, 'the loop must open a fresh client after a drop'
        assert state['connected'] is True

    async def test_the_lifespan_starts_the_loop_and_stops_it(self, ghrc, monkeypatch):
        app = ghrc['app']
        started = []

        async def fake_keep(publisher):
            started.append(publisher)
            await asyncio.Event().wait()

        monkeypatch.setattr(app, 'keep_nats_connected', fake_keep)
        monkeypatch.setattr(app, 'load_runner_configs', lambda path: {})

        class Publisher:
            def __init__(self, url):
                self.closed = False

            async def connect(self, retry=True):
                return True

            async def close(self):
                self.closed = True

        monkeypatch.setattr(app, 'NATSPublisher', Publisher)
        monkeypatch.setattr(app, 'github_client', None)
        monkeypatch.setattr(app, '_nats_task', None)

        async def drive():
            async with app.lifespan(app.app):
                # create_task() only schedules the loop; give it one turn so the
                # coroutine body actually starts before asserting on it.
                for _ in range(5):
                    await asyncio.sleep(0)
                assert len(started) == 1, 'the reconnect loop was not started'
                task = app._nats_task
                assert task is not None and not task.done()
                return task, app.nats_publisher

        task, publisher = await drive()
        assert task.cancelled() or task.done(), 'the loop must be cancelled on shutdown'
        assert publisher.closed is True, 'the publisher must be closed on shutdown'
