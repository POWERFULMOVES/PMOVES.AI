#!/usr/bin/env python3
"""Ask a built Agent Zero image whether a presets.yaml is in A0's canonical form.

Opt-in, needs docker and a local image. It runs the image's OWN code -- the
``_normalize_preset_collection`` + ``clean_presets_for_file`` pair that A0's
startup migration uses to decide whether to rewrite presets.yaml
(``plugins/_model_config/extensions/python/startup_migration/
_10_migrate_model_config.py:120-129``) -- on the file you pass, inside a
throwaway container with ``--network none`` as the runtime uid. Nothing on the
host is written; the file is mounted read-only and staged inside the
container's own layer.

Canonical means A0 would NOT rewrite the file at startup (for this reason;
a config.json selecting a missing preset is a separate trigger).

Exit codes (PMOVES doctrine): 0 canonical, 1 not canonical (fields A0 would
drop are listed), 3 could not measure (no docker, no image, probe error).

Usage:
  python tools/models/a0_presets_canonical_probe.py --presets PATH [--image IMG]

Typical: generate to a scratch path first, then probe it, e.g.
  make -C pmoves a0-model-sync A0_SYNC_OUT=/tmp/x/presets.yaml
  python pmoves/tools/models/a0_presets_canonical_probe.py --presets /tmp/x/presets.yaml
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_IMAGE = "pmoves-agent-zero:latest"

PROBE = r'''
import json, os, shutil, sys
sys.path.insert(0, "/git/agent-zero")
os.chdir("/git/agent-zero")
target = os.path.join("/git/agent-zero", "usr", "plugins", "_model_config", "presets.yaml")
os.makedirs(os.path.dirname(target), exist_ok=True)
shutil.copyfile("/probe/in.yaml", target)
from helpers import files, yaml as yh
from plugins._model_config.helpers import model_config as mc
from plugins._model_config.extensions.python.startup_migration._10_migrate_model_config import MigrateModelConfig
saved = yh.loads(files.read_file(mc._get_presets_path()))
m = MigrateModelConfig.__new__(MigrateModelConfig)
canon = mc.clean_presets_for_file(m._normalize_preset_collection(mc.get_presets()))
diffs = []
for s, c in zip(saved or [], canon):
    for slot in ("chat", "utility", "embedding", "vision"):
        a, b = (s or {}).get(slot), c.get(slot)
        if a != b:
            diffs.append({"preset": s.get("name"), "slot": slot,
                          "dropped": sorted(set(a or {}) - set(b or {}))})
print("PROBE-RESULT " + json.dumps({"canonical": saved == canon, "saved": len(saved or []),
                                    "canonical_len": len(canon), "diffs": diffs}))
'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--presets", required=True, help="presets.yaml to probe")
    ap.add_argument("--image", default=DEFAULT_IMAGE, help=f"A0 image (default {DEFAULT_IMAGE})")
    args = ap.parse_args()

    presets = Path(args.presets)
    if not presets.is_file():
        print(f"COULD-NOT-MEASURE: {presets} is not a file", file=sys.stderr)
        return 3
    if not shutil.which("docker"):
        print("COULD-NOT-MEASURE: docker not on PATH", file=sys.stderr)
        return 3
    have = subprocess.run(["docker", "image", "inspect", args.image],
                          capture_output=True, text=True)
    if have.returncode != 0:
        print(f"COULD-NOT-MEASURE: image {args.image} not present locally", file=sys.stderr)
        return 3

    with tempfile.TemporaryDirectory(prefix="a0-canon-probe-") as tmp:
        work = Path(tmp)
        (work / "probe.py").write_text(PROBE, encoding="utf-8")
        shutil.copyfile(presets, work / "in.yaml")
        work.chmod(0o755)
        for f in work.iterdir():
            f.chmod(0o644)
        run = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--user", "65532",
             "--entrypoint", "/opt/venv-a0/bin/python",
             "-v", f"{work}:/probe:ro", args.image, "/probe/probe.py"],
            capture_output=True, text=True,
        )
    line = next((ln for ln in run.stdout.splitlines() if ln.startswith("PROBE-RESULT ")), None)
    if run.returncode != 0 or line is None:
        tail = "\n".join((run.stderr or run.stdout).splitlines()[-8:])
        print(f"COULD-NOT-MEASURE: probe exited {run.returncode}\n{tail}", file=sys.stderr)
        return 3
    result = json.loads(line[len("PROBE-RESULT "):])
    print(json.dumps({"image": args.image, "presets": str(presets), **result}, indent=2))
    return 0 if result["canonical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
