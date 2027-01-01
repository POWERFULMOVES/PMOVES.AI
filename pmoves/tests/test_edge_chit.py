"""Offline controls for persistent synthetic geometry and public receipts."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator
import pytest

from pmoves.tools import edge_chit as edge

EVENT = 'b' * 32


def pin(key):
    """Return a public test pin."""
    return key.public_key().public_bytes_raw().hex()


def test_journal_reopen_and_verify(tmp_path):
    """Preserve the first receipt across process boundaries and signed conflicts."""
    source, observer = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    body = edge.packet(EVENT)
    schema = Path(__file__).parents[1] / 'contracts/schemas/geometry/cgp.v1.schema.json'
    Draft202012Validator(json.loads(schema.read_text(encoding='utf-8'))).validate(body)
    envelope = edge.signed(body, source)
    args = (EVENT, pin(source), observer)
    path = tmp_path / 'history.db'
    with closing(edge.journal(path)) as db:
        result, bundle = edge.accept(db, envelope, *args)
        assert result == 'accepted'
        assert db.execute('PRAGMA max_page_count').fetchone() == (2048,)
    with closing(edge.journal(path)) as db:
        other = edge.signed(edge.packet(EVENT, 1), source)
        assert edge.accept(db, other, *args) == ('conflict', None)
        assert edge.accept(db, envelope, *args) == ('duplicate', bundle)
        assert db.execute('SELECT count(*) FROM history').fetchone() == (1,)
    edge.verify(bundle, EVENT, pin(source), pin(observer))
    with pytest.raises(InvalidSignature):
        edge.verify(bundle, EVENT, pin(observer), pin(source))
    with pytest.raises(ValueError):
        edge.verify(bundle, EVENT, pin(source), pin(source))
    with pytest.raises(ValueError):
        edge.verify(bundle, 'a' * 32, pin(source), pin(observer))
    changed = deepcopy(bundle)
    changed['receipt']['body']['links'] = []
    with pytest.raises(InvalidSignature):
        edge.verify(changed, EVENT, pin(source), pin(observer))
    changed['receipt'] = edge.signed(changed['receipt']['body'], observer)
    with pytest.raises(ValueError):
        edge.verify(changed, EVENT, pin(source), pin(observer))
    body['meta']['source']['click'] = 'changed'
    with pytest.raises(ValueError):
        edge.receipt(edge.signed(body, source), EVENT, pin(source))


def test_links():
    """Exclude time boundary, distance, modality and provenance mismatches."""
    points = edge.packet(EVENT)['super_nodes'][0]['constellations'][0]['points']
    assert edge.relationships(points) == [dict(pair=['click', 'flash'], overlap=1, distance=5)]
    for field, value in [('source_ref', 'unrelated'), ('modality', 'audio'), ('x', 4), ('t_start', 3)]:
        assert edge.relationships([points[0], {**points[1], field: value}]) == []
