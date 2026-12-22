"""The Pattern B artifact must be sealed before it leaves the runner.

From 2026-05-26 (b99058d38) sync-secrets-local.yml uploaded env.cgp.json --
values only base16 hex, an encoding -- as an artifact on a PUBLIC repository,
so any signed-in account could download every prod secret, CHIT_PASSPHRASE
included. These tests drive the REAL workflow steps (extracted from the YAML
and run with bash in a sandbox workspace) and the REAL consumer script
(pull_chit_bundle.sh against a fake ``gh``), so each one fails on the old code
because of what the artifact contains or what the consumer installs -- not
because a helper symbol is missing. The crypto module is imported lazily for
that reason.

Only FAKE values are used. Nothing here contacts GitHub, reads env.shared, or
touches a real key.
"""

from __future__ import annotations

import binascii
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

from pmoves.tools.bash_resolver import resolve_bash  # never System32's WSL stub

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "sync-secrets-local.yml"
PULL = ROOT / "pmoves" / "scripts" / "pull_chit_bundle.sh"
TOOLS = ROOT / "pmoves" / "tools"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_SECRET = "sk-test-FAKE-provider-value-NOT-REAL-424242"
FAKE_PASSPHRASE = "fake-chit-passphrase-NOT-REAL-0000000000000"
FAKE_BUNDLE_KEY = "fake-bundle-key-for-tests-ONLY-not-real-0123456789"
WRONG_KEY = "a-different-fake-key-also-NOT-REAL-9876543210xx"
REPO = "POWERFULMOVES/PMOVES.AI"
RUN_ID = "500"
TARGET = "b850"
JOB = "sync-secrets"


# --------------------------------------------------------------------------
# harness: run the workflow's Pattern B steps for real
# --------------------------------------------------------------------------

def _steps():
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc["jobs"][JOB]["steps"]


def _upload_step():
    ups = [s for s in _steps() if str(s.get("uses", "")).startswith("actions/upload-artifact")]
    assert len(ups) == 1, "expected exactly one upload-artifact step"
    return ups[0]


def _resolve(value, secrets: dict) -> str:
    v = str(value)
    v = re.sub(r"\$\{\{\s*secrets\.([A-Za-z0-9_]+)\s*\}\}", lambda m: secrets.get(m.group(1), ""), v)
    v = re.sub(r"\$\{\{\s*vars\.[A-Za-z0-9_]+\s*\}\}", "", v)
    v = re.sub(r"\$\{\{\s*matrix\.target\s*\}\}", TARGET, v)
    v = re.sub(r"\$\{\{\s*github\.run_id\s*\}\}", RUN_ID, v)
    return v


def _read_outputs(path: Path) -> dict:
    out = {}
    if path.exists():
        for ln in path.read_text(encoding="utf-8").splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                out[k] = v  # last write wins, as in Actions
    return out


def _if_true(expr, outputs: dict) -> bool:
    if expr is None:
        return True
    m = re.fullmatch(r"\s*steps\.([\w-]+)\.outputs\.([\w-]+)\s*==\s*'([^']*)'\s*", str(expr))
    assert m, f"harness cannot evaluate if: {expr!r}"
    return outputs.get(m.group(1), {}).get(m.group(2)) == m.group(3)


def _make_bundle(ws: Path, extra: dict | None = None) -> bytes:
    from pmoves.chit import encode_secret_map

    secrets = {"OPENAI_API_KEY": FAKE_SECRET, "CHIT_PASSPHRASE": FAKE_PASSPHRASE, **(extra or {})}
    cgp = encode_secret_map(secrets, namespace="pmoves.secrets", description="test",
                            include_cleartext=False)
    p = ws / "pmoves" / "data" / "chit" / "env.cgp.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(cgp, indent=2).encode("utf-8")
    p.write_bytes(data)
    return data


def _shim_bin(tmp: Path) -> Path:
    """`uv run ... python X` and `python3` both resolve to this interpreter,
    so the seal step runs offline exactly as written."""
    b = tmp / "shim"
    b.mkdir(exist_ok=True)
    uv = b / "uv"
    uv.write_text(textwrap.dedent(f"""\
        #!/usr/bin/env bash
        while [ $# -gt 0 ] && [ "$1" != python ]; do shift; done
        shift
        exec "{sys.executable}" "$@"
        """), encoding="utf-8")
    py3 = b / "python3"
    py3.write_text(f'#!/usr/bin/env bash\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    for f in (uv, py3):
        f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return b


def run_pattern_b(tmp: Path, secrets: dict, *, bundle_extra: dict | None = None):
    """Run every `run:` step between the host-copy step and the upload step.

    Returns (uploaded_path_or_None, plaintext_bundle_bytes, step_results).
    On the pre-fix workflow there are no such steps and the upload is
    unconditional on env.cgp.json -- which is the defect.
    """
    ws = tmp / "ws"
    plaintext = _make_bundle(ws, bundle_extra)
    (ws / "pmoves" / "tools").mkdir(parents=True, exist_ok=True)
    for name in ("chit_bundle_crypto.py",):
        if (TOOLS / name).exists():
            shutil.copy(TOOLS / name, ws / "pmoves" / "tools" / name)
    steps = _steps()
    names = [s.get("name", "") for s in steps]
    start = next(i for i, n in enumerate(names) if n.startswith("Copy secrets to host config dir")) + 1
    up = _upload_step()
    end = steps.index(up)
    outputs: dict = {}
    results = []
    shim = _shim_bin(tmp)
    for step in steps[start:end]:
        if "run" not in step:
            continue
        if not _if_true(step.get("if"), outputs):
            continue
        gh_out = tmp / f"out-{step.get('id', 'x')}"
        gh_out.write_text("", encoding="utf-8")
        env = {
            "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(tmp),
            "GITHUB_WORKSPACE": str(ws),
            "GITHUB_OUTPUT": str(gh_out),
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_RUN_ID": RUN_ID,
        }
        env.update({k: _resolve(v, secrets) for k, v in (step.get("env") or {}).items()})
        r = subprocess.run([resolve_bash(), "-c", step["run"]], env=env, capture_output=True,
                           text=True, timeout=120, cwd=str(ws))
        results.append((step.get("name"), r))
        if step.get("id"):
            outputs[step["id"]] = _read_outputs(gh_out)
        if r.returncode != 0:
            return None, plaintext, results  # a failed step stops the job
    if not _if_true(up.get("if"), outputs):
        return None, plaintext, results
    path = ws / _resolve(up["with"]["path"], secrets)
    return (path if path.is_file() else None), plaintext, results


def _forms(value: str) -> list[bytes]:
    raw = value.encode()
    hx = binascii.hexlify(raw)
    return [raw, hx, hx.upper()]


# --------------------------------------------------------------------------
# harness: run the real consumer against a fake gh serving that artifact
# --------------------------------------------------------------------------

def run_pull(tmp: Path, artifact_file: Path, *, key: str | None) -> tuple[subprocess.CompletedProcess, Path, str]:
    b = tmp / "pullbin"
    b.mkdir(exist_ok=True)
    state = tmp / "pullstate"
    state.mkdir(exist_ok=True)
    gh = b / "gh"
    gh.write_text(textwrap.dedent(f"""\
        #!/usr/bin/env bash
        echo "$*" >> "{state}/calls"
        case "$1 $2" in
          "run list") echo {RUN_ID} ;;
          "api repos/"*) printf 'chit-bundle-{TARGET}-{RUN_ID}\\t77\\tsha256:%064d\\n' 7 ;;
          "run download")
            d=""; while [ $# -gt 0 ]; do [ "$1" = --dir ] && d="$2"; shift; done
            mkdir -p "$d/x"; cp "{artifact_file}" "$d/x/{artifact_file.name}" ;;
          *) echo "unexpected gh $*" >&2; exit 9 ;;
        esac
        """), encoding="utf-8")
    py = b / "python"
    py.write_text(f'#!/usr/bin/env bash\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    for f in (gh, py):
        f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    dest = tmp / "cfg" / "chit" / "env.cgp.json"
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CHIT_", "PMOVES_BUNDLE", "PMOVES_REPO", "APPDATA"))}
    env.update({
        "PATH": f"{b}{os.pathsep}{env['PATH']}",
        "CHIT_EXPORT_PATH": str(dest),
        "PMOVES_NODE": TARGET,
        "PMOVES_BUNDLE_NO_DISPATCH": "1",
        "PMOVES_PY": sys.executable,
        "HOME": str(tmp),
    })
    if key is not None:
        env["CHIT_BUNDLE_KEY"] = key
    r = subprocess.run([resolve_bash(), str(PULL)], env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    calls = (state / "calls").read_text(encoding="utf-8") if (state / "calls").exists() else ""
    return r, dest, calls


SECRETS = {"CHIT_BUNDLE_KEY": FAKE_BUNDLE_KEY}


# --------------------------------------------------------------------------
# 1. round trip
# --------------------------------------------------------------------------

def test_round_trip_the_artifact_is_not_the_bundle_but_opens_to_it(tmp_path):
    uploaded, plaintext, _ = run_pattern_b(tmp_path, SECRETS)
    assert uploaded is not None, "with a key configured, an artifact must be produced"
    blob = uploaded.read_bytes()
    assert blob != plaintext, "the uploaded file IS the bundle -- nothing was sealed"
    for form in _forms(FAKE_SECRET) + _forms(FAKE_PASSPHRASE):
        assert form not in blob, "a bundled value is recoverable from the artifact without any key"

    r, dest, _ = run_pull(tmp_path, uploaded, key=FAKE_BUNDLE_KEY)
    assert r.returncode == 0, r.stdout + r.stderr
    assert dest.read_bytes() == plaintext, "consumer did not reproduce the producer's bundle"
    assert stat.S_IMODE(dest.stat().st_mode) == 0o600
    assert FAKE_SECRET not in r.stdout + r.stderr


# --------------------------------------------------------------------------
# 2. a wrong key fails
# --------------------------------------------------------------------------

def test_a_wrong_key_installs_nothing(tmp_path):
    uploaded, _, _ = run_pattern_b(tmp_path, SECRETS)
    assert uploaded is not None
    r, dest, _ = run_pull(tmp_path, uploaded, key=WRONG_KEY)
    assert r.returncode != 0, "a bundle opened (or was installed) under the wrong key"
    assert not dest.exists(), "something was installed under the wrong key"
    assert FAKE_SECRET not in r.stdout + r.stderr


# --------------------------------------------------------------------------
# 3. tampered ciphertext or AAD fails
# --------------------------------------------------------------------------

def _tamper(path: Path, how: str) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if "ct" in doc:  # sealed envelope
        if how == "ct":
            ct = bytearray(binascii.a2b_base64(doc["ct"]))
            ct[0] ^= 0x01
            doc["ct"] = binascii.b2a_base64(bytes(ct), newline=False).decode()
        else:
            doc["aad"]["run_id"] = "501"
    else:  # the old, unsealed artifact: alter a value the same way an attacker would
        doc["points"][0]["value"] = "00" + doc["points"][0]["value"][2:]
    path.write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize("how", ["ct", "aad"])
def test_a_tampered_artifact_is_refused_and_the_old_bundle_kept(tmp_path, how):
    uploaded, _, _ = run_pattern_b(tmp_path, SECRETS)
    assert uploaded is not None
    _tamper(uploaded, how)
    dest = tmp_path / "cfg" / "chit" / "env.cgp.json"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b'{"previous": "bundle"}')
    r, dest, _ = run_pull(tmp_path, uploaded, key=FAKE_BUNDLE_KEY)
    assert r.returncode != 0, f"tampered ({how}) artifact accepted"
    assert dest.read_bytes() == b'{"previous": "bundle"}', "existing bundle was clobbered"


# --------------------------------------------------------------------------
# 4. no key -> no plaintext (or hex) artifact
# --------------------------------------------------------------------------

def test_no_bundle_key_means_nothing_is_uploaded(tmp_path):
    uploaded, _, results = run_pattern_b(tmp_path, {})  # CHIT_BUNDLE_KEY unset
    assert uploaded is None, f"an artifact was uploaded with no bundle key: {uploaded}"
    seal = [r for n, r in results if n and n.startswith("Seal")]
    assert seal and "::error" in seal[0].stdout, "the skip must be announced, not silent"


def test_the_upload_step_can_only_ship_a_sealed_file():
    up = _upload_step()
    path = str(up["with"]["path"])
    assert path.endswith(".enc"), f"upload path {path!r} is not the sealed envelope"
    assert up.get("if"), "upload is unconditional -- it runs even when nothing was sealed"
    assert up["with"].get("if-no-files-found") == "error"


def test_a_key_equal_to_a_bundled_value_fails_the_step_and_uploads_nothing(tmp_path):
    # Reusing CHIT_PASSPHRASE (which IS bundled) as the bundle key would ship
    # the key inside the ciphertext it protects.
    uploaded, _, results = run_pattern_b(tmp_path, {"CHIT_BUNDLE_KEY": FAKE_PASSPHRASE})
    assert uploaded is None, "sealed with a key that travels inside the bundle"
    assert any(r.returncode != 0 for _, r in results), "key reuse must FAIL the step, loudly"


# --------------------------------------------------------------------------
# 5. the bundle key is never in the allowlist
# --------------------------------------------------------------------------

def test_the_sealing_key_exists_and_is_not_in_the_bundle_allowlist():
    from pmoves.tools.secrets_bundle_map_gap import declared_env_keys

    allow = declared_env_keys(WORKFLOW)
    steps = _steps()
    up = _upload_step()
    before = steps[: steps.index(up)]
    sealing_refs = set()
    for s in before:
        if s.get("name") == "Sync Secrets to Local":
            continue
        for v in (s.get("env") or {}).values():
            sealing_refs |= set(re.findall(r"secrets\.([A-Za-z0-9_]+)", str(v)))
    assert sealing_refs, "no step before the upload reads a key: the artifact is protected by nothing"
    assert not (sealing_refs & allow), f"sealing key(s) {sealing_refs & allow} ride inside the bundle"
    # and never one of the CHIT keys the bundle does carry
    assert not (sealing_refs & {"CHIT_PASSPHRASE", "CHIT_PROD_PASSPHRASE",
                                "CHIT_SIGNING_KEY", "CHIT_ENCRYPTION_KEY"})


def test_the_builder_refuses_an_allowlist_that_declares_the_bundle_key():
    src = WORKFLOW.read_text(encoding="utf-8")
    builder = src.split("$PY << 'PYTHON_SCRIPT'", 1)[1].split("PYTHON_SCRIPT", 1)[0]
    assert "NEVER_BUNDLE" in builder and "sys.exit(1)" in builder.split("NEVER_BUNDLE", 2)[-1], \
        "the bundle builder does not refuse a declared sealing key"


# --------------------------------------------------------------------------
# consumer fails closed without a key; legacy artifacts are refused
# --------------------------------------------------------------------------

def test_the_consumer_without_a_key_stops_before_any_gh_call(tmp_path):
    uploaded, _, _ = run_pattern_b(tmp_path, SECRETS)
    assert uploaded is not None
    r, dest, calls = run_pull(tmp_path, uploaded, key=None)
    assert r.returncode != 0
    assert "CHIT bundle key" in r.stdout
    assert calls == "", f"gh was called without a key: {calls!r}"
    assert not dest.exists()


def test_the_consumer_refuses_an_unsealed_legacy_artifact(tmp_path):
    legacy = tmp_path / "legacy" / "env.cgp.json"
    legacy.parent.mkdir()
    legacy.write_bytes(_make_bundle(tmp_path / "lw"))
    r, dest, _ = run_pull(tmp_path, legacy, key=FAKE_BUNDLE_KEY)
    assert r.returncode != 0, "an unsealed artifact was installed"
    assert not dest.exists()


# --------------------------------------------------------------------------
# provenance: the artifact digest is recorded and compared
# --------------------------------------------------------------------------

def test_the_digest_is_recorded_after_upload():
    steps = _steps()
    up = _upload_step()
    after = steps[steps.index(up) + 1:]
    rec = [s for s in after if "artifact-digest" in json.dumps(s.get("env") or {})]
    assert rec, "no step records upload-artifact's artifact-digest"
    assert "artifact_digest=" in rec[0]["run"]
    assert up.get("id") and up["id"] in str(rec[0].get("if", ""))


def _load_check():
    spec = importlib.util.spec_from_file_location("cpc_sealed", TOOLS / "chit_provenance_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_provenance_check_flags_a_marker_that_no_longer_matches(tmp_path, monkeypatch, capsys):
    mod = _load_check()
    b = tmp_path / "env.cgp.json"
    b.write_text("{}", encoding="utf-8")
    Path(str(b) + ".provenance").write_text(
        "source=ci\nartifact=chit-bundle-b850-1\nbundle_sha256=%s\n" % ("0" * 64), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", "--bundle", str(b), "--offline", "--strict"])
    assert mod.main() == 1, "a marker whose digest does not match the bundle passed --strict"
    assert "MISMATCH" in capsys.readouterr().out


def test_provenance_check_compares_the_artifact_digest_with_the_api(tmp_path, monkeypatch, capsys):
    mod = _load_check()
    b = tmp_path / "env.cgp.json"
    b.write_text("{}", encoding="utf-8")
    good = hashlib.sha256(b"{}").hexdigest()
    Path(str(b) + ".provenance").write_text(
        "source=ci\nbundle_sha256=%s\nartifact_id=77\nartifact_digest=sha256:%s\n"
        % (good, "a" * 64), encoding="utf-8")

    class R:
        returncode = 0
        stdout = '"sha256:%s"' % ("b" * 64)
        stderr = ""

    def fake_run(cmd, **kw):
        if cmd[:2] == ["gh", "api"] and "/actions/artifacts/77" in cmd[2]:
            return R()
        raise OSError("no other gh calls in this test")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["x", "--bundle", str(b), "--strict"])
    assert mod.main() == 1, "the API digest disagreed with the marker and --strict passed"
    assert "artifact    MISMATCH" in capsys.readouterr().out


# --------------------------------------------------------------------------
# the minted Tailscale token is masked
# --------------------------------------------------------------------------

def test_the_minted_tailscale_token_is_masked_before_use():
    src = next(s for s in _steps() if s.get("name") == "Sync Secrets to Local")["run"]
    branch = src.split('MINTED="$(bash', 1)[1].split("else", 1)[0]
    assert '::add-mask::$MINTED' in branch, "minted token is not ::add-mask::ed"
    assert branch.index("::add-mask::") < branch.index('export TAILSCALE_API_KEY="$MINTED"')
