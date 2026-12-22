"""Regression guard: the bundle map covers every secret GitHub holds.

The CHIT bundle every node consumes (Linux runners and the Windows 4090/5090
alike) is built only from the env: block of sync-secrets-local.yml. PR #2888
found COMPOSIO_API_KEY registered everywhere except that block; on 2026-09-26
the same gap was measured at 32 names. Every node is a full copy of PMOVES.AI,
so the map must cover the full repo + Prod name set, not a runtime subset.

Offline tests run everywhere. ``test_live_full_coverage`` lists names with
``gh`` and skips (could-not-measure) where gh cannot list repository secrets,
e.g. in CI with the default token. Names only -- no value is ever read.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap

import pytest

from pmoves.tools import secrets_bundle_map_gap as gap

# Rows added 2026-09-26 (plus #2888's COMPOSIO_API_KEY). Deleting any of them
# re-opens the gap for that name on every node. The node-local address labels,
# the node-sovereign Supabase keys and the DB-init names are deliberately NOT
# here: see
# test_must_not_map_names_have_no_row.
ROWS_ADDED = {
    "ACTIVEPIECES_API_KEY", "CF_AI_GATEWAY_TOKEN", "CF_SSH_PUB", "CI_GHCR_NAMESPACE",
    "GHCR_APP_CLIENT_ID", "GHCR_APP_SEC", "GH_DARKXSIDE", "GH_PAT_PUBLISH",
    "N8N_API_KEY", "N8N_RUNNERS_AUTH_TOKEN",
    "NEXT_PUBLIC_BACKEND_API_KEY",
    "NGC_KEY",
    "SURREAL_PASS", "SURREAL_USER",
    "TAILSCALE_WEBHOOK", "TELEGRAM_BOT_NAME", "TS_TAILNET",
    "COMPOSIO_API_KEY",
}

NODE_LOCAL_ADDRESSES = {
    "NATS_URL", "NATS_URL_TAILNET", "SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL",
    "POSTGRES_HOSTNAME", "POSTGRES_DB", "OLLAMA_BASE_URL", "OPENAI_COMPATIBLE_BASE_URL",
}

# Node-sovereign Supabase keys (operator decision 2026-11-20). Minted per node;
# the JWT-shaped ones are signed with the node's own JWT secret, so a Prod value
# fails verification on that node. SUPABASE_KEY was a ROWS_ADDED entry until
# this decision moved it here.
NODE_SOVEREIGN_SUPABASE = {
    "SUPABASE_JWT_SECRET", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_KEY",
    "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_KEY",
    "SUPABASE_REALTIME_KEY", "SUPABASE_REALTIME_SECRET",
}

NODE_LOCAL = NODE_LOCAL_ADDRESSES | NODE_SOVEREIGN_SUPABASE

# Self-generated / DB-init values: main never shipped them, and mapping one
# needs operator sign-off against the manifest (#3188 review P2).
DB_INIT_LOCAL = {
    "NEXT_PUBLIC_SUPABASE_ANON_KEY",
    "SERVICE_PASSWORD_POSTGRES", "SERVICE_PASSWORD_ADMIN", "SERVICE_USER_ADMIN",
}

# The key that seals the uploaded bundle (chit_bundle_crypto.py). It must
# never ride inside the bundle it seals, so it can never have a map row.
NEVER_BUNDLE = {"CHIT_BUNDLE_KEY"}


@pytest.fixture(scope="module")
def bmap():
    return gap.load_map()


def test_map_parses_from_the_real_workflow(bmap):
    # Guards the parser: a silently empty map would make every check vacuous.
    # Floors lowered by 7 on 2026-11-20 when the node-sovereign Supabase rows
    # left the map (measured after: 122 rows, 120 sources).
    assert len(bmap.rows) >= 120, len(bmap.rows)
    assert len(bmap.sources) >= 118, len(bmap.sources)
    assert (bmap.environment or "").lower() == "prod"


def test_stdlib_allowlist_parser_matches_yaml(bmap):
    # The workflow step builds its allowlist with declared_env_keys() (runner
    # Python may lack PyYAML). It must agree with the YAML parse exactly.
    assert gap.declared_env_keys() == set(bmap.rows)


def test_must_not_map_names_have_no_row(bmap):
    # #3188 review P1 (addresses) and P2 (self-generated / DB-init values).
    assert set(gap.NODE_LOCAL) == NODE_LOCAL
    assert set(gap.DB_INIT_LOCAL) == DB_INIT_LOCAL
    assert set(gap.NEVER_BUNDLE) == NEVER_BUNDLE
    assert set(gap.MUST_NOT_MAP) == NODE_LOCAL | DB_INIT_LOCAL | NEVER_BUNDLE
    forbidden = (NODE_LOCAL | DB_INIT_LOCAL | NEVER_BUNDLE) & set(bmap.rows)
    assert not forbidden, sorted(forbidden)
    assert set(gap.NODE_LOCAL_ADDRESSES) == NODE_LOCAL_ADDRESSES
    assert set(gap.NODE_SOVEREIGN_SUPABASE) == NODE_SOVEREIGN_SUPABASE
    for name in NODE_LOCAL_ADDRESSES:
        assert gap.EXCEPTIONS[name] == gap.MUST_NOT_MAP[name] == gap.NODE_LOCAL_REASON
    for name in NODE_SOVEREIGN_SUPABASE:
        assert gap.EXCEPTIONS[name] == gap.MUST_NOT_MAP[name] == gap.NODE_SOVEREIGN_SUPABASE_REASON
    for name in DB_INIT_LOCAL:
        assert gap.EXCEPTIONS[name] == gap.DB_INIT_LOCAL_REASON


def test_must_not_map_names_are_known_exceptions_not_findings(bmap):
    # Registered in GitHub but deliberately unmapped: reported as exceptions.
    rep = gap.analyse(bmap, NODE_LOCAL | DB_INIT_LOCAL | {"COMPOSIO_API_KEY"})
    assert rep.uncovered == [] and rep.must_not_map_mapped == []
    assert not rep.findings


@pytest.mark.parametrize("name", [
    "NATS_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY", "SERVICE_PASSWORD_POSTGRES",
    *sorted(NODE_SOVEREIGN_SUPABASE),
])
def test_must_not_map_row_is_a_finding(bmap, name):
    fake = gap.BundleMap(dict(bmap.rows, **{name: {name}}), bmap.environment)
    rep = gap.analyse(fake, {name})
    assert rep.must_not_map_mapped == [name] and rep.findings


def test_must_not_map_secret_under_another_label_is_a_finding(bmap):
    # The label is innocuous; the secret it reads is not (#3188 re-review P3).
    fake = gap.BundleMap(
        dict(bmap.rows, POSTGRES_PASSWORD={"SERVICE_PASSWORD_POSTGRES"}), bmap.environment
    )
    rep = gap.analyse(fake, {"SERVICE_PASSWORD_POSTGRES"})
    assert rep.must_not_map_mapped == ["SERVICE_PASSWORD_POSTGRES"] and rep.findings


def test_builder_is_an_allowlist_not_an_environ_walk():
    text = gap.WORKFLOW.read_text(encoding="utf-8")
    assert "skip_prefixes" not in text
    assert "for name in sorted(os.environ)" not in text
    assert "declared_env_keys(workflow) - NON_SECRET_ROWS" in text


def _builder_script() -> str:
    import yaml

    doc = yaml.safe_load(gap.WORKFLOW.read_text(encoding="utf-8"))
    _, step = gap._find_step(doc)
    body = step["run"].split("<< 'PYTHON_SCRIPT'\n", 1)[1].rsplit("PYTHON_SCRIPT", 1)[0]
    return textwrap.dedent(body)


def test_builder_bundles_declared_rows_only(tmp_path):
    """Run the step's real Python in a scratch workspace with fake values.

    Declared rows land (including CI_GHCR_NAMESPACE, which the old 'CI' skip
    prefix dropped); runner variables, node-local addresses and DB-init names
    do not.
    """
    wf = tmp_path / ".github" / "workflows" / "sync-secrets-local.yml"
    wf.parent.mkdir(parents=True)
    wf.write_text(gap.WORKFLOW.read_text(encoding="utf-8"), encoding="utf-8")
    script = tmp_path / "builder.py"
    script.write_text(_builder_script(), encoding="utf-8")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(gap.REPO_ROOT),
        "GITHUB_WORKSPACE": str(tmp_path),
        "COMPOSIO_API_KEY": "fake-composio-value",
        "CI_GHCR_NAMESPACE": "fake-namespace",
        "ANTHROPIC_API_KEY": "",
        # Runner leakage the old os.environ walk let through:
        "HOSTNAME": "runner-container-id",
        "LABELS": "self-hosted,linux",
        "_": "/usr/bin/python3",
        "http_proxy": "http://fake-proxy",
        # Node-local: no row, so never bundled even when present:
        "SUPABASE_URL": "http://fake-prod-supabase",
        # DB-init: no row, so never bundled even when present:
        "SERVICE_PASSWORD_POSTGRES": "fake-db-password",
    }
    # MEASURED 2026-11-02: on WINDOWS this MINIMISED environment could not
    # even import the standard library, so the test failed for a reason that
    # said nothing about the secrets bundle it is about.
    #
    # The chain: `import asyncio` -> `asyncio.windows_events` ->
    # `import _overlapped` raised `OSError [WinError 10106] The requested
    # service provider could not be loaded or initialized`. `asyncio/__init__.py`
    # swallows the ImportError from `from .base_events import *`, so the
    # failure surfaced as `NameError: name 'base_events' is not defined` --
    # raised from inside a stdlib file, in a test about secret bundling.
    #
    # BISECTED to the single variable: `SystemRoot`. Adding it ALONE to the
    # minimised env makes the import succeed; every other system variable
    # tried (SystemDrive, windir, COMSPEC, PATHEXT, TEMP, TMP,
    # NUMBER_OF_PROCESSORS, PROCESSOR_ARCHITECTURE, USERPROFILE, HOMEDRIVE,
    # HOMEPATH, OS) left it failing exactly as before. Winsock cannot
    # initialise without it.
    #
    # The env therefore stays MINIMISED. Inheriting the whole `os.environ`
    # would also fix the import, but it would let the operator's REAL
    # secrets into this test's own assertion (`bundled == {...}` reads the
    # labels of the bundle the builder produced, and a declared row that
    # happens to be set in the real environment would be bundled too). One
    # platform variable is the whole fix; the rest of the isolation is the
    # point of the test.
    if "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    out = subprocess.run([sys.executable, str(script)], env=env, cwd=tmp_path,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    bundled = set(gap.bundle_labels(tmp_path / "pmoves" / "data" / "chit" / "env.cgp.json"))
    assert bundled == {"COMPOSIO_API_KEY", "CI_GHCR_NAMESPACE"}, bundled
    local_env = (tmp_path / "pmoves" / "secrets" / "local.env").read_text()
    assert {ln.split("=", 1)[0] for ln in local_env.splitlines()} == bundled


def test_rows_added_are_present_and_self_named(bmap):
    missing = sorted(n for n in ROWS_ADDED if n not in bmap.rows.get(n, set()))
    assert not missing, f"map rows removed or renamed: {missing}"


def test_tailscale_reads_canonical_prod_secret_first(bmap):
    assert bmap.rows["TAILSCALE_API_KEY"] == {"TAILSCALE_API_KEY", "TAILSCALE_APIKEY"}
    text = gap.WORKFLOW.read_text(encoding="utf-8")
    assert "secrets.TAILSCALE_API_KEY || secrets.TAILSCALE_APIKEY" in text


def test_anthropic_label_kept_but_reads_no_secret(bmap):
    assert "ANTHROPIC_API_KEY" in bmap.rows
    assert bmap.rows["ANTHROPIC_API_KEY"] == set()
    assert "ANTHROPIC_API_KEY" in gap.EXCEPTIONS


def test_analyse_flags_unmapped_and_honours_exceptions(bmap):
    registered = {"COMPOSIO_API_KEY", "ANTHROPIC_API_KEY", "GITHUB_TOKEN", "BRAND_NEW_SECRET"}
    rep = gap.analyse(bmap, registered)
    assert rep.uncovered == ["BRAND_NEW_SECRET"]
    assert rep.findings


def test_analyse_bundle_reports_mapped_but_undelivered(bmap):
    rep = gap.analyse(bmap, {"COMPOSIO_API_KEY", "N8N_API_KEY"}, bundle={"COMPOSIO_API_KEY"})
    assert rep.not_in_bundle == ["N8N_API_KEY"]


def test_cli_exit_codes(tmp_path):
    clean = tmp_path / "clean.txt"
    clean.write_text("COMPOSIO_API_KEY\nANTHROPIC_API_KEY\n")
    dirty = tmp_path / "dirty.txt"
    dirty.write_text("COMPOSIO_API_KEY\nBRAND_NEW_SECRET\n")
    empty = tmp_path / "empty.txt"
    empty.write_text("")
    assert gap.main(["--names-file", str(clean)]) == gap.EXIT_CLEAN
    assert gap.main(["--names-file", str(dirty)]) == gap.EXIT_FINDINGS
    # Zero names must not read as "clean".
    assert gap.main(["--names-file", str(empty)]) == gap.EXIT_COULD_NOT_MEASURE
    assert gap.main(["--names-file", str(tmp_path / "absent.txt")]) == gap.EXIT_COULD_NOT_MEASURE


def test_bundle_reader_uses_labels_only(tmp_path):
    bundle = tmp_path / "env.cgp.json"
    bundle.write_text(json.dumps({"points": [{"label": "A", "value": "x"}, {"label": "B"}]}))
    assert gap.bundle_labels(bundle) == {"A", "B"}


def test_gh_failure_is_could_not_measure(monkeypatch, tmp_path):
    def fake_run(*a, **k):
        return subprocess.CompletedProcess(a[0], 1, stdout="", stderr="HTTP 403")

    monkeypatch.setattr(gap.subprocess, "run", fake_run)
    assert gap.main(["--live"]) == gap.EXIT_COULD_NOT_MEASURE


def test_live_full_coverage(bmap):
    """The full repo + Prod name set, measured via gh (names only)."""
    if shutil.which("gh") is None:
        pytest.skip("COULD-NOT-MEASURE: gh not installed")
    try:
        scopes = gap.live_names(bmap.environment)
    except gap.CouldNotMeasure as exc:
        pytest.skip(f"COULD-NOT-MEASURE: {exc}")
    registered = set().union(*scopes.values())
    if not registered:
        # An empty listing must not read as "fully covered".
        pytest.skip("COULD-NOT-MEASURE: gh listed zero secret names")
    rep = gap.analyse(bmap, registered)
    sizes = {k: len(v) for k, v in scopes.items()}
    assert rep.uncovered == [], f"inputs {sizes}; unmapped GitHub secrets: {rep.uncovered}"
