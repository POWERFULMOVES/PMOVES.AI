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
import yaml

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


# Unit tests for signing-card multi-key schema / ssh_keys checks


def _load_audit_module():
    sys.path.insert(0, str(REPO_ROOT / "pmoves" / "scripts"))
    try:
        import audit_naming_drift as aud
    finally:
        sys.path.pop(0)
    return aud


def _card(card_id="00000000-0000-4000-8000-000000000057", agent="mavis", ml=None):
    return {
        "card_id": card_id,
        "issued_at": "2026-12-18T00:00:00Z",
        "active": True,
        "ml": ml or {
            "primary_method": "ssh",
            "ssh_fingerprint": None,
            "ssh_allowed_signers_line": None,
            "ssh_keys": [],
        },
        "h": {
            "agent_id": agent,
            "display_name": "Mavis",
            "glyph": "M",
            "color": "#7C3AED",
            "role": "agent",
        },
    }


@pytest.fixture()
def audit_cards(tmp_path, monkeypatch):
    """Run check_signing_cards against a temp cards/signatures pair."""
    aud = _load_audit_module()
    cards_path = tmp_path / "signing_identity_cards.yaml"
    sigs_path = tmp_path / "agent_signatures.yaml"
    sigs_path.write_text(
        yaml.safe_dump({"signatures": {"mavis": {"glyph": "M"}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(aud, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(aud, "SIGNING_CARDS", cards_path)
    monkeypatch.setattr(aud, "AGENT_SIGNATURES", sigs_path)

    def _run(cards):
        cards_path.write_text(yaml.safe_dump({"cards": cards}), encoding="utf-8")
        report = aud.Report()
        aud.check_signing_cards(report)
        return report

    return _run


def test_signing_card_schema_exposes_ssh_keys():
    aud = _load_audit_module()
    props = aud.SIGNING_CARD_V1_SCHEMA["properties"]["ml"]["properties"]
    keys = props["ssh_keys"]
    assert keys["type"] == "array"
    item = keys["items"]
    assert item["required"] == ["node", "ssh_fingerprint", "ssh_allowed_signers_line"]
    assert item["additionalProperties"] is False
    fallback = aud._SIGNING_CARD_V1_SCHEMA_LITERAL["properties"]["ml"]["properties"]
    assert "ssh_keys" in fallback


def test_ssh_keys_entries_validate_cleanly(audit_cards):
    card = _card(ml={
        "primary_method": "ssh",
        "ssh_fingerprint": None,
        "ssh_allowed_signers_line": None,
        "ssh_keys": [
            {
                "node": "5090",
                "ssh_fingerprint": "SHA256:aaa",
                "ssh_allowed_signers_line": "mavis@pmoves.ai ssh-ed25519 AAAA m@example.com",
            },
            {
                "node": "z890",
                "ssh_fingerprint": "SHA256:bbb",
                "ssh_allowed_signers_line": "mavis@pmoves.ai ssh-ed25519 BBBB m@example.com",
            },
        ],
    })
    report = audit_cards([card])
    checks = [f.check for f in report.findings]
    assert not any(c.startswith("card.ssh_key") for c in checks), checks
    assert "card.schema" not in checks, [f.message for f in report.findings]


def test_ssh_keys_duplicate_node_and_fingerprint_are_flagged(audit_cards):
    card = _card(ml={
        "primary_method": "ssh",
        "ssh_keys": [
            {
                "node": "5090",
                "ssh_fingerprint": "SHA256:same",
                "ssh_allowed_signers_line": "mavis@pmoves.ai ssh-ed25519 AAAA m@example.com",
            },
            {
                "node": "5090",
                "ssh_fingerprint": "SHA256:same",
                "ssh_allowed_signers_line": "mavis@pmoves.ai ssh-ed25519 AAAA m@example.com",
            },
        ],
    })
    report = audit_cards([card])
    by_check = {f.check: f for f in report.findings}
    assert by_check["card.ssh_keys.duplicate_node"].severity == "P0"
    assert by_check["card.ssh_keys.duplicate_fingerprint"].severity == "P0"


def test_ssh_keys_incomplete_and_mixed_shape_are_flagged(audit_cards):
    card = _card(ml={
        "primary_method": "ssh",
        "ssh_fingerprint": "SHA256:legacy",
        "ssh_allowed_signers_line": "mavis@pmoves.ai ssh-ed25519 LEGACY m@example.com",
        "ssh_keys": [
            {
                "node": "5090",
                "ssh_fingerprint": "SHA256:aaa",
                "ssh_allowed_signers_line": "",
            },
        ],
    })
    report = audit_cards([card])
    by_check = {f.check: f for f in report.findings}
    assert by_check["card.ssh_key_shape"].severity == "P1"
    assert by_check["card.ssh_keys.incomplete"].severity == "P1"
    assert "ssh_allowed_signers_line" in by_check["card.ssh_keys.incomplete"].message


@pytest.mark.skipif(not SCRIPT.exists(), reason="audit script not present")
def test_live_cards_have_no_ssh_keys_drift() -> None:
    _run_audit()
    data = json.loads(DRIFT_REPORT.read_text(encoding="utf-8"))
    ssh_key_findings = [
        f for f in data["findings"]
        if f["check"].startswith("card.ssh_keys") or f["check"] == "card.ssh_key_shape"
    ]
    assert not ssh_key_findings, ssh_key_findings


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
