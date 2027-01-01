"""Disposable CHIT round trip inside the loopback-only edge sandbox."""

import asyncio
from contextlib import asynccontextmanager, closing
from hashlib import sha256
import json
from pathlib import Path
import secrets
import socket
import sqlite3
from tempfile import TemporaryDirectory
import uuid

from pmoves.tools.chit_common import canon
from pmoves.tools.chit_security import sign_cgp, verify_cgp

SENDER = 'sandbox-source'
RECEIVER = 'sandbox-receiver'


def fixture(subject: str, event: str) -> dict:
    """Link two observations by source digest and shared segment."""
    source = {'audio': 'synthetic click', 'video': 'synthetic flash'}
    digest = sha256(canon(source)).hexdigest()
    points = [dict(id=mod, modality=mod, text=text, source_ref='sha256:' + digest,
                   t_start=1, t_end=2, x=i, y=0)
              for i, (mod, text) in enumerate(source.items())]
    group = dict(id='segment-1', points=points)
    return dict(spec='chit.cgp.v1.0', summary='Synthetic co-occurrence',
                meta=dict(subject=subject, event=event, source=source, sha256=digest),
                super_nodes=[dict(id='clip', constellations=[group])])


def authenticated(doc: dict, kid: str, key: str) -> bool:
    """Pin the role and algorithm as well as checking the MAC."""
    sig = doc.get('sig')
    return (isinstance(sig, dict) and sig.get('kid') == kid
            and sig.get('alg') == 'HMAC-SHA256' and verify_cgp(doc, passphrase=key))


def record(path: Path, packet: dict, subject: str, event: str, key: str) -> str:
    """Validate the known synthetic evidence before committing one effect per event."""
    if not authenticated(packet, SENDER, key):
        return 'invalid'
    expected = fixture(subject, event)
    expected['summary'] = packet.get('summary')
    body = {k: v for k, v in packet.items() if k != 'sig'}
    if not isinstance(body.get('summary'), str) or canon(body) != canon(expected):
        return 'invalid'
    digest = sha256(canon(packet)).hexdigest()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS accepted (event TEXT PRIMARY KEY, digest TEXT)')
        if db.execute('INSERT OR IGNORE INTO accepted VALUES (?, ?)', (event, digest)).rowcount:
            return 'accepted'
        prior, = db.execute('SELECT digest FROM accepted WHERE event = ?', (event,)).fetchone()
        return 'duplicate' if prior == digest else 'conflict'


def receipt(packet: dict, route: str) -> dict:
    """Sandbox-only acknowledgement of a committed signed packet."""
    return dict(spec='sandbox.receipt.v1', subject=route, result='accepted',
                event=packet['meta']['event'], source_subject=packet['meta']['subject'],
                packet_sha256=sha256(canon(packet)).hexdigest())


def verified(reply: dict, packet: dict, route: str, key: str) -> bool:
    """Check all receipt bindings against the sender's original packet."""
    return (authenticated(reply, RECEIVER, key)
            and {k: v for k, v in reply.items() if k != 'sig'} == receipt(packet, route))


@asynccontextmanager
async def connect():
    """Never connect from a networked namespace."""
    if {name for _, name in socket.if_nameindex()} != {'lo'}:
        raise SystemExit('Refusing to probe outside the loopback-only sandbox')
    import nats
    client = await nats.connect('nats://127.0.0.1:4222', allow_reconnect=False, connect_timeout=2)
    try:
        yield client
    finally:
        await client.close()


async def exercise(sender, stream: str, subject: str, event: str, path: Path) -> None:
    """Disconnect before publish and again after commit but before acknowledgement."""
    from nats.js.api import ConsumerConfig

    source_key, receiver_key = secrets.token_hex(32), secrets.token_hex(32)
    packet = sign_cgp(fixture(subject, event), passphrase=source_key, kid=SENDER)
    route = f'sandbox.{event}.receipt.v1'
    replies = await sender.subscribe(route)
    durable = 'observer'
    async with connect() as receiver:
        await receiver.jetstream().pull_subscribe(
            subject, durable=durable, stream=stream, config=ConsumerConfig(ack_wait=1))
    js = sender.jetstream()
    ack = await js.publish(subject, canon(packet), stream=stream)
    async with connect() as receiver:
        sub = await receiver.jetstream().pull_subscribe_bind(stream=stream, durable=durable)
        msg, = await sub.fetch(1, timeout=3)
        if msg.subject != subject or msg.metadata.sequence.stream != ack.seq:
            raise RuntimeError('Offline delivery mismatch')
        if record(path, json.loads(msg.data), subject, event, source_key) != 'accepted':
            raise RuntimeError('First delivery rejected')
        # Deliberately lose the ACK. Both the connection and SQLite handle close.

    async with connect() as receiver:
        sub = await receiver.jetstream().pull_subscribe_bind(stream=stream, durable=durable)
        msg, = await sub.fetch(1, timeout=4)
        if msg.metadata.num_delivered < 2 or msg.metadata.sequence.stream != ack.seq:
            raise RuntimeError('Expected broker redelivery')
        recovered = json.loads(msg.data)
        if record(path, recovered, msg.subject, event, source_key) != 'duplicate':
            raise RuntimeError('Lost-ACK recovery failed')
        await msg.ack_sync()
        reply = sign_cgp(receipt(recovered, route), passphrase=receiver_key, kid=RECEIVER)
        await receiver.publish(route, canon(reply))
        response = await replies.next_msg(timeout=2)
        if not verified(json.loads(response.data), packet, response.subject, receiver_key):
            raise RuntimeError('Receipt verification failed')

        conflict = sign_cgp(dict(packet, summary='Revised'), passphrase=source_key, kid=SENDER)
        altered = json.loads(canon(packet))
        altered['meta']['source']['video'] = 'altered'
        for candidate, expected in [(packet, 'duplicate'), (conflict, 'conflict'), (altered, 'invalid')]:
            sent = await js.publish(subject, canon(candidate), stream=stream)
            msg, = await sub.fetch(1, timeout=3)
            result = record(path, json.loads(msg.data), msg.subject, event, source_key)
            if msg.metadata.sequence.stream != sent.seq or result != expected:
                raise RuntimeError(f'Expected {expected}, got {result}')
            await msg.ack_sync()
    with closing(sqlite3.connect(path)) as db:
        if db.execute('SELECT * FROM accepted').fetchall() != [(event, sha256(canon(packet)).hexdigest())]:
            raise RuntimeError('Unexpected journal contents')


async def check() -> None:
    """Scope the stream, consumer and journal to a single bounded rehearsal."""
    from nats.js.api import StorageType
    from nats.js.errors import NotFoundError

    event = uuid.uuid4().hex
    stream = 'EDGE_' + event
    subject = f'sandbox.{event}.geometry.cgp.v1'
    async with connect() as sender:
        js = sender.jetstream()
        try:
            await js.stream_info(stream)
        except NotFoundError:
            pass
        else:
            raise RuntimeError('Stream already exists')
        await js.add_stream(name=stream, subjects=[subject], max_age=60,
                            max_bytes=65536, storage=StorageType.FILE)
        try:
            with TemporaryDirectory(dir='/tmp') as tmp:
                await asyncio.wait_for(exercise(sender, stream, subject, event, Path(tmp) / 'events.db'), 20)
        finally:
            if not await js.delete_stream(stream):
                raise RuntimeError('Stream cleanup failed')
    print('CHIT OK: 2 linked points; offline delivery; lost ACK recovered; verified receipt; '
          'replay, conflict and tamper blocked; 1 journal entry; stream removed')


if __name__ == '__main__':
    asyncio.run(check())
