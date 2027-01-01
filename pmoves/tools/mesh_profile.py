"""Inventory tracked Creator and Flute sources and observe a local workload window."""

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

from pmoves.services.resource_detector.telemetry import sample

ROOT = Path(__file__).resolve().parents[2]


def inventory() -> dict[str, dict]:
    """Read Git objects, not workflow prompts, API payloads or user configuration."""
    paths = ('pmoves/creator/workflows', 'pmoves/tools/comfyui/workflows',
             'pmoves/services/flute-gateway/providers')
    tree = subprocess.run(['git', 'ls-tree', '-rz', 'HEAD', '--', *paths], cwd=ROOT,
                          capture_output=True, timeout=5, check=True)
    sources = {}
    for entry in tree.stdout.decode().split('\0'):
        if not entry.startswith('100644 blob '):
            continue
        meta, name = entry.split('\t', 1)
        path = Path(name)
        if str(path.parent) not in paths:
            continue
        if str(path.parent) == paths[-1]:
            if path.suffix != '.py' or path.stem in ('base', '__init__'):
                continue
            kind = 'flute'
        elif path.suffix == '.json':
            kind = 'creator'
        else:
            continue
        sources[f'{kind}/{path.stem}'] = {'source': name, 'git_blob': meta.split()[-1]}
    return sources


def observe(seconds: int) -> dict:
    """Sample host pressure without starting a job or claiming process attribution."""
    start = time.monotonic()
    first = sample()
    readings = [first]
    while (remaining := seconds - (time.monotonic() - start)) > 0:
        time.sleep(min(0.5, remaining))
        readings.append(sample())
    floor = min(row['available_memory_mb'] for row in readings)
    gpu = [row['orin_gpu_load'] for row in readings if row['orin_gpu_load'] is not None]
    return {'sample_count': len(readings), 'elapsed_s': round(time.monotonic() - start, 2),
            'baseline': first, 'min_available_mb': floor,
            'observed_drop_mb': first['available_memory_mb'] - floor,
            'max_orin_gpu_load_per_mille': max(gpu, default=None),
            'scope': 'host pressure only; not a workflow peak, slot offer or dispatch grant'}


def main() -> None:
    """Produce a read-only local profile or tagged observation without writing a database."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', action='store_true')
    parser.add_argument('--workflow')
    parser.add_argument('--seconds', type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.seconds <= 3600:
        parser.error('Window must be 0–3600 seconds')
    if args.inventory or args.workflow:
        sources = inventory()
        if args.inventory:
            print(json.dumps(sources, indent=2, sort_keys=True))
            return
        if args.workflow not in sources:
            parser.error('Select a tracked ID from --inventory')
    try:
        result = observe(args.seconds)
    except (OSError, AttributeError, KeyError, ValueError):
        parser.error('Host counters unavailable; no fallback estimates')
    if args.workflow:
        result['operator_label'] = args.workflow
        result['reference'] = sources[args.workflow]
    result['checkout_disk_free_gib'] = shutil.disk_usage(ROOT).free // (1024 ** 3)
    result['tools_on_path'] = {k: shutil.which(k) is not None for k in ('docker', 'tailscale', 'brv')}
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
