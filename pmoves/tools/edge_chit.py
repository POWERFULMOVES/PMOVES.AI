"""Persistent synthetic CGP exchange. Only public pins and signed data leave the roles."""

import asyncio
from contextlib import closing
from hashlib import sha256
from itertools import combinations
import json
from math import dist
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pmoves.tools.chit_common import canon

DATA = Path('/data')
STREAM = 'EDGE_CHIT_V1'
PREFIX = 'sandbox.chit.v1.'
LIMIT = 4 * 1024 * 1024


def digest(body: dict) -> str:
    """Hash the canonical payload used by both roles."""
    return sha256(canon(body)).hexdigest()


def packet(event: str, revision: int = 0) -> dict:
    """Create a known clip with one related pair and two negative controls."""
    if not re.fullmatch('[0-9a-f]{32}', event):
        raise ValueError('Invalid event')
    source = {'click': 'audio', 'flash': 'video', 'distant': 'video', 'late': 'video'}
    ref = digest(source)
    points = [dict(id=name, modality=source[name], source_ref='sha256:' + ref,
                   x=x, y=y, t_start=start, t_end=start + 2)
              for name, x, y, start in [('click', 0, 0, 1), ('flash', 3, 4, 2),
                                        ('distant', 6, 0, 1), ('late', 1, 0, 3)]]
    group = dict(id='clip-av', points=points)
    return dict(spec='chit.cgp.v1.0', meta=dict(event=event, subject=PREFIX + event + '.cgp',
                revision=revision, source=source, sha256=ref),
                super_nodes=[dict(id='fixture', constellations=[group])])


def relationships(points: list[dict]) -> list[dict]:
    """Find cross-modal neighbors with overlapping intervals and common provenance."""
    links = []
    for a, b in combinations(points, 2):
        if a['source_ref'] != b['source_ref'] or a['modality'] == b['modality']:
            continue
        overlap = min(a['t_end'], b['t_end']) - max(a['t_start'], b['t_start'])
        distance = dist((a['x'], a['y']), (b['x'], b['y']))
        if overlap > 0 and distance <= 5:
            links.append(dict(pair=[a['id'], b['id']], distance=distance, overlap=overlap))
    return links


def identity(create: bool = False) -> Ed25519PrivateKey:
    """Load only this role's sandbox identity, creating it exclusively on initialization."""
    path = DATA / 'synthetic.ed25519'
    if create and not path.exists():
        key = Ed25519PrivateKey.generate()
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as out:
            out.write(key.private_bytes_raw())
    return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def signed(body: dict, key: Ed25519PrivateKey) -> dict:
    """Use a sandbox detached signature, not a fleet CGP sig block."""
    return dict(body=body, ed25519=key.sign(canon(body)).hex())


def checked(envelope: dict, pin: str) -> dict:
    """Authenticate an envelope against an external public pin."""
    if set(envelope) != {'body', 'ed25519'}:
        raise ValueError('Unexpected envelope')
    signature = bytes.fromhex(envelope['ed25519'])
    if signature.hex() != envelope['ed25519']:
        raise ValueError('Noncanonical signature')
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(pin)).verify(signature, canon(envelope['body']))
    return envelope['body']


def receipt(envelope: dict, event: str, source: str) -> dict:
    """Validate synthetic evidence and derive receipt fields independently of the sender."""
    body = checked(envelope, source)
    if not any(canon(body) == canon(packet(event, rev)) for rev in (0, 1)):
        raise ValueError('Evidence mismatch')
    group = body['super_nodes'][0]['constellations'][0]
    return dict(spec='sandbox.chit.receipt.v1', event=event, result='accepted',
                subject=PREFIX + event + '.receipt', packet_sha256=digest(envelope),
                constellation=group['id'], source=body['meta']['sha256'],
                links=relationships(group['points']))


def verify(bundle: dict, event: str, source: str, observer: str) -> None:
    """Recompute evidence, links and receipt bindings using two distinct pinned keys."""
    if set(bundle) != {'packet', 'receipt'} or bytes.fromhex(source) == bytes.fromhex(observer):
        raise ValueError('Invalid bundle or role separation')
    expected = receipt(bundle['packet'], event, source)
    if canon(checked(bundle['receipt'], observer)) != canon(expected):
        raise ValueError('Receipt mismatch')


def journal(path: Path) -> sqlite3.Connection:
    """Bound the main database to 8 MiB; fail rather than evict replay records."""
    db = sqlite3.connect(path)
    db.executescript('''
        PRAGMA max_page_count=2048;
        CREATE TABLE IF NOT EXISTS history (
            event TEXT PRIMARY KEY, digest TEXT UNIQUE, source TEXT, constellation TEXT, bundle BLOB);
        CREATE INDEX IF NOT EXISTS by_source ON history(source);
        CREATE INDEX IF NOT EXISTS by_group ON history(constellation);
    ''')
    return db


def accept(db, envelope: dict, event: str, source: str, key: Ed25519PrivateKey) -> tuple:
    """Commit the original and receipt together, never replacing the first event."""
    body = receipt(envelope, event, source)
    with db:
        db.execute('BEGIN IMMEDIATE')
        old = db.execute('SELECT digest, bundle FROM history WHERE event=?', (event,)).fetchone()
        if old:
            if old[0] != body['packet_sha256']:
                return 'conflict', None
            return 'duplicate', json.loads(old[1])
        bundle = dict(packet=envelope, receipt=signed(body, key))
        db.execute('INSERT INTO history VALUES (?,?,?,?,?)',
                   (event, body['packet_sha256'], body['source'], body['constellation'], canon(bundle)))
        return 'accepted', bundle


async def exchange(action: str, event: str, source: str, observer: str) -> None:
    """Read retained subjects by event, including after broker recreation."""
    import nats
    from nats.js.api import StorageType
    from nats.js.errors import NotFoundError

    nc = await nats.connect('nats://127.0.0.1:4222', allow_reconnect=False, connect_timeout=2)
    try:
        js = nc.jetstream(timeout=3)
        try:
            info = await js.stream_info(STREAM)
        except NotFoundError:
            if action == 'status':
                print('No persistent stream; run edge-chit-check')
                return
            if action != 'send':
                raise
            info = await js.add_stream(name=STREAM, subjects=[PREFIX + '>'], max_bytes=LIMIT,
                                       max_msg_size=8192, storage=StorageType.FILE)
        if (info.config.subjects != [PREFIX + '>'] or info.config.storage != StorageType.FILE
                or info.config.max_bytes != LIMIT):
            raise RuntimeError('Unexpected sandbox stream')
        if action == 'status':
            with closing(journal(DATA / 'journal.db')) as db:
                count, = db.execute('SELECT count(*) FROM history').fetchone()
            print(f'events={count} db_bytes={(DATA / "journal.db").stat().st_size} '
                  f'messages={info.state.messages} stream_bytes={info.state.bytes}')
            return
        key = identity()
        original = packet(event)
        subject = original['meta']['subject']
        route = PREFIX + event + '.receipt'
        if action == 'send':
            await js.publish(subject, canon(signed(original, key)), stream=STREAM)
            await js.publish(subject + '.revision', canon(signed(packet(event, 1), key)), stream=STREAM)
            return
        if action == 'confirm':
            reply = json.loads((await js.get_last_msg(STREAM, route)).data)
            verify(dict(packet=signed(original, key), receipt=reply), event, source, observer)
            print(f'Confirmed {event}: {reply["body"]["links"]}')
            return
        incoming = json.loads((await js.get_last_msg(STREAM, subject)).data)
        revision = json.loads((await js.get_last_msg(STREAM, subject + '.revision')).data)
        with closing(journal(DATA / 'journal.db')) as db:
            result, bundle = accept(db, incoming, event, source, key)
            if result != {'receive': 'accepted', 'recover': 'duplicate'}[action]:
                raise RuntimeError('Replay state mismatch')
            if accept(db, revision, event, source, key)[0] != 'conflict':
                raise RuntimeError('Conflicting revision not blocked')
        verify(bundle, event, source, observer)
        if action == 'recover' and (await js.get_last_msg(STREAM, route)).data != canon(bundle['receipt']):
            raise RuntimeError('Retained receipt mismatch')
        await js.publish(route, canon(bundle['receipt']), stream=STREAM)
        print(f'{result}; signed conflict blocked')
    finally:
        await nc.close()


def main(action: str, *args: str) -> None:
    """Keep offline verification independent of Docker, NATS and private keys."""
    if action in ('verify', 'explore'):
        directory = Path(args[0])
        bundle = json.loads(Path(args[1]).read_bytes())
        event = bundle['packet']['body']['meta']['event']
        pins = [(directory / role).read_text(encoding='utf-8').strip() for role in ('source', 'observer')]
        verify(bundle, event, *pins)
        print('Offline signatures, evidence and links verified:', event)
        if action == 'explore':
            from html import escape
            from string import Template
            template = Path(__file__).with_name('edge_chit.html').read_text(encoding='utf-8')
            body = bundle['receipt']['body']
            points = bundle['packet']['body']['super_nodes'][0]['constellations'][0]['points']
            rows = ''.join(f'<tr><th>{p["id"]}</th><td>{p["modality"]}</td>'
                           f'<td>{p["t_start"]}–{p["t_end"]}</td><td>{p["x"]}, {p["y"]}</td></tr>'
                           for p in points)
            links = ''.join(f'<li>{a} ↔ {b} · distance {link["distance"]} · overlap {link["overlap"]} s</li>'
                            for link in body['links'] for a, b in [link['pair']])
            page = Template(template).substitute(event=event, rows=rows, links=links,
                                                source=body['source'], group=body['constellation'],
                                                bundle=escape(json.dumps(bundle, indent=2)))
            (directory / 'evidence.html').write_text(page, encoding='utf-8')
            print((directory / 'evidence.html').resolve())
        return
    if {name for _, name in socket.if_nameindex()} != {'lo'}:
        raise SystemExit('Loopback-only sandbox required')
    if action == 'pin':
        print(identity(create=True).public_key().public_bytes_raw().hex())
    elif action in ('export', 'lookup'):
        with closing(journal(DATA / 'journal.db')) as db:
            query = 'SELECT bundle FROM history'
            if args[0]:
                query += ' WHERE event=:q OR digest=:q OR source=:q OR constellation=:q'
            rows = db.execute(query + ' ORDER BY rowid DESC LIMIT 25', {'q': args[0]})
            for raw, in rows:
                if action == 'export':
                    print(raw.decode())
                    return
                print(json.dumps(json.loads(raw)['receipt']['body']))
            if action == 'export':
                raise SystemExit('No matching event')
    else:
        asyncio.run(exchange(action, *args))


if __name__ == '__main__':
    main(*sys.argv[1:])
