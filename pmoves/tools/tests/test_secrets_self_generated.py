"""Tests for the funnel-side self-generated secrets guard.

The Supabase JWT derivation must match scripts/supabase/generate-keys.sh
byte-for-byte; the guard must be additive (never overwrite operator values) and
must not fabricate POSTGRES_PASSWORD. An EXPIRED self-generated JWT is the one
exception to additivity: these labels are re-derivable from JWT_SECRET by
construction, so a dead key is stale, not operator intent.
"""
import base64
from pathlib import Path

import pytest
import json
import time

from pmoves.tools.secrets_self_generated import (
    SELF_GENERATED,
    _jwt_exp_claim,
    derive_supabase_jwt,
    fill_self_generated,
)

# Vector produced by generate-keys.sh's generate_jwt_token for this secret+role
# (verified byte-for-byte against the shell openssl pipeline).
_SECRET = "test-jwt-secret-1234567890"
_ANON = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJyb2xlIjoiYW5vbiIsImlzcyI6InN1cGFiYXNlLWxvY2FsIiwiaWF0IjoxNjQxNzY5MjAwLCJleHAiOjE3OTk1MzU2MDB9."
    "XBdxir4-NBsyWuaWBM3b6me3NKgqkUroUMeCCbAMM90"
)


def _decode_claims(token: str) -> dict:
    payload = token.split(".")[1]
    pad = payload + "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(pad))


def test_derive_matches_generate_keys_sh_vector():
    assert derive_supabase_jwt(_SECRET, "anon") == _ANON


def test_derive_role_changes_token():
    assert derive_supabase_jwt(_SECRET, "service_role") != derive_supabase_jwt(_SECRET, "anon")


def test_fill_derives_all_supabase_labels_from_jwt_secret():
    out = fill_self_generated({"JWT_SECRET": _SECRET})
    assert out["SUPABASE_ANON_KEY"] == _ANON
    assert out["ANON_KEY"] == _ANON
    assert out["NEXT_PUBLIC_SUPABASE_ANON_KEY"] == _ANON
    # service_role derived and consistent across its aliases
    assert out["SUPABASE_SERVICE_ROLE_KEY"] == out["SERVICE_ROLE_KEY"]
    assert out["SUPABASE_SERVICE_ROLE_KEY"] == derive_supabase_jwt(_SECRET, "service_role")


def test_fill_accepts_supabase_jwt_secret_alias():
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _SECRET})
    assert out["SUPABASE_ANON_KEY"] == _ANON


def test_fill_never_overwrites_operator_value():
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SUPABASE_ANON_KEY": "operator-set"})
    assert out["SUPABASE_ANON_KEY"] == "operator-set"


def test_fill_no_jwt_secret_is_noop():
    src = {"SOME_OTHER_KEY": "x"}
    assert fill_self_generated(src) == src


def test_fill_does_not_fabricate_postgres_password():
    out = fill_self_generated({"JWT_SECRET": _SECRET})
    assert "POSTGRES_PASSWORD" not in out


def test_postgres_recognized_but_not_derivable():
    # Recognized as self-generated (skip operator-missing reports) but never minted here.
    assert "POSTGRES_PASSWORD" in SELF_GENERATED


def test_self_generated_covers_supabase_labels():
    for label in ("SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "POSTGRES_PASSWORD"):
        assert label in SELF_GENERATED


# --- expired-JWT refresh (knuckles 2026-10-22 incident) ---


def _expired_jwt(secret: str, role: str, exp: int) -> str:
    return derive_supabase_jwt(secret, role, iat=exp - 365 * 86400, exp=exp)


def test_fill_refreshes_expired_service_role_jwt():
    dead = _expired_jwt(_SECRET, "service_role", exp=int(time.time()) - 3600)
    # #3433: the refresh needs the local compose runtime STATED (expired keys are
    # gated like live ones: minted by this node AND this node's stack verifies).
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SERVICE_ROLE_KEY": dead, "SUPABASE_RUNTIME": "compose"})
    fresh = out["SERVICE_ROLE_KEY"]
    assert fresh != dead
    claims = _decode_claims(fresh)
    assert claims["role"] == "service_role"
    assert claims["exp"] > int(time.time()) + 9 * 365 * 86400


def test_fill_refreshes_all_aliases_of_same_role_consistently():
    dead = _expired_jwt(_SECRET, "anon", exp=int(time.time()) - 60)
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SUPABASE_ANON_KEY": dead, "SUPABASE_RUNTIME": "compose"})
    assert out["SUPABASE_ANON_KEY"] != dead
    assert out["ANON_KEY"] == out["NEXT_PUBLIC_SUPABASE_ANON_KEY"] == out["SUPABASE_ANON_KEY"]


def test_fill_never_touches_live_operator_jwt():
    # The canonical fixed-exp vector is far-future; must survive byte-exact.
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SUPABASE_ANON_KEY": _ANON})
    assert out["SUPABASE_ANON_KEY"] == _ANON


def test_fill_leaves_non_jwt_values_alone():
    # New-style sb_secret_* / opaque tokens are not refreshable here.
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SERVICE_ROLE_KEY": "sb_secret_opaque"})
    assert out["SERVICE_ROLE_KEY"] == "sb_secret_opaque"


def test_jwt_exp_claim_shapes():
    assert _jwt_exp_claim(None) is None
    assert _jwt_exp_claim("") is None
    assert _jwt_exp_claim("not-a-jwt") is None
    assert _jwt_exp_claim("a.b.c") is None  # undecodable payload
    assert _jwt_exp_claim(_ANON) == 1799535600
    no_exp = derive_supabase_jwt(_SECRET, "anon", exp=0)
    # exp claim present but zero is still an int
    assert _jwt_exp_claim(no_exp) == 0


def test_refreshed_token_signature_verifies_with_same_secret():
    import hashlib
    import hmac as hmac_mod

    dead = _expired_jwt(_SECRET, "service_role", exp=int(time.time()) - 1)
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SERVICE_ROLE_KEY": dead, "SUPABASE_RUNTIME": "compose"})
    token = out["SERVICE_ROLE_KEY"]
    assert token != dead  # otherwise the signature check below is vacuous
    header, payload, sig = token.split(".")
    expected = base64.urlsafe_b64encode(
        hmac_mod.new(_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    assert sig == expected


# ── verifier precedence (#3433 review P2) ────────────────────────────────────
# Every compose verifier (PostgREST, GoTrue, Realtime, Studio) reads
# ${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}. Minting JWT_SECRET-first produced keys
# Kong admits but PostgREST refuses (PGRST301) wherever the two secrets differ.

_VERIFIER = "verifier-secret-abcdefghijklmnopqrstuvwxyz"
_OTHER = "legacy-jwt-secret-abcdefghijklmnopqrstuvwxyz"


def _signed_by(token: str, secret: str) -> bool:
    import hashlib
    import hmac as hmac_mod

    header, payload, sig = token.split(".")
    expected = base64.urlsafe_b64encode(
        hmac_mod.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return sig == expected


def test_mints_with_the_verifiers_secret_when_the_two_secrets_differ():
    out = fill_self_generated({"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER})
    for label in ("SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "ANON_KEY"):
        assert _signed_by(out[label], _VERIFIER), label
        assert not _signed_by(out[label], _OTHER), label


def test_remints_a_live_key_that_does_not_verify_under_the_verifiers_secret():
    # Live (unexpired) but minted under the other secret: the old funnel left it,
    # so PostgREST refused it forever. It is self-generated, so re-mint it.
    live_exp = int(time.time()) + 365 * 86400
    wrong = derive_supabase_jwt(_OTHER, "service_role", exp=live_exp)
    out = fill_self_generated({
        "JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER,
        "SUPABASE_SERVICE_ROLE_KEY": wrong, "SERVICE_ROLE_KEY": wrong,
        "SUPABASE_RUNTIME": "compose",
    })
    assert out["SUPABASE_SERVICE_ROLE_KEY"] != wrong
    assert _signed_by(out["SUPABASE_SERVICE_ROLE_KEY"], _VERIFIER)
    # one role, one key: every alias moves to the same mint
    assert out["SERVICE_ROLE_KEY"] == out["SUPABASE_SERVICE_ROLE_KEY"]


def test_live_key_that_verifies_is_still_never_touched():
    live = derive_supabase_jwt(_VERIFIER, "service_role", exp=int(time.time()) + 86400)
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SERVICE_ROLE_KEY": live})
    assert out["SERVICE_ROLE_KEY"] == live


def test_non_hs256_values_are_never_judged_by_signature():
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SERVICE_ROLE_KEY": "sb_secret_opaque"})
    assert out["SERVICE_ROLE_KEY"] == "sb_secret_opaque"



# ── ownership + runtime gates on the live re-mint (#3433 follow-up P1/P2/P3) ──
# A live key is rewritten only if it is provably funnel-minted (HS256, iss
# supabase-local, the label's role) AND this node's compose Supabase is the
# verifier. Before #3433 live keys were never touched; a CLI/cloud key that does
# not verify under OUR secret may be exactly right for ITS verifier.

from pmoves.tools.secrets_self_generated import compose_consumers, local_runtime_is_verifier  # noqa: E402

_LIVE = int(time.time()) + 365 * 86400
_COMPOSE = {"SUPABASE_RUNTIME": "compose"}


def _jwt(header: dict, claims: dict, secret: str = "x") -> str:
    import hashlib
    import hmac as hmac_mod

    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d, separators=(",", ":")).encode()).rstrip(b"=").decode()  # noqa: E731
    si = f"{enc(header)}.{enc(claims)}"
    sig = base64.urlsafe_b64encode(hmac_mod.new(secret.encode(), si.encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    return f"{si}.{sig}"


def _base(**extra):
    return {"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER, **_COMPOSE, **extra}


def test_rs256_shaped_jwt_is_left_alone():
    rs = _jwt({"alg": "RS256", "typ": "JWT"}, {"role": "anon", "iss": "supabase-local", "exp": _LIVE})
    events = []
    out = fill_self_generated(_base(SUPABASE_ANON_KEY=rs), events=events)
    assert out["SUPABASE_ANON_KEY"] == rs
    # Never judged or rewritten; but it differs from the role's key the other anon
    # labels end on, so it is REPORTED (names only), not silently kept (#3433 P2).
    assert [(e["action"], e["reason"]) for e in events if e["label"] == "SUPABASE_ANON_KEY"] == [
        ("left_unchanged", "divergent_foreign")]


def test_foreign_iss_hs256_cloud_key_is_left_alone_and_warned_by_name():
    cloud = _jwt({"alg": "HS256", "typ": "JWT"},
                 {"iss": "supabase", "ref": "abcd", "role": "anon", "exp": _LIVE}, secret="cloud-secret")
    events = []
    out = fill_self_generated(_base(SUPABASE_ANON_KEY=cloud, NEXT_PUBLIC_SUPABASE_ANON_KEY=cloud), events=events)
    assert out["SUPABASE_ANON_KEY"] == cloud and out["NEXT_PUBLIC_SUPABASE_ANON_KEY"] == cloud
    assert {(e["label"], e["action"], e["reason"]) for e in events if e["role"] == "anon" and e["action"] != "filled"} == {
        ("SUPABASE_ANON_KEY", "left_unchanged", "not_minted_here"),
        ("NEXT_PUBLIC_SUPABASE_ANON_KEY", "left_unchanged", "not_minted_here"),
    }
    assert all(cloud not in str(e) for e in events)


def test_our_key_signed_with_the_other_secret_is_reminted_and_announced(capsys):
    from pmoves.tools.secrets_sync import announce_jwt_events

    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)  # iss supabase-local
    events = []
    out = fill_self_generated(_base(SUPABASE_SERVICE_ROLE_KEY=ours, SERVICE_ROLE_KEY=ours), events=events)
    assert out["SUPABASE_SERVICE_ROLE_KEY"] != ours and _signed_by(out["SUPABASE_SERVICE_ROLE_KEY"], _VERIFIER)
    assert ("SUPABASE_SERVICE_ROLE_KEY", "reminted", "signed_with_other_secret") in {
        (e["label"], e["action"], e["reason"]) for e in events}
    consumers = announce_jwt_events(events)  # real compose files
    printed = capsys.readouterr().out
    assert "could not read" not in printed  # every docker-compose*.yml parsed (incl. !reset overlays)
    assert "RE-MINTED SUPABASE_SERVICE_ROLE_KEY (service_role): signed_with_other_secret" in printed
    assert {"supabase-kong", "cipher-api"} <= set(consumers)
    assert "make -C pmoves up-supabase" in printed and "make -C pmoves up-cipher" in printed
    assert ours not in printed and out["SUPABASE_SERVICE_ROLE_KEY"] not in printed


@pytest.mark.parametrize(
    "ctx, reason",
    [
        ({"SUPABASE_RUNTIME": "compose", "SUPABASE_URL": "https://abcd.supabase.co"}, "remote_url"),
        ({"SUPABASE_RUNTIME": "compose", "SUPABASE_REST_URL": "http://node.tailnet.example:8000/rest/v1"}, "remote_url"),
        ({"SUPABASE_RUNTIME": "cli"}, "runtime_cli"),
        ({}, "runtime_unknown"),
    ],
    ids=["cloud-url", "remote-rest-url", "cli-runtime", "runtime-unstated"],
)
def test_no_live_remint_unless_the_local_compose_stack_is_the_verifier(ctx, reason):
    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    secrets = {"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER,
               "SUPABASE_SERVICE_ROLE_KEY": ours, "SERVICE_ROLE_KEY": ours, **ctx}
    events = []
    out = fill_self_generated(secrets, events=events)
    assert out["SUPABASE_SERVICE_ROLE_KEY"] == ours and out["SERVICE_ROLE_KEY"] == ours
    # (#3434 added SUPABASE_SERVICE_KEY to the map; absent here, it is filled --
    # the assertion is about the refusals for the keys that ARE present.)
    assert {e["reason"] for e in events
            if e["role"] == "service_role" and e["action"] == "left_unchanged"} == {reason}


_SERVICES = frozenset({"supabase-kong", "supabase-postgrest"})


def test_local_urls_count_as_local():
    for url in ("http://supabase-kong:8000", "http://localhost:3001", "http://127.0.0.1:8000/rest/v1",
                "http://host.docker.internal:8000"):
        assert local_runtime_is_verifier({"SUPABASE_RUNTIME": "compose", "SUPABASE_URL": url},
                                         _SERVICES) == (True, "local"), url


@pytest.mark.parametrize(
    "url",
    ["http://pmoves-z890:8000",      # tailnet MagicDNS short name (a PEER's Supabase)
     "http://nas:8000",              # LAN short hostname
     "http://supabase-kong:8000"],   # a real compose name, but no service set was loaded
    ids=["magicdns-short", "lan-short", "compose-name-without-service-set"],
)
def test_dotless_hosts_are_not_local_unless_defined_in_compose(url):
    ctx = {"SUPABASE_RUNTIME": "compose", "SUPABASE_URL": url}
    services = None if "supabase-kong" in url else _SERVICES
    assert local_runtime_is_verifier(ctx, services) == (False, "remote_url")


def test_peer_short_name_never_triggers_a_remint():
    """Measured by the #3433 final review: runtime=compose +
    SUPABASE_URL=http://pmoves-z890:8000 re-minted our-iss key. It must not."""
    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    secrets = _base(SERVICE_ROLE_KEY=ours, SUPABASE_URL="http://pmoves-z890:8000")
    events = []
    out = fill_self_generated(secrets, events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] == ours
    assert ("SERVICE_ROLE_KEY", "left_unchanged", "remote_url") in {(e["label"], e["action"], e["reason"]) for e in events}


def test_real_compose_service_names_are_local():
    from pmoves.tools.secrets_self_generated import compose_service_names
    from pmoves.tools.secrets_sync import load_compose_docs

    docs, skipped = load_compose_docs()
    assert skipped == []
    services = compose_service_names(docs)
    assert {"supabase-kong", "supabase-postgrest", "cipher-api"} <= services
    assert "pmoves-z890" not in services
    assert local_runtime_is_verifier({"SUPABASE_RUNTIME": "compose",
                                      "SUPABASE_REST_URL": "http://supabase-kong:8000/rest/v1"},
                                     services) == (True, "local")


def test_another_pmoves_nodes_key_is_not_ours_even_with_our_iss():
    """iss supabase-local is stamped by EVERY PMOVES funnel. A key signed by a
    peer's secret verifies under neither of this node's secrets: leave it."""
    peer = derive_supabase_jwt("peer-node-secret-abcdefghijklmnopqrstuvwxyz", "service_role", exp=_LIVE)
    events = []
    out = fill_self_generated(_base(SERVICE_ROLE_KEY=peer), events=events)
    assert out["SERVICE_ROLE_KEY"] == peer
    assert ("SERVICE_ROLE_KEY", "left_unchanged", "not_minted_here") in {(e["label"], e["action"], e["reason"]) for e in events}


# ── set-but-EMPTY is unknown, and the context's source is announced ────────


@pytest.mark.parametrize("var", ["SUPABASE_URL", "SUPABASE_REST_URL", "SUPABASE_RUNTIME"])
def test_set_but_empty_shell_export_means_no_live_remint(var, capsys):
    """Measured by the final review: cloud SUPABASE_URL in the map + `export
    SUPABASE_URL=` + runtime=compose RE-MINTED. Empty must be UNKNOWN."""
    from pmoves.tools.secrets_sync import announce_jwt_events, runtime_context

    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    # The secret map holds the REAL value under the very name the empty export
    # shadows (a cloud URL, or runtime=compose); the export blanks it.
    shadowed = {var: "compose" if var == "SUPABASE_RUNTIME" else "https://abcd.supabase.co"}
    secret_map = {**_base(SERVICE_ROLE_KEY=ours), **shadowed}
    environ = {var: ""} if var == "SUPABASE_RUNTIME" else {var: "", "SUPABASE_RUNTIME": "compose"}
    context, sources = runtime_context(secret_map, environ)
    events = []
    out = fill_self_generated(secret_map, context=context, events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] == ours
    assert {e["reason"] for e in events if e["label"] == "SERVICE_ROLE_KEY"} == {f"empty_{var}"}
    announce_jwt_events(events, docs=[], context=context, sources=sources, local_services=_SERVICES)
    printed = capsys.readouterr().out
    assert f"{var} is set but EMPTY (from shell env)" in printed
    assert "abcd.supabase.co" not in printed  # URLs are classified, never printed


def test_runtime_from_shell_env_is_announced_as_such(capsys):
    from pmoves.tools.secrets_sync import announce_jwt_events, runtime_context

    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    secret_map = {k: v for k, v in _base(SERVICE_ROLE_KEY=ours).items() if k != "SUPABASE_RUNTIME"}
    context, sources = runtime_context(secret_map, {"SUPABASE_RUNTIME": "compose"})
    events = []
    fill_self_generated(secret_map, context=context, events=events, local_services=_SERVICES)
    announce_jwt_events(events, docs=[], context=context, sources=sources, local_services=_SERVICES)
    printed = capsys.readouterr().out
    assert "SUPABASE_RUNTIME=compose (from shell env)" in printed
    assert "SUPABASE_URL=unset" in printed


def test_context_overrides_the_secret_map():
    # secrets_sync passes {**secrets, **os.environ}: an exported runtime wins.
    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    out = fill_self_generated(_base(SERVICE_ROLE_KEY=ours), context={"SUPABASE_RUNTIME": "cli"})
    assert out["SERVICE_ROLE_KEY"] == ours


# ── expired keys are gated too (#3433 final review P2) ─────────────────────


@pytest.mark.parametrize(
    "secret, ctx, reason",
    [
        ("cloud", {"SUPABASE_RUNTIME": "compose"}, "expired_not_minted_here"),       # cloud key, foreign secret
        (_VERIFIER, {"SUPABASE_RUNTIME": "cli"}, "expired_runtime_cli"),            # CLI runtime verifies it
        (_VERIFIER, {"SUPABASE_RUNTIME": "compose", "SUPABASE_URL": "https://abcd.supabase.co"},
         "expired_remote_url"),
    ],
    ids=["cloud-key", "cli-runtime", "remote-url"],
)
def test_expired_key_not_ours_or_not_local_is_left_dead_and_warned(secret, ctx, reason, capsys):
    from pmoves.tools.secrets_sync import _refusal_text

    dead = _jwt({"alg": "HS256", "typ": "JWT"}, {"iss": "supabase-demo", "role": "service_role",
                                                 "exp": int(time.time()) - 60}, secret=secret)
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SERVICE_ROLE_KEY": dead, **ctx},
                              events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] == dead  # visibly dead beats fresh-looking-but-refused
    ev = [e for e in events if e["label"] == "SERVICE_ROLE_KEY"]
    assert [(e["action"], e["reason"]) for e in ev] == [("left_unchanged", reason)]
    text = _refusal_text(ev[0], {})
    assert "expired" in text and dead not in text
    if reason == "expired_not_minted_here":
        assert "obtain a new key from its issuer" in text


def test_expired_key_minted_here_on_local_runtime_is_refreshed_like_3410():
    """The knuckles 2026-10-21 shape: a CLI-minted (iss supabase-demo) 1-year key
    signed with THIS node's secret. Ours by signature, so it refreshes."""
    dead = _jwt({"alg": "HS256", "typ": "JWT"}, {"iss": "supabase-demo", "role": "service_role",
                                                 "exp": int(time.time()) - 60}, secret=_VERIFIER)
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SERVICE_ROLE_KEY": dead,
                               "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_REST_URL": "http://supabase-kong:8000/rest/v1"},
                              events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] != dead and _signed_by(out["SERVICE_ROLE_KEY"], _VERIFIER)
    assert ("SERVICE_ROLE_KEY", "reminted", "expired") in {(e["label"], e["action"], e["reason"]) for e in events}


def test_compose_consumers_reads_environment_and_build_args():
    docs = [{"services": {
        "kong": {"environment": ["SUPABASE_SERVICE_KEY=${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}"]},
        "ui": {"build": {"args": {"NEXT_PUBLIC_SUPABASE_ANON_KEY": "${NEXT_PUBLIC_SUPABASE_ANON_KEY}"}}},
        "other": {"environment": {"X": "${SERVICE_ROLE_KEYS_LIST}"}},   # different name, no match
    }}]
    assert compose_consumers(["SERVICE_ROLE_KEY", "NEXT_PUBLIC_SUPABASE_ANON_KEY"], docs) == ["kong", "ui"]


# ── announcement output is a closed vocabulary (#3433 CodeQL clear-text) ────

_FAKE = "sk_live_FAKE-SECRET-9f8e7d6c5b4a"


def test_raw_runtime_value_never_reaches_a_reason():
    """The one real flow found: SUPABASE_RUNTIME's VALUE (secret map / shell)
    used to become reason f"runtime_{value}". It is now a closed name."""
    assert local_runtime_is_verifier({"SUPABASE_RUNTIME": _FAKE}) == (False, "runtime_other")
    assert local_runtime_is_verifier({"SUPABASE_RUNTIME": "cli"}) == (False, "runtime_cli")


def test_every_emitted_event_field_is_in_the_closed_vocabulary():
    from pmoves.tools.secrets_self_generated import EVENT_ACTIONS, EVENT_REASONS, EVENT_ROLES, _SUPABASE_JWT_KEYS

    ours_other = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    dead_local = derive_supabase_jwt(_VERIFIER, "anon", iat=1, exp=int(time.time()) - 5)
    dead_cloud = _jwt({"alg": "HS256"}, {"role": "anon", "exp": int(time.time()) - 5}, secret="cloud")
    contexts = [{}, {"SUPABASE_RUNTIME": ""}, {"SUPABASE_RUNTIME": "cli"}, {"SUPABASE_RUNTIME": _FAKE},
                {"SUPABASE_RUNTIME": "compose"}, {"SUPABASE_RUNTIME": "compose", "SUPABASE_URL": ""},
                {"SUPABASE_RUNTIME": "compose", "SUPABASE_REST_URL": "https://x.example"}]
    seen = 0
    for ctx in contexts:
        for values in ({"SERVICE_ROLE_KEY": ours_other}, {"ANON_KEY": dead_local}, {"SUPABASE_ANON_KEY": dead_cloud}, {}):
            events = []
            fill_self_generated({"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER, **values},
                                context=ctx, events=events, local_services=_SERVICES)
            for e in events:
                seen += 1
                assert e["label"] in _SUPABASE_JWT_KEYS and e["role"] in EVENT_ROLES
                assert e["action"] in EVENT_ACTIONS and e["reason"] in EVENT_REASONS, e
    assert seen > 20


@pytest.mark.parametrize("field", ["label", "role", "action", "reason"])
@pytest.mark.parametrize("shape", ["whole", "prefixed-expired", "prefixed-empty", "suffix"])
def test_fuzzed_event_fields_never_print_a_secret(field, shape, capsys):
    from pmoves.tools.secrets_sync import _refusal_text, announce_jwt_events

    poison = {"whole": _FAKE, "prefixed-expired": "expired_" + _FAKE,
              "prefixed-empty": "empty_" + _FAKE, "suffix": "SERVICE_ROLE_KEY" + _FAKE}[shape]
    base = [
        {"label": "SERVICE_ROLE_KEY", "role": "service_role", "action": "reminted", "reason": "expired"},
        {"label": "SUPABASE_ANON_KEY", "role": "anon", "action": "left_unchanged", "reason": "empty_SUPABASE_URL"},
    ]
    events = [{**e, field: poison, "extra": _FAKE} for e in base]
    context = {"SUPABASE_RUNTIME": _FAKE, "SUPABASE_URL": "https://user:" + _FAKE + "@abcd.supabase.co",
               "SUPABASE_REST_URL": _FAKE}
    sources = {k: _FAKE for k in ("SUPABASE_RUNTIME", "SUPABASE_URL", "SUPABASE_REST_URL")}
    announce_jwt_events(events, docs=[], context=context, sources=sources, local_services=_SERVICES)
    for e in events:
        print(_refusal_text(e, sources))
    printed = capsys.readouterr().out
    assert _FAKE not in printed
    assert "FAKE-SECRET" not in printed and "abcd.supabase.co" not in printed
    assert "<unrecognised>" in printed or field == "action"


# ── review threads on #3433: announce only what is written; tags as data ───


def _run_sync_main(monkeypatch, capsys, argv, *, required_missing=False, withhold=None):
    """Drive secrets_sync.main end to end with an in-memory manifest + secret map;
    nothing touches disk. Returns (rc, stdout, written outputs or None)."""
    from pmoves.tools import secrets_sync as ss

    ours = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)   # signed with our OTHER secret
    secrets = {"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
               "SERVICE_ROLE_KEY": ours, "SUPABASE_SERVICE_ROLE_KEY": ours, "OTHER_TOKEN": "x" * 40}
    entries = [
        # withhold: "optional" / "required" -> a min_length no JWT meets, so
        # build_outputs vetoes the re-minted value (silently for an optional
        # entry; via `missing` for a required one).
        ss.Entry(id="srk", label="SUPABASE_SERVICE_ROLE_KEY", required=(withhold != "optional"),
                 targets=[ss.Target(file="env.tier-agent", key="SUPABASE_SERVICE_ROLE_KEY")],
                 aliases=("SERVICE_ROLE_KEY",), min_length=10**6 if withhold else 0),
        ss.Entry(id="other", label="OTHER_TOKEN", required=True,
                 targets=[ss.Target(file="env.tier-agent", key="OTHER_TOKEN")]),
    ]
    if required_missing:
        entries.append(ss.Entry(id="gone", label="ABSENT_REQUIRED", required=True,
                                targets=[ss.Target(file="env.tier-agent", key="ABSENT_REQUIRED")]))
    written = {}
    monkeypatch.setattr(ss, "load_manifest", lambda path: (path, entries))
    monkeypatch.setattr(ss, "load_cgp", lambda path: b"")
    monkeypatch.setattr(ss, "decode_secret_map", lambda payload: dict(secrets))
    monkeypatch.setattr(ss, "load_compose_docs", lambda *a, **k: ([], []))
    monkeypatch.setattr(ss, "write_env_files", lambda outputs, **kw: written.update(outputs))
    for k in ("SUPABASE_RUNTIME", "SUPABASE_URL", "SUPABASE_REST_URL"):
        monkeypatch.delenv(k, raising=False)
    rc = ss.main(argv)
    return rc, capsys.readouterr().out, (written or None)


def test_full_generate_announces_the_remint_it_writes(monkeypatch, capsys):
    rc, out, written = _run_sync_main(monkeypatch, capsys, ["generate"])
    assert rc == 0 and written
    assert "RE-MINTED SUPABASE_SERVICE_ROLE_KEY (service_role): signed_with_other_secret" in out
    assert "RECREATE every consumer" in out and "NOT WRITTEN" not in out


@pytest.mark.parametrize(
    "argv, missing",
    [(["generate", "--keys", "OTHER_TOKEN"], False),   # --keys excludes the re-minted label
     (["report"], False),                               # report-only run writes nothing
     (["generate"], True)],                             # aborted run (missing required secret)
    ids=["keys-excludes-it", "report-mode", "aborted-run"],
)
def test_a_remint_that_is_not_written_is_never_announced_as_one(argv, missing, monkeypatch, capsys):
    """r4428996868 / r4429049880: 'RE-MINTED ... RECREATE' must correspond to a
    value written on THIS run; otherwise it is reported as NOT WRITTEN."""
    rc, out, written = _run_sync_main(monkeypatch, capsys, argv, required_missing=missing)
    assert "RE-MINTED" not in out and "RECREATE" not in out
    assert "NOT WRITTEN SUPABASE_SERVICE_ROLE_KEY (service_role)" in out
    if missing:
        assert rc == 1 and written is None


def test_keys_including_the_label_still_announces_it(monkeypatch, capsys):
    rc, out, _ = _run_sync_main(monkeypatch, capsys, ["generate", "--keys", "SUPABASE_SERVICE_ROLE_KEY"])
    assert "RE-MINTED SUPABASE_SERVICE_ROLE_KEY" in out and "NOT WRITTEN" not in out


def test_not_written_path_never_prints_a_secret(capsys):
    from pmoves.tools.secrets_sync import announce_jwt_events

    events = [{"label": _FAKE, "role": _FAKE, "action": "reminted", "reason": _FAKE},
              {"label": "SERVICE_ROLE_KEY", "role": "service_role", "action": "reminted", "reason": "expired" + _FAKE}]
    announce_jwt_events(events, docs=[], written_labels=set())
    printed = capsys.readouterr().out
    assert "NOT WRITTEN" in printed and _FAKE not in printed and "FAKE-SECRET" not in printed


def test_override_and_reset_blocks_are_parsed_as_data_not_dropped(tmp_path):
    """r4428996874: a label named only inside an !override env list must still
    make its service a consumer."""
    from pmoves.tools.secrets_sync import load_compose_docs

    f = tmp_path / "docker-compose.overlay.yml"
    f.write_text('services:\n  studio:\n    environment: !override\n      - SUPABASE_SERVICE_KEY=${SUPABASE_SERVICE_ROLE_KEY:-}\n  voice:\n    deploy: !reset {}\n    build:\n      args: !override\n        ANON: ${NEXT_PUBLIC_SUPABASE_ANON_KEY}\n', encoding='utf-8')
    docs, skipped = load_compose_docs([f])
    assert skipped == []
    assert compose_consumers(["SUPABASE_SERVICE_ROLE_KEY"], docs) == ["studio"]
    assert compose_consumers(["NEXT_PUBLIC_SUPABASE_ANON_KEY"], docs) == ["voice"]



@pytest.mark.parametrize(
    "withhold, argv",
    [("optional", ["generate"]),                          # optional entry, vetoed silently
     ("required", ["generate", "--allow-missing"])],      # required, vetoed, run continues
    ids=["optional-entry", "allow-missing"],
)
def test_a_remint_withheld_by_build_outputs_is_not_written(withhold, argv, monkeypatch, capsys):
    """r4429289224: written_labels must come from what build_outputs EMITTED,
    not from entries that merely survived --keys."""
    rc, out, written = _run_sync_main(monkeypatch, capsys, argv, withhold=withhold)
    assert rc == 0
    assert "SUPABASE_SERVICE_ROLE_KEY" not in (written or {}).get("env.tier-agent", {})
    assert "RE-MINTED" not in out and "RECREATE" not in out
    assert "NOT WRITTEN SUPABASE_SERVICE_ROLE_KEY (service_role)" in out


def test_emitted_labels_maps_target_keys_back_to_labels():
    from pmoves.tools import secrets_sync as ss

    entries = [ss.Entry(id="a", label="A", required=True,
                        targets=[ss.Target(file="f1", key="A_KEY")], aliases=("A_OLD",)),
               ss.Entry(id="b", label="B", required=False, targets=[ss.Target(file="f2", key="B")])]
    assert ss.emitted_labels(entries, {"f1": {"A_KEY": "v"}}) == {"A", "A_OLD"}
    assert ss.emitted_labels(entries, {"f1": {}, "f2": {"B": "v"}}) == {"B"}
    assert ss.emitted_labels(entries, {"f2": {"A_KEY": "v"}}) == set()   # right key, wrong file


# ── from #3434 (main): the label consumers read first refreshes too ─────────


def test_fill_refreshes_the_service_key_label_consumers_read_first():
    # cipher auth.ts reads SUPABASE_SERVICE_KEY ?? SERVICE_ROLE_KEY — the
    # first label must refresh too, not just the ROLE_KEY aliases.
    dead = _expired_jwt(_SECRET, "service_role", exp=int(time.time()) - 3600)
    # #3433: refreshes need the local compose runtime STATED (same as the #3410 tests).
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SUPABASE_SERVICE_KEY": dead,
                               "SUPABASE_RUNTIME": "compose"})
    assert out["SUPABASE_SERVICE_KEY"] != dead
    claims = _decode_claims(out["SUPABASE_SERVICE_KEY"])
    assert claims["role"] == "service_role"
    assert claims["exp"] > int(time.time()) + 9 * 365 * 86400


# ── one role, one key (#3434 merge: SUPABASE_SERVICE_KEY joins the map) ────
# The measured knuckles shape after the #3410 funnel run (2026-10-31, booleans
# only): SUPABASE_SERVICE_ROLE_KEY set-but-EMPTY; SERVICE_ROLE_KEY (Kong's key)
# live, iss supabase-local, verifies under JWT_SECRET only; SUPABASE_SERVICE_KEY
# live, verifies under SUPABASE_JWT_SECRET; the two secrets differ.


def _knuckles_shape():
    kong_key_wrong_secret = derive_supabase_jwt(_OTHER, "service_role", exp=_LIVE)
    good_service_key = derive_supabase_jwt(_VERIFIER, "service_role", iat=1_700_000_000, exp=_LIVE)
    return {"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
            "SUPABASE_SERVICE_ROLE_KEY": "", "SERVICE_ROLE_KEY": kong_key_wrong_secret,
            "SUPABASE_SERVICE_KEY": good_service_key}, good_service_key


def test_stale_and_absent_labels_adopt_the_live_verifying_sibling():
    secrets, good = _knuckles_shape()
    events = []
    out = fill_self_generated(secrets, events=events, local_services=_SERVICES)
    # every service_role label ends on the ONE key that already verifies
    assert out["SUPABASE_SERVICE_ROLE_KEY"] == out["SERVICE_ROLE_KEY"] == out["SUPABASE_SERVICE_KEY"] == good
    assert out["SUPABASE_KEY"] == good   # #3498: the alias takes the same role key
    got = {(e["label"], e["action"], e["reason"]) for e in events if e["role"] == "service_role"}
    assert got == {("SERVICE_ROLE_KEY", "reminted", "signed_with_other_secret"),
                   ("SUPABASE_SERVICE_ROLE_KEY", "filled", "absent"),
                   ("SUPABASE_KEY", "filled", "absent")}   # SERVICE_KEY untouched


def test_knuckles_shape_after_the_funnel_passes_both_gates():
    """End to end with the cipher check: Kong's key (its own expression) equals
    what cipher presents AND verifies under PostgREST's secret."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "cipher_service_key_check_t", Path(__file__).resolve().parents[1] / "cipher_service_key_check.py")
    ck = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ck)
    secrets, _ = _knuckles_shape()
    before = ck.assess(secrets, {"cipher": "${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}",
                                 "gateway": "${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}",
                                 "pgrst_secret": "${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}"})
    assert [f["code"] for f in before["findings"]] == ["wrong_pair_signature"]   # Kong admits, PostgREST refuses
    out = fill_self_generated(secrets, local_services=_SERVICES)
    after = ck.assess(out, {"cipher": "${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}",
                            "gateway": "${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}",
                            "pgrst_secret": "${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}"})
    assert after["status"] == "ok", after["findings"]


def test_anon_role_adopts_its_verifying_sibling_in_kongs_order():
    good = derive_supabase_jwt(_VERIFIER, "anon", iat=1_700_000_000, exp=_LIVE)
    wrong = derive_supabase_jwt(_OTHER, "anon", exp=_LIVE)
    out = fill_self_generated({"JWT_SECRET": _OTHER, "SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "ANON_KEY": wrong, "SUPABASE_ANON_KEY": "", "NEXT_PUBLIC_SUPABASE_ANON_KEY": good},
                              local_services=_SERVICES)
    assert out["ANON_KEY"] == out["SUPABASE_ANON_KEY"] == out["NEXT_PUBLIC_SUPABASE_ANON_KEY"] == good


def test_an_expired_or_foreign_sibling_is_never_adopted():
    dead_good = derive_supabase_jwt(_VERIFIER, "service_role", iat=1, exp=int(time.time()) - 5)
    foreign = _jwt({"alg": "HS256"}, {"role": "service_role", "exp": _LIVE}, secret="cloud")
    for donor_candidate in (dead_good, foreign):
        out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                                   "SUPABASE_SERVICE_KEY": donor_candidate, "SERVICE_ROLE_KEY": ""},
                                  local_services=_SERVICES)
        assert out["SERVICE_ROLE_KEY"] != donor_candidate
        assert _signed_by(out["SERVICE_ROLE_KEY"], _VERIFIER)


# ── #3433 review issuecomment-6550168885 P3: exp types ─────────────────────


def test_exp_claim_accepts_int_and_float_not_bool():
    f = _jwt({"alg": "HS256"}, {"role": "anon", "exp": 1799535600.5}, secret=_SECRET)
    b = _jwt({"alg": "HS256"}, {"role": "anon", "exp": True}, secret=_SECRET)
    assert _jwt_exp_claim(f) == 1799535600.5
    assert _jwt_exp_claim(b) is None


def test_a_float_exp_in_the_past_is_expired_and_never_adopted():
    """Reviewer's input: a token signed with V carrying exp=float(now-100) was
    adopted as donor because a float exp read as 'no expiry'."""
    dead_float = _jwt({"alg": "HS256", "typ": "JWT"},
                      {"role": "service_role", "iss": "supabase-local", "exp": float(time.time() - 100)}, secret=_VERIFIER)
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_SERVICE_KEY": dead_float, "SERVICE_ROLE_KEY": ""},
                              events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] != dead_float and out["SUPABASE_SERVICE_KEY"] != dead_float
    assert ("SUPABASE_SERVICE_KEY", "reminted", "expired") in {(e["label"], e["action"], e["reason"]) for e in events}


@pytest.mark.parametrize("bad_exp", ["2099-01-01", True, [1], {"t": 1}])
def test_a_non_numeric_exp_is_unknown_never_live_never_adopted(bad_exp):
    weird = _jwt({"alg": "HS256", "typ": "JWT"},
                 {"role": "service_role", "iss": "supabase-local", "exp": bad_exp}, secret=_VERIFIER)
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_SERVICE_KEY": weird, "SERVICE_ROLE_KEY": ""},
                              events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] != weird            # not adopted as donor
    assert ("SUPABASE_SERVICE_KEY", "reminted", "malformed_exp") in {(e["label"], e["action"], e["reason"]) for e in events}


# ── #3433 review issuecomment-6550168885 P2: one role, one key, always ─────


def test_two_divergent_live_verifying_keys_converge_on_kongs_label():
    """Reviewer input (a): two distinct live service values, no events before."""
    now = int(time.time())
    kong_label = derive_supabase_jwt(_VERIFIER, "service_role")
    other = derive_supabase_jwt(_VERIFIER, "service_role", iat=now, exp=now + 9999)
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_SERVICE_ROLE_KEY": kong_label, "SERVICE_ROLE_KEY": other},
                              events=events, local_services=_SERVICES)
    vals = {out[lb] for lb in ("SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY")}
    assert vals == {kong_label}            # Kong's own consumer-key label wins
    assert ("SERVICE_ROLE_KEY", "reminted", "converged_to_role_key") in {
        (e["label"], e["action"], e["reason"]) for e in events}


def test_an_anon_token_under_a_service_label_is_role_mismatch():
    """Reviewer input (b): a live, verifying anon token sat as Kong's service key."""
    anon_in_service = derive_supabase_jwt(_VERIFIER, "anon")
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_SERVICE_ROLE_KEY": anon_in_service},
                              events=events, local_services=_SERVICES)
    for lb in ("SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY"):
        assert _decode_claims(out[lb])["role"] == "service_role", lb
    assert len({out[lb] for lb in ("SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY")}) == 1
    assert ("SUPABASE_SERVICE_ROLE_KEY", "reminted", "role_mismatch") in {
        (e["label"], e["action"], e["reason"]) for e in events}


def test_role_mismatch_obeys_the_runtime_gate_and_ownership():
    anon_in_service = derive_supabase_jwt(_VERIFIER, "anon")
    foreign_anon = _jwt({"alg": "HS256"}, {"role": "anon", "exp": _LIVE}, secret="cloud")
    for value, ctx, reason in ((anon_in_service, {}, "runtime_unknown"),
                               (foreign_anon, {"SUPABASE_RUNTIME": "compose"}, "not_minted_here")):
        events = []
        out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_SERVICE_ROLE_KEY": value, **ctx},
                                  events=events, local_services=_SERVICES)
        assert out["SUPABASE_SERVICE_ROLE_KEY"] == value
        assert ("SUPABASE_SERVICE_ROLE_KEY", "left_unchanged", reason) in {
            (e["label"], e["action"], e["reason"]) for e in events}


def test_convergence_never_overwrites_a_foreign_key_and_reports_it():
    kong_label = derive_supabase_jwt(_VERIFIER, "service_role")
    rs = _jwt({"alg": "RS256", "typ": "JWT"}, {"role": "service_role", "exp": _LIVE})
    for foreign in (rs, "sb_secret_hosted_opaque"):
        events = []
        out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                                   "SUPABASE_SERVICE_ROLE_KEY": kong_label, "SUPABASE_SERVICE_KEY": foreign},
                                  events=events, local_services=_SERVICES)
        assert out["SUPABASE_SERVICE_KEY"] == foreign
        assert out["SERVICE_ROLE_KEY"] == kong_label
        assert ("SUPABASE_SERVICE_KEY", "left_unchanged", "divergent_foreign") in {
            (e["label"], e["action"], e["reason"]) for e in events}


def test_convergence_waits_for_a_stated_local_runtime():
    now = int(time.time())
    a = derive_supabase_jwt(_VERIFIER, "service_role")
    b = derive_supabase_jwt(_VERIFIER, "service_role", iat=now, exp=now + 9999)
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_SERVICE_ROLE_KEY": a,
                               "SERVICE_ROLE_KEY": b}, events=events, local_services=_SERVICES)
    assert out["SERVICE_ROLE_KEY"] == b
    assert ("SERVICE_ROLE_KEY", "left_unchanged", "runtime_unknown") in {
        (e["label"], e["action"], e["reason"]) for e in events}


def test_converged_and_divergent_events_print_closed_text(capsys):
    from pmoves.tools.secrets_sync import _refusal_text, announce_jwt_events

    print(_refusal_text({"label": "SUPABASE_SERVICE_KEY", "reason": "divergent_foreign"}, {}))
    announce_jwt_events([{"label": "SERVICE_ROLE_KEY", "role": "service_role", "action": "reminted",
                          "reason": "converged_to_role_key"}], docs=[])
    out = capsys.readouterr().out
    assert "SUPABASE_SERVICE_KEY left unchanged: differs from the role's key" in out
    assert "RE-MINTED SERVICE_ROLE_KEY (service_role): converged_to_role_key" in out
    assert "<unrecognised>" not in out


# ── #3433 re-review at d5e1b6d19 P3: non-finite and null exp ───────────────
# Python's json emits/accepts NaN, Infinity, -Infinity literals, so a token
# signed with our secret can carry them. None of them is a NumericDate.

_NONFINITE = {"nan": float("nan"), "inf": float("inf"), "-inf": float("-inf"), "null": None}


def _svc_token(exp):
    return _jwt({"alg": "HS256", "typ": "JWT"},
                {"role": "service_role", "iss": "supabase-local", "exp": exp}, secret=_VERIFIER)


@pytest.mark.parametrize("kind", list(_NONFINITE))
def test_nonfinite_or_null_exp_is_malformed_not_numeric_not_absent(kind):
    from pmoves.tools.secrets_self_generated import _exp_state

    tok = _svc_token(_NONFINITE[kind])
    payload = base64.urlsafe_b64decode(tok.split(".")[1] + "==").decode()
    assert {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity", "null": "null"}[kind] in payload
    assert _exp_state(tok) == "malformed"
    assert _jwt_exp_claim(tok) is None
    no_key = _jwt({"alg": "HS256"}, {"role": "service_role"}, secret=_VERIFIER)
    assert _exp_state(no_key) == "absent"     # MISSING key stays absent


@pytest.mark.parametrize("kind", list(_NONFINITE))
def test_nonfinite_or_null_exp_is_never_adopted_and_is_reminted(kind):
    """Infinity used to be adopted as donor forever; -Infinity read as expired;
    null read as 'no exp'."""
    tok = _svc_token(_NONFINITE[kind])
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_SERVICE_KEY": tok, "SERVICE_ROLE_KEY": ""},
                              events=events, local_services=_SERVICES)
    vals = {out[lb] for lb in ("SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY")}
    assert tok not in vals and len(vals) == 1
    assert ("SUPABASE_SERVICE_KEY", "reminted", "malformed_exp") in {
        (e["label"], e["action"], e["reason"]) for e in events}


@pytest.mark.parametrize("kind", list(_NONFINITE))
def test_nonfinite_or_null_sibling_converges_not_divergent_foreign(kind):
    """NaN read numeric-but-never-live: the label was neither stale nor the role
    key, got 'divergent_foreign', and the role ended on TWO keys."""
    good = derive_supabase_jwt(_VERIFIER, "service_role")
    tok = _svc_token(_NONFINITE[kind])
    events = []
    out = fill_self_generated({"SUPABASE_JWT_SECRET": _VERIFIER, "SUPABASE_RUNTIME": "compose",
                               "SUPABASE_SERVICE_ROLE_KEY": good, "SUPABASE_SERVICE_KEY": tok},
                              events=events, local_services=_SERVICES)
    assert {out[lb] for lb in ("SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY")} == {good}
    reasons = {(e["label"], e["reason"]) for e in events}
    assert ("SUPABASE_SERVICE_KEY", "malformed_exp") in reasons
    assert ("SUPABASE_SERVICE_KEY", "divergent_foreign") not in reasons


@pytest.mark.parametrize("kind", list(_NONFINITE) + ["bool"])
def test_cipher_check_treats_nonfinite_null_or_bool_exp_as_unmeasured(kind):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "cipher_service_key_check_nf", Path(__file__).resolve().parents[1] / "cipher_service_key_check.py")
    ck = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ck)
    tok = _svc_token(True if kind == "bool" else _NONFINITE[kind])
    expr = "${SUPABASE_SERVICE_ROLE_KEY:-${SERVICE_ROLE_KEY:-}}"
    v = ck.assess({"SUPABASE_SERVICE_ROLE_KEY": tok, "SUPABASE_JWT_SECRET": _VERIFIER},
                  {"cipher": expr, "gateway": expr, "pgrst_secret": "${SUPABASE_JWT_SECRET:-${JWT_SECRET:-}}"})
    assert v["facets"]["exp_in_past"] is None        # neither 'live' nor 'expired'
    assert v["exit"] == 3 and "expired" not in [f["code"] for f in v["findings"]]
    assert not ck._live_service_role(tok, _VERIFIER, int(time.time()))


# --- SUPABASE_KEY alias (#3498: no longer shipped from GitHub Prod) ---


def test_fill_mints_supabase_key_as_service_role_alias_on_a_fresh_node():
    # A fresh node has only its JWT secret. SUPABASE_KEY must come out as the
    # SAME service-role key as its siblings, not a second service key.
    out = fill_self_generated({"JWT_SECRET": _SECRET})
    assert out["SUPABASE_KEY"] == out["SUPABASE_SERVICE_ROLE_KEY"] == out["SERVICE_ROLE_KEY"]
    payload = out["SUPABASE_KEY"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert claims["role"] == "service_role"
    assert "SUPABASE_KEY" in SELF_GENERATED


def test_fill_adopts_live_service_role_key_into_absent_supabase_key():
    now = int(time.time())
    live = derive_supabase_jwt(_SECRET, "service_role", iat=now, exp=now + 86400)
    out = fill_self_generated({"JWT_SECRET": _SECRET, "SUPABASE_SERVICE_ROLE_KEY": live})
    assert out["SUPABASE_KEY"] == live


# ── durable convergence: the funnel's decisions must reach env.shared ──────
# (register lane ops/spark-jwt-secret-reconcile-2026-12-17, follow-up (1),
# NOTE 2026-12-17T17:15:15Z): fill_self_generated converged only the funnel
# OUTPUTS (tier files); env.shared kept stale material, so every later
# rotate -> chit-export -> funnel round re-imported stale values and re-minted
# from scratch (kong_stale_for_env three times on SPARK; copy-rotates
# destroyed by the next funnel). secrets_jwt_durable_converge runs the SAME
# decision function against the env.shared map and writes every moved label
# back through bootstrap_env.rotate_secret -- BEFORE chit-export seals the
# bundle -- so the next funnel round finds a live donor and ADOPTS.

from pmoves.tools import secrets_jwt_durable_converge as dc  # noqa: E402
from pmoves.tools._secrets_common import parse_env_file  # noqa: E402


def _durable_tokens():
    """The measured SPARK shape, as values: a live anon DONOR, an
    other-secret-signed anon alias, an expired this-node service mint."""
    donor = derive_supabase_jwt(_VERIFIER, "anon", iat=1_700_000_000, exp=_LIVE)
    expired = _expired_jwt(_VERIFIER, "service_role", exp=int(time.time()) - 3600)
    foreign_signed = derive_supabase_jwt(_OTHER, "anon", exp=_LIVE)
    return donor, expired, foreign_signed


def _durable_env(tmp_path):
    """env.shared fixture with the stale durable source. Returns (path, tokens, body)."""
    donor, expired, foreign_signed = _durable_tokens()
    body = "\n".join([
        "# env.shared fixture",
        f"JWT_SECRET={_OTHER}",
        f"SUPABASE_JWT_SECRET={_VERIFIER}",
        "SUPABASE_RUNTIME=compose",
        f"SUPABASE_ANON_KEY={donor}",
        f"ANON_KEY={foreign_signed}",
        f"SUPABASE_SERVICE_KEY={expired}",
        f"SERVICE_ROLE_KEY={expired}",
        "OTHER_LABEL=untouched",
        # SUPABASE_SERVICE_ROLE_KEY, SUPABASE_KEY, NEXT_PUBLIC_SUPABASE_ANON_KEY absent
    ]) + "\n"
    p = tmp_path / "env.shared"
    p.write_text(body, encoding="utf-8")
    return p, {"donor": donor, "expired": expired, "foreign": foreign_signed}, body


def _durable_isolate(monkeypatch):
    """Pin the context keys and the compose surface so tests are offline and
    deterministic: the shell exports nothing, _compose_context reports the
    known local service set and no docs."""
    for k in ("SUPABASE_RUNTIME", "SUPABASE_URL", "SUPABASE_REST_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(dc, "_compose_context", lambda: (_SERVICES, []))


def test_durable_converges_a_stale_source_in_one_pass(tmp_path, monkeypatch, capsys):
    p, tokens, _ = _durable_env(tmp_path)
    _durable_isolate(monkeypatch)
    assert dc.main(["--env-file", str(p)]) == 0
    vals = parse_env_file(p)
    # the live donor is adopted at the source, byte-identical
    assert vals["SUPABASE_ANON_KEY"] == tokens["donor"]
    assert vals["ANON_KEY"] == vals["NEXT_PUBLIC_SUPABASE_ANON_KEY"] == tokens["donor"]
    # the service_role mints converge onto ONE fresh rolling key, including
    # SUPABASE_SERVICE_ROLE_KEY, which was ABSENT from env.shared. SUPABASE_KEY
    # (also absent) is deliberately NOT filled: oversubscribed label.
    svc = {vals[k] for k in ("SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY",
                             "SERVICE_ROLE_KEY")}
    assert len(svc) == 1
    assert "SUPABASE_KEY" not in vals
    claims = _decode_claims(svc.pop())
    assert claims["role"] == "service_role"
    assert claims["exp"] > int(time.time()) + 9 * 365 * 86400
    assert vals["OTHER_LABEL"] == "untouched" and vals["JWT_SECRET"] == _OTHER
    out = capsys.readouterr().out
    assert "converged" in out and "ANON_KEY" in out and "SUPABASE_SERVICE_ROLE_KEY" in out
    # names only: no value ever reaches the announcement
    for secret in (tokens["donor"], tokens["expired"], tokens["foreign"], _VERIFIER, _OTHER):
        assert secret not in out


def test_durable_writes_are_surgical_single_line_replaces(tmp_path, monkeypatch):
    p, _, _ = _durable_env(tmp_path)
    _durable_isolate(monkeypatch)
    assert dc.main(["--env-file", str(p)]) == 0
    lines = p.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# env.shared fixture"  # comments and ordering preserved
    assert any(line == "OTHER_LABEL=untouched" for line in lines)
    keys = [l.split("=", 1)[0] for l in lines if "=" in l and not l.startswith("#")]
    assert len(keys) == len(set(keys))  # no duplicate keys introduced


def test_second_funnel_is_a_noop(tmp_path, monkeypatch, capsys):
    """THE NEGATIVE CONTROL: one funnel converges the stale durable source;
    the second run changes nothing at all -- no re-mint, no write, no churn."""
    p, _, _ = _durable_env(tmp_path)
    _durable_isolate(monkeypatch)
    assert dc.main(["--env-file", str(p)]) == 0
    capsys.readouterr()  # discard the first run's output
    after_first = p.read_text(encoding="utf-8")
    assert dc.main(["--env-file", str(p)]) == 0
    assert p.read_text(encoding="utf-8") == after_first  # byte-identical
    out = capsys.readouterr().out
    assert "already live" in out
    assert "RE-MINTED" not in out and "NOT WRITTEN" not in out
    plan_again = dc.plan(p, environ={}, local_services=_SERVICES)
    assert plan_again.status == "planned" and plan_again.changes == {}


def test_the_funnel_adopts_after_durable_convergence(tmp_path, monkeypatch):
    """The funnel-level negative control: after the durable convergence, the
    NEXT funnel round (decode the sealed bundle == parse env.shared, then run
    fill_self_generated exactly as secrets_sync.main does) re-mints NOTHING
    and materializes tier values byte-equal to the durable source."""
    p, tokens, _ = _durable_env(tmp_path)
    _durable_isolate(monkeypatch)
    assert dc.main(["--env-file", str(p)]) == 0
    vals = parse_env_file(p)
    events: list = []
    out = fill_self_generated(vals, context={**vals}, events=events, local_services=_SERVICES)
    # Nothing is re-minted. The ONE permitted event is the funnel's pre-existing
    # fill of an absent SUPABASE_KEY into the tier OUTPUTS: the durable step
    # never writes that label (oversubscribed; see dc.EXCLUDED_KEYS).
    assert [(e["label"], e["action"]) for e in events] == [("SUPABASE_KEY", "filled")], events
    for lb in ("ANON_KEY", "SUPABASE_ANON_KEY", "NEXT_PUBLIC_SUPABASE_ANON_KEY",
               "SUPABASE_SERVICE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY"):
        assert out[lb] == vals[lb], lb


def test_durable_never_rewrites_a_foreign_key(tmp_path, monkeypatch, capsys):
    """A cloud-anon token under both anon labels is not ours and not stale:
    it stays in env.shared byte-identical (divergent-foreign once the absent
    sibling is filled), announced by name."""
    cloud = _jwt({"alg": "HS256", "typ": "JWT"},
                 {"iss": "supabase", "ref": "abcd", "role": "anon", "exp": _LIVE},
                 secret="cloud-secret")
    body = (f"JWT_SECRET={_OTHER}\nSUPABASE_JWT_SECRET={_VERIFIER}\n"
            f"SUPABASE_RUNTIME=compose\nSUPABASE_ANON_KEY={cloud}\nANON_KEY={cloud}\n")
    p = tmp_path / "env.shared"
    p.write_text(body, encoding="utf-8")
    _durable_isolate(monkeypatch)
    assert dc.main(["--env-file", str(p)]) == 0
    vals = parse_env_file(p)
    assert vals["SUPABASE_ANON_KEY"] == cloud and vals["ANON_KEY"] == cloud
    out = capsys.readouterr().out
    assert "left unchanged" in out and cloud not in out


def test_durable_without_a_verifier_secret_is_a_noop(tmp_path):
    p = tmp_path / "env.shared"
    p.write_text("OTHER=1\nANON_KEY=whatever\n", encoding="utf-8")
    before = p.read_text(encoding="utf-8")
    plan_ = dc.plan(p, environ={}, local_services=_SERVICES)
    assert plan_.status == "skipped" and plan_.changes == {}
    assert p.read_text(encoding="utf-8") == before


def test_durable_missing_env_shared_is_could_not_measure(tmp_path, capsys):
    assert dc.main(["--env-file", str(tmp_path / "absent")]) == 3
    assert "COULD-NOT-MEASURE" in capsys.readouterr().err


def test_durable_dry_run_writes_nothing(tmp_path, monkeypatch, capsys):
    p, _, body = _durable_env(tmp_path)
    _durable_isolate(monkeypatch)
    assert dc.main(["--env-file", str(p), "--dry-run"]) == 0
    assert p.read_text(encoding="utf-8") == body
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "would converge" in out
    # a re-mint that is not written on this run never demands a recreate
    assert "NOT WRITTEN" in out and "RECREATE" not in out


def test_durable_shell_env_shadows_the_file_context(tmp_path):
    """Context precedence matches secrets_sync.runtime_context: the shell wins
    over the file, INCLUDING set-but-empty (which makes the gate UNKNOWN).
    Absent labels are filled from the verifier secret either way (that mint
    needs no runtime gate -- same as the funnel); the STALE labels move only
    when the local compose stack is the stated verifier."""
    p, tokens, _ = _durable_env(tmp_path)
    plan_empty = dc.plan(p, environ={"SUPABASE_RUNTIME": ""}, local_services=_SERVICES)
    assert plan_empty.status == "planned"
    # only the ABSENT labels move; every stale label is refused (the refusal
    # reason carries the expired_ prefix where the why was expiry)
    assert set(plan_empty.changes) == {
        "NEXT_PUBLIC_SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY"}
    assert {e["reason"] for e in plan_empty.events if e["action"] == "left_unchanged"} == {
        "empty_SUPABASE_RUNTIME", "expired_empty_SUPABASE_RUNTIME"}
    assert all(e["action"] != "reminted" for e in plan_empty.events)
    plan_compose = dc.plan(p, environ={"SUPABASE_RUNTIME": "compose"}, local_services=_SERVICES)
    assert set(plan_compose.changes) == {
        "ANON_KEY", "NEXT_PUBLIC_SUPABASE_ANON_KEY", "SUPABASE_SERVICE_KEY",
        "SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY"}
    assert plan_compose.changes["ANON_KEY"] == tokens["donor"]


def test_durable_never_writes_supabase_key(tmp_path, monkeypatch, capsys):
    """SUPABASE_KEY is oversubscribed: the transcribe stack reads it expecting
    the ANON role while the role map calls it service_role. Measured on SPARK
    2026-12-20 (zero-write dry run): the step computed a service_role re-mint
    for a node holding an anon token there. It must leave whatever the node
    holds -- an anon token byte-identical, or nothing -- and never write."""
    p, tokens, _ = _durable_env(tmp_path)
    _durable_isolate(monkeypatch)

    assert dc.main(["--env-file", str(p)]) == 0  # absent stays absent
    assert "SUPABASE_KEY" not in parse_env_file(p)

    # An anon token stays byte-identical whatever the runtime context says.
    p.write_text(p.read_text(encoding="utf-8") + f"SUPABASE_KEY={tokens['donor']}\n", encoding="utf-8")
    for environ in ({}, {"SUPABASE_RUNTIME": "compose"}):
        durable_plan = dc.plan(p, environ=environ, local_services=_SERVICES)
        assert durable_plan.status == "planned" and durable_plan.changes == {}, environ
    capsys.readouterr()
    assert dc.main(["--env-file", str(p)]) == 0
    assert parse_env_file(p)["SUPABASE_KEY"] == tokens["donor"]
    out = capsys.readouterr().out
    assert "SUPABASE_KEY" in out and tokens["donor"] not in out  # named, never shown


def test_refused_labels_are_not_reported_as_already_live(capsys):
    """Archon review of a632712f1 (2026-12-20), D1: with the summary keyed on the
    write set, a node holding a REFUSED foreign label would read "env.shared
    already live" -- for a key that is not live and was not written."""
    foreign = {"label": "SERVICE_ROLE_KEY", "role": "service_role",
               "action": "left_unchanged", "reason": "divergent-foreign"}
    excluded = {"label": "SUPABASE_KEY", "role": "service_role",
                "action": "filled", "reason": "absent"}
    context = {"SUPABASE_RUNTIME": "compose"}
    sources = {k: "secret map" for k in dc._CONTEXT_KEYS}

    def run(events, dry_run):
        dc.announce(dc.DurablePlan(status="planned", changes={}, events=events,
                                   context=context, sources=sources),
                    written=set(), failed=[], dry_run=dry_run,
                    local_services=_SERVICES, docs=[])
        return capsys.readouterr().out

    out = run([foreign], dry_run=False)
    assert "already live" not in out and "nothing written to env.shared: 1 label(s)" in out
    assert "already live" in run([excluded], dry_run=False)
    assert "already live" not in run([foreign], dry_run=True)
