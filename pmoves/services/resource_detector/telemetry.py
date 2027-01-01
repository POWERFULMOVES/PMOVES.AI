"""Linux host observations for planning only; never add these to allocator slots."""

import math
import os
import re
import time
from pathlib import Path

GPU_LOAD = ('/sys/devices/platform/17000000.gpu/load',
            '/sys/devices/platform/bus@0/17000000.gpu/load')


def orin_load() -> int | None:
    """Orin integrated GPU load in per mille; no counter means unknown, not idle."""
    for path in GPU_LOAD:
        try:
            value = int(Path(path).read_text(encoding='utf-8'))
            if 0 <= value <= 1000:
                return value
        except (OSError, ValueError):
            continue
    return None


def sample() -> dict:
    """Use live kernel counters, never the hardware detector's fallback profile."""
    mem = dict(re.findall(r'^(MemTotal|MemAvailable):\s+(\d+) kB',
                          Path('/proc/meminfo').read_text(encoding='utf-8'), re.M))
    total = int(mem['MemTotal']) // 1024
    available = int(mem['MemAvailable']) // 1024
    cpus = len(os.sched_getaffinity(0))
    load = math.ceil(os.getloadavg()[0])
    if not 0 <= available <= total or total <= 0 or cpus <= 0 or load < 0:
        raise ValueError('invalid kernel counters')
    return {'observed_at': int(time.time()), 'memory_mb': total,
            'available_memory_mb': available, 'cpu_threads': cpus,
            'idle_cpu_estimate': max(0, cpus - load), 'orin_gpu_load': orin_load()}


def validated(data: object, now: int, ttl: int) -> dict | None:
    """Strip everything except bounded counters and reject expired or future samples."""
    keys = ('observed_at', 'memory_mb', 'available_memory_mb', 'cpu_threads', 'idle_cpu_estimate')
    if not isinstance(data, dict) or any(type(data.get(k)) is not int for k in keys):
        return None
    if not (0 <= now - data['observed_at'] <= ttl
            and 0 <= data['available_memory_mb'] <= data['memory_mb'] <= 2**30
            and data['memory_mb'] > 0 and 0 < data['cpu_threads'] <= 65536
            and 0 <= data['idle_cpu_estimate'] <= data['cpu_threads']):
        return None
    gpu = data.get('orin_gpu_load')
    if gpu is not None and (type(gpu) is not int or not 0 <= gpu <= 1000):
        return None
    return {**{key: data[key] for key in keys}, 'orin_gpu_load': gpu}
