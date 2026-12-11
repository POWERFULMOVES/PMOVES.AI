#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["nats-py==2.10.0"]
# ///
"""Persistent NATS inbox for node-bound agent coordination messages."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlsplit, urlunsplit


DEFAULT_SUBJECTS = (
    "claw.task.assign.v1",
    "branch.>",
    "chit.>",
    "p7.>",
    "owner.presence.>",
)


# LEGACY INBOX IDENTITY, kept byte-equivalent to origin/main on purpose (lane C,
# #3577 review). agent_terminal_theme moved whoami onto node_identity.py and
# dropped its hostname map; the 5090's hostname POWERFULMOVES is declared
# `kind: unresolved` in node-vocabulary.yaml, so the resolver says
# "unresolved" there and a non-launcher inbox would listen as
# "POWERFULMOVES-agent" -- messages to 5090-claude unread. Until the operator
# decides the 5090's vocabulary entry, the INBOX keeps the old chain: this map
# is that chain, copied verbatim from agent_terminal_theme at origin/main
# 39d59dfa4. Follow-up: migrate the inbox to node_identity.py once the 5090
# resolves there (tracked in PR #3577).
_LEGACY_INBOX_HOST_MAP = {
    "z890": "z890-claude",
    "pmoves-z890": "z890-claude",
    "powerfulmoves": "5090-claude",
    "pmoves-powerfulmoves": "5090-claude",
    "pmoves-4090": "4090-claude",
    "4090": "4090-claude",
    "laptop": "4090-claude",
    "pmoves-laptop": "4090-claude",
}


def _legacy_whoami() -> str:
    """origin/main's agent_terminal_theme._resolve_whoami, verbatim in behaviour."""
    agent_id = os.environ.get("PMOVES_AGENT_ID")
    if agent_id:
        return agent_id
    hostname = socket.gethostname().lower()
    for pattern, aid in _LEGACY_INBOX_HOST_MAP.items():
        if pattern in hostname:
            return aid
    try:
        from urllib.request import Request, urlopen
        gateway = os.getenv("BOTZ_GATEWAY_URL", "http://localhost:8054")
        req = Request(f"{gateway}/v1/agent/whoami")
        req.add_header("Accept", "application/json")
        with urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read())
        return data.get("agent_id", "unknown")
    except Exception:
        print(
            f"[whoami] hostname {socket.gethostname()!r} matched no _HOST_MAP "
            f"pattern, PMOVES_AGENT_ID is unset, and the BoTZ gateway is "
            f"unreachable. Add the hostname to _HOST_MAP in "
            f"pmoves/tools/agent_terminal_theme.py, or export PMOVES_AGENT_ID.",
            file=sys.stderr,
        )
        return "unknown"


def _load_whoami() -> Callable[[], str] | None:
    """The inbox's identity chain (legacy, see _LEGACY_INBOX_HOST_MAP)."""
    return _legacy_whoami


def _canonical_identity() -> str | None:
    resolver = _load_whoami()
    if resolver is None:
        return None
    try:
        agent_id = (resolver() or "").strip()
    except Exception:
        return None
    return agent_id if agent_id and agent_id != "unknown" else None


def resolve_agent_id() -> tuple[str, str]:
    """Return (agent_id, source) for this node's inbox.

    Order: PMOVES_AGENT_ID, PMOVES_REGISTER_IDENTITY, the canonical node
    resolver, then "<hostname>-agent". The old default was the literal
    "5090-CODEX", so every node that forgot the env var listened (and wrote its
    JSONL) as the 5090's Codex agent.
    """
    for name in ("PMOVES_AGENT_ID", "PMOVES_REGISTER_IDENTITY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value, name
    canonical = _canonical_identity()
    if canonical:
        return canonical, "whoami"
    return f"{socket.gethostname()}-agent", "hostname"


async def _ignore_nats_error(exc: Exception) -> None:
    return None


def resolve_host_nats_url(url: str) -> str:
    if os.environ.get("PMOVES_NATS_NO_HOST_REWRITE", "").lower() in ("1", "true", "yes"):
        return url
    parts = urlsplit(url)
    userinfo = ""
    hostport = parts.netloc
    if "@" in hostport:
        userinfo, hostport = hostport.rsplit("@", 1)
        userinfo += "@"
    if hostport == "nats":
        hostport = "127.0.0.1"
    elif hostport.startswith("nats:"):
        hostport = "127.0.0.1:" + hostport.split(":", 1)[1]
    return urlunsplit((parts.scheme, userinfo + hostport, parts.path, parts.query, parts.fragment))


def parse_subjects(value: str | None) -> list[str]:
    if not value:
        return list(DEFAULT_SUBJECTS)
    subjects = [part.strip() for part in value.split(",") if part.strip()]
    return subjects or list(DEFAULT_SUBJECTS)


def default_inbox_dir() -> Path:
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(root) / "PMOVES" / "agent-inbox"
    root = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(root) / "pmoves" / "agent-inbox"


def inbox_path(agent_id: str, inbox_dir: str | None = None) -> Path:
    safe_agent = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in agent_id)
    root = Path(inbox_dir) if inbox_dir else default_inbox_dir()
    return root / f"{safe_agent}.jsonl"


def decode_payload(data: bytes) -> object:
    text = data.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def append_record(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")


async def run_inbox(
    *,
    nats_url: str,
    agent_id: str,
    subjects: Iterable[str],
    output_path: Path,
    max_messages: int | None,
) -> int:
    try:
        import nats
    except ImportError:
        print("ERROR: nats-py is required. Install with: pip install nats-py", file=sys.stderr)
        return 2

    stop_event = asyncio.Event()

    def _stop() -> None:
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except NotImplementedError:
            pass

    received = 0

    async def handler(msg) -> None:
        nonlocal received
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "agent_id": agent_id,
            "subject": msg.subject,
            "reply": msg.reply or None,
            "payload": decode_payload(msg.data),
        }
        append_record(output_path, record)
        received += 1
        print(json.dumps({"received": received, "subject": msg.subject, "path": str(output_path)}))
        if max_messages is not None and received >= max_messages:
            stop_event.set()

    nc = await asyncio.wait_for(
        nats.connect(
            nats_url,
            name=f"pmoves-agent-inbox-{agent_id}",
            connect_timeout=5,
            allow_reconnect=False,
            error_cb=_ignore_nats_error,
        ),
        timeout=8,
    )
    try:
        for subject in subjects:
            await nc.subscribe(subject, cb=handler)
        await nc.flush(timeout=2)
        print(json.dumps({
            "status": "listening",
            "agent_id": agent_id,
            "subjects": list(subjects),
            "path": str(output_path),
        }))
        await stop_event.wait()
        await nc.flush(timeout=2)
        return 0
    finally:
        await nc.drain()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Persist node-bound PMOVES NATS messages to a JSONL inbox.")
    parser.add_argument(
        "--agent-id",
        default=None,
        help="Inbox identity. Default: PMOVES_AGENT_ID, PMOVES_REGISTER_IDENTITY, the node whoami "
        "resolver (agent_terminal_theme), then <hostname>-agent.",
    )
    parser.add_argument("--nats-url", default=os.environ.get("NATS_URL", "nats://127.0.0.1:4222"))
    parser.add_argument(
        "--subjects",
        default=os.environ.get("PMOVES_AGENT_INBOX_SUBJECTS"),
        help="Comma-separated NATS subjects. Defaults to task, branch, CHIT, P7, and owner-presence subjects.",
    )
    parser.add_argument("--inbox-dir", default=os.environ.get("PMOVES_AGENT_INBOX_DIR"))
    parser.add_argument("--max-messages", type=int, default=None, help="Exit after this many messages; useful for smoke tests.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.agent_id:
        agent_id, source = args.agent_id, "--agent-id"
    else:
        agent_id, source = resolve_agent_id()
    print(f"[agent-inbox] agent_id={agent_id} (from {source})", file=sys.stderr)
    subjects = parse_subjects(args.subjects)
    path = inbox_path(agent_id, args.inbox_dir)
    try:
        return asyncio.run(
            run_inbox(
                nats_url=resolve_host_nats_url(args.nats_url),
                agent_id=agent_id,
                subjects=subjects,
                output_path=path,
                max_messages=args.max_messages,
            )
        )
    except Exception as exc:
        print(f"ERROR: NATS inbox failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
