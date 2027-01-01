"""Preview one workload against fresh, declared capacity. Never reserve or dispatch."""

import argparse
import http.client
import json
import sys
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

import yaml

from pmoves.services.node_registry.storage import DEFAULT_STALE_THRESHOLD_SECONDS
from pmoves.services.resource_detector.models import WorkRequest
from pmoves.services.resource_detector.telemetry import validated
from pmoves.tools.node_identity import canonical_node, load_vocabulary

ROOT = Path(__file__).resolve().parents[2]


def get_local(path: str) -> dict:
    """Read bounded loopback responses only; never follow redirects or print host fields."""
    conn = http.client.HTTPConnection('127.0.0.1', 8115, timeout=1)
    try:
        conn.request('GET', path)
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError('registry unavailable')
        body = reply.read(524289)
        if len(body) > 524288:
            raise ValueError('registry response too large')
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError('invalid registry response')
        return data
    finally:
        conn.close()


def assess(row: dict, request: WorkRequest | None, now: datetime) -> str:
    """Check one lease and per-device headroom, not a sum of fleet resources."""
    if row.get('status') != 'online' or row.get('is_draining') is not False or row.get('is_online') is not True:
        return 'held: busy, draining or state unknown'
    # A heartbeat can renew presence without refreshing a GPU budget.
    for field in ('last_heartbeat', 'capacity_timestamp'):
        try:
            stamp = datetime.fromisoformat(row[field])
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if not 0 <= (now - stamp).total_seconds() <= DEFAULT_STALE_THRESHOLD_SECONDS:
                return 'held: expired or future ' + field
        except (KeyError, ValueError, TypeError):
            return 'held: missing ' + field
    observation = validated(row.get('capacity_preview'), int(now.timestamp()), DEFAULT_STALE_THRESHOLD_SECONDS)
    if observation and not row.get('available_memory_mb'):
        load = observation['orin_gpu_load']
        gpu = 'unknown' if load is None else f'{load / 10:g}%'
        ram = observation['available_memory_mb']
        reason = 'no resource lease'
        if request and ram < request.required_ram_mb:
            reason = 'below requested memory'
        return (f'held: {reason}; observed {ram} MiB available, '
                f"~{observation['idle_cpu_estimate']} idle threads, Orin GPU load {gpu}")
    fields = ('available_cpu_slots', 'available_memory_mb', 'available_gpu_slots', 'available_vram_mb')
    amounts = [row.get(key) for key in fields]
    if any(type(v) is not int or v < 0 for v in amounts) or not amounts[1]:
        return 'held: capacity unknown'
    if not request:
        return f'fresh: {amounts[1]} MiB free, CPU slots {amounts[0]}, GPU slots {amounts[2]}'
    if request.min_tier is not None:
        return 'held: tier constraint needs allocator verification'
    ram = request.required_ram_mb
    if request.required_gpu_slots or request.required_vram_mb:
        # Unified-memory workflows must supply a measured combined high-water mark.
        memory = request.metadata.get('memory_layout')
        if memory == 'unified':
            if not request.required_gpu_slots or request.required_vram_mb:
                return 'held: use combined peak RAM and GPU slots for unified memory'
        elif memory != 'discrete' or not request.required_gpu_slots or not request.required_vram_mb:
            return 'held: GPU memory layout or budget unknown'
    required = (request.required_cpu_slots, ram, request.required_gpu_slots, request.required_vram_mb)
    if any(have < need for have, need in zip(amounts, required)):
        return 'held: insufficient headroom'
    if request.required_vram_mb:
        # /nodes reports only aggregate free VRAM. Even one free slot on a
        # multi-GPU host cannot tell us which device owns that headroom.
        count, total = row.get('gpu_count'), row.get('total_gpu_vram_mb')
        if (type(count) is not int or count != 1 or amounts[2] != 1
                or type(total) is not int or amounts[3] > total):
            return 'held: per-device VRAM not verified'
    return 'budget fit only: verify memory layout, workflow, runtime and local consent'


def preview(request: WorkRequest | None = None) -> list[str]:
    """Join the existing registry to declared identities; aliases never count twice."""
    try:
        if get_local('/healthz').get('status') != 'healthy':
            raise ValueError('unhealthy registry')
        rows = get_local('/nodes?online_only=true')['nodes']
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError('invalid node list')
        vocab = load_vocabulary()
        policy = yaml.safe_load((ROOT / 'pmoves/config/operator_nodes.yaml').read_text(encoding='utf-8'))['nodes']
        ids = [canonical_node(r.get('node_id'), vocab) for r in rows]
        counts = Counter(ids)
        lines = []
        now = datetime.now(timezone.utc)
        for key, row in zip(ids, rows):
            if not key:
                continue
            declared = [entry for entry in policy if entry['node_id'] == key]
            if counts[key] != 1 or len(declared) != 1:
                decision = 'held: ambiguous or undeclared placement'
            elif declared[0].get('schedulable', True) is not True:
                decision = 'held: scheduling disabled'
            else:
                decision = assess(row, request, now)
            lines.append(f'{key}: {decision}')
        if counts[None]:
            lines.append(f'{counts[None]} unbound registry records held')
        return sorted(set(lines)) or ['No fresh registry records; remote capacity unknown.']
    except (OSError, ValueError, TypeError, AttributeError, KeyError, http.client.HTTPException, yaml.YAMLError):
        return ['Local registry unavailable or incomplete; remote capacity unknown.']


def main() -> None:
    """Accept an optional measured WorkRequest JSON on stdin, not executable jobs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', action='store_true', help='read a single WorkRequest from stdin')
    args = parser.parse_args()
    request = None
    if args.request:
        try:
            request = WorkRequest(**json.load(sys.stdin))
            if not isinstance(request.metadata, dict) or any(type(value) is not int for value in (
                    request.required_cpu_slots, request.required_ram_mb,
                    request.required_gpu_slots, request.required_vram_mb)):
                raise ValueError
        except (ValueError, TypeError):
            parser.error('Expected a WorkRequest with integer budgets and metadata object')
    print('Read-only mesh preview · no reservation or dispatch', *preview(request), sep='\n')


if __name__ == '__main__':
    main()
