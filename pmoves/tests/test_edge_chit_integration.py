"""Test sandbox locking and offline evidence export without container operations."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pmoves.tools import edge_chit as edge
from pmoves.tools.bash_resolver import resolve_bash

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux sandbox requires flock')
def test_reset_lock(tmp_path):
    """Never invoke Compose or archive pins while another role holds the lock."""
    import fcntl

    out = tmp_path / 'out'
    (out / 'edge-chit').mkdir(parents=True)
    with (out / 'edge-chit.lock').open('w', encoding='utf-8') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = subprocess.run(
            [resolve_bash(), ROOT / 'tools/edge-chit.sh', 'reset', 'false'], cwd=tmp_path,
            env={**os.environ, 'CONFIRM': 'RESET-SANDBOX'}, capture_output=True,
        )
    assert result.returncode and b'already running' in result.stderr
    assert (out / 'edge-chit').is_dir()


def test_history_export(tmp_path, monkeypatch, capsys):
    """Verify the historical record and render the offline view without Docker."""
    from contextlib import closing

    monkeypatch.setattr(edge, 'DATA', tmp_path)
    monkeypatch.setattr(edge.socket, 'if_nameindex', lambda: [(1, 'lo')])
    source, observer = edge.Ed25519PrivateKey.generate(), edge.Ed25519PrivateKey.generate()
    for role, key in [('source', source), ('observer', observer)]:
        (tmp_path / role).write_text(key.public_key().public_bytes_raw().hex(), encoding='utf-8')
    event = 'a' * 32
    with closing(edge.journal(tmp_path / 'journal.db')) as db:
        for name in (event, 'b' * 32):
            packet = edge.signed(edge.packet(name), source)
            edge.accept(db, packet, name, (tmp_path / 'source').read_text(encoding='utf-8'), observer)
    edge.main('export', event)
    bundle = tmp_path / 'bundle.json'
    bundle.write_text(capsys.readouterr().out, encoding='utf-8')
    edge.main('explore', str(tmp_path), str(bundle))
    body = json.loads(bundle.read_text(encoding='utf-8'))['receipt']['body']
    assert body['links'] == [{'pair': ['click', 'flash'], 'distance': 5, 'overlap': 1}]
    assert event in (tmp_path / 'evidence.html').read_text(encoding='utf-8')
