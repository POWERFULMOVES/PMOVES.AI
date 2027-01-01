"""Offline controls for the isolated JetStream rehearsal."""

import json
from pathlib import Path
import secrets

from jsonschema import Draft202012Validator, FormatChecker

from pmoves.tools import edge_chit_probe as probe
from pmoves.tools.chit_security import sign_cgp


SUBJECT = 'sandbox.test.geometry.cgp.v1'
ROUTE = 'sandbox.test.receipt.v1'


def test_packet_contract_and_replay(tmp_path):
    """A reopened journal must reject reuse without overwriting the first digest."""
    key = secrets.token_hex(32)
    packet = sign_cgp(probe.fixture(SUBJECT, 'test'), passphrase=key, kid=probe.SENDER)
    schema = Path(__file__).parents[1] / 'contracts/schemas/geometry/cgp.v1.schema.json'
    Draft202012Validator(json.loads(schema.read_text(encoding='utf-8')), format_checker=FormatChecker()).validate(packet)
    path = tmp_path / 'events.db'
    assert probe.record(path, packet, SUBJECT, 'test', key) == 'accepted'
    changed = sign_cgp(dict(packet, summary='edited'), passphrase=key, kid=probe.SENDER)
    assert probe.record(path, changed, SUBJECT, 'test', key) == 'conflict'
    assert probe.record(path, packet, SUBJECT, 'test', key) == 'duplicate'


def test_invalid_evidence_and_role(tmp_path):
    """Even a valid MAC cannot substitute for matching evidence and provenance."""
    key = secrets.token_hex(32)
    body = probe.fixture(SUBJECT, 'test')
    packet = sign_cgp(body, passphrase=key, kid=probe.SENDER)
    path = tmp_path / 'events.db'
    assert probe.record(path, packet, ROUTE, 'test', key) == 'invalid'
    assert probe.record(path, packet, SUBJECT, 'other', key) == 'invalid'
    for field, value in [('kid', probe.RECEIVER), ('alg', 'none')]:
        forged = dict(packet, sig={**packet['sig'], field: value})
        assert probe.record(path, forged, SUBJECT, 'test', key) == 'invalid'
    body['meta']['source']['audio'] = 'changed'
    altered = sign_cgp(body, passphrase=key, kid=probe.SENDER)
    assert probe.record(path, altered, SUBJECT, 'test', key) == 'invalid'
    body = probe.fixture(SUBJECT, 'test')
    body['super_nodes'][0]['constellations'][0]['points'][1]['t_start'] = 0
    altered = sign_cgp(body, passphrase=key, kid=probe.SENDER)
    assert probe.record(path, altered, SUBJECT, 'test', key) == 'invalid'
    assert not path.exists()


def test_receipt_bindings():
    """Reject the wrong signer or a signed receipt for any other context."""
    key, other = secrets.token_hex(32), secrets.token_hex(32)
    packet = sign_cgp(probe.fixture(SUBJECT, 'test'), passphrase=other, kid=probe.SENDER)
    body = probe.receipt(packet, ROUTE)
    reply = sign_cgp(body, passphrase=key, kid=probe.RECEIVER)
    assert probe.verified(reply, packet, ROUTE, key)
    assert not probe.verified(reply, packet, ROUTE, other)
    assert not probe.verified(reply, packet, SUBJECT, key)
    for field in ('packet_sha256', 'event', 'source_subject', 'subject', 'result', 'spec'):
        changed = sign_cgp({**body, field: 'wrong'}, passphrase=key, kid=probe.RECEIVER)
        assert not probe.verified(changed, packet, ROUTE, key)
