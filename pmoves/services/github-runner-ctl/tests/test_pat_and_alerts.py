'''PAT loading and the refresh loop, pinned by the 2026-12-26 PMOVES-SPARK outage.

The compose files bind-mount ./secrets/github_pat to /run/secrets/github_pat.
The host file was absent, so Docker created an empty DIRECTORY at the bind
target, and the service then, every 60 s:

  * raised IsADirectoryError in GitHubClient._load_pat (only FileNotFoundError
    was handled) and printed the full traceback,
  * logged ``Runner status refreshed: 0 online, 0 busy, 0 offline`` for a repo
    GitHub listed 21 runners for that morning (22 by evening), and
  * failed the health alert with ``publish_alert() got an unexpected keyword
    argument 'event_type'`` (the parameter is ``alert_type``).

A fourth defect hid behind the first: a runner the API reports as ``offline``
was counted ``online`` (and reported up), because only the ``busy`` flag was
read.

Every credential here is a throwaway literal; nothing reads the environment or
the real secret mount.
'''

from __future__ import annotations

import asyncio
import builtins
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from prometheus_client import REGISTRY

pytestmark = pytest.mark.asyncio

FAKE_TOKEN = 'FAKE_TOKEN_FOR_TESTS_0123456789'


def _runner(runner_id, name, status='online', busy=False):
    '''One entry as GET /repos/{owner}/{repo}/actions/runners returns it.'''
    return {
        'id': runner_id,
        'name': name,
        'status': status,
        'busy': busy,
        'os': 'Linux',
        'labels': [{'id': 1, 'name': 'self-hosted'}],
    }


def _client(ghrc, monkeypatch, tmp_path):
    '''A GitHubClient pointed at a scratch path, with the env PAT unset.'''
    monkeypatch.delenv('GITHUB_PAT', raising=False)
    path = tmp_path / 'github_pat'
    return ghrc['client'].GitHubClient(pat_file=str(path)), path


def _tracebacks(records):
    return [r.getMessage() for r in records if r.exc_info]


def _errors(records):
    return [r.getMessage() for r in records if r.levelno >= logging.ERROR]


class TestPatLoading:
    async def test_directory_at_the_pat_path_is_refused_without_a_traceback(
        self, ghrc, monkeypatch, tmp_path, caplog
    ):
        '''The bind-mount failure: the path exists, but it is a directory.'''
        client, path = _client(ghrc, monkeypatch, tmp_path)
        path.mkdir()

        with caplog.at_level(logging.DEBUG, logger='github-runner-ctl'):
            assert await client._load_pat() is False

        assert client.is_authenticated is False
        assert _tracebacks(caplog.records) == [], 'a one-line refusal was expected'
        assert len(_errors(caplog.records)) == 1
        assert str(path) in _errors(caplog.records)[0]
        assert 'is a directory' in _errors(caplog.records)[0]
        assert 'Traceback' not in caplog.text

    @pytest.mark.parametrize('content', ['', '  \n'], ids=['empty', 'whitespace'])
    async def test_blank_pat_file_is_refused_with_a_reason(
        self, ghrc, monkeypatch, tmp_path, caplog, content
    ):
        client, path = _client(ghrc, monkeypatch, tmp_path)
        path.write_text(content, encoding='utf-8')

        with caplog.at_level(logging.DEBUG, logger='github-runner-ctl'):
            assert await client._load_pat() is False

        assert client.is_authenticated is False
        assert _tracebacks(caplog.records) == []
        assert len(_errors(caplog.records)) == 1
        assert 'empty' in _errors(caplog.records)[0]

    async def test_missing_pat_file_keeps_the_not_found_message(
        self, ghrc, monkeypatch, tmp_path, caplog
    ):
        client, _path = _client(ghrc, monkeypatch, tmp_path)

        with caplog.at_level(logging.DEBUG, logger='github-runner-ctl'):
            assert await client._load_pat() is False

        assert _tracebacks(caplog.records) == []
        assert len(_errors(caplog.records)) == 1
        assert 'not found' in _errors(caplog.records)[0]

    async def test_unreadable_pat_file_is_refused_with_the_os_reason(
        self, ghrc, monkeypatch, tmp_path, caplog
    ):
        '''The container runs as a non-root user, so a 0600 file it does not own
        is unreadable. Still a one-line refusal, naming the OS reason.'''
        client, path = _client(ghrc, monkeypatch, tmp_path)
        path.write_text(FAKE_TOKEN, encoding='utf-8')
        real_open = builtins.open

        def denied_open(target, *args, **kwargs):
            if str(target) == str(path):
                raise PermissionError(13, 'Permission denied', str(path))
            return real_open(target, *args, **kwargs)

        monkeypatch.setattr(builtins, 'open', denied_open)

        with caplog.at_level(logging.DEBUG, logger='github-runner-ctl'):
            assert await client._load_pat() is False

        assert client.is_authenticated is False
        assert _tracebacks(caplog.records) == []
        assert len(_errors(caplog.records)) == 1
        assert 'Permission denied' in _errors(caplog.records)[0]

    async def test_pat_file_is_read_stripped_and_never_logged(
        self, ghrc, monkeypatch, tmp_path, caplog
    ):
        client, path = _client(ghrc, monkeypatch, tmp_path)
        path.write_text('  ' + FAKE_TOKEN + '\n', encoding='utf-8')

        with caplog.at_level(logging.DEBUG, logger='github-runner-ctl'):
            assert await client._load_pat() is True

        assert client.is_authenticated is True
        assert client._pat == FAKE_TOKEN
        assert all(FAKE_TOKEN not in r.getMessage() for r in caplog.records), (
            'the token must never reach a log line'
        )

    async def test_env_pat_still_wins_over_the_file(self, ghrc, monkeypatch, tmp_path):
        '''The documented priority: GITHUB_PAT env var first, then the file.'''
        client, path = _client(ghrc, monkeypatch, tmp_path)
        path.write_text('file-' + FAKE_TOKEN, encoding='utf-8')
        monkeypatch.setenv('GITHUB_PAT', 'env-' + FAKE_TOKEN)

        assert await client._load_pat() is True
        assert client._pat == 'env-' + FAKE_TOKEN


class _FakeGitHub:
    '''Just enough of GitHubClient for RunnerMonitor.refresh_all.'''

    def __init__(self, runners):
        self._runners = runners
        self.asked = []

    async def get_runners(self, owner, repo):
        self.asked.append((owner, repo))
        return list(self._runners)

    async def get_organization_runners(self, org):
        self.asked.append(org)
        return list(self._runners)


def _monitor(ghrc, runners, sources):
    return ghrc['client'].RunnerMonitor(
        github_client=_FakeGitHub(runners), runners=list(sources), nats_publisher=None
    )


def _tally(results):
    return (results['online'], results['busy'], results['offline'])


class TestRunnerCounts:
    async def test_offline_runners_are_counted_offline(self, ghrc):
        '''What GitHub listed on 2026-12-26: 4 online, 17 offline, 0 busy.'''
        api = [
            _runner(1, 'pmoves-4090-ailab'),
            _runner(32, 'pmoves-kvm4-1-runner'),
            _runner(33, 'pmoves-kvm4-2-runner'),
            _runner(37, 'pmoves-spark-ailab'),
        ]
        api += [_runner(100 + i, 'pmoves-b850-stale-%d' % i, 'offline') for i in range(17)]

        results = await _monitor(ghrc, api, ['acme/widgets']).refresh_all()

        assert _tally(results) == (4, 0, 17)
        assert len(results['runners']) == 21
        assert [r['status'] for r in results['runners'][-17:]] == ['offline'] * 17

    async def test_busy_wins_and_an_unexpected_status_is_not_online(self, ghrc):
        odd = _runner(3, 'odd-one', status='something-new')
        del odd['status']  # a payload with no status field at all
        api = [
            _runner(1, 'busy-one', busy=True),
            _runner(2, 'weird-one', status='something-new'),
            odd,
        ]

        results = await _monitor(ghrc, api, ['acme/widgets']).refresh_all()

        assert _tally(results) == (0, 1, 2)
        assert [r['status'] for r in results['runners']] == ['busy', 'offline', 'offline']

    async def test_organization_runners_are_classified_the_same_way(self, ghrc):
        api = [_runner(1, 'org-up'), _runner(2, 'org-down', 'offline')]

        results = await _monitor(ghrc, api, ['acme']).refresh_all()

        assert _tally(results) == (1, 0, 1)


class TestRefreshLoop:
    async def _one_cycle(
        self, ghrc, monkeypatch, *, api_runners=(), healthy=False, errors=(), authenticated=True
    ):
        '''Run exactly one pass of app.refresh_runner_status, then stop the loop.'''
        app = ghrc['app']

        async def _cancel(_seconds):
            raise asyncio.CancelledError()

        class _StopLoop:
            sleep = staticmethod(_cancel)

        monkeypatch.setattr(app, 'asyncio', _StopLoop)
        monkeypatch.setattr(app, 'check_runner_health', AsyncMock(return_value=healthy))
        monkeypatch.setattr(
            app, 'github_client', SimpleNamespace(is_authenticated=authenticated)
        )
        publisher = SimpleNamespace(
            publish_alert=AsyncMock(return_value=True),
            publish_job_event=AsyncMock(return_value=True),
        )
        monkeypatch.setattr(app, 'nats_publisher', publisher)
        monkeypatch.setattr(
            app,
            'runner_configs',
            {'ai-lab': {'location': 'local', 'health_url': 'http://ai-lab.invalid:8080'}},
        )
        monkeypatch.setattr(
            app,
            'runner_monitor',
            SimpleNamespace(
                refresh_all=AsyncMock(
                    return_value={
                        'online': 0, 'busy': 0, 'offline': 0,
                        'runners': list(api_runners), 'errors': list(errors),
                    }
                )
            ),
        )

        with pytest.raises(asyncio.CancelledError):
            await app.refresh_runner_status()
        return publisher

    async def test_health_alert_is_published_with_the_alert_type_keyword(
        self, ghrc, monkeypatch, caplog
    ):
        '''The 2026-12-26 TypeError: publish_alert takes alert_type, not
        event_type, and the TypeError cut the rest of the refresh cycle short.'''
        with caplog.at_level(logging.INFO, logger='github-runner-ctl'):
            publisher = await self._one_cycle(ghrc, monkeypatch, healthy=False)

        publisher.publish_alert.assert_awaited_once()
        kwargs = publisher.publish_alert.await_args.kwargs
        assert 'event_type' not in kwargs
        assert kwargs['alert_type'] == 'unreachable'
        assert kwargs['runner'] == 'ai-lab'
        assert kwargs['severity'] == 'warning'
        assert 'Failed to refresh runner status' not in caplog.text

    async def test_a_healthy_runner_publishes_no_alert(self, ghrc, monkeypatch):
        publisher = await self._one_cycle(ghrc, monkeypatch, healthy=True)
        publisher.publish_alert.assert_not_awaited()

    async def test_the_up_gauge_follows_the_api_status(self, ghrc, monkeypatch):
        source = 'acme/widgets'
        api = [
            {**_runner(1, 'up-one'), 'source': source},
            {**_runner(2, 'down-one', 'offline'), 'source': source},
        ]
        await self._one_cycle(ghrc, monkeypatch, api_runners=api)

        def up(name):
            return REGISTRY.get_sample_value(
                'github_runner_up', {'runner': name, 'location': source}
            )

        assert up('up-one') == 1.0
        assert up('down-one') == 0.0


    async def test_an_unauthenticated_cycle_prints_no_count(
        self, ghrc, monkeypatch, caplog
    ):
        '''With no loadable PAT the zeros are not a measurement, so the log
        must not read like a refreshed count.'''
        with caplog.at_level(logging.INFO, logger='github-runner-ctl'):
            await self._one_cycle(ghrc, monkeypatch, authenticated=False)

        assert 'Runner status refreshed' not in caplog.text
        assert 'Runner status NOT refreshed' in caplog.text
        assert 'no GitHub PAT was loaded' in caplog.text

    async def test_a_failed_source_prints_no_count(self, ghrc, monkeypatch, caplog):
        '''A source whose listing failed must not yield a tally that reads as measured.'''
        with caplog.at_level(logging.INFO, logger='github-runner-ctl'):
            await self._one_cycle(ghrc, monkeypatch, errors=['acme/widgets'])

        assert 'Runner status refreshed' not in caplog.text
        assert 'Runner status NOT refreshed' in caplog.text
        assert 'acme/widgets' in caplog.text

    async def test_an_authenticated_clean_cycle_prints_the_count(
        self, ghrc, monkeypatch, caplog
    ):
        '''The existing line is kept for a cycle that really measured.'''
        with caplog.at_level(logging.INFO, logger='github-runner-ctl'):
            await self._one_cycle(ghrc, monkeypatch)

        assert 'Runner status refreshed: 0 online, 0 busy, 0 offline' in caplog.text
        assert 'NOT refreshed' not in caplog.text

class TestEndToEnd:
    async def test_pat_file_reaches_the_api_and_the_listing_is_tallied(
        self, ghrc, monkeypatch, tmp_path
    ):
        '''PAT file -> Authorization header -> GET actions/runners -> tally.'''
        client_mod = ghrc['client']
        monkeypatch.delenv('GITHUB_PAT', raising=False)
        path = tmp_path / 'github_pat'
        path.write_text(FAKE_TOKEN + chr(10), encoding='utf-8')
        seen = {}

        def handler(request):
            seen['url'] = str(request.url)
            seen['auth'] = request.headers.get('authorization')
            return httpx.Response(
                200,
                json={
                    'total_count': 3,
                    'runners': [
                        _runner(1, 'up-one'),
                        _runner(2, 'down-one', 'offline'),
                        _runner(3, 'busy-one', busy=True),
                    ],
                },
            )

        real_async_client = httpx.AsyncClient

        def patched_client(**kwargs):
            kwargs['transport'] = httpx.MockTransport(handler)
            return real_async_client(**kwargs)

        monkeypatch.setattr(client_mod.httpx, 'AsyncClient', patched_client)

        client = client_mod.GitHubClient(pat_file=str(path))
        monitor = client_mod.RunnerMonitor(
            github_client=client, runners=['acme/widgets'], nats_publisher=None
        )
        results = await monitor.refresh_all()
        await client.close()

        assert seen['url'] == 'https://api.github.com/repos/acme/widgets/actions/runners'
        assert seen['auth'] == 'Bearer ' + FAKE_TOKEN
        assert _tally(results) == (1, 1, 1)



class TestFailedSources:
    async def test_the_monitor_records_a_source_it_could_not_list(self, ghrc):
        '''A failed source is reported as such, not as a source with zero runners.'''
        client_mod = ghrc['client']

        class Failing:
            async def get_runners(self, owner, repo):
                raise RuntimeError('GitHub API error: 401 Unauthorized')

            async def get_organization_runners(self, org):
                return [_runner(1, 'org-up')]

        monitor = client_mod.RunnerMonitor(
            github_client=Failing(), runners=['acme/widgets', 'acme'], nats_publisher=None
        )

        results = await monitor.refresh_all()

        assert results['errors'] == ['acme/widgets']
        assert _tally(results) == (1, 0, 0)
