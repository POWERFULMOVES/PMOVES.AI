'''The NATS URL is never logged with its credentials (agent-zero).

``NATS_URL`` carries the broker password, so every log line in this service
that prints the URL, or an exception from a connect attempt, routes it
through ``redact_url`` / ``redact_url_in_text``. The credential these tests
check against is generated per run and never written anywhere.
'''

from __future__ import annotations

import ast
import importlib.util
import re
import secrets
import sys
from pathlib import Path

import pytest

SERVICE_DIR = Path(__file__).resolve().parents[1]
#: The helper module this service imports, loaded from that same file so the
#: tests exercise the code the service runs.
HELPER_PATH = SERVICE_DIR.parent / 'common' / 'nats_client.py'
SOURCE_FILES = ['python/events/bus.py', 'python/gateway/gateway.py']
#: Names a NATS URL is kept under in SOURCE_FILES; a log call that formats one
#: of them outside a redact call is a leak.
RAW_URL_NAMES = ('NATS_URL', 'nats_url', '_nats_url')


def _load_helper():
    spec = importlib.util.spec_from_file_location('_nats_redaction_helper', HELPER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(spec.name, None)
        raise
    return module


HELPER = _load_helper()
redact_url = HELPER.redact_url
redact_url_in_text = HELPER.redact_url_in_text


def _credentialed_url() -> str:
    '''A NATS URL whose password is generated for this run only.'''
    alphabet = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    return 'nats://user:' + ''.join(secrets.choice(alphabet) for _ in range(20)) + '@nats:4222'


def _password_of(url: str) -> str:
    return url.split('://', 1)[1].split('@', 1)[0].split(':', 1)[1]


class TestHelpers:
    def test_a_credentialed_url_loses_its_userinfo_and_keeps_the_rest(self):
        url = _credentialed_url()
        assert redact_url(url) == 'nats://nats:4222'
        assert _password_of(url) not in redact_url(url)

    def test_a_schemeless_address_is_redacted_and_stays_schemeless(self):
        pw = _password_of(_credentialed_url())
        assert redact_url(f'user:{pw}@nats:4222') == 'nats:4222'

    def test_a_url_without_userinfo_is_returned_unchanged(self):
        assert redact_url('nats://nats:4222') == 'nats://nats:4222'

    def test_what_cannot_be_split_safely_is_replaced_whole(self):
        pw = _password_of(_credentialed_url())
        assert redact_url(f'nats://user:{pw}/cut@nats:4222') == '<redacted>'
        assert redact_url(f'nats://user:{pw}@nats:notaport') == '<redacted>'

    @pytest.mark.parametrize('odd', [None, '', 7, b'nats://x', ['nats://x']])
    def test_the_helpers_never_raise(self, odd):
        assert isinstance(redact_url(odd), (str, type(odd)))
        redact_url_in_text(odd)

    def test_an_exception_message_keeps_its_words_and_loses_the_password(self):
        url = _credentialed_url()
        out = redact_url_in_text(f'could not connect to {url}, retrying')
        assert out == 'could not connect to nats://nats:4222, retrying'

    def test_a_password_cut_short_by_a_space_leaks_no_fragment(self):
        pw = _password_of(_credentialed_url())
        out = redact_url_in_text(f'auth rejected for nats://user:{pw[:9]} host=nats:4222')
        assert pw[:9] not in out and pw not in out

    def test_a_bare_name_at_host_loses_the_name(self):
        name = secrets.token_hex(6)
        assert redact_url_in_text(f'rejected {name}@nats:4222') == 'rejected nats:4222'

    def test_plain_text_and_host_port_tokens_are_left_alone(self):
        text = 'dial tcp 10.0.0.1:4222: connect: connection refused'
        assert redact_url_in_text(text) == text

    def test_a_non_string_is_stringified_first(self):
        url = _credentialed_url()
        out = redact_url_in_text(RuntimeError(f'dial {url} failed'))
        assert out == 'dial nats://nats:4222 failed'
        assert redact_url_in_text(None) is None


_RAW_URL_NAME = re.compile(r'^(?:' + '|'.join(RAW_URL_NAMES) + r')$')
_LOG_METHODS = {'debug', 'info', 'warning', 'warn', 'error', 'exception', 'critical', 'log', 'print'}
_REDACT_CALLEES = {'redact_url', 'redact_url_in_text', '_redact_url'}


def _callee(call):
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ''


def _is_redact_call(node):
    return isinstance(node, ast.Call) and _callee(node) in _REDACT_CALLEES


def _formats_raw_url(node):
    '''True when *node* renders a raw URL name outside a redact call.'''
    if _is_redact_call(node):
        return False
    if isinstance(node, ast.Name) and _RAW_URL_NAME.match(node.id):
        return True
    if isinstance(node, ast.Attribute) and _RAW_URL_NAME.match(node.attr):
        return True
    return any(_formats_raw_url(child) for child in ast.iter_child_nodes(node))


def test_no_log_call_formats_the_nats_url_without_redaction():
    leaks = []
    for name in SOURCE_FILES:
        path = SERVICE_DIR / name
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and _callee(node) in _LOG_METHODS):
                continue
            rendered = list(node.args) + [keyword.value for keyword in node.keywords]
            if any(_formats_raw_url(value) for value in rendered):
                leaks.append(f'{name}:{node.lineno}')
    assert not leaks, 'these log calls format the NATS URL as configured: ' + ', '.join(leaks)


def test_each_source_file_imports_the_helpers_its_log_calls_use():
    missing = []
    for name in SOURCE_FILES:
        path = SERVICE_DIR / name
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        bound = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and (
                node.module.endswith('nats_client') or node.module.endswith('redaction')
            ):
                bound.update(alias.asname or alias.name for alias in node.names)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                bound.add(node.name)
            if isinstance(node, ast.Assign):
                bound.update(t.id for t in node.targets if isinstance(t, ast.Name))
        used = {_callee(node) for node in ast.walk(tree) if _is_redact_call(node)}
        if used - bound:
            missing.append(f'{name}: {sorted(used - bound)} not imported')
    assert not missing, '; '.join(missing)
