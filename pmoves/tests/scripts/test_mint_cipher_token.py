"""The minted cipher token must reach stdout exactly ONCE, and labelled.

Why this test exists, precisely:

`mint_cipher_token.py` builds the bearer as `token = f"cipher_{token_uuid.hex}"`
and stores that same `token_uuid` in `pmoves_core.cipher_agent_tokens`. There is
no hash column (migration 20260728100000: `token_uuid UUID PRIMARY KEY`), so the
STORED ROW IS THE CREDENTIAL -- anyone holding the row can reconstruct the
bearer.

The insert is sent with `Prefer: return=representation`, so Supabase echoes that
row back, and the script used to `print()` the raw response verbatim. That put a
SECOND copy of the credential on stdout in a form nobody recognises as a secret:
an operator or log scrubber redacting `CIPHER_TOKEN=` removes the labelled copy
and leaves the unlabelled one behind. Two emissions, one of them invisible to
redaction, is worse than one.

These tests pin the invariant, not the wording: whatever the script prints, the
token's uuid may appear at most once, and only on the labelled line.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import urllib.error
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE = REPO_ROOT / "pmoves" / "scripts" / "mint_cipher_token.py"

spec = importlib.util.spec_from_file_location("mint_cipher_token", MODULE)
assert spec and spec.loader
mint = importlib.util.module_from_spec(spec)
sys.modules["mint_cipher_token"] = mint
spec.loader.exec_module(mint)


class _FakeResponse:
    """Stand-in for the urlopen context manager."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def stub_cards(tmp_path, monkeypatch):
    """Point the card gate at a fixture roster.

    The gate added alongside these tests refuses to mint for an agent with no
    ACTIVE signing card. `test-agent` has no card and must not acquire one just
    to keep a test green -- the live roster is fleet state, not test scaffolding.
    Redirecting the lookup keeps these tests measuring emission, and leaves the
    gate itself to the card-gate tests at the bottom of this file.
    """
    yaml = pytest.importorskip("yaml")

    def _write(agents=("test-agent",)):
        doc = {
            "cards": [
                {
                    "card_id": f"00000000-0000-4000-8000-{i:012d}",
                    "active": True,
                    "ml": {"primary_method": "github-app"},
                    "h": {"agent_id": a, "role": "agent"},
                }
                for i, a in enumerate(agents, start=1)
            ]
        }
        p = tmp_path / "cards.yaml"
        p.write_text(yaml.safe_dump(doc), encoding="utf-8")
        monkeypatch.setattr(mint, "CARDS", p)
        return p

    _write()
    return _write


@pytest.fixture
def run_mint(monkeypatch, stub_cards):
    """Run main() with the network stubbed; return (exit_code, stdout, sent_payload)."""

    def _run(argv_extra=None, representation=True, http_error_body=None):
        captured: dict = {}

        def fake_urlopen(req, *a, **kw):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["headers"] = {k.lower(): v for k, v in req.headers.items()}
            if http_error_body is not None:
                # Supabase quotes the offending value back on a constraint error.
                detail = http_error_body.replace(
                    "{TOKEN_UUID}", captured["body"]["token_uuid"]
                ).encode("utf-8")
                raise urllib.error.HTTPError(
                    req.full_url, 409, "Conflict", {}, io.BytesIO(detail)
                )
            row = dict(captured["body"])
            # Supabase echoes the stored row back under return=representation,
            # including columns the client never sent.
            row.update({"created_at": "2026-09-07T20:00:00Z", "revoked_at": None})
            body = json.dumps([row]).encode("utf-8") if representation else b""
            return _FakeResponse(body)

        monkeypatch.setattr(mint.urllib.request, "urlopen", fake_urlopen)
        argv = [
            "mint_cipher_token.py",
            "--agent", "test-agent",
            "--service-key", "svc-key",
            "--rest-url", "http://stub/rest/v1",
        ]
        monkeypatch.setattr(sys, "argv", argv + list(argv_extra or []))

        buf = io.StringIO()
        errbuf = io.StringIO()
        monkeypatch.setattr(sys, "stdout", buf)
        monkeypatch.setattr(sys, "stderr", errbuf)
        code = mint.main()
        monkeypatch.undo()
        captured["stderr"] = errbuf.getvalue()
        return code, buf.getvalue(), captured

    return _run


def _token_line(stdout: str) -> str:
    lines = [ln for ln in stdout.splitlines() if ln.startswith("CIPHER_TOKEN=")]
    assert len(lines) == 1, f"expected exactly one CIPHER_TOKEN= line, got {lines!r}"
    return lines[0]


def test_token_uuid_appears_exactly_once_in_stdout(run_mint):
    """The credential is emitted once. This is the regression under test."""
    code, out, captured = run_mint()
    assert code == 0, out

    stored_uuid = captured["body"]["token_uuid"]
    hex_form = stored_uuid.replace("-", "")

    # BOTH spellings must be counted, and that is the whole trap. The bearer is
    # cipher_<hex>, but Supabase echoes the row with the uuid DASHED. Counting
    # only the hex form PASSES against the unfixed script -- verified as a
    # negative control -- because the dashed copy is a complete reconstruction
    # of the credential that was sailing straight past the assertion.
    assert out.count(hex_form) == 1, (
        f"token hex appears {out.count(hex_form)}x in stdout; the stored row is "
        f"the bearer, so every occurrence is a copy of the credential:\n{out}"
    )
    assert out.count(stored_uuid) == 0, (
        f"dashed token_uuid leaked into stdout {out.count(stored_uuid)}x -- strip the dashes and it is the bearer:\n{out}"
    )


def test_the_only_occurrence_is_the_labelled_line(run_mint):
    """Redaction keys on the label; an unlabelled copy defeats it."""
    _, out, captured = run_mint()
    hex_form = captured["body"]["token_uuid"].replace("-", "")

    line = _token_line(out)
    assert hex_form in line, "the labelled line must be the one carrying the token"

    # Compare by VALUE, not identity. `ln is not line` reads as equivalent and
    # is not: splitlines() rebuilds each string, so the labelled line failed an
    # identity check against itself and the assertion fired on CORRECT output.
    dashed = captured["body"]["token_uuid"]
    others = [
        ln for ln in out.splitlines()
        if ln != line and (hex_form in ln or dashed in ln)
    ]
    assert others == [], f"token also present on unlabelled line(s): {others!r}"


def test_raw_server_response_is_not_dumped(run_mint):
    """Columns the client never sent are proof the raw row was printed."""
    _, out, _ = run_mint()
    assert "created_at" not in out, f"raw Supabase row echoed to stdout:\n{out}"
    assert "revoked_at" not in out, f"raw Supabase row echoed to stdout:\n{out}"


def test_confirmation_still_reports_agent_and_scopes(run_mint):
    """Silencing the raw row must not cost the operator their confirmation."""
    _, out, _ = run_mint(["--scopes", "memory:read,memory:write"])
    assert "AGENT=test-agent" in out
    assert "SCOPES=memory:read,memory:write" in out


def test_empty_representation_still_succeeds(run_mint):
    """A server that returns no body is not a mint failure."""
    code, out, captured = run_mint(representation=False)
    assert code == 0, out
    assert _token_line(out)


def test_error_body_cannot_leak_the_uuid_to_stderr(run_mint):
    """A 409 quotes the offending VALUE back, and that value is the credential.

    Server-controlled text is not a safe place to assume the token is absent, so
    both spellings are blanked before the detail is surfaced.
    """
    code, out, captured = run_mint(
        http_error_body='{"code":"23505","message":"duplicate key value violates '
                        'unique constraint","detail":"Key (token_uuid)=({TOKEN_UUID}) '
                        'already exists."}'
    )
    assert code == 1
    dashed = captured["body"]["token_uuid"]
    err = captured["stderr"]

    assert dashed not in err, "token_uuid reached stderr verbatim:\n" + err
    assert dashed.replace("-", "") not in err, "hex form reached stderr:\n" + err
    # The operator still needs to know what went wrong.
    assert "23505" in err and "409" in err, err
    assert "<redacted:token_uuid>" in err, err
    # And nothing at all on stdout: the mint failed.
    assert out == "", "failed mint still emitted stdout:\n" + out


# ---------------------------------------------------------------------------
# The card gate: a minted token is an authority to BE someone in fleet memory.
#
# Before this gate, `--agent` accepted any string. That is the mechanism behind
# #2935's "the signature and the ledger are separate systems" -- not a stance,
# an implementation. The CHIT signing pipeline knows every agent by card; the
# memory layer knew none of them, and nothing refused to widen the gap.
# ---------------------------------------------------------------------------

def _run_gate(monkeypatch, agent, extra=(), cards_path=None):
    """Invoke main() with the network stubbed to EXPLODE.

    The gate must refuse before any request is built, so a urlopen that raises
    on contact is the assertion: if the mint reaches the network, the test fails
    with the stub's error rather than silently passing.
    """
    def exploding_urlopen(req, *a, **kw):  # pragma: no cover - must never run
        raise AssertionError("gate let the mint reach the network")

    monkeypatch.setattr(mint.urllib.request, "urlopen", exploding_urlopen)
    if cards_path is not None:
        monkeypatch.setattr(mint, "CARDS", cards_path)
    monkeypatch.setattr(sys, "argv", [
        "mint_cipher_token.py",
        "--agent", agent,
        "--service-key", "svc-key",
        "--rest-url", "http://stub/rest/v1",
    ] + list(extra))
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    code = mint.main()
    monkeypatch.undo()
    return code, out.getvalue(), err.getvalue()


def test_uncarded_agent_is_refused_before_the_network(monkeypatch, stub_cards):
    stub_cards(("z890-claude",))
    code, out, err = _run_gate(monkeypatch, "not-an-agent")
    assert code == 1
    assert "no ACTIVE card" in err
    assert out == "", "a refused mint must not emit a token:\n" + out


def test_carded_agent_passes_the_gate(monkeypatch, stub_cards):
    """NEGATIVE CONTROL for the test above.

    Without this, a gate that refused EVERY agent would pass the refusal test
    and quietly break minting for the whole fleet. Reaching the network is the
    proof that the gate opened -- the exploding stub turns that into a failure
    with a message that says so.
    """
    stub_cards(("z890-claude",))
    with pytest.raises(AssertionError, match="reach the network"):
        _run_gate(monkeypatch, "z890-claude")


def test_inactive_card_does_not_authorise_a_mint(monkeypatch, tmp_path):
    yaml = pytest.importorskip("yaml")
    p = tmp_path / "cards.yaml"
    p.write_text(yaml.safe_dump({"cards": [{
        "card_id": "00000000-0000-4000-8000-000000000001",
        "active": False,
        "ml": {"primary_method": "github-app"},
        "h": {"agent_id": "retired-agent", "role": "agent"},
    }]}), encoding="utf-8")
    code, out, err = _run_gate(monkeypatch, "retired-agent", cards_path=p)
    # Revocation has to mean something on this path too, or deactivating a card
    # leaves the agent free to mint itself a fresh memory identity.
    assert code == 1 and "no ACTIVE card" in err


def test_allow_uncarded_proceeds_but_is_never_quiet(monkeypatch, stub_cards):
    stub_cards(("z890-claude",))
    with pytest.raises(AssertionError, match="reach the network"):
        _run_gate(monkeypatch, "not-an-agent", extra=["--allow-uncarded"])


def test_allow_uncarded_warns_on_stderr(monkeypatch, stub_cards):
    """The escape hatch is an operator decision, not a silent one."""
    stub_cards(("z890-claude",))

    def refusing_urlopen(req, *a, **kw):
        raise urllib.error.URLError("stubbed: no network in tests")

    monkeypatch.setattr(mint.urllib.request, "urlopen", refusing_urlopen)
    monkeypatch.setattr(sys, "argv", [
        "mint_cipher_token.py", "--agent", "not-an-agent",
        "--service-key", "svc-key", "--rest-url", "http://stub/rest/v1",
        "--allow-uncarded",
    ])
    err = io.StringIO()
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "stderr", err)
    try:
        mint.main()
    except urllib.error.URLError:
        pass
    monkeypatch.undo()
    text = err.getvalue()
    assert "UNCARDED" in text
    assert "cannot be verified by the CHIT signing pipeline" in text


def test_importing_the_cli_does_not_mutate_sys_path():
    """The card reader is shared by path, not by rearranging the importer.

    `sys.path.insert(0, pmoves/tools)` was the first way this script reached
    `cipher_identity`. That directory holds several `test_*.py` helpers
    (`test_bpm_encoder`, `test_chit_tools`, `test_hf_ssl`, ...), so prepending it
    inside a pytest process can shadow real test modules by bare name -- a CLI
    import silently changing which tests run. Caught while auditing a full-suite
    run for contamination from this lane.
    """
    import importlib.util as _il

    before = list(sys.path)
    spec = _il.spec_from_file_location("_mint_syspath_probe", MODULE)
    assert spec and spec.loader
    module = _il.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert sys.path == before, (
        "importing mint_cipher_token mutated sys.path: "
        f"{[p for p in sys.path if p not in before]!r}"
    )
    # NEGATIVE CONTROL: the import must still have produced a working gate, or a
    # script that imported nothing at all would pass the assertion above.
    assert module.CARDS.name == "signing_identity_cards.yaml"
    assert callable(module.load_active_card_agents)


# ---------------------------------------------------------------------------
# Transcript-safe handoff (--emit). ADDITIVE: stdout stays the default because
# TAC_CIPHER_VILLAGE.md:86 specifies it, and the tests above enforce that.
# These cover the opt-in paths that let the mint run where stdout is a log.
# ---------------------------------------------------------------------------


def test_emit_file_writes_the_token_and_keeps_it_off_stdout(run_mint, tmp_path):
    """The whole point: the credential reaches the caller, not the transcript."""
    dest = tmp_path / "nested" / "tok"
    code, out, captured = run_mint(["--emit", "file", "--emit-file", str(dest)])
    assert code == 0, out

    stored = captured["body"]["token_uuid"]
    hex_form = stored.replace("-", "")

    assert dest.read_text(encoding="utf-8") == f"cipher_{hex_form}"
    # BOTH spellings, same trap the stdout test documents: the dashed uuid is a
    # complete reconstruction of the bearer.
    assert hex_form not in out, "token hex reached stdout on --emit=file"
    assert stored not in out, "dashed uuid reached stdout on --emit=file"
    # The operator still learns WHO and WHAT, just not the secret.
    assert "AGENT=" in out and "SCOPES=" in out
    assert str(dest) in out, "the caller must be told where the token landed"


def test_emit_file_is_created_0600(run_mint, tmp_path):
    """0600 at CREATION, not chmod after: a write-then-chmod leaves a window
    where the credential is world-readable, which is the entire hazard."""
    import stat as _stat

    dest = tmp_path / "tok"
    code, _out, _cap = run_mint(["--emit", "file", "--emit-file", str(dest)])
    assert code == 0
    mode = _stat.S_IMODE(dest.stat().st_mode)
    # Windows does not honour POSIX bits; assert only where it is meaningful.
    if os.name != "nt":
        assert mode == 0o600, f"expected 0600, got {oct(mode)}"
    assert dest.exists()


def test_emit_file_without_a_path_is_refused(run_mint):
    """A silent default path would put credentials somewhere nobody looked."""
    with pytest.raises(SystemExit) as excinfo:
        run_mint(["--emit", "file"])
    assert excinfo.value.code != 0


def test_emit_fd_writes_to_the_caller_opened_descriptor(run_mint, tmp_path):
    """fd is the automation path: the value never touches a filesystem path an
    onlooker could read later."""
    sink = tmp_path / "fd-sink"
    fd = os.open(str(sink), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        code, out, captured = run_mint(["--emit", "fd", "--emit-fd", str(fd)])
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    assert code == 0, out
    hex_form = captured["body"]["token_uuid"].replace("-", "")
    assert sink.read_text(encoding="utf-8") == f"cipher_{hex_form}"
    assert hex_form not in out, "token hex reached stdout on --emit=fd"


def test_emit_fd_that_cannot_be_written_fails_loudly(run_mint):
    """A closed or absent fd must not silently discard a minted credential --
    the token would exist in the registry with nobody holding it.

    NOT fd 9: the first draft used it and PASSED-as-0 under pytest, because
    pytest holds descriptors open in that range and `os.dup(9)` therefore
    succeeded. The token went somewhere real and the assertion was measuring
    the runner, not the code. Pick one nothing can plausibly hold, and prove it
    is closed before relying on it."""
    probe = 9999
    try:
        os.fstat(probe)
    except OSError:
        pass  # closed, as required
    else:  # pragma: no cover - only if the runner really holds 9999
        pytest.skip(f"fd {probe} is open in this runner; cannot test the failure path")

    code, out, _cap = run_mint(["--emit", "fd", "--emit-fd", str(probe)])
    assert code == 1, out


# ---------------------------------------------------------------------------
# An unreachable REST URL is a clean one-line error, not a traceback.
#
# #3540 review P1-1: with-env.sh sets SUPABASE_REST_URL to the compose-network
# name supabase-kong, which no host resolver answers. The minter caught only
# HTTPError, so the URLError escaped as a traceback. HTTPError is a URLError
# subclass, so the order of the handlers matters and is pinned here too.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("exc", [
    urllib.error.URLError(OSError(-2, "Name or service not known")),
    ConnectionRefusedError(111, "Connection refused"),
    TimeoutError("timed out"),
])
def test_unreachable_rest_url_is_one_clean_line(monkeypatch, stub_cards, exc):
    sent = {}

    def unreachable(req, *a, **kw):
        sent["uuid"] = json.loads(req.data.decode("utf-8"))["token_uuid"]
        raise exc

    monkeypatch.setattr(mint.urllib.request, "urlopen", unreachable)
    monkeypatch.setattr(sys, "argv", [
        "mint_cipher_token.py", "--agent", "test-agent",
        "--service-key", "svc-key-not-for-output",
        "--rest-url", "http://supabase-kong:8000/rest/v1",
    ])
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    code = mint.main()  # a traceback here IS the defect: the test errors
    monkeypatch.undo()
    err_text = err.getvalue()
    assert code == 1
    assert out.getvalue() == "", "an unreachable mint emitted stdout"
    assert len(err_text.strip().splitlines()) == 1, err_text
    assert "could not reach Supabase" in err_text and "supabase-kong" in err_text
    assert "svc-key-not-for-output" not in err_text
    assert sent["uuid"] not in err_text and sent["uuid"].replace("-", "") not in err_text


def test_http_error_is_still_reported_as_http_not_as_unreachable(run_mint):
    code, out, captured = run_mint(http_error_body='{"code":"42501"}')
    assert code == 1
    assert "Supabase returned 409" in captured["stderr"]
    assert "could not reach" not in captured["stderr"]
