'''The NATS URL never reaches a log line with its credentials.

``NATS_URL`` carries the broker password in the URL, and
``NATSPublisher.connect()`` logged ``self.nats_url`` verbatim on every
successful connect. Measured 2026-12-26: ``docker logs pmoves-github-runner-ctl-1``
showed the credential in plaintext on every "Connected to NATS" line, and
the reconnect loop writes that line again on every reconnect. An exception
from a connect attempt is the other place the URL can reach a log, because
a client library may quote the server it was given.

Pinned here:

  * the helper: a credentialed URL loses its userinfo, a URL without any is
    left alone, and anything the helper cannot split safely is replaced
    whole rather than risk echoing part of a password;
  * every log line in this service that prints the URL, or an exception
    from a connect attempt, goes through it -- exercised on the real code
    paths with a stand-in client, for the success and the failure path;
  * the client still receives the URL as configured: redaction is for logs
    only;
  * no log call in the service formats the raw URL, so a new line cannot
    bring the leak back unnoticed.

Every credential is generated at run time and none is read from the
environment, so a failing test can never print a real secret. The absence
checks go through :func:`_assert_absent`, which reports only *where* a value
turned up, with the value masked.

The service modules are loaded under their private names by ``conftest.py``.
'''

from __future__ import annotations

import ast
import logging
import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest

LOGGER = 'github-runner-ctl'
SERVICE_DIR = Path(__file__).resolve().parents[1]

#: Log-call method names, plus ``print``.
_LOG_METHODS = {'debug', 'info', 'warning', 'error', 'exception', 'critical', 'log'}
#: The module-level setting and the attribute ``NATSPublisher`` keeps.
_RAW_URL_NAMES = {'NATS_URL'}
_RAW_URL_ATTRS = {'nats_url'}
#: What a log call has to pass the URL through.
_REDACT_PREFIX = 'redact_'
#: The globals the lifespan sets, so one test's startup is not the next one's state.
_LIFESPAN_GLOBALS = ('github_client', 'runner_monitor', 'nats_publisher', 'runner_configs', '_refresh_task')


def _credential(password=None):
    '''A broker address with a password generated for this call, and its parts.'''
    password = password or secrets.token_urlsafe(24)
    user = 'runner-' + secrets.token_hex(4)
    host = 'nats.internal:4222'
    return SimpleNamespace(
        user=user,
        password=password,
        host=host,
        url=f'nats://{user}:{password}@{host}',
        schemeless=f'{user}:{password}@{host}',
    )


def _assert_absent(secret, records, where):
    '''Fail if *secret* is in any record. Say which record; never say the value.'''
    hits = [i for i, record in enumerate(records) if secret in record.getMessage()]
    if hits:
        masked = ' | '.join(records[i].getMessage().replace(secret, '<credential>') for i in hits)
        pytest.fail(
            f'{where}: the credential turned up in record(s) {hits} of {len(records)}; '
            f'masked, they read: {masked}'
        )


def _lines(caplog, prefix):
    '''Every captured message that starts with *prefix*.'''
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(prefix)]


def _the_line(caplog, prefix):
    '''The one captured message that starts with *prefix*.'''
    lines = _lines(caplog, prefix)
    assert len(lines) == 1, f'expected one {prefix!r} line, captured {lines}'
    return lines[0]


class _Client:
    '''A nats-py client stand-in: the real one needs a broker.'''

    def __init__(self, state):
        self._state = state  # read at call time: a test may set a knob after building a client
        self.is_connected = False

    async def connect(self, url):
        self._state.given.append(url)
        if self._state.behaviour is not None:
            await self._state.behaviour(self, url)

    async def close(self):
        self.is_connected = False
        if self._state.on_close is not None:
            await self._state.on_close(self)


async def _accept(client, url):
    client.is_connected = True


async def _refuse(client, url):
    '''Refuse the way a client library reports it: quoting the server.'''
    raise ConnectionError(f'could not connect to {url}')


@pytest.fixture
def clients(ghrc, monkeypatch):
    '''Hand the publisher stand-in clients. Returns the knobs and the URLs given.'''
    state = SimpleNamespace(behaviour=None, on_close=None, given=[])

    def factory():
        return _Client(state)

    monkeypatch.setattr(ghrc['nats_publisher'], 'NATS', factory)
    return state


@pytest.fixture
def app_state(ghrc, monkeypatch, tmp_path):
    '''Start from no runners to monitor, and put the lifespan's globals back afterwards.'''
    app = ghrc['app']
    for name in _LIFESPAN_GLOBALS:
        monkeypatch.setattr(app, name, getattr(app, name))
    monkeypatch.setattr(app, 'RUNNERS_CONFIG', str(tmp_path / 'no-runners.yaml'))
    monkeypatch.delenv('GITHUB_REPOSITORIES', raising=False)
    return app


def _redact(ghrc):
    return ghrc['nats_publisher'].redact_nats_url


def _redact_text(ghrc):
    return ghrc['nats_publisher'].redact_nats_url_in_text


class TestTheHelper:

    def test_a_credentialed_url_loses_its_userinfo_and_keeps_the_rest(self, ghrc):
        cred = _credential()
        shown = _redact(ghrc)(cred.url)
        assert cred.password not in shown
        assert cred.user not in shown
        assert shown == 'nats://' + cred.host

    def test_a_schemeless_address_is_redacted_and_stays_schemeless(self, ghrc):
        cred = _credential()
        shown = _redact(ghrc)(cred.schemeless)
        assert cred.password not in shown
        assert cred.user not in shown
        assert shown == cred.host

    def test_a_url_without_userinfo_is_returned_unchanged(self, ghrc):
        for url in ('nats://nats:4222', 'nats://[::1]:4222', 'nats://nats:4222/x?y=1#z', ''):
            assert _redact(ghrc)(url) == url

    def test_an_ipv6_host_keeps_its_brackets(self, ghrc):
        cred = _credential()
        shown = _redact(ghrc)(f'nats://{cred.user}:{cred.password}@[::1]:4222')
        assert shown == 'nats://[::1]:4222'

    @pytest.mark.parametrize(
        'shape',
        ['server-list', 'password-with-a-slash', 'unparseable-port', 'at-sign-after-the-authority'],
    )
    def test_what_cannot_be_split_safely_is_replaced_whole(self, ghrc, shape):
        cred = _credential()
        head = f'nats://{cred.user}:{cred.password}@'
        built = {
            'server-list': head + 'a:4222,nats://b:4222',
            'password-with-a-slash': f'nats://{cred.user}:p{cred.password}/w@h:4222',
            'unparseable-port': head + 'h:port',
            'at-sign-after-the-authority': head + 'h:4222/x@y',
        }[shape]
        shown = _redact(ghrc)(built)
        assert cred.password not in shown
        assert shown == '<redacted>'

    @pytest.mark.parametrize('odd', ['', None, 'nats://', '@', ':@:', 'nats://:@:___', 17])
    def test_the_helpers_never_raise(self, ghrc, odd):
        _redact(ghrc)(odd)
        _redact_text(ghrc)(odd)

    def test_an_exception_message_keeps_its_words_and_loses_the_password(self, ghrc):
        cred = _credential()
        text = f'could not connect to {cred.url}: connection refused'
        shown = _redact_text(ghrc)(text)
        assert cred.password not in shown
        assert shown == f'could not connect to nats://{cred.host}: connection refused'

    def test_a_schemeless_address_in_text_loses_its_credentials_too(self, ghrc):
        cred = _credential()
        shown = _redact_text(ghrc)(f'could not connect to {cred.schemeless}, retrying')
        assert cred.password not in shown
        assert shown == f'could not connect to {cred.host}, retrying'

    @pytest.mark.parametrize('host', ['nats.internal:4222', 'nats.internal'])
    def test_a_password_cut_short_inside_text_leaks_no_fragment(self, ghrc, host):
        # A password holding a space splits the URL across two tokens of the
        # message; neither piece of it may survive, with a port behind the
        # second piece or without one. The pieces are built here rather than
        # generated, so the split is always where this test cuts.
        first, last = 'fu' + secrets.token_hex(5), 'fu' + secrets.token_hex(5)
        cred = _credential(password=f'{first}_{last}')
        cut = f"got 'nats://{cred.user}:{first} {last}@{host}'"
        assert cred.password not in cut
        shown = _redact_text(ghrc)(cut)
        assert first not in shown
        assert last not in shown

    @pytest.mark.parametrize('address', ['operator@pmoves.ai', 'runner-1@nats.internal'])
    def test_a_bare_name_at_host_in_text_loses_the_name(self, ghrc, address):
        # Fail-closed: after a password was cut short, its last piece looks
        # exactly like this, and a username is no loss in a log line.
        name, _, host = address.rpartition('@')
        shown = _redact_text(ghrc)(f'login as {address} failed')
        assert name not in shown
        assert shown == f'login as {host} failed'

    def test_text_without_an_address_is_returned_unchanged(self, ghrc):
        # The message the real nats-py client raises on a bad password, a
        # socket error, and URLs that carry no userinfo.
        for text in (
            "nats: 'Authorization Violation'",
            'dial tcp 10.0.0.1:4222: connect: connection refused',
            'see https://example.com:8443/docs and http://[2001:db8::1]:8080/x.',
            'no scheme here, just host:4222 and a/b/c',
        ):
            assert _redact_text(ghrc)(text) == text

    def test_a_url_whose_password_was_cut_short_becomes_redacted(self, ghrc):
        shown = _redact_text(ghrc)("dial nats://runner:fu-abc failed")
        assert shown == 'dial <redacted> failed'
        assert 'fu-abc' not in shown

    def test_every_address_in_the_text_is_redacted(self, ghrc):
        cred = _credential()
        text = f'a {cred.url} and {cred.schemeless} and nats://k:4222 b'
        shown = _redact_text(ghrc)(text)
        assert cred.password not in shown
        assert shown == f'a nats://{cred.host} and {cred.host} and nats://k:4222 b'


class TestThePublisherLogLines:

    async def test_a_successful_connect_logs_the_host_and_not_the_password(self, ghrc, clients, caplog):
        cred = _credential()
        clients.behaviour = _accept
        publisher = ghrc['nats_publisher'].NATSPublisher(cred.url)
        with caplog.at_level(logging.INFO, logger=LOGGER):
            assert await publisher.connect() is True
        assert clients.given == [cred.url], 'the client must still get the URL as configured'
        assert _the_line(caplog, 'Connected to NATS at') == 'Connected to NATS at nats://' + cred.host
        _assert_absent(cred.password, caplog.records, 'NATSPublisher.connect(), success')

    async def test_a_schemeless_url_is_logged_without_its_credentials_too(self, ghrc, clients, caplog):
        cred = _credential()
        clients.behaviour = _accept
        publisher = ghrc['nats_publisher'].NATSPublisher(cred.schemeless)
        with caplog.at_level(logging.INFO, logger=LOGGER):
            assert await publisher.connect() is True
        assert clients.given == [cred.schemeless], 'the client must still get the address as configured'
        assert _the_line(caplog, 'Connected to NATS at') == 'Connected to NATS at ' + cred.host
        _assert_absent(cred.password, caplog.records, 'NATSPublisher.connect(), scheme-less URL')

    async def test_a_failed_connect_attempt_logs_the_exception_without_the_url_it_quotes(
        self, ghrc, clients, caplog
    ):
        cred = _credential()
        clients.behaviour = _refuse
        publisher = ghrc['nats_publisher'].NATSPublisher(cred.url)
        with caplog.at_level(logging.INFO, logger=LOGGER):
            assert await publisher.connect(retry=False) is False
        expected = 'NATS connection failed: could not connect to nats://' + cred.host
        assert _the_line(caplog, 'NATS connection failed:') == expected
        _assert_absent(cred.password, caplog.records, 'NATSPublisher.connect(retry=False), failure')

    async def test_a_failed_close_logs_the_exception_without_the_url_it_quotes(self, ghrc, clients, caplog):
        cred = _credential()
        clients.behaviour = _accept
        publisher = ghrc['nats_publisher'].NATSPublisher(cred.url)
        assert await publisher.connect() is True

        async def fail(client):
            raise ConnectionError(f'could not drain {cred.schemeless}')

        clients.on_close = fail
        caplog.clear()
        with caplog.at_level(logging.INFO, logger=LOGGER):
            await publisher.close()
        assert _the_line(caplog, 'Error closing NATS connection:') == (
            'Error closing NATS connection: could not drain ' + cred.host
        )
        _assert_absent(cred.password, caplog.records, 'NATSPublisher.close(), failure')


class TestStartupLogLines:

    async def test_startup_logs_the_host_and_not_the_password(
        self, ghrc, clients, app_state, monkeypatch, caplog
    ):
        cred = _credential()
        monkeypatch.setattr(app_state, 'NATS_URL', cred.url)
        clients.behaviour = _accept
        with caplog.at_level(logging.INFO, logger=LOGGER):
            async with app_state.lifespan(app_state.app):
                assert app_state.nats_publisher.is_connected is True
        assert clients.given == [cred.url], 'the client must still get the URL as configured'
        assert _the_line(caplog, 'NATS publisher connected to ') == (
            'NATS publisher connected to nats://' + cred.host
        )
        _assert_absent(cred.password, caplog.records, 'lifespan startup, connect succeeded')

    async def test_a_startup_connect_failure_logs_the_exception_without_the_url_it_quotes(
        self, ghrc, clients, app_state, monkeypatch, caplog
    ):
        cred = _credential()
        monkeypatch.setattr(app_state, 'NATS_URL', cred.url)

        async def escaping_connect(publisher, retry=True):
            # What reaches the lifespan's own handler: connect() itself raising.
            raise ConnectionError(f'could not connect to {cred.url}')

        monkeypatch.setattr(ghrc['nats_publisher'].NATSPublisher, 'connect', escaping_connect)
        with caplog.at_level(logging.INFO, logger=LOGGER):
            async with app_state.lifespan(app_state.app):
                assert app_state.nats_publisher is None
        expected = 'NATS connection failed: could not connect to nats://' + cred.host + ' (continuing without NATS)'
        assert _the_line(caplog, 'NATS connection failed:') == expected
        _assert_absent(cred.password, caplog.records, 'lifespan startup, connect raised')


def _receiver(attribute):
    value = attribute.value
    if isinstance(value, ast.Name):
        return value.id
    if isinstance(value, ast.Attribute):
        return value.attr
    return ''


def _callee(call):
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, 'id', '')


def _is_log_call(node):
    '''``<something with log in its name>.info(...)``, ``self.warning(...)``, ``print(...)``.'''
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name):
        return node.func.id == 'print'
    if isinstance(node.func, ast.Attribute) and node.func.attr in _LOG_METHODS:
        owner = _receiver(node.func)
        return 'log' in owner.lower() or owner in {'self', 'cls'}
    return False


def _raw_url_uses(node):
    '''Every ``NATS_URL`` / ``*.nats_url`` in *node* that no ``redact_*`` call wraps.'''
    if isinstance(node, ast.Call) and _callee(node).startswith(_REDACT_PREFIX):
        return
    if isinstance(node, ast.Name) and node.id in _RAW_URL_NAMES:
        yield node
        return
    if isinstance(node, ast.Attribute) and node.attr in _RAW_URL_ATTRS:
        yield node
        return
    for child in ast.iter_child_nodes(node):
        yield from _raw_url_uses(child)


class TestNoLogCallFormatsTheRawUrl:

    def test_every_log_call_that_prints_the_url_passes_it_through_the_helper(self):
        '''A log line that formats the URL as configured is the leak this change closes.

        Reads the service's own source, tests excluded. It sees the two names
        the URL is kept under (``NATS_URL``, ``.nats_url``); a copy under
        another name is not followed.
        '''
        offenders = []
        for path in sorted(SERVICE_DIR.rglob('*.py')):
            if 'tests' in path.relative_to(SERVICE_DIR).parts:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if not _is_log_call(node):
                    continue
                for argument in list(node.args) + [keyword.value for keyword in node.keywords]:
                    for use in _raw_url_uses(argument):
                        offenders.append(f'{path.relative_to(SERVICE_DIR)}:{use.lineno}')
        assert not offenders, (
            'these log calls format the NATS URL as configured, password included; pass it '
            'through redact_nats_url(), or redact_nats_url_in_text() for an exception message: '
            + ', '.join(offenders)
        )
