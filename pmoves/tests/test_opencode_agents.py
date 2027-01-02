"""The Three-Body agents carried into OpenCode V2 keep the Claude agents' denials.

`.claude/agents/{delivery,control,memory}-agent.md` are Claude Code frontmatter
(`tools:` allowlist, `disallowedTools:`). `.opencode/agents/{delivery,control,
memory}.md` are OpenCode V2 frontmatter (https://opencode.ai/docs/agents:
`description`, `mode`, `permissions` as an ordered list of
`{action, resource, effect}`, where `edit` covers the edit, write and patch
tools). This file pins the translation so a denial added on one side cannot be
missing on the other.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
V2_DIR = REPO_ROOT / ".opencode" / "agents"
#: Claude agent file stem -> OpenCode agent id
PAIRS = {"delivery-agent": "delivery", "control-agent": "control", "memory-agent": "memory"}
#: A Claude tool with no OpenCode V2 counterpart, and why it is safe to drop.
NO_COUNTERPART = {"EnterPlanMode": "OpenCode V2 has no plan-mode tool"}
VALID_MODES = {"primary", "subagent", "all"}
VALID_EFFECTS = {"allow", "ask", "deny"}


def _frontmatter(path: Path) -> tuple[dict, str]:
    """Return ``(frontmatter, body)`` of a Markdown agent file."""
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    assert match, f"{path.name} has no frontmatter block"
    return (yaml.safe_load(match.group(1)) or {}), match.group(2)


def _denied_actions(frontmatter: dict) -> set[str]:
    """The actions a V2 permissions list ends on DENY for (last matching rule wins)."""
    verdict: dict[str, str] = {}
    for rule in frontmatter.get("permissions") or []:
        assert rule["effect"] in VALID_EFFECTS and set(rule) == {"action", "resource", "effect"}, rule
        verdict[rule["action"]] = rule["effect"]
    return {action for action, effect in verdict.items() if effect == "deny"}


@pytest.mark.parametrize("claude_stem, v2_id", sorted(PAIRS.items()))
def test_every_v2_agent_is_well_formed_and_pairs_with_a_claude_agent(claude_stem: str, v2_id: str) -> None:
    """Frontmatter is V2-shaped; the body (the system prompt) is not empty; the pair exists."""
    frontmatter, body = _frontmatter(V2_DIR / f"{v2_id}.md")
    assert set(frontmatter) <= {"description", "mode", "model", "permissions"}, frontmatter.keys()
    assert frontmatter["mode"] in VALID_MODES
    assert isinstance(frontmatter["description"], str) and "Three-Body" in frontmatter["description"]
    assert len(body.strip()) > 200, "the body replaces the provider's base prompt; it must say the role"
    assert (REPO_ROOT / ".claude" / "agents" / f"{claude_stem}.md").is_file()
    assert frontmatter.get("model") is None, "inherits the session model (the pinned suit)"


@pytest.mark.parametrize("claude_stem, v2_id", sorted(PAIRS.items()))
def test_the_claude_denials_are_carried(claude_stem: str, v2_id: str) -> None:
    """`Write` / `Edit` under disallowedTools -> `edit` denied; anything else denied is named as droppable."""
    claude, _ = _frontmatter(REPO_ROOT / ".claude" / "agents" / f"{claude_stem}.md")
    v2, _ = _frontmatter(V2_DIR / f"{v2_id}.md")
    disallowed = {tool.strip() for tool in (claude.get("disallowedTools") or "").split(",") if tool.strip()}
    denied = _denied_actions(v2)
    expects_edit_deny = bool(disallowed & {"Write", "Edit"})
    assert ("edit" in denied) is expects_edit_deny, (claude_stem, disallowed, denied)
    # every Claude denial is either carried or is a tool V2 does not have
    unexplained = disallowed - {"Write", "Edit"} - set(NO_COUNTERPART)
    assert not unexplained, f"{claude_stem}: {unexplained} has no V2 mapping recorded here"
    if expects_edit_deny:
        rule = [r for r in v2["permissions"] if r["action"] == "edit"][0]
        assert rule["resource"] == "*"
        assert (V2_DIR / f"{v2_id}.md").read_text(encoding="utf-8").count("`edit`") >= 1  # the mapping is written down


def test_delivery_writes_and_the_other_two_do_not() -> None:
    """The body that writes is Delivery (role_class worker); Control and Memory are read-only subagents."""
    delivery = _frontmatter(V2_DIR / "delivery.md")[0]
    control = _frontmatter(V2_DIR / "control.md")[0]
    memory = _frontmatter(V2_DIR / "memory.md")[0]
    assert "permissions" not in delivery and delivery["mode"] == "all"
    assert control["mode"] == memory["mode"] == "subagent"
    assert _denied_actions(control) == _denied_actions(memory) == {"edit"}


def test_the_readme_documents_claim_sign_and_release_with_the_real_targets() -> None:
    """The README's roads are the register tooling's own target names, not paraphrases."""
    readme = (REPO_ROOT / ".opencode" / "README.md").read_text(encoding="utf-8")
    for target in ("register-claim", "register-release", "register-note", "sign-trail", "pr-closeout-merge", "opencode-bootstrap-check"):
        assert f"make -C pmoves {target}" in readme, target
    makefile = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted((REPO_ROOT / "pmoves").glob("mk/*.mk")) + [REPO_ROOT / "pmoves" / "Makefile"]
    )
    for target in ("register-claim", "register-release", "register-note", "sign-trail", "pr-closeout-merge"):
        assert re.search(rf"^{re.escape(target)}:", makefile, re.M), f"{target} is not a make target"
    assert "Never `gh pr merge`" in readme
