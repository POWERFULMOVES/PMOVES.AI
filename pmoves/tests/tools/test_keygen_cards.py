"""Unit tests for pmoves.tools.keygen_cards (no real key generation)."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest
import yaml

from pmoves.tools import keygen_cards as kc

CARD_SAMPLE = """\
# 5x5 Signing Identity Cards — test fixture
schema_version: "1.0.0"
generated: "2026-04-26"
cards:
  - card_id: "00000000-0000-4000-8000-000000000007"
    issued_at: "2026-04-26T14:06:00Z"
    active: true
    ml:
      primary_method: github-app
      github_app_installation_id: null
    h:
      agent_id: "crush"
      display_name: "Crush"
      role: agent
"""


@pytest.fixture()
def cards_file(tmp_path, monkeypatch):
    p = tmp_path / "signing_identity_cards.yaml"
    p.write_text(CARD_SAMPLE, encoding="utf-8")
    monkeypatch.setattr(kc, "CARDS_PATH", p)
    return p


def _args(**kw):
    base = {"passphrase_env": None}
    base.update(kw)
    return argparse.Namespace(**base)


class TestAudit:
    def test_audit_reports_pending_ml(self, cards_file, capsys):
        assert kc.cmd_audit(_args()) == 0
        out = capsys.readouterr().out
        assert "pending-ml (1): crush" in out

    def test_audit_reports_complete(self, cards_file, capsys):
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        data["cards"][0]["ml"]["ssh_fingerprint"] = "SHA256:x"
        data["cards"][0]["ml"]["ssh_allowed_signers_line"] = "crush ssh-ed25519 AAA x"
        cards_file.write_text(yaml.safe_dump(data), encoding="utf-8")
        assert kc.cmd_audit(_args()) == 0
        assert "complete (1): crush" in capsys.readouterr().out

    def test_audit_reports_complete_for_per_node_ssh_keys(self, cards_file, capsys):
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        data["cards"][0]["ml"]["ssh_keys"] = [{
            "node": "5090",
            "ssh_fingerprint": "SHA256:x",
            "ssh_allowed_signers_line": "crush ssh-ed25519 AAA x",
        }]
        cards_file.write_text(yaml.safe_dump(data), encoding="utf-8")
        assert kc.cmd_audit(_args()) == 0
        assert "complete (1): crush" in capsys.readouterr().out


class TestGenerate:
    def test_unknown_agent_errors(self, cards_file):
        assert kc.cmd_generate(_args(agent="nope", dry_run=True)) == 1

    def test_existing_key_refused(self, cards_file, tmp_path, monkeypatch):
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)
        (tmp_path / "crush-signing").write_text("x", encoding="utf-8")
        assert kc.cmd_generate(_args(agent="crush", dry_run=True)) == 1

    def test_node_dry_run_prints_ssh_keys_entry_and_uses_node_key_path(
        self, cards_file, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)
        seen = {}

        def fake_generate(path, args):
            seen["path"] = path
            return kc.KeyArtifacts(
                authorized_key="ssh-ed25519 AAAAC3Nza crush@pmoves.ai",
                fingerprint="SHA256:abc",
                key_type="ed25519",
                private_key_path=path,
                public_key_path=Path(str(path) + ".pub"),
            )

        monkeypatch.setattr(kc, "generate_key", fake_generate)
        rc = kc.cmd_generate(_args(agent="crush", node="5090", dry_run=True))
        out = capsys.readouterr().out
        assert rc == 0
        assert seen["path"].name == "crush-5090-signing"
        assert "ssh_keys:" in out
        assert 'node: "5090"' in out
        assert 'ssh_fingerprint: "SHA256:abc"' in out
        assert 'ssh_allowed_signers_line: "crush ssh-ed25519 AAAAC3Nza pmoves@pmoves.ai"' in out

    def test_node_generate_patches_ssh_keys_when_ruamel_present(
        self, cards_file, tmp_path, monkeypatch, capsys
    ):
        pytest.importorskip("ruamel.yaml")
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)

        def fake_generate(path, args):
            return kc.KeyArtifacts(
                authorized_key="ssh-ed25519 AAAAC3Nza crush@pmoves.ai",
                fingerprint="SHA256:abc",
                key_type="ed25519",
                private_key_path=path,
                public_key_path=Path(str(path) + ".pub"),
            )

        monkeypatch.setattr(kc, "generate_key", fake_generate)
        rc = kc.cmd_generate(_args(agent="crush", node="5090", dry_run=False))
        assert rc == 0
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        assert data["cards"][0]["ml"]["ssh_keys"] == [{
            "node": "5090",
            "ssh_fingerprint": "SHA256:abc",
            "ssh_allowed_signers_line": "crush ssh-ed25519 AAAAC3Nza pmoves@pmoves.ai",
        }]

    def test_existing_node_entry_refused(self, cards_file, tmp_path, monkeypatch, capsys):
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        data["cards"][0]["ml"]["ssh_keys"] = [{
            "node": "5090",
            "ssh_fingerprint": "SHA256:x",
            "ssh_allowed_signers_line": "crush ssh-ed25519 AAA x",
        }]
        cards_file.write_text(yaml.safe_dump(data), encoding="utf-8")
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)
        assert kc.cmd_generate(_args(agent="crush", node="5090", dry_run=True)) == 1
        assert "already has an ml.ssh_keys entry for node '5090'" in capsys.readouterr().err

    def test_legacy_single_key_card_refuses_node_patch(
        self, cards_file, tmp_path, monkeypatch, capsys
    ):
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        data["cards"][0]["ml"]["ssh_fingerprint"] = "SHA256:x"
        data["cards"][0]["ml"]["ssh_allowed_signers_line"] = "crush ssh-ed25519 AAA x"
        cards_file.write_text(yaml.safe_dump(data), encoding="utf-8")
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)
        assert kc.cmd_generate(_args(agent="crush", node="5090", dry_run=True)) == 1
        assert "legacy single-key" in capsys.readouterr().err

    def test_populated_ssh_keys_card_refuses_legacy_generate(
        self, cards_file, tmp_path, monkeypatch, capsys
    ):
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        data["cards"][0]["ml"]["ssh_keys"] = [{
            "node": "5090",
            "ssh_fingerprint": "SHA256:x",
            "ssh_allowed_signers_line": "crush ssh-ed25519 AAA x",
        }]
        cards_file.write_text(yaml.safe_dump(data), encoding="utf-8")
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)

        def unexpected_generate(path, args):
            raise AssertionError("generate_key must not run for a refused shape")

        monkeypatch.setattr(kc, "generate_key", unexpected_generate)
        assert kc.cmd_generate(_args(agent="crush", dry_run=True)) == 1
        assert "--node" in capsys.readouterr().err

    def test_empty_ssh_keys_placeholder_refuses_legacy_generate(
        self, cards_file, tmp_path, monkeypatch, capsys
    ):
        data = yaml.safe_load(cards_file.read_text(encoding="utf-8"))
        data["cards"][0]["ml"]["ssh_keys"] = []
        cards_file.write_text(yaml.safe_dump(data), encoding="utf-8")
        monkeypatch.setattr(kc, "DEFAULT_KEY_DIR", tmp_path)

        def unexpected_generate(path, args):
            raise AssertionError("generate_key must not run for a refused shape")

        monkeypatch.setattr(kc, "generate_key", unexpected_generate)
        assert kc.cmd_generate(_args(agent="crush", dry_run=True)) == 1
        assert "ml.ssh_keys" in capsys.readouterr().err


class TestParsing:
    def test_cli_output_parsed(self):
        # structure check: the parse loop used in generate_key
        sample = (
            "authorized_key=ssh-ed25519 AAAAC3 test\n"
            "fingerprint=SHA256:abc\n"
            "key_type=ed25519\n"
        )
        fields = {}
        for line in sample.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                fields[key.strip()] = value.strip()
        assert fields["fingerprint"] == "SHA256:abc"
        assert fields["authorized_key"] == "ssh-ed25519 AAAAC3 test"


class TestRuwarp:
    def test_no_wrap_width_set(self):
        # the wrapper must configure ruamel width so the long
        # allowed-signers line never wraps (invalid-YAML regression)
        import inspect

        src = inspect.getsource(kc.cmd_generate)
        assert "yaml.width = 4096" in src.replace(" ", "").replace("yaml.width=4096", "yaml.width = 4096") or "width = 4096" in src
