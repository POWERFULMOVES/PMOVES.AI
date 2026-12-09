"""flute-gateway/main.py must import cleanly whatever NATS_URL holds.

main.py redacts NATS_URL at IMPORT time (``NATS_URL_REDACTED = ...``). The old
``_redact_url_password`` called ``urlsplit(...).port`` outside its try, so a
password with an unescaped ``/`` or a non-numeric port raised ValueError and the
service could not start at all. It now uses services.common.nats_client's
fail-closed redact_url.

Runs the import in a subprocess: main.py registers Prometheus collectors in the
global registry, so importing it a second time in-process (other tests in this
directory already import ``main``) would fail for an unrelated reason.
Credentials are fake.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_FLUTE_DIR = Path(__file__).resolve().parents[1]
_PMOVES_DIR = _FLUTE_DIR.parents[1]

_PROBE = (
    "import main\n"
    "print('REDACTED=' + repr(main.NATS_URL_REDACTED))\n"
)


@pytest.mark.parametrize(
    "nats_url",
    [
        "nats://svc-user:pa/ss@nats:4222",      # unescaped '/' -> ValueError before the fix
        "nats://svc-user:s3cr3t@nats:notaport",  # bad port -> ValueError before the fix
        "svc-user:s3cr3t@nats:4222",            # scheme-less (nats-py authenticates with it)
        "nats://s3cr3t-token@nats:4222",        # token-only (username was kept before the fix)
    ],
)
def test_main_imports_and_redacts_with_hostile_nats_url(nats_url):
    env = dict(os.environ)
    env["NATS_URL"] = nats_url
    env.pop("NATS_URL_FILE", None)
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(_FLUTE_DIR), str(_PMOVES_DIR), env.get("PYTHONPATH", "")) if p
    )
    env.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-key")
    env.setdefault("FLUTE_API_KEY", "test-api-key")
    proc = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=str(_FLUTE_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, f"main.py failed to import with NATS_URL={nats_url!r}:\n{proc.stderr[-2000:]}"
    line = next(ln for ln in proc.stdout.splitlines() if ln.startswith("REDACTED="))
    redacted = line[len("REDACTED="):]
    for secret in ("s3cr3t", "pa/ss", "svc-user"):
        assert secret not in redacted, (nats_url, redacted)
        # ...and nowhere else the import wrote to (logs, warnings).
        assert secret not in proc.stdout + proc.stderr, (nats_url, secret)
    assert "@" not in redacted, (nats_url, redacted)
