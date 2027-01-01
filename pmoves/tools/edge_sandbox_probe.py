"""Run inside the isolated registry only. Announce a synthetic observation, not a lease."""

import asyncio
import json
import socket
import time
import uuid


async def check() -> None:
    """Prove the isolated NATS-to-HTTP path with a fresh unique fixture."""
    if {name for _, name in socket.if_nameindex()} != {'lo'}:
        raise SystemExit('Refusing to probe outside the loopback-only sandbox')

    import aiohttp
    import nats
    from pmoves.services.node_registry.registry import SUBJECTS

    node = 'fixture-' + uuid.uuid4().hex
    now = int(time.time())
    observation = dict(observed_at=now, memory_mb=1024, available_memory_mb=512,
                       cpu_threads=2, idle_cpu_estimate=1, orin_gpu_load=None)
    payload = dict(node_id=node, ts=now, capacity_preview=observation)
    base = 'http://127.0.0.1:8115'
    async with aiohttp.ClientSession(raise_for_status=True) as session:
        async with session.get(base + '/healthz') as response:
            if (await response.json())['status'] != 'healthy':
                raise SystemExit('Registry not healthy')
        nc = await nats.connect('nats://127.0.0.1:4222', allow_reconnect=False)
        try:
            await nc.publish(SUBJECTS['announce_v2'], json.dumps(payload).encode())
            await nc.flush(timeout=2)
        finally:
            await nc.close()
        for _ in range(20):
            async with session.get(base + '/nodes') as response:
                rows = (await response.json())['nodes']
            for row in rows:
                if row['node_id'] != node:
                    continue
                if row['capacity_preview'] != observation or any(row[k] != 0 for k in (
                        'available_cpu_slots', 'available_memory_mb', 'available_gpu_slots', 'available_vram_mb')):
                    raise SystemExit('Observation mismatch or unexpected resource lease')
                print('Sandbox OK: loopback only, registry healthy, v2 observation received, zero lease')
                return
            await asyncio.sleep(0.1)
    raise SystemExit('No matching announcement in sandbox registry')


if __name__ == '__main__':
    asyncio.run(asyncio.wait_for(check(), timeout=10))
