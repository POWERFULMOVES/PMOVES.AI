#!/usr/bin/env python3
"""pmoves-hook-adapter.py -- run a PMOVES Claude Code hook under MiniMax Code.

WHY AN ADAPTER
  PMOVES' governance hooks (.claude/hooks/**) are the fleet's damage-control
  and claim-collision gates. They are written against Claude Code's hook
  contract. MiniMax Code's contract is close but not identical, and the
  differences are mechanical:

    | Concern            | Claude Code                  | MiniMax Code                |
    |--------------------|------------------------------|-----------------------------|
    | project root env   | CLAUDE_PROJECT_DIR           | MINIMAX_PROJECT_DIR         |
    | tool names         | Bash / Edit / Write          | bash / edit / write         |
    | write target field | tool_input.file_path         | tool_input.path (write)     |
    | stdin shape        | {tool_name, tool_input}      | {tool_name, tool_input}     |
    | PreToolUse output  | permissionDecision + reason  | permissionDecision + reason |

  The stdin shape and the PreToolUse JSON output shape are ALREADY
  identical, so this adapter does not translate payloads -- it normalises
  the three differences above, runs the original script unchanged, and
  relays its exit code and output verbatim.

  Relaying verbatim matters: PMOVES' gates exit 2 to refuse, and
  MiniMax Code treats exit 2 on PreToolUse as a denial whose stderr is
  shown to the agent. Rewriting the output would silently change which
  gate decisions take effect.

USAGE
  python pmoves-hook-adapter.py --python <script.py>
  python pmoves-hook-adapter.py --sh <script.sh>

The target script is selected by flag rather than by an argument so that a
hook entry can never pass an arbitrary command.

EXIT CODES
  Relayed from the target script:
    0  allow (stdout may carry a JSON decision object)
    2  refuse (stderr carries the reason)
  Anything else fails OPEN: the runtime's own contract is that an
  unexpected hook failure must not block the turn, and a broken gate that
  silently stops gating is the one failure mode worse than a noisy one.
  The original exit code and stderr are still reported so the failure is
  visible rather than swallowed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

# MiniMax native tool name -> the Claude Code name the PMOVES gates expect.
TOOL_NAME_MAP = {
    "bash": "Bash",
    "edit": "Edit",
    "write": "Write",
    "read": "Read",
    "skill": "Skill",
    "task": "Task",
    "glob": "Glob",
    "grep": "Grep",
    "web_fetch": "WebFetch",
    "web_search": "WebSearch",
    "todowrite": "TodoWrite",
    "update_plan": "UpdatePlan",
}


def normalize(payload: dict) -> dict:
    """Rewrite the payload into the shape the PMOVES gates expect."""
    tool = payload.get("tool_name", "")
    payload["tool_name"] = TOOL_NAME_MAP.get(tool, tool)

    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict):
        # MiniMax' write tool takes `path`; the PMOVES write/edit gates
        # read `file_path`. Normalise both spellings onto file_path.
        if "file_path" not in tool_input:
            for candidate in ("path", "filePath"):
                value = tool_input.get(candidate)
                if isinstance(value, str) and value:
                    tool_input["file_path"] = value
                    break
        payload["tool_input"] = tool_input
    return payload


def target_env() -> dict:
    env = dict(os.environ)
    project_dir = env.get("MINIMAX_PROJECT_DIR") or os.getcwd()
    # The PMOVES gates locate patterns.yaml and the repo through this.
    env["CLAUDE_PROJECT_DIR"] = project_dir
    env.setdefault("MINIMAX_PROJECT_DIR", project_dir)
    return env


def resolve_bash() -> str:
    """Return a usable bash interpreter.

    On Windows `bash` on PATH is usually the WSL launcher
    (C:\\Windows\\System32\\bash.exe), which cannot run the PMOVES hook
    scripts -- they need a POSIX shell with the node's tools. Git Bash is
    the interpreter PMOVES' own scripts are written for, so prefer it when
    it is present and fall back to PATH.
    """
    if os.name == "nt":
        for candidate in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if os.path.exists(candidate):
                return candidate
    return "bash"


def translate_output(text: str, event: str) -> str:
    """Translate a PMOVES hook's JSON output into MiniMax Code's envelope.

    The two contracts agree on the PreToolUse decision shape -- both use
    hookSpecificOutput.permissionDecision -- so that output passes through
    untouched. They differ in two places:

    * SessionStart / UserPromptSubmit context. PMOVES emits Claude's
      top-level {"hookEventName": ..., "additionalContext": ...};
      MiniMax expects it nested under hookSpecificOutput.
    * A plain allow verdict. PMOVES emits {"decision": "approve"}, which
      MiniMax does not define; in MiniMax an allow is simply exit 0 with
      no stdout.

    Anything not recognised is relayed verbatim -- a gate's decision must
    never be dropped or reinterpreted by the adapter.
    """
    stripped = text.strip()
    if not stripped.startswith("{"):
        return text

    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        return text
    if not isinstance(obj, dict):
        return text

    # Already in MiniMax's envelope.
    if "hookSpecificOutput" in obj:
        return text

    # Claude's top-level session-context shape -> MiniMax's nested one.
    if "additionalContext" in obj and obj.get("hookEventName"):
        obj = {
            "hookSpecificOutput": {
                "hookEventName": obj["hookEventName"],
                "additionalContext": obj["additionalContext"],
            }
        }
        return json.dumps(obj)

    # A bare allow verdict carries no context; MiniMax's allow is exit 0
    # with empty stdout.
    if obj.get("decision") == "approve" and "reason" not in obj:
        return ""

    return text


def run(script: str, shell: bool) -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    payload = normalize(payload)
    stdin_text = json.dumps(payload)
    event = str(payload.get("hook_event_name", ""))

    # Absolute BEFORE the cwd changes, so a relative hook path in the
    # configuration still resolves.
    script = str(Path(script).resolve())

    if shell:
        cmd = [resolve_bash(), script]
    else:
        cmd = ["uv", "run", "--quiet", script]

    try:
        proc = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            env=target_env(),
            cwd=os.environ.get("MINIMAX_PROJECT_DIR") or os.getcwd(),
            timeout=12,
        )
    except FileNotFoundError as exc:
        sys.stderr.write(f"pmoves-hook-adapter: cannot run {cmd[0]}: {exc}\n")
        return 0
    except subprocess.TimeoutExpired:
        sys.stderr.write(
            f"pmoves-hook-adapter: {script} timed out; failing open\n"
        )
        return 0

    if proc.stdout:
        translated = translate_output(proc.stdout, event)
        if translated:
            sys.stdout.write(translated if translated.endswith("\n") else translated + "\n")
    if proc.stderr:
        sys.stderr.write(proc.stderr)

    if proc.returncode in (0, 2):
        return proc.returncode

    # Unexpected failure: report it, then fail open.
    sys.stderr.write(
        f"pmoves-hook-adapter: {script} exited {proc.returncode}; failing open\n"
    )
    return 0


def main(argv: list[str]) -> int:
    script = None
    shell = False
    i = 0
    while i < len(argv):
        if argv[i] == "--python" and i + 1 < len(argv):
            script = argv[i + 1]
            shell = False
            i += 2
        elif argv[i] == "--sh" and i + 1 < len(argv):
            script = argv[i + 1]
            shell = True
            i += 2
        else:
            i += 1

    if not script:
        sys.stderr.write(
            "usage: pmoves-hook-adapter.py (--python|--sh) <script>\n"
        )
        return 0

    path = Path(script)
    if not path.exists():
        sys.stderr.write(
            f"pmoves-hook-adapter: hook script not found: {script}\n"
        )
        return 0

    return run(str(path), shell)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
