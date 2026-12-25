<!-- Landed 2026-12-24 from the 5090 host checkout, where this file sat untracked since 2026-10-11. Historical record of the 2026-10-11 merge-wave review harvest. The fixes below cite the fix/merge-wave-followup branch of that wave; where that branch did not merge, main carries the fix through a later PR. Landing note only; body unchanged. -->

# Merge Wave 2026-10-11 — Bot-Findings Harvest (3348/3349/3350)

Context: kilo-code-bot first-pass roasts on three PRs (compose fail-closed
guards, voice-router scaffold, SSH cert surface). Operator directive: nits
and out-of-diff findings are first-class — they are anti-pattern hints or
something we missed. This harvest proves it: one CRITICAL was hiding inside
what triage initially scored as mechanical.

## The CRITICAL that nits concealed (PR #3350)

issue_cert demanded `serial` from the token payload, but
generate-enrollment.py NEVER minted a serial (payload and ledger both lacked
it). Result: the cert surface refused 100% of real tokens while the test
suite showed green — because the tests hand-crafted dicts with `serial: 42`.
**A test suite that only verifies the fiction it was told is worse than no
test suite: it launders the bug.**

Fix (fix/merge-wave-followup): generate-enrollment.py now mints
`serial = (active_tokens + 1) * 100000 + sha256entropy % 99999`, writes it
to payload AND ledger, and `test_serial_roundtrip.py` drives the REAL
generate() flow (LEDGER_PATH monkeypatched to tmp, QR stubbed, RustDesk env
dummies) end-to-end into issue_cert. Lesson: **round-trip tests must cross
the producer/consumer boundary — producer-only tests verify fiction.**

## Merged code that broke the documented standalone path (PR #3348)

The `:?` fail-closed guards fire on empty AND unset — but
`deploy/sidecar/sidecar-env.template` ships `CHIT_PASSPHRASE=` (empty) and
`deploy/provision/darkxside-sidecar-setup.sh` seeds a dev sentinel. Fresh
sidecar + `docker compose up` = instant wall, while the fleet's own
provisioning script and the guard disagreed on who owns the value.
**Fix (fix/merge-wave-followup):** sentinel defaults restored in main
compose (`dev-local-sidecar-override` / `pmoves-local-dev-secret-key`),
matching the provisioning script; the secrets-funnel requirement stays
documented for production (docked/fleet mode per topology gradient).
Lesson: **fail-closed guards must be validated against the LEAST-resourced
documented deployment path, not just the production one.**

## Empty-string != unset (PR #3348)

Replacing truthy placeholder sentinels (`tensorzero-routed`,
`local-disabled`) with `${VAR:-}` empty strings changes semantics: presence
checks now see a configured key, truthiness checks see nothing, and
`Authorization: Bearer ` with a trailing space ships in headers. The
LiteLLM warning banner may return depending on whether the consumer
truthiness-checks `get_api_key()`. Lesson: **when replacing placeholder
sentinels, verify the consumer's check convention (presence vs truthiness)
before changing the empty-string semantics — or keep a non-secret sentinel.**
Follow-up lane: verify A0/LiteLLM `get_api_key()` behavior and normalize.

## Comment eulogies + untracked-file claims (PR #3348)

Comments asserting facts about untracked files (`env.shared carries
dev-change-me`) are unverifiable from the repo and drift silently — env.shared
is untracked, only env.shared.example is committed. Lesson: **word comments
value-agnostically about untracked files ("may carry a dev placeholder;
value varies by node") and keep every placeholder flavor in exactly one home
(the step env: block, one value string).**

## SSH surface specifics (PR #3350)

- TrustedUserCAKeys takes the RAW CA public key per line — `@cert-authority`
  is authorized_keys host-cert syntax; mixing them silently disables trust.
- Write-then-validate is self-lockout: run `sshd -t` with rollback BEFORE
  restarting sshd, never after installing the drop-in.
- Type-checks are not identity checks: 'contains ssh-ed25519' accepts any
  ed25519 key including an attacker's — verify the FINGERPRINT against
  generate_ca output (`--fp` flag) and fail closed.
- Temp files in security paths need tempfile.mkdtemp + full cleanup, not
  predictable shared-directory names.

## Process learnings

- Isolated-tree pytest (--rootdir outside the repo) unmasked a root-conftest
  failure that silently zeroed the suite inside the repo tree. **Never trust
  a pytest run whose collection was interrupted before it started.**
- Substantive ratio (Jev 0.90) was RIGHT — the 'nits' were the
  out-of-diff surface the substantive bugs hid behind.
