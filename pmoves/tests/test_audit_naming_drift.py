"""Tests for ``pmoves/scripts/audit_naming_drift.py``.

Smoke tests against the live repo (the audit is read-only; running it
is safe in tests). Plus targeted unit tests for the canonical-aliases
parser and the NATS subject regex.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "pmoves" / "scripts" / "audit_naming_drift.py"
DRIFT_REPORT = REPO_ROOT / "pmoves" / "docs" / "logs" / "naming_drift_latest.json"
NODE_DIFF_REPORT = REPO_ROOT / "pmoves" / "docs" / "logs" / "node_descriptions_diff_latest.md"


def _run_audit(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_audit_writes_drift_report() -> None:
    result = _run_audit()
    assert result.returncode == 0, f"non-strict run should succeed; stderr: {result.stderr}"
    assert DRIFT_REPORT.exists()
    data = json.loads(DRIFT_REPORT.read_text(encoding="utf-8"))
    assert "by_severity" in data
    assert "findings" in data
    assert "surfaces_scanned" in data
    assert "cards_summary" in data


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_audit_writes_node_diff() -> None:
    _run_audit()
    assert NODE_DIFF_REPORT.exists()
    text = NODE_DIFF_REPORT.read_text(encoding="utf-8")
    assert text.startswith("# Node-Description Diff")
    assert "| Node |" in text


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_audit_strict_fails_on_p0() -> None:
    """The repo currently has 9 P0 PEM-misuse findings (per sitrep §2)."""
    result = _run_audit("--strict", "--severity", "P0")
    assert result.returncode == 1, "strict mode must fail when P0 findings exist"


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_audit_json_mode_emits_summary() -> None:
    result = _run_audit("--json")
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert "by_severity" in data
    assert "findings" in data
    assert isinstance(data["findings"], list)


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_cards_summary_active_count_matches_seed() -> None:
    """Snapshot of active cards (refreshed 2026-12-19: 29 -> 30).

    The previous snapshot (23 active / 14 agent) had already drifted by five
    active cards on main before this change; main now carries 28 active cards
    and 17 agent-role cards. The 2026-12-18 Mavis passport card ...0057 adds
    one more agent card, bringing active to 29 and agent to 18. The
    spark-opencode card ...0058 (PR #3588) adds one more agent card, bringing
    active to 30 and agent to 19.
    """
    _run_audit()
    data = json.loads(DRIFT_REPORT.read_text(encoding="utf-8"))
    assert data["cards_summary"]["active"] == 30
    by_role = data["cards_summary"]["by_role"]
    assert by_role.get("operator") == 1
    # 17 agent cards + mavis (...0057) + spark-opencode (...0058)
    assert by_role.get("agent") == 19
    assert by_role.get("service-account") == 1
    assert by_role.get("runner") == 5
    assert by_role.get("ci-bot") == 1
    assert by_role.get("evaluator") == 1


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_pem_misuse_count_matches_sitrep() -> None:
    """Snapshot of audit-detected GH_APP_SEC-in-``private-key:`` sites.

    SITREP §2 originally enumerated 8 workflows w/ 10 ``GH_APP_SEC`` misuse
    sites; the audit's ``workflow.pem_misuse`` check matches only the
    ``secrets.GH_APP_SEC`` context, so it detected 9 of the 10 — the
    ``integrations-ghcr.yml`` site passes the misused key via
    ``env.GH_APP_SEC`` and remains a known audit false-negative (see
    ``CREDENTIAL_AND_DRIFT_SITREP.md`` §2). This guard tracks the
    audit-detected count.

    2026-12-21 refresh: 9 -> 16 (13 files). The drift accumulated on main
    between the #1970 snapshot (41e4b62ac, 2026-07-05) and 2026-12 — seven
    new audit-detected sites landed with new/expanded GitHub-App workflows
    (commit that introduced each site):

    - ``app-pr-approve.yml`` (73971fde3, 2026-09-28)
    - ``branch-protection-drift.yml`` (3b314aa2d, #2569, 2026-08-15)
    - ``branch-protection-ruleset-sync.yml`` (8cacaa28d, #2568, 2026-08-15)
    - ``branch-protection-sync.yml`` second site (00f9f30d0, #3158, 2026-09-23)
    - ``build-nats-workers.yml`` (c411d598f, 2026-07-08)
    - ``gh-app-installation-audit.yml`` (db3fc4b95, #3445, 2026-11-02)
    - ``review-collect.yml`` (94cb6cf8c, #2479, 2026-08-08)

    Not the 2026-12-21 merge wave: ``git grep`` counts 16 sites already at
    pre-wave 16ae859e8. Every site passes ``secrets.GH_APP_SEC`` where the
    canonical ``GH_APP_PRIVATE_KEY`` PEM is expected — real findings, no
    counter false positives.
    """
    _run_audit()
    data = json.loads(DRIFT_REPORT.read_text(encoding="utf-8"))
    pem_findings = [f for f in data["findings"] if f["check"] == "workflow.pem_misuse"]
    assert len(pem_findings) == 16


# Unit tests for helpers — import directly


def test_canonical_aliases_parser_reads_uppercase_canonicals() -> None:
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "scripts"))
    try:
        import audit_naming_drift as aud
    finally:
        sys.path.pop(0)
    aliases = aud.parse_canonical_aliases(aud.CANONICAL_NAMES_DOC)
    # At minimum the four uppercase canonicals from CANONICAL_NAMES.md sections 1,2,3,7
    assert "JWT_SECRET" in aliases
    assert "SERVICE_ROLE_KEY" in aliases
    assert "GH_APP_PRIVATE_KEY" in aliases
    assert "NATS_URL" in aliases


def test_nats_subject_regex_accepts_canonical_subjects() -> None:
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "scripts"))
    try:
        import audit_naming_drift as aud
    finally:
        sys.path.pop(0)
    valid = [
        "agent.graphiti.signed.v1",
        "geometry.cgp.v1",
        "tokenism.simulation.result.v1",
        "archon.work_order.github.v1",
        "ops.pr.monitor.completed.v1",
    ]
    for subj in valid:
        assert aud.NATS_SUBJECT_RE.match(subj), f"should accept canonical subject {subj!r}"


def test_nats_subject_regex_rejects_malformed() -> None:
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "scripts"))
    try:
        import audit_naming_drift as aud
    finally:
        sys.path.pop(0)
    bad = [
        "Agent.Graphiti.Signed.v1",  # uppercase
        "agent.graphiti.signed",     # no version
        "agent..signed.v1",          # empty segment
        "agent.signed.vV1",          # bad version
    ]
    for subj in bad:
        assert not aud.NATS_SUBJECT_RE.match(subj), f"should reject malformed {subj!r}"


def test_compose_var_regex_extracts_empty_defaults() -> None:
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "scripts"))
    try:
        import audit_naming_drift as aud
    finally:
        sys.path.pop(0)
    line = '    - A0_SET_mcp_server_token=${MCP_SERVER_TOKEN:-}'
    matches = list(aud.COMPOSE_VAR_RE.finditer(line))
    assert len(matches) == 1
    m = matches[0]
    assert m.group(1) == "MCP_SERVER_TOKEN"
    assert m.group(2) == ":-"
    assert m.group(3) == ""


# --- per-node signing keys (ml.keys) -------------------------------------


def _audit_module():
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "scripts"))
    try:
        import audit_naming_drift as aud
    finally:
        sys.path.pop(0)
    return aud


def _card(**kw):
    card = {
        "card_id": "00000000-0000-4000-8000-0000000000a1",
        "issued_at": "2026-12-20T00:00:00Z",
        "active": True,
        "ml": {"primary_method": "ssh"},
        "h": {"agent_id": "mavis", "glyph": "M", "color": "#7C3AED", "role": "agent"},
    }
    card.update(kw)
    return card


def _run_cards(tmp_path, monkeypatch, cards, signatures=None):
    import yaml

    aud = _audit_module()
    cards_path = tmp_path / "cards.yaml"
    cards_path.write_text(yaml.safe_dump({"cards": cards}), encoding="utf-8")
    sig_path = tmp_path / "agent_signatures.yaml"
    sig_path.write_text(
        yaml.safe_dump({"signatures": signatures or {"mavis": {}}}), encoding="utf-8"
    )
    vocab_path = tmp_path / "node-vocabulary.yaml"
    vocab_path.write_text(
        "nodes:\n- canonical: '5090'\n  aliases: ['5090']\n- canonical: z890\n  aliases: [z890]\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(aud, "SIGNING_CARDS", cards_path)
    monkeypatch.setattr(aud, "AGENT_SIGNATURES", sig_path)
    monkeypatch.setattr(aud, "NODE_VOCABULARY", vocab_path)
    report = aud.Report()
    aud.check_signing_cards(report)
    return report


def _checks(report):
    return {f.check for f in report.findings}


def test_valid_node_keys_raise_nothing(tmp_path, monkeypatch):
    card = _card()
    card["ml"]["keys"] = [
        {"node": "5090", "ssh_allowed_signers_line": "a@example.com ssh-ed25519 K1 c"},
        {"node": "z890", "ssh_allowed_signers_line": "b@example.com ssh-ed25519 K2 c"},
    ]
    report = _run_cards(tmp_path, monkeypatch, [card])
    assert not {c for c in _checks(report) if c.startswith("card.key")}, _checks(report)


def test_duplicate_key_node_is_p0(tmp_path, monkeypatch):
    card = _card()
    card["ml"]["keys"] = [
        {"node": "z890", "ssh_allowed_signers_line": "a@example.com ssh-ed25519 K1 c"},
        {"node": "z890", "ssh_allowed_signers_line": "b@example.com ssh-ed25519 K2 c"},
    ]
    report = _run_cards(tmp_path, monkeypatch, [card])
    assert "card.key_node_unique" in _checks(report)


def test_undeclared_key_node_is_p1(tmp_path, monkeypatch):
    card = _card()
    card["ml"]["keys"] = [
        {"node": "not-a-node", "ssh_allowed_signers_line": "a@example.com ssh-ed25519 K1 c"},
    ]
    report = _run_cards(tmp_path, monkeypatch, [card])
    assert "card.key_node_declared" in _checks(report)


def test_key_without_line_is_p0(tmp_path, monkeypatch):
    card = _card()
    card["ml"]["keys"] = [{"node": "z890"}]
    report = _run_cards(tmp_path, monkeypatch, [card])
    assert "card.key_line" in _checks(report)


def test_reused_allowed_signers_line_is_p1(tmp_path, monkeypatch):
    line = "a@example.com ssh-ed25519 K1 c"
    first = _card()
    first["ml"]["keys"] = [{"node": "z890", "ssh_allowed_signers_line": line}]
    second = _card(card_id="00000000-0000-4000-8000-0000000000a2")
    second["h"] = {**second["h"], "agent_id": "other"}
    second["ml"]["keys"] = [{"node": "5090", "ssh_allowed_signers_line": line}]
    report = _run_cards(tmp_path, monkeypatch, [first, second], signatures={"mavis": {}, "other": {}})
    assert "card.key_line_unique" in _checks(report)
