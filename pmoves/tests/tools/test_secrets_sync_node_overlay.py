"""secrets_sync generate: the node-sovereign keys reach fill_self_generated.

Since #3498 the CI bundle carries no Supabase JWT secret or DB password. Before
this overlay, `generate` built its secret map from the bundle alone, so
fill_self_generated had no verifier secret and refreshed nothing -- measured on
the 4090 2026-12-07: an expired service_role key survived
`make secrets-funnel-sync-from-bundle`. Codex P1 on #3549 found the same gap.
Values below are invented fixtures.
"""
from __future__ import annotations

import pytest

from pmoves.tools import secrets_sync as S

NODE_JWT = "node-jwt-secret-fixture-" + "n" * 20
BUNDLE_JWT = "bundle-jwt-secret-fixture-" + "b" * 20


def test_overlay_fills_only_what_the_bundle_lacks_and_names_it():
    bundle = {"SUPABASE_JWT_SECRET": BUNDLE_JWT, "JWT_SECRET": "${SUPABASE_JWT_SECRET}"}
    node = {"SUPABASE_JWT_SECRET": NODE_JWT, "JWT_SECRET": NODE_JWT,
            "SUPABASE_DB_PASSWORD": "changeme", "POSTGRES_PASSWORD": "pw-fixture-123"}
    out, taken = S.node_overlay(bundle, node, S.NODE_SOVEREIGN_KEYS)
    assert out["SUPABASE_JWT_SECRET"] == BUNDLE_JWT      # a bundle value always wins
    assert out["JWT_SECRET"] == NODE_JWT                 # a bare ${REF} is not a value
    assert "SUPABASE_DB_PASSWORD" not in out             # a placeholder is not taken
    assert taken == ["JWT_SECRET", "POSTGRES_PASSWORD"]


class _Stop(Exception):
    pass


def test_generate_hands_the_node_secret_and_runtime_to_the_refresher(tmp_path, monkeypatch, capsys):
    node_env = tmp_path / "env.shared"
    node_env.write_text(
        f"SUPABASE_JWT_SECRET={NODE_JWT}\nSUPABASE_RUNTIME=compose\n"
        "SUPABASE_URL=http://localhost:8000\nUNRELATED=1\n", encoding="utf-8")
    monkeypatch.setattr(S, "load_rules", lambda: {})
    monkeypatch.setattr(S, "load_manifest", lambda p: (tmp_path / "b.cgp", []))
    monkeypatch.setattr(S, "load_cgp", lambda p: {})
    monkeypatch.setattr(S, "decode_secret_map", lambda d: {"SUPABASE_SERVICE_KEY": "x.y.z"})
    for var in ("SUPABASE_RUNTIME", "SUPABASE_URL", "SUPABASE_REST_URL"):
        monkeypatch.delenv(var, raising=False)
    seen = {}

    def spy(secrets, *, context, events, local_services):
        seen.update(secrets=dict(secrets), context=dict(context))
        raise _Stop

    monkeypatch.setattr(S, "fill_self_generated", spy)
    with pytest.raises(_Stop):
        S.main(["generate", "--manifest", "m.yaml", "--node-env", str(node_env)])
    assert seen["secrets"]["SUPABASE_JWT_SECRET"] == NODE_JWT        # verifier secret present
    assert "SUPABASE_RUNTIME" not in seen["secrets"]                  # context only, not projected
    assert "UNRELATED" not in seen["secrets"]                         # only the named keys
    assert seen["context"]["SUPABASE_RUNTIME"] == "compose"
    err = capsys.readouterr().err
    assert "SUPABASE_JWT_SECRET" in err and "SUPABASE_RUNTIME (context only)" in err
    assert NODE_JWT not in err


def test_node_env_can_be_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "load_rules", lambda: {})
    monkeypatch.setattr(S, "load_manifest", lambda p: (tmp_path / "b.cgp", []))
    monkeypatch.setattr(S, "load_cgp", lambda p: {})
    monkeypatch.setattr(S, "decode_secret_map", lambda d: {})
    seen = {}

    def spy(secrets, **kw):
        seen["secrets"] = dict(secrets)
        raise _Stop

    monkeypatch.setattr(S, "fill_self_generated", spy)
    with pytest.raises(_Stop):
        S.main(["generate", "--manifest", "m.yaml", "--node-env", ""])
    assert seen["secrets"] == {}
