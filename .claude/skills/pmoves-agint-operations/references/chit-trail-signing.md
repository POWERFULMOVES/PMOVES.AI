# CHIT trail signing — attesting work as a named AGInT

## When

- A doctrine doc, audit, or handoff ends with *"unsigned pending Cipher attestation."*
- You recorded a decision that must survive as *"I was here"* provenance (register doctrine §8:
  a signed row is a **presence record**, not access control).
- Someone asks whether a claim was signed rather than merely written.

## Sanctioned path — never hand-roll the crypto

```bash
# target lives at pmoves/mk/preflight.mk:568
make -C pmoves sign-trail AGENT=spark-keel PHASE="Phase H" SUMMARY="what you did, why it matters"
# equivalently:
cd pmoves && python3 tools/sign_trail.py --agent-id spark-keel --summary "..." --phase "Phase H"
```

`tools/sign_trail.py` builds an `agent.graphiti.signed.v1` payload and calls `sign_cgp()` from
`chit_security.py`. **`chit_security` is the single source of truth for crypto** — the CLI
deliberately contains none. Do not compute an HMAC yourself to "prove" something.

## Key resolution — and the file it does NOT read

`sign_trail._resolve_chit_passphrase()` and `chit_security` resolve in this order:

1. `CHIT_SIGNING_KEY` (recommended — separate key for signing)
2. `CHIT_PASSPHRASE` (legacy fallback, same key signs + encrypts)
3. `CHIT_SIGNING_KEY_FILE` / `CHIT_PASSPHRASE_FILE` (path to key material)
4. **scan `pmoves/env.tier-*` for `CHIT_PASSPHRASE=`**

It does **not** read `pmoves/env.shared`. If the only copy is in `env.shared`, export it
yourself. And a fresh `git worktree` has **no `env.tier-*` files** (they are gitignored), so
running the signer from a lane worktree requires exporting from the live checkout:

```bash
set -a
CHIT_PASSPHRASE="$(grep -m1 '^CHIT_PASSPHRASE=' \
  /home/powerfulmoves/agent-zero/PMOVES.AI/pmoves/env.tier-data | cut -d= -f2-)"
set +a
[ -n "$CHIT_PASSPHRASE" ] && echo "resolved ${#CHIT_PASSPHRASE} chars"   # length only, never echo
```

## The silent-downgrade trap

If no key resolves, `sign_trail.py` prints `[warn] CHIT_PASSPHRASE not set — payload is
unsigned` to stderr and **exits 0**. A zero exit code proves nothing. Always inspect the
payload for `sig`.

## The glyph check — the reason this file exists

`sign_trail.py`'s own header records a real defect: `_load_signature()` imported yaml *inside*
a `try`, and the surrounding `except Exception: pass` returned a fallback. Under a bare `uv run`
with no pyyaml, every signature was emitted with the **default presentation** — glyph `◆`,
colour `#7C3AED` — while the HMAC stayed perfectly valid. Provenance misattributing at the
presentation layer, with no warning.

So the signature is not the evidence that the registry loaded. **The glyph is.**

```
spark-keel   ⊥  #8A8170     <- registered identity, registry loaded
fallback     ◆  #7C3AED     <- HMAC valid, registry NEVER loaded
```

Assert the glyph and colour against `pmoves/config/agent_signatures.yaml` for that agent id
before calling an attestation good. A signed payload carrying the default glyph is worse than
an unsigned one: it looks attested and is misattributed.

## Payload shape

```
agent_id  display_name  glyph  color  accent  voice  phase  timestamp
resonance  summary  signing_card_id  sig:{alg, hmac}
```

`signing_card_id` should match the agent's card in `pmoves/config/signing_identity_cards.yaml`
(e.g. `00000000-0000-4000-8000-000000000058`), and `sig.alg` is `HMAC-SHA256`.

Side effects:
- writes `pmoves/docs/logs/graphiti_signed_latest.json` (gitignored; `--no-log` to skip)
- publishes to NATS **only** if `CHIT_SIGN_PUBLISH=1` and `NATS_URL` are both set

Run it from the lane worktree so the log artifact lands beside the lane's work.

## Verification recipe

```bash
cd <lane worktree>/pmoves
python3 tools/sign_trail.py --agent-id <id> --summary "..." --phase "Phase H" \
  > /tmp/signed.json 2>/tmp/sign-err.txt
echo "exit=$?"; cat /tmp/sign-err.txt          # must be empty
python3 - <<'PY'
import json; d=json.load(open("/tmp/signed.json"))
print("agent      :", d["agent_id"])
print("glyph/color:", d["glyph"], d["color"])      # assert registered values, not ◆ / #7C3AED
print("card       :", d.get("signing_card_id"))
print("sig        :", d["sig"]["alg"], d["sig"]["hmac"][:16] + "...")
print("ts         :", d["timestamp"])
PY
```

## Recording the result in the doc it attests

Replace the doc's placeholder line (`Unsigned pending Cipher attestation.`) with the measured
facts — timestamp, agent id, card id, signature, and the glyph/colour **plus one line on why
the glyph is load-bearing**. If the doc says "unsigned", leaving a bare "signed by X" is not a
record; the glyph argument is what makes it checkable later.

Also cite the other anchors created alongside it (`pmoves_cipher_store` record id,
`pmoves_cipher_session_save` checkpoint id, lane commit SHA), so a future reader can reach the
provenance from three directions.

## Pitfalls

- Never print the passphrase or the key; report its length only.
- `exit 0` does not mean signed — grep the payload for `sig`.
- Do not sign from the live checkout if the doc lives on a lane branch; run in the lane worktree.
- Do not "verify" by recomputing the HMAC in a scratch script — that proves your script, not
  the estate's signer.
- The trail log is gitignored, so a signature is only durable once the numbers land in a
  committed doc or register row.
