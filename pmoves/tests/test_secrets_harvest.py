"""Tests for tools/secrets_harvest.py — the guard in front of the funnel's mint.

WHY THIS EXISTS
---------------
``make secrets-funnel`` calls ``secrets-ensure-generated`` unconditionally, and
that step mints every key in ``SECRETS_ENSURE_KEYS`` whose env.shared slot is
absent or empty. On a node in the recovery state this PR describes -- env.shared
has lost the value but a RUNNING container still holds it -- the mint is not a
bootstrap. It is a silent replacement of live cryptographic material, and
``secrets-funnel-sync`` materializes it into the tier files on the very next
line. A later pooler recreation then receives a different ``VAULT_ENC_KEY`` and
can no longer decrypt existing tenant credentials, nor the yt OAuth cookies the
same key protects. Documentation cannot guard a step that fires automatically.

The classifier answers ONE question, and it is not "is this node new?" --
it is "does any running container or persisted volume hold state encrypted
under the old value?". Three answers, three behaviours:

  STATE 1  no holder, no state volume      -> MINT (correct, not degraded)
  STATE 2  a running container holds it    -> HARVEST (never mint over it)
  STATE 3  no holder, state volume present -> REFUSE (harvest impossible AND
                                               minting destructive)

State 3 must fail CLOSED. A mint that destroys tenant credentials is the worst
outcome available here, so an unnecessary refusal is strictly preferable to an
unnecessary mint.

No test in this file executes docker. Every probe is a fake.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_MOD_PATH = Path(__file__).resolve().parents[1] / "tools" / "secrets_harvest.py"
_spec = importlib.util.spec_from_file_location("secrets_harvest_under_test", _MOD_PATH)
sh = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = sh
_spec.loader.exec_module(sh)

REGISTRY = Path(__file__).resolve().parents[1] / "bootstrap" / "registry.json"

# Values below are TEST FIXTURES invented for these tests. They are not, and must
# never be, real material: the tool's contract is that it never prints a value,
# so a test that needed a real one would be testing the wrong thing.
FAKE_HEX32 = "0123456789abcdef0123456789abcdef"
FAKE_HEX32_OTHER = "fedcba9876543210fedcba9876543210"
FAKE_URLSAFE64 = "A" * 64


class FakeProbe:
    """Stands in for the host-side docker probe.

    Mirrors the real probe's interface exactly: container envs are a mapping of
    container name -> {KEY: VALUE}, volumes are bare names. Nothing execs into a
    container; the real probe reads ``docker inspect`` on the host, same as this
    returns canned data.
    """

    def __init__(self, containers=None, volumes=(), available=True):
        self._containers = dict(containers or {})
        self._volumes = list(volumes)
        self._available = available

    def available(self) -> bool:
        return self._available

    def container_envs(self):
        return dict(self._containers)

    def volumes(self):
        return list(self._volumes)


def _env(tmp_path, text="OTHER=keep\n") -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "env.shared"
    p.write_text(text, encoding="utf-8")
    return p


def _plan(env, probe, keys=("VAULT_ENC_KEY",), **kw):
    return sh.build_plan(
        list(keys), env_path=env, probe=probe, registry_path=str(REGISTRY), **kw
    )


def _for(plan, key):
    return next(d for d in plan if d.key == key)


# ---------------------------------------------------------------------------
# STATE 1 — virgin node. Must still bootstrap, unchanged.
# ---------------------------------------------------------------------------


def test_state1_no_holder_no_volume_defers_to_mint(tmp_path):
    env = _env(tmp_path)
    plan = _plan(env, FakeProbe(containers={}, volumes=["portainer_data"]))
    d = _for(plan, "VAULT_ENC_KEY")
    assert d.state == sh.STATE_MINT
    assert d.action == "mint"
    # The guard writes NOTHING in state 1 — bootstrap_env --ensure does the mint,
    # so the existing minting path stays the only minting path.
    assert sh.apply_plan(plan, env_path=env) == []
    assert sh.read_env_value("VAULT_ENC_KEY", env) is None


def test_state1_docker_absent_entirely_defers_to_mint(tmp_path):
    """No docker at all (CI, a fresh laptop) is state 1, not an error."""
    env = _env(tmp_path)
    plan = _plan(env, FakeProbe(available=False))
    assert _for(plan, "VAULT_ENC_KEY").state == sh.STATE_MINT


def test_state1_unrelated_volumes_do_not_trigger_refusal(tmp_path):
    """Only volumes that actually hold state keyed by the secret count."""
    env = _env(tmp_path)
    probe = FakeProbe(
        volumes=["pmoves_qdrant-data", "pmoves_n8n-data", "monitoring_loki-data"]
    )
    assert _for(_plan(env, probe), "VAULT_ENC_KEY").state == sh.STATE_MINT


# ---------------------------------------------------------------------------
# STATE 2 — a running container holds it. Harvest, never mint.
# ---------------------------------------------------------------------------


def test_state2_harvests_the_live_value_byte_for_byte(tmp_path):
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32}},
        volumes=["pmoves_supabase-db-data"],
    )
    plan = _plan(env, probe)
    d = _for(plan, "VAULT_ENC_KEY")
    assert d.state == sh.STATE_HARVEST
    assert d.action == "harvest"
    assert d.holders == ("pmoves-supabase-pooler-1",)

    assert sh.apply_plan(plan, env_path=env) == ["VAULT_ENC_KEY"]
    assert sh.read_env_value("VAULT_ENC_KEY", env) == FAKE_HEX32
    assert sh.read_env_value("OTHER", env) == "keep"


def test_state2_beats_a_present_state_volume(tmp_path):
    """A holder outranks the volume signal: harvest is possible, so harvest."""
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={"pmoves-supabase-analytics-1": {"VAULT_ENC_KEY": FAKE_HEX32}},
        volumes=["pmoves_supabase-db-data"],
    )
    assert _for(_plan(env, probe), "VAULT_ENC_KEY").state == sh.STATE_HARVEST


def test_state2_unanimous_across_many_holders_is_still_a_harvest(tmp_path):
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={
            "pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32},
            "pmoves-supabase-analytics-1": {"VAULT_ENC_KEY": FAKE_HEX32},
            "pmoves-yt-cookie-writer-1": {"VAULT_ENC_KEY": FAKE_HEX32},
        }
    )
    d = _for(_plan(env, probe), "VAULT_ENC_KEY")
    assert d.state == sh.STATE_HARVEST
    assert len(d.holders) == 3


def test_state2_disagreement_refuses_rather_than_guessing(tmp_path):
    """Two live values means we cannot know which one the volumes are keyed to."""
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={
            "pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32},
            "pmoves-supabase-analytics-1": {"VAULT_ENC_KEY": FAKE_HEX32_OTHER},
        }
    )
    d = _for(_plan(env, probe), "VAULT_ENC_KEY")
    assert d.state == sh.STATE_REFUSE
    assert "disagree" in d.reason.lower()
    assert "pmoves-supabase-pooler-1" in d.detail
    assert "pmoves-supabase-analytics-1" in d.detail


def test_state2_placeholder_holder_is_not_a_holder(tmp_path):
    """A container carrying `changeme` holds nothing worth preserving."""
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": "changeme"}}
    )
    assert _for(_plan(env, probe), "VAULT_ENC_KEY").state == sh.STATE_MINT


def test_state2_harvest_is_idempotent(tmp_path):
    """Second pass sees the slot filled and does nothing at all."""
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32}}
    )
    sh.apply_plan(_plan(env, probe), env_path=env)
    before = env.read_text(encoding="utf-8")

    plan2 = _plan(env, probe)
    assert _for(plan2, "VAULT_ENC_KEY").state == sh.STATE_SATISFIED
    assert sh.apply_plan(plan2, env_path=env) == []
    assert env.read_text(encoding="utf-8") == before


def test_state2_shape_mismatch_still_harvests_but_warns(tmp_path):
    """A live value that fails its registry spec is still the fleet's value.

    Refusing on shape would brick recovery on exactly the node that needs it
    (the 4090's urlsafe-instead-of-hex VAULT_ENC_KEY). Desync is the greater
    hazard than a malformed-but-agreed value, so harvest and say so.
    """
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": "not-hex-" * 5}}
    )
    d = _for(_plan(env, probe), "VAULT_ENC_KEY")
    assert d.state == sh.STATE_HARVEST
    assert d.shape_ok is False
    assert "registry" in (d.warning or "").lower()


# ---------------------------------------------------------------------------
# STATE 3 — the dangerous middle. Harvest impossible AND minting destructive.
# ---------------------------------------------------------------------------


def test_state3_volume_without_holder_refuses(tmp_path):
    env = _env(tmp_path)
    probe = FakeProbe(containers={}, volumes=["pmoves_supabase-db-data"])
    d = _for(_plan(env, probe), "VAULT_ENC_KEY")
    assert d.state == sh.STATE_REFUSE
    assert d.action == "refuse"


def test_state3_message_names_the_volume_and_the_key(tmp_path):
    """An operator must be able to act on the refusal without reading the source."""
    env = _env(tmp_path)
    probe = FakeProbe(containers={}, volumes=["pmoves_supabase-db-data"])
    d = _for(_plan(env, probe), "VAULT_ENC_KEY")
    assert "VAULT_ENC_KEY" in d.detail
    assert "pmoves_supabase-db-data" in d.detail
    # and it must say what to DO, not merely that it stopped
    assert "SECRETS_HARVEST_ACK_DESTRUCTIVE" in d.detail


def test_state3_writes_nothing_at_all(tmp_path):
    env = _env(tmp_path)
    before = env.read_text(encoding="utf-8")
    probe = FakeProbe(containers={}, volumes=["pmoves_supabase-db-data"])
    plan = _plan(env, probe)
    assert sh.apply_plan(plan, env_path=env) == []
    assert env.read_text(encoding="utf-8") == before


def test_state3_refusal_is_not_partial(tmp_path):
    """One refusal aborts the whole batch — no key is written.

    A partial apply is the sequencing trap in miniature: some keys correct, some
    minted, and `compose config` green over the top of the damage.
    """
    env = _env(tmp_path)
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"SECRET_KEY_BASE": FAKE_URLSAFE64}},
        volumes=["pmoves_supabase-db-data"],
    )
    plan = _plan(env, probe, keys=("SECRET_KEY_BASE", "VAULT_ENC_KEY"))
    assert _for(plan, "SECRET_KEY_BASE").state == sh.STATE_HARVEST
    assert _for(plan, "VAULT_ENC_KEY").state == sh.STATE_REFUSE

    written = sh.apply_plan(plan, env_path=env)
    assert written == []
    assert sh.read_env_value("SECRET_KEY_BASE", env) is None


def test_state3_ack_is_per_key_not_a_blanket_switch(tmp_path):
    """The escape hatch must name the key, because a blanket `=1` gets pasted."""
    env = _env(tmp_path)
    probe = FakeProbe(containers={}, volumes=["pmoves_supabase-db-data"])

    acked = _plan(
        env,
        probe,
        keys=("SECRET_KEY_BASE", "VAULT_ENC_KEY"),
        ack_destructive={"VAULT_ENC_KEY"},
    )
    assert _for(acked, "VAULT_ENC_KEY").state == sh.STATE_MINT
    assert _for(acked, "SECRET_KEY_BASE").state == sh.STATE_REFUSE

    assert sh.parse_ack("1") == set()
    assert sh.parse_ack("true") == set()
    assert sh.parse_ack("VAULT_ENC_KEY,SECRET_KEY_BASE") == {
        "VAULT_ENC_KEY",
        "SECRET_KEY_BASE",
    }


# ---------------------------------------------------------------------------
# Already-satisfied — the guard must agree with ensure_secret's own predicate.
# ---------------------------------------------------------------------------


def test_a_set_slot_is_never_touched_even_when_it_disagrees_with_the_fleet(tmp_path):
    """The guard fills empty slots. It is not a reconciler and must not rotate."""
    env = _env(tmp_path, "VAULT_ENC_KEY=%s\n" % FAKE_HEX32_OTHER)
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32}}
    )
    plan = _plan(env, probe)
    assert _for(plan, "VAULT_ENC_KEY").state == sh.STATE_SATISFIED
    assert sh.apply_plan(plan, env_path=env) == []
    assert sh.read_env_value("VAULT_ENC_KEY", env) == FAKE_HEX32_OTHER


def test_empty_slot_is_unsatisfied_matching_ensure_secret(tmp_path):
    """`KEY=` is what ensure_secret treats as absent; the guard must agree, or a
    slot exists that the guard skips and the mint then fills."""
    env = _env(tmp_path, "VAULT_ENC_KEY=\n")
    probe = FakeProbe(
        containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32}}
    )
    assert _for(_plan(env, probe), "VAULT_ENC_KEY").state == sh.STATE_HARVEST


# ---------------------------------------------------------------------------
# Exit codes and the no-value-anywhere contract.
# ---------------------------------------------------------------------------


def test_main_exit_codes(tmp_path, monkeypatch):
    env = _env(tmp_path / "a")

    monkeypatch.setattr(sh, "DockerProbe", lambda: FakeProbe(volumes=[]))
    assert sh.main(["--key", "VAULT_ENC_KEY", "--env-file", str(env)]) == 0
    assert sh.read_env_value("VAULT_ENC_KEY", env) is None

    monkeypatch.setattr(
        sh,
        "DockerProbe",
        lambda: FakeProbe(
            containers={"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32}}
        ),
    )
    assert sh.main(["--key", "VAULT_ENC_KEY", "--env-file", str(env)]) == 0
    assert sh.read_env_value("VAULT_ENC_KEY", env) == FAKE_HEX32

    env2 = _env(tmp_path / "b")
    monkeypatch.setattr(
        sh, "DockerProbe", lambda: FakeProbe(volumes=["pmoves_supabase-db-data"])
    )
    assert sh.main(["--key", "VAULT_ENC_KEY", "--env-file", str(env2)]) == 3


def test_no_output_path_ever_renders_a_value(tmp_path, monkeypatch, capsys):
    """The whole point of harvesting host-side is that the value stays unseen.

    A tool that prints `VAULT_ENC_KEY=<live>` into a make log has moved the
    secret from a container's environment into everyone's scrollback.
    """
    env = _env(tmp_path)
    monkeypatch.setattr(
        sh,
        "DockerProbe",
        lambda: FakeProbe(
            containers={
                "pmoves-supabase-pooler-1": {
                    "VAULT_ENC_KEY": FAKE_HEX32,
                    "SECRET_KEY_BASE": FAKE_URLSAFE64,
                }
            }
        ),
    )
    rc = sh.main(
        ["--key", "VAULT_ENC_KEY", "--key", "SECRET_KEY_BASE", "--env-file", str(env)]
    )
    assert rc == 0
    out = capsys.readouterr()
    blob = out.out + out.err
    assert FAKE_HEX32 not in blob
    assert FAKE_URLSAFE64 not in blob
    # not even a masked prefix — runtime_secrets_hydrate's `abcd...wxyz` style
    # leaks 8 characters into the same log.
    assert FAKE_HEX32[:4] not in blob
    assert "VAULT_ENC_KEY" in blob  # the NAME is the whole report


def test_refusal_message_carries_no_value(tmp_path, monkeypatch, capsys):
    env = _env(tmp_path)
    monkeypatch.setattr(
        sh,
        "DockerProbe",
        lambda: FakeProbe(
            containers={
                "pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32},
                "pmoves-supabase-analytics-1": {"VAULT_ENC_KEY": FAKE_HEX32_OTHER},
            }
        ),
    )
    assert sh.main(["--key", "VAULT_ENC_KEY", "--env-file", str(env)]) == 3
    out = capsys.readouterr()
    blob = out.out + out.err
    assert FAKE_HEX32 not in blob
    assert FAKE_HEX32_OTHER not in blob
    assert "pmoves-supabase-pooler-1" in blob
    assert "pmoves-supabase-analytics-1" in blob


def test_unknown_key_has_no_spec_and_is_left_to_mint(tmp_path):
    """A key with no declared holders/volumes cannot be classified as state 3.

    Inventing a refusal for a key we know nothing about would block the funnel
    on every node for no measured reason.
    """
    env = _env(tmp_path)
    probe = FakeProbe(volumes=["pmoves_supabase-db-data"])
    d = _for(_plan(env, probe, keys=("SOME_UNRELATED_KEY",)), "SOME_UNRELATED_KEY")
    assert d.state == sh.STATE_MINT


# ---------------------------------------------------------------------------
# Wiring — a guard that is not in front of the mint is not a guard.
# ---------------------------------------------------------------------------

MK = Path(__file__).resolve().parents[1] / "mk" / "codex.mk"


def _ensure_generated_recipe() -> str:
    """The recipe body of secrets-ensure-generated, comments stripped."""
    lines = MK.read_text(encoding="utf-8").split("\n")
    start = next(
        i for i, l in enumerate(lines) if l.startswith("secrets-ensure-generated:")
    )
    body = []
    for line in lines[start + 1 :]:
        if line and not line.startswith("\t"):
            break
        if line.startswith("\t@#"):
            continue
        body.append(line)
    return "\n".join(body)


def test_the_guard_runs_before_the_mint():
    recipe = _ensure_generated_recipe()
    guard = recipe.index("tools/secrets_harvest.py")
    mint = recipe.index("scripts/bootstrap_env.py")
    assert guard < mint, "the harvest guard must precede the mint, not follow it"


def test_a_refusal_stops_the_funnel_rather_than_warning():
    """`&&`, not `;`. With `;` the mint runs anyway and the refusal is noise."""
    recipe = _ensure_generated_recipe()
    between = recipe[
        recipe.index("tools/secrets_harvest.py") : recipe.index(
            "scripts/bootstrap_env.py"
        )
    ]
    assert "&&" in between
    assert ";" not in between.split("&&")[0]


def test_the_guard_examines_exactly_the_keys_the_mint_would_write():
    """A key in SECRETS_ENSURE_KEYS but not passed to the guard is unguarded."""
    recipe = _ensure_generated_recipe()
    assert recipe.count("$(foreach k,$(SECRETS_ENSURE_KEYS),--key $(k))") == 1
    assert recipe.count("$(foreach k,$(SECRETS_ENSURE_KEYS),--ensure $(k))") == 1


def test_empty_key_list_still_mints_nothing():
    """The pre-existing EOFError guard must survive the rewiring."""
    recipe = _ensure_generated_recipe()
    assert 'if [ -z "$(strip $(SECRETS_ENSURE_KEYS))" ]' in recipe


# --- DockerProbe decoding (2026-10-09, z890) -----------------------------------
# `text=True` with no encoding decoded docker output as cp1252 on Windows. One
# UTF-8 byte (0x8d, e.g. the tail of U+200D) in `docker inspect` killed the
# subprocess reader thread, stdout came back None, and the probe reported "NO
# running container holds" SECRET_KEY_BASE / VAULT_ENC_KEY while the Supabase
# pooler was up -- a false refusal that blocked `make secrets-funnel`.

_UTF8_EMITTER = (
    "import sys; sys.stdout.buffer.write("
    "'{\"Env\": [\"NOTE=a\u200db\"]}'.encode('utf-8'))"
)


def test_probe_decodes_docker_output_as_utf8_on_every_platform():
    """Byte 0x8d is undefined in cp1252; the probe must still read it."""
    out = sh.DockerProbe._run([sys.executable, "-c", _UTF8_EMITTER])
    assert "a\u200db" in out


class _Proc:
    def __init__(self, returncode=0, stdout=b"", stderr=b""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_probe_decodes_stdout_itself_as_utf8_strict(monkeypatch):
    """Pins the intent where the platform codec is already UTF-8 (Linux CI):
    the probe captures BYTES and decodes stdout itself, never via the
    platform codec (no text=/encoding= handed to subprocess)."""
    seen = {}

    def fake_run(cmd, **kwargs):
        seen.update(kwargs)
        return _Proc(stdout="a\u200db".encode("utf-8"))

    monkeypatch.setattr(sh.subprocess, "run", fake_run)
    assert sh.DockerProbe._run(["docker", "ps"]) == "a\u200db"
    assert not seen.get("text") and not seen.get("universal_newlines")
    assert "encoding" not in seen and "errors" not in seen


def test_probe_raises_when_stdout_is_lost(monkeypatch):
    """Exit 0 with no stdout is "could not read", not "nothing there"."""
    monkeypatch.setattr(sh.subprocess, "run", lambda cmd, **kw: _Proc(stdout=None))
    import pytest

    with pytest.raises(sh.DockerProbeUnreadable):
        sh.DockerProbe._run(["docker", "inspect", "x"])


def test_probe_raises_on_undecodable_stdout_without_leaking_bytes(monkeypatch):
    """Non-UTF-8 stdout from a successful docker call must surface as
    unreadable, and the error must never echo the offending bytes."""
    monkeypatch.setattr(
        sh.subprocess, "run", lambda cmd, **kw: _Proc(stdout=b"\xff\xfeSECRETBYTES")
    )
    import pytest

    with pytest.raises(sh.DockerProbeUnreadable) as info:
        sh.DockerProbe._run(["docker", "version", "--format", "x"])
    assert "SECRETBYTES" not in str(info.value)
    assert "position 0" in str(info.value)


def test_probe_ignores_undecodable_stderr_on_a_failed_call(monkeypatch):
    """Fleet review on #3321: a localized, non-UTF-8 docker error message on
    stderr must not turn a plain failure into an unreadable-output refusal."""
    monkeypatch.setattr(
        sh.subprocess, "run", lambda cmd, **kw: _Proc(returncode=1, stderr=b"\x8d\xff")
    )
    assert sh.DockerProbe._run(["docker", "version"]) == ""


def test_absent_docker_still_reads_as_nothing(monkeypatch):
    """The legitimate STATE 1 path (no docker binary) must keep returning ""."""

    def missing(cmd, **kw):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(sh.subprocess, "run", missing)
    assert sh.DockerProbe._run(["docker", "version"]) == ""


class _UnreadableProbe:
    def container_envs(self):
        raise sh.DockerProbeUnreadable("`docker version` exited 0 but its output was lost (undecodable)")

    def volumes(self):  # pragma: no cover - container_envs raises first
        return []


def test_undecodable_docker_version_refuses_instead_of_minting(tmp_path):
    """The Kilo finding on #3321: if an undecodable `docker version` read as
    "no docker", available() would be False, volumes() empty, and classify()
    would MINT over live state. It must REFUSE instead."""
    plan = _plan(_env(tmp_path), _UnreadableProbe())
    d = _for(plan, "VAULT_ENC_KEY")
    assert d.state == sh.STATE_REFUSE
    assert d.value is None
    assert "could NOT be measured" in d.detail


def test_undecodable_docker_leaves_already_set_keys_satisfied(tmp_path):
    env = _env(tmp_path, "VAULT_ENC_KEY=%s\n" % FAKE_HEX32)
    plan = _plan(env, _UnreadableProbe(), keys=("VAULT_ENC_KEY", "SECRET_KEY_BASE"))
    assert _for(plan, "VAULT_ENC_KEY").state == sh.STATE_SATISFIED
    assert _for(plan, "SECRET_KEY_BASE").state == sh.STATE_REFUSE
    assert sh.apply_plan(plan, env_path=env) == []


def test_real_probe_refuses_end_to_end_when_docker_version_is_undecodable(tmp_path, monkeypatch):
    """Drive the REAL DockerProbe (no fake) through build_plan with a
    subprocess that reports success but loses stdout."""

    class _Lost:
        returncode = 0
        stdout = None

    monkeypatch.setattr(sh.subprocess, "run", lambda cmd, **kw: _Lost())
    plan = _plan(_env(tmp_path), sh.DockerProbe())
    assert _for(plan, "VAULT_ENC_KEY").state == sh.STATE_REFUSE


# --- Node-sovereign carry keys (#3549 rework) ------------------------------------
# The JWT secret and DB password are never shipped by the bundle and never minted
# by the funnel. A fresh checkout's init FILLS the slot with an invented value, so
# the ensure-key rule ("filled = satisfied") would wave it through and a recreated
# Supabase would be locked out of its own volume. The running verifier decides.

FAKE_JWT_LIVE = "live-jwt-secret-fixture-" + "x" * 16
FAKE_JWT_INVENTED = "invented-by-init-fixture-" + "y" * 16
FAKE_DB_LIVE = "live-db-password-fixture"


class ServiceProbe(FakeProbe):
    """FakeProbe plus compose service labels, as the real probe reads them."""

    def __init__(self, containers=None, services=None, volumes=("pmoves_supabase-db-data",)):
        super().__init__(containers, volumes)
        self._services = dict(services or {})

    def container_services(self):
        return dict(self._services)


def _live_stack(**extra):
    containers = {
        "pmoves-supabase-postgrest-1": {"PGRST_JWT_SECRET": FAKE_JWT_LIVE},
        "pmoves-supabase-db-1": {"POSTGRES_PASSWORD": FAKE_DB_LIVE},
        # an app container started from ANOTHER checkout: a stale copy, not a vote
        "pmoves-hi-rag-1": {"JWT_SECRET": FAKE_JWT_INVENTED},
    }
    containers.update(extra)
    services = {"pmoves-supabase-postgrest-1": "supabase-postgrest",
                "pmoves-supabase-db-1": "supabase-db", "pmoves-hi-rag-1": "hi-rag"}
    return ServiceProbe(containers, services)


CARRY = ("JWT_SECRET", "SUPABASE_JWT_SECRET", "SUPABASE_DB_PASSWORD", "POSTGRES_PASSWORD")


def test_empty_carry_slots_are_harvested_from_the_authority_only(tmp_path):
    env = _env(tmp_path)
    plan = _plan(env, _live_stack(), keys=CARRY)
    assert {d.state for d in plan} == {sh.STATE_HARVEST}
    assert _for(plan, "JWT_SECRET").value == FAKE_JWT_LIVE        # not the app copy
    assert _for(plan, "SUPABASE_JWT_SECRET").value == FAKE_JWT_LIVE  # pair cannot split
    assert _for(plan, "POSTGRES_PASSWORD").value == FAKE_DB_LIVE
    assert _for(plan, "JWT_SECRET").holders == ("pmoves-supabase-postgrest-1",)
    assert sh.apply_plan(plan, env_path=env) == list(CARRY)
    text = env.read_text(encoding="utf-8")
    assert f"SUPABASE_JWT_SECRET={FAKE_JWT_LIVE}" in text and "OTHER=keep" in text


def test_a_slot_init_invented_is_refused_not_waved_through(tmp_path):
    env = _env(tmp_path, f"JWT_SECRET={FAKE_JWT_INVENTED}\n")
    d = _for(_plan(env, _live_stack(), keys=("JWT_SECRET",)), "JWT_SECRET")
    assert d.state == sh.STATE_REFUSE
    assert "SECRETS_HARVEST_ADOPT_LIVE=JWT_SECRET" in d.detail
    assert FAKE_JWT_LIVE not in d.detail and FAKE_JWT_INVENTED not in d.detail


def test_adopt_live_by_name_replaces_the_slot(tmp_path):
    env = _env(tmp_path, f"A=1\nJWT_SECRET={FAKE_JWT_INVENTED}\nB=2\n")
    plan = _plan(env, _live_stack(), keys=("JWT_SECRET",), adopt_live={"JWT_SECRET"})
    assert _for(plan, "JWT_SECRET").state == sh.STATE_HARVEST
    sh.apply_plan(plan, env_path=env)
    assert env.read_text(encoding="utf-8") == f"A=1\nJWT_SECRET={FAKE_JWT_LIVE}\nB=2\n"


def test_keep_source_by_name_keeps_a_deliberate_rotation_and_says_so(tmp_path):
    env = _env(tmp_path, f"JWT_SECRET={FAKE_JWT_INVENTED}\n")
    d = _for(_plan(env, _live_stack(), keys=("JWT_SECRET",), keep_source={"JWT_SECRET"}),
             "JWT_SECRET")
    assert d.state == sh.STATE_SATISFIED and d.warning and "recreated" in d.warning


def test_matching_slot_is_satisfied_and_a_stopped_stack_warns_not_refuses(tmp_path):
    env = _env(tmp_path, f"JWT_SECRET={FAKE_JWT_LIVE}\n")
    assert _for(_plan(env, _live_stack(), keys=("JWT_SECRET",)), "JWT_SECRET").state \
        == sh.STATE_SATISFIED
    down = _for(_plan(env, ServiceProbe(), keys=("JWT_SECRET",)), "JWT_SECRET")
    assert down.state == sh.STATE_SATISFIED and "UNVERIFIED" in down.reason and down.warning


def test_two_authority_containers_that_disagree_are_refused(tmp_path):
    probe = _live_stack(**{"pmoves-supabase-postgrest-2": {"PGRST_JWT_SECRET": FAKE_JWT_INVENTED}})
    probe._services["pmoves-supabase-postgrest-2"] = "supabase-postgrest"
    d = _for(_plan(_env(tmp_path), probe, keys=("JWT_SECRET",)), "JWT_SECRET")
    assert d.state == sh.STATE_REFUSE and "disagree" in d.reason


def test_ensure_keys_keep_their_old_rule_a_filled_slot_is_never_judged(tmp_path):
    # The disagreement check is for authority keys only: secrets-rotate re-runs the
    # full funnel, so judging every filled slot would refuse every rotation.
    env = _env(tmp_path, f"VAULT_ENC_KEY={FAKE_HEX32}\n")
    probe = ServiceProbe({"pmoves-supabase-pooler-1": {"VAULT_ENC_KEY": FAKE_HEX32_OTHER}})
    assert _for(_plan(env, probe), "VAULT_ENC_KEY").state == sh.STATE_SATISFIED


def test_main_never_prints_a_value_and_refuses_contradictory_names(tmp_path, monkeypatch, capsys):
    env = _env(tmp_path, f"JWT_SECRET={FAKE_JWT_INVENTED}\n")
    monkeypatch.setattr(sh, "DockerProbe", _live_stack)
    rc = sh.main(["--env-file", str(env), "--dry-run", *[a for k in CARRY for a in ("--key", k)]])
    out = capsys.readouterr()
    assert rc == 3
    for v in (FAKE_JWT_LIVE, FAKE_JWT_INVENTED, FAKE_DB_LIVE):
        assert v not in out.out + out.err
    monkeypatch.setenv("SECRETS_HARVEST_ADOPT_LIVE", "JWT_SECRET")
    monkeypatch.setenv("SECRETS_HARVEST_KEEP_SOURCE", "JWT_SECRET")
    assert sh.main(["--env-file", str(env), "--key", "JWT_SECRET"]) == 2


def test_real_probe_reads_the_compose_service_label(monkeypatch):
    inspect = ('[{"Name": "/pmoves-supabase-db-1", "Config": {"Env": ["POSTGRES_PASSWORD=p"],'
               ' "Labels": {"com.docker.compose.service": "supabase-db"}}}]')
    answers = {"version": "27.0", "ps": "pmoves-supabase-db-1\n", "inspect": inspect}
    monkeypatch.setattr(sh.DockerProbe, "_run", staticmethod(lambda cmd: answers[cmd[1]]))
    probe = sh.DockerProbe()
    assert probe.container_envs()["pmoves-supabase-db-1"]["POSTGRES_PASSWORD"] == "p"
    assert probe.container_services() == {"pmoves-supabase-db-1": "supabase-db"}


def _recipe(target: str) -> str:
    lines = MK.read_text(encoding="utf-8").split("\n")
    start = next(i for i, ln in enumerate(lines) if ln.startswith(target + ":"))
    body = [lines[start]]
    for line in lines[start + 1:]:
        if line and not line.startswith("\t"):
            break
        if not line.startswith("\t@#"):
            body.append(line)
    return "\n".join(body)


def test_make_wiring_carry_keys_harvested_never_minted_and_rotate_names_its_key():
    ensure = _ensure_generated_recipe()
    assert "$(foreach k,$(SECRETS_CARRY_KEYS),--key $(k))" in ensure
    assert "SECRETS_CARRY_KEYS),--ensure" not in MK.read_text(encoding="utf-8")
    prod = _recipe("secrets-funnel-from-prod").split("\n")[0]
    assert prod.index("secrets-harvest ") < prod.index("secrets-funnel-sync-from-bundle")
    assert 'SECRETS_HARVEST_KEEP_SOURCE="$(KEY)' in _recipe("secrets-rotate")


# ---------------------------------------------------------------------------
# ROLE KEYS -- the anon / service_role JWTs, refereed by the RUNNING Kong.
# Kong's key-auth is an exact-string match on the key it started with
# (CIPHER_TOKEN_STORE_RECOVERY_2026-10-22.md, "Kong is the last key-holder"),
# so a key that merely VERIFIES under the live secret is still refused unless
# it is Kong's string. Measured on the 4090 2026-12-07 after the move to
# C:\dev: Kong's own keys answered 200 through PostgREST while the checkout's
# key matched no Kong consumer. Harvest-only, like the JWT secret they are
# signed with: a role key is never minted here (fill_self_generated mints).
# ---------------------------------------------------------------------------
import pytest  # noqa: E402
from pmoves.tools.secrets_self_generated import derive_supabase_jwt as _mint  # noqa: E402

# Real HS256 tokens: the harvest now adopts Kong's key only when it is a LIVE
# role key under the running PostgREST secret (FAKE_JWT_LIVE below).
FAKE_SERVICE_LIVE = _mint(FAKE_JWT_LIVE, "service_role")
FAKE_ANON_LIVE = _mint(FAKE_JWT_LIVE, "anon")
FAKE_SERVICE_OTHER = _mint(FAKE_JWT_INVENTED, "service_role")
ROLE_KEYS = ("SERVICE_ROLE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY",
             "ANON_KEY", "SUPABASE_ANON_KEY")


def _kong_stack(service=None, anon=None, postgrest=True):
    containers = {
        "pmoves-supabase-kong-1": {
            "SUPABASE_SERVICE_KEY": FAKE_SERVICE_LIVE if service is None else service,
            "SUPABASE_ANON_KEY": FAKE_ANON_LIVE if anon is None else anon},
        # a consumer started elsewhere carries its own copy: not a vote
        "pmoves-cipher-api-1": {"SUPABASE_SERVICE_KEY": FAKE_SERVICE_OTHER},
    }
    services = {"pmoves-supabase-kong-1": "supabase-kong", "pmoves-cipher-api-1": "cipher-api"}
    if postgrest:
        containers["pmoves-supabase-postgrest-1"] = {"PGRST_JWT_SECRET": FAKE_JWT_LIVE}
        services["pmoves-supabase-postgrest-1"] = "supabase-postgrest"
    return ServiceProbe(containers, services)


def test_role_keys_are_harvested_from_kong_only(tmp_path):
    env = _env(tmp_path)
    plan = _plan(env, _kong_stack(), keys=ROLE_KEYS)
    assert {d.state for d in plan} == {sh.STATE_HARVEST}
    for k in ("SERVICE_ROLE_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_KEY"):
        assert _for(plan, k).value == FAKE_SERVICE_LIVE      # not cipher's copy
        assert _for(plan, k).holders == ("pmoves-supabase-kong-1",)
    for k in ("ANON_KEY", "SUPABASE_ANON_KEY"):
        assert _for(plan, k).value == FAKE_ANON_LIVE


def test_a_role_key_kong_does_not_hold_needs_adopt_live_by_name(tmp_path):
    env = _env(tmp_path, f"SERVICE_ROLE_KEY={FAKE_SERVICE_OTHER}\n")
    d = _for(_plan(env, _kong_stack(), keys=("SERVICE_ROLE_KEY",)), "SERVICE_ROLE_KEY")
    assert d.state == sh.STATE_REFUSE
    assert "SECRETS_HARVEST_ADOPT_LIVE=SERVICE_ROLE_KEY" in d.detail
    assert FAKE_SERVICE_LIVE not in d.detail and FAKE_SERVICE_OTHER not in d.detail
    plan = _plan(env, _kong_stack(), keys=("SERVICE_ROLE_KEY",),
                 adopt_live={"SERVICE_ROLE_KEY"})
    sh.apply_plan(plan, env_path=env)
    assert env.read_text(encoding="utf-8") == f"SERVICE_ROLE_KEY={FAKE_SERVICE_LIVE}\n"


@pytest.mark.parametrize("label, service, anon", [
    ("expired", _mint(FAKE_JWT_LIVE, "service_role", iat=1, exp=2), None),
    ("other secret", FAKE_SERVICE_OTHER, None),
    ("service key in anon slot", None, _mint(FAKE_JWT_LIVE, "service_role")),
    ("not a jwt", "not-a-jwt-at-all-xxxxxxxxxxxx", None),
])
def test_kong_holding_an_unfit_role_key_is_not_adopted_and_not_refused(tmp_path, label, service, anon):
    # P2 from review: Kong admits any string it started with, so its key is only
    # adopted when it is LIVE under the running PostgREST secret. An unfit one is
    # neither harvested nor refused -- refusing would re-fire after every re-mint.
    key = "ANON_KEY" if anon is not None else "SERVICE_ROLE_KEY"
    for env_text in ("", f"{key}=already-set-by-generate\n"):
        env = _env(tmp_path, env_text)
        d = _for(_plan(env, _kong_stack(service=service, anon=anon), keys=(key,)), key)
        assert d.state == sh.STATE_SATISFIED, label
        assert d.value is None and "NOT adopted" in d.reason, label
        assert "recreate Kong" in (d.warning or ""), label
        bad = service if service is not None else anon
        assert bad not in (d.reason + (d.warning or "") + d.detail), label


def test_role_key_without_a_running_postgrest_is_not_adopted(tmp_path):
    env = _env(tmp_path)
    plan = _plan(env, _kong_stack(postgrest=False), keys=ROLE_KEYS)
    assert all(d.state == sh.STATE_SATISFIED and d.value is None for d in plan)
    assert all("no single running PostgREST secret" in d.reason for d in plan)


def test_role_keys_ride_the_carry_list_and_the_generate_overlay():
    carry = MK.read_text(encoding="utf-8")
    block = carry[carry.index("SECRETS_CARRY_KEYS ?="):].split("\n\n")[0]
    for k in ROLE_KEYS:
        assert k in block, k
        assert sh.HARVEST_SPECS[k].authority, k


def test_every_harvested_carry_key_is_overlaid_by_generate():
    # harvest writes env.shared; generate must carry those values to the tier
    # files, or the consumers never see what Kong admits.
    from pmoves.tools import secrets_sync as ss
    carry = MK.read_text(encoding="utf-8")
    block = carry[carry.index("SECRETS_CARRY_KEYS ?="):].split("\n\n")[0]
    keys = [t for t in block.replace("\\", " ").split()[2:] if t.isupper()]
    assert set(keys) <= set(ss.NODE_SOVEREIGN_KEYS), set(keys) - set(ss.NODE_SOVEREIGN_KEYS)
