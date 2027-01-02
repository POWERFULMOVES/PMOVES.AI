#!/usr/bin/env python3
"""Encode environment secrets into a CHIT Geometry Packet (CGP)."""

from __future__ import annotations

import sys
import argparse
import json
from pathlib import Path
from typing import Dict

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PMOVES_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = PMOVES_DIR / "env.shared"
DEFAULT_OUT = PMOVES_DIR / "data/chit/env.cgp.json"

from pmoves.chit import encode_secret_map
from pmoves.tools._secrets_common import is_unexpanded_ref


def load_env_file(path: Path, keys: set[str] | None = None) -> Dict[str, str]:
    if not path.exists():
        raise FileNotFoundError(path)
    secrets: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw or raw.lstrip().startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        if keys and key not in keys:
            continue
        # A value that is NOTHING BUT a trailing comment is not a value.
        #
        # env.shared.example shipped lines like
        #     PMOVES_BRIDGE_TOKEN=   # REQUIRED - generate: openssl rand -hex 32
        # and this loader returned the 80-character comment as the secret. It is
        # non-empty, so secrets_sync._first_usable accepted it and build_outputs
        # emitted a PUBLIC TEMPLATE STRING into env.tier-worker while the
        # required-secret check reported the funnel as successful. Three REQUIRED
        # keys were exposed this way -- PMOVES_BRIDGE_TOKEN, PMOVES_BRIDGE_API_KEY
        # and GATE_API_KEY -- none of which brand_defaults mints, so nothing
        # downstream ever overwrote the placeholder. (NATS_EVENT_BUS_TOKEN had the
        # same line shape but is minted, which is why it never surfaced.)
        #
        # Two shapes, both handled below:
        #   * the value is NOTHING BUT a comment -> empty string (the placeholder
        #     class above, already treated as unset by the mint path);
        #   * the value is a real value followed by a compose-style trailing
        #     comment -> the value itself, because Compose already dropped the
        #     comment and every service sees the short value. Keeping the comment
        #     here made the funnel carry a different password than the broker.
        # `strip_inline_comment` only strips a WHITESPACE-preceded `#` outside
        # quotes, so a secret that legitimately contains '#' (a#b) is untouched; a
        # quoted value keeps its '#' literal.
        if value.strip().startswith("#"):
            secrets[key] = ""
        else:
            from pmoves.tools._secrets_common import strip_inline_comment

            secrets[key] = strip_inline_comment(value)
    if not secrets:
        raise RuntimeError(f"{path} did not contain any key=value pairs")
    return secrets


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        default=DEFAULT_ENV_FILE,
        type=Path,
        help=f"Environment file to encode (default: {DEFAULT_ENV_FILE})",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        type=Path,
        help=f"Output CGP JSON path (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--namespace",
        default="pmoves.secrets",
        help="Namespace stored in CGP meta",
    )
    parser.add_argument(
        "--description",
        default="PMOVES shared secrets",
        help="Human-friendly description recorded in meta.summary",
    )
    parser.add_argument(
        "--keys",
        nargs="*",
        default=None,
        help="Optional subset of keys to export",
    )
    parser.add_argument(
        "--no-cleartext",
        dest="include_cleartext",
        action="store_false",
        help="Store values using hex encoding instead of cleartext",
    )
    parser.set_defaults(include_cleartext=True)

    args = parser.parse_args()

    secrets = load_env_file(args.env_file, set(args.keys) if args.keys else None)

    # Keep unexpanded `${VAR}` refs out of the bundle. A ref is interpolation
    # SOURCE text; once it is inside a CGP it is decoupled from the file that
    # could have expanded it, and it travels as if it were the value -- the Z890
    # JWT reversion (58 -> 13 chars). secrets_sync refuses refs and placeholders
    # too; this side stops the poison at the source. Blanks and placeholder
    # literals are left for secrets_sync to judge: env.shared also carries
    # non-secret config, and a word like `none` can be a real config value.
    refs = sorted(key for key, value in secrets.items() if is_unexpanded_ref(value))
    for key in refs:
        del secrets[key]
    if refs:
        # COUNT ONLY -- same doctrine as emit_local_env.emit(). `refs` holds key
        # names, and a key name is not a secret, but they are drawn from the
        # loaded secret map and CodeQL's py/clear-text-logging-sensitive-data
        # (alert #438 on this line) recognises no barrier between the two. A
        # count keeps the operator signal without dismissing an alert on a
        # secrets path. The keys are recoverable from the env file itself: they
        # are its whole-value `KEY=${OTHER}` / `KEY=$OTHER` lines.
        print(
            f"WARNING: excluded {len(refs)} unexpanded ${{VAR}} ref(s) from the "
            f"CGP (the whole-value KEY=${{OTHER}} lines of {args.env_file}; names "
            "omitted deliberately). Set real values in the env file before "
            "exporting.",
            file=sys.stderr,
        )
    if not secrets:
        raise RuntimeError(
            f"{args.env_file} held no exportable values (every candidate was an "
            "unexpanded ${VAR} ref)"
        )

    cgp = encode_secret_map(
        secrets,
        namespace=args.namespace,
        description=args.description,
        include_cleartext=args.include_cleartext,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cgp, indent=2), encoding="utf-8")
    print(f"CGP written to {args.out}")


if __name__ == "__main__":
    main()
