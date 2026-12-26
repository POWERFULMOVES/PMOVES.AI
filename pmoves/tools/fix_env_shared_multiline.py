#!/usr/bin/env python3
"""One-shot repair: collapse multi-line PEM/SSH values in env.shared to
single-line so Docker Compose's env-file parser stops choking on body lines.

Why this exists
---------------
Docker Compose's `--env-file` parser is strict: every non-comment line must be
`KEY=VALUE` and KEY must be a valid identifier (no `+`, `/`, `=` etc.). The
`secrets_local_hydrate.py` tool writes multi-line PEM keys (HOSTINGER_SSH_*,
GH_APP_SEC, etc.) raw — preserving the line breaks that come straight from
`$APPDATA/pmoves/secrets/local.env`. Python's iter-by-line consumers (which
include `_load_env_shared()` in tools/local_cert_runners.py) silently skip
the body lines as "no-equal", but Docker Compose errors out:

    failed to read env.shared: line 507: unexpected character "+" in
    variable name "t2+5bsdL/CVKMNeC8nyvAAA..."

Fix
---
For known multi-line key patterns (PEM headers/SSH key blocks), join the
value across continuation lines and write it back as a single line with
literal `\\n` escapes. Docker Compose treats `\\n` as a two-character
literal in env-file values, which is what services that consume PEM keys
(via env-var → write-to-tempfile pattern) expect.

Idempotent: if no multi-line values are detected, exits with no changes.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Patterns that indicate the start of a multi-line PEM/SSH block as the value
# of a KEY=VALUE line. We treat any line where the value begins with one of
# these markers as the start of a multi-line block, and fold subsequent lines
# (until matching END marker or blank line) into the same logical value.
def _write_private(path: Path, text: str) -> None:
    """Write *text* to *path* with 0600 permissions.

    The file is a copy of env.shared, i.e. it holds EVERY secret on the node.
    ``Path.write_text`` creates new files with the process umask, so under the
    usual 0022 the backup landed 0644 world-readable next to a 0600
    env.shared. Measured 2026-12-26: healing a 0600 env.shared produced a 0644
    ``env.shared.bak.<epoch>``. O_CREAT's mode is masked by the umask, so the
    chmod is what actually guarantees it.
    """
    import os

    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    try:
        os.chmod(path, 0o600)
    except OSError:
        # Windows: os.chmod only toggles the read-only bit. Not fatal.
        pass


PEM_START_MARKERS = (
    "-----BEGIN ",       # generic PEM
)
SSH_KEY_MARKERS = (
    "ssh-rsa ",
    "ssh-ed25519 ",
    "ssh-dss ",
    "ecdsa-sha2-",
)


def fix_env_shared(path: Path) -> tuple[int, int]:
    """Return (lines_before, lines_after). Re-writes path in place if needed."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    # Normalize line endings to LF for parsing; preserve content otherwise.
    src_lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    out: list[str] = []
    i = 0
    fixed_blocks = 0
    while i < len(src_lines):
        line = src_lines[i]
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if not m:
            out.append(line)
            i += 1
            continue
        key, val = m.group(1), m.group(2)
        # Treat the line as a multi-line block start whenever ANY of the next
        # non-blank/comment lines is NOT a valid KEY=VALUE — that means the
        # parser would error there. This catches bodies whose value-line did
        # not start with a recognized PEM/SSH marker (e.g. PEM was cleaned to
        # remove the BEGIN header, or value was truncated).
        peek = i + 1
        looks_multiline = False
        while peek < len(src_lines):
            nxt = src_lines[peek]
            if nxt.strip() == "" or nxt.lstrip().startswith("#"):
                break
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", nxt):
                break
            looks_multiline = True
            break
        if not looks_multiline:
            out.append(line)
            i += 1
            continue
        # Look ahead and absorb lines until we hit either an END marker (PEM)
        # or a line that looks like a new KEY=VALUE / blank / comment.
        body_parts = [val]
        j = i + 1
        while j < len(src_lines):
            nxt = src_lines[j]
            # New KEY= line means previous block ended.
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", nxt):
                break
            # Blank line ends the block.
            if nxt.strip() == "":
                # Don't consume the blank — let it stay as a separator.
                break
            # Comment lines also end the block (rare in PEM but safe).
            if nxt.lstrip().startswith("#"):
                break
            body_parts.append(nxt)
            # If the line is the END marker, consume it then stop.
            if nxt.startswith("-----END "):
                j += 1
                break
            j += 1
        if len(body_parts) == 1:
            # No continuation lines — pass through unchanged.
            out.append(line)
            i += 1
            continue
        # Join with literal \n (two chars) so Docker env-file parsing stays
        # within a single value. Consumers that need real newlines must
        # decode \n → \n at use time (most PEM consumers via base64-decode
        # or tempfile write handle this naturally; if not, the consumer
        # is the one to fix, not the storage format).
        joined = "\\n".join(body_parts)
        out.append(f"{key}={joined}")
        fixed_blocks += 1
        i = j

    if fixed_blocks == 0:
        print(f"No multi-line PEM/SSH blocks detected in {path}. No changes.")
        return len(src_lines), len(src_lines)

    new_text = "\n".join(out)
    if not new_text.endswith("\n"):
        new_text += "\n"
    # Backup before overwrite (sibling .bak with timestamp suffix).
    import time
    bak = path.with_suffix(path.suffix + f".bak.{int(time.time())}")
    _write_private(bak, raw)
    path.write_text(new_text, encoding="utf-8")
    print(f"Fixed {fixed_blocks} multi-line block(s) in {path}.")
    print(f"Backup: {bak}")
    return len(src_lines), len(out)


_KEY_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def heal_inline_comments(path: Path) -> list[str]:
    """Rewrite ``KEY=value  # comment`` to ``KEY=value``; return the key names.

    Compose's env-file parser drops a whitespace-preceded ``#`` comment, so the
    running services already see the short value. Python readers in the funnel
    (``chit_encode_secrets``, ``bootstrap_env.read_env_value``) keep the whole
    remainder, so the secrets pipeline and the bus disagree about the password.

    Measured on pmoves-kvm4-2 (2026-12-26): env.shared line 32 was the legacy
    template line ``NATS_PASSWORD=pmoves  # REQUIRED — change in production``
    (41 chars). nats-server accepted ``pmoves``; the funnel carried the 41-char
    string. PR #2278 stripped the comment from env.shared.example, but a node
    seeded from the old template was never healed.

    Only a line with a NON-EMPTY effective value is rewritten. A value that is
    nothing but a comment (``KEY=   # REQUIRED ...``) is left alone: it is a
    documented class already handled by chit_encode_secrets (empty) and
    brand_defaults, and rewriting it here would change what those tools mint.

    Key NAMES only are printed; values are never shown.
    """
    # Local copy of the compose-style strip so this repair tool stays standalone
    # (it runs on nodes whose checkout predates the shared helper).
    import re as _re

    def strip_inline_comment(value: str) -> str:
        v = value.strip()
        if not v:
            return v
        if v.startswith("#"):
            return ""
        if v[0] in ("'", '"'):
            end = v.find(v[0], 1)
            if end != -1:
                rest = v[end + 1 :]
                if not rest.strip() or rest.lstrip().startswith("#"):
                    return v[: end + 1]
            return v
        m = _re.search(r"\s+#", v)
        return v[: m.start()].rstrip() if m else v

    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = raw.split("\n")
    healed: list[str] = []
    out: list[str] = []
    for line in lines:
        m = _KEY_LINE_RE.match(line)
        if not m:
            out.append(line)
            continue
        key, val = m.group(1), m.group(2)
        cleaned = strip_inline_comment(val)
        if cleaned and cleaned != val.strip():
            out.append(f"{key}={cleaned}")
            healed.append(key)
        else:
            out.append(line)
    if not healed:
        return []
    new_text = "\n".join(out)
    if not new_text.endswith("\n"):
        new_text += "\n"
    import time

    bak = path.with_suffix(path.suffix + f".bak.{int(time.time())}")
    _write_private(bak, raw)
    path.write_text(new_text, encoding="utf-8")
    for key in healed:
        print(f"healed inline comment: {key} (value not shown)")
    print(f"Backup: {bak}")
    return healed


def main() -> int:
    """Entry point: locate env.shared and repair multi-line + inline-comment values."""
    repo_root = Path(__file__).resolve().parents[2]
    env_path = repo_root / "pmoves" / "env.shared"
    if not env_path.exists():
        print(f"env.shared not found at {env_path}", file=sys.stderr)
        return 1
    before, after = fix_env_shared(env_path)
    print(f"Lines: {before} -> {after}")
    healed = heal_inline_comments(env_path)
    if healed:
        print(f"Healed {len(healed)} inline-comment value(s): {', '.join(healed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
