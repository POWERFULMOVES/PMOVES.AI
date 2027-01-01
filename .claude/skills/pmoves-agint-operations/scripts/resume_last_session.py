#!/usr/bin/env python3
"""Reconstruct where a compacted Hermes session left off.

Reads the newest saved transcript in ~/.hermes/sessions/saved/ and prints the two things
that matter: every user message (decisions, corrections, preserved task lists) and the tail
of assistant/tool messages (where work actually stopped). Built for PMOVES sessions where a
transcript is 300+ messages / 1.5 MB and dumping it is not an option.

Usage:
    python3 resume_last_session.py                  # newest saved session
    python3 resume_last_session.py --list           # list saved sessions
    python3 resume_last_session.py --file <path>    # a specific transcript
    python3 resume_last_session.py --tail 20        # longer tail (default 14)
    python3 resume_last_session.py --user-chars 2500
    python3 resume_last_session.py --tasks          # ONLY the preserved-task-list blocks
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

SAVED_DIR = os.path.expanduser("~/.hermes/sessions/saved")
TASK_MARKER = "[Your active task list was preserved across context compression]"

# Matches the pending-task lines Hermes re-injects after compaction:
#   - [ ] 10. RELAUNCH through hermes-pmoves — operator action (pending)
TASK_LINE = re.compile(r"^\s*-\s*\[[ xX]\]\s*\d+\..*$", re.MULTILINE)


def text_of(msg: dict) -> str:
    """Flatten a message's content whether it is a string or a list of parts."""
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                parts.append(
                    part.get("text")
                    or part.get("content")
                    or part.get("output")
                    or str(part.get("type", ""))
                )
            else:
                parts.append(str(part))
        return "\n".join(p for p in parts if p)
    return "" if content is None else str(content)


def newest_transcript() -> str | None:
    files = sorted(glob.glob(os.path.join(SAVED_DIR, "hermes_conversation_*.json")))
    return files[-1] if files else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--tail", type=int, default=14)
    ap.add_argument("--user-chars", type=int, default=1800)
    ap.add_argument("--tasks", action="store_true", help="print only preserved task lists")
    args = ap.parse_args()

    if args.list:
        for f in sorted(glob.glob(os.path.join(SAVED_DIR, "hermes_conversation_*.json"))):
            print(f"{os.path.getsize(f):>10,}  {f}")
        return 0

    path = args.file or newest_transcript()
    if not path or not os.path.exists(path):
        print(f"no transcript found in {SAVED_DIR}", file=sys.stderr)
        return 1

    with open(path) as fh:
        data = json.load(fh)

    msgs = data.get("messages") or []
    meta = {k: data.get(k) for k in ("model", "session_id", "session_start")}
    print(f"file      {path}")
    print(f"session   {meta.get('session_id')}  started {meta.get('session_start')}")
    print(f"model     {meta.get('model')}   messages {len(msgs)}")

    from collections import Counter

    print("roles     " + ", ".join(f"{r}={n}" for r, n in Counter(
        m.get("role") for m in msgs).most_common()))

    users = [(i, text_of(m)) for i, m in enumerate(msgs) if m.get("role") == "user"]

    # Highest-value artifact: task lists that survived compaction.
    task_blocks = [t for _, t in users if TASK_MARKER in t]
    print(f"\npreserved task lists found: {len(task_blocks)}")
    if task_blocks:
        lines = TASK_LINE.findall(task_blocks[-1])
        print(f"  latest block has {len(lines)} pending items:")
        for line in lines:
            print("   " + line.strip())

    if args.tasks:
        return 0

    print("\n" + "=" * 78)
    print("USER MESSAGES (decisions, corrections — read these first)")
    print("=" * 78)
    for i, body in users:
        head = body[: args.user_chars].rstrip()
        truncated = "  …[truncated]" if len(body) > args.user_chars else ""
        print(f"\n--- user #{i}  ({len(body)} chars) ---")
        print(head + truncated)

    print("\n" + "=" * 78)
    print(f"TAIL — last {args.tail} messages (where work stopped)")
    print("=" * 78)
    start = max(0, len(msgs) - args.tail)
    for i, m in enumerate(msgs[start:], start=start):
        role = m.get("role")
        body = text_of(m)[:1200].rstrip()
        print(f"\n--- #{i} {role} ---")
        print(body)

    print("\nNEXT: do not trust this for current state — probe it.")
    print("  git status --porcelain | cat")
    print("  git rev-list --left-right --count origin/main...HEAD")
    print("  git diff --stat HEAD origin/main -- <files you intend to touch>")
    print("  make -C pmoves cipher-identity AGENT=<node>-<harness>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
