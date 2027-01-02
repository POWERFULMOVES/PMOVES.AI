# Supabase mail store behind TitanMail MCP: design options

**Status:** DRAFT. Options only, no decision. Author 5090-CLAUDE. Date 2026-12-03.
Lane `feat/titanmail-mcp` (draft PR #3403). Table plan course 3, operator approval 2026-11-30 as recorded in the register claim (commit `a7a283cb0da`).
Changelog: 2026-12-03 rev 2: code-review findings applied (grants, empty-ID key, pass-1 group semantics, KVM2 citation, phrasing, citations); 3G ingress options added after the operator pointed at PMOVES-a0-plugins. rev 3: re-review nits (sync PR #12 merge date, 'memory' kept in the transport CHECK for CI/eval, config values vs transport names).

Operator brief, verbatim: "a0 DARKXSIDE has prs for email that we can look to fold in w supabase".

Code citations below are against `origin/feat/titanmail-mcp` under `pmoves/services/titanmail-mcp/titanmail/`. Nothing here was run live. Docker was down on the 5090 when this was written, so every runtime fact is either cited or marked "not measured".

## 1. What exists today

- **TitanMail is stateless.** There is no Supabase, sqlite, or other persistence code. Transports are `mailpit` (dev), `composio-gmail` and `composio-outlook` (config values; the store keys on the transport name, section 2) (not run live), and an in-memory transport for CI (service `README.md`, "Transports").
- **Nothing in the tree writes mail to Supabase.** A `git grep` on this branch across `pmoves/supabase`, `pmoves/services` and `pmoves/tools` for mail table names (`mail_messages`, `email_messages`, `mailbox`) and for insert, upsert or REST calls naming mail matched only TitanMail's own mailpit client and its test.
- **The email organizer is spec only.** `pmoves/skills/pmoves-email-organizer/SKILL.md` (v0.1.0) describes Himalaya/imaplib triage into buckets (legal, finance, operations, marketing, spam, needs-review). The `pmoves/tools/email_organizer.py` it names does not exist.
- **The "A0 DARKXSIDE email PRs" are upstream plugin PRs, not PRs in this repo.** Rev 1 found no email-titled PR here and listed three weak leads: #3535 (an agent-inbox row in the NATS accounts spec), `origin/feat/agent-inbox-road` (agent messaging, not mail), and the `PMOVES-a0-plugins` submodule. The operator then pointed at the submodule; section 3G records what is there.
- **Placement on record is KVM2, seed spec only** (`pmoves/docs/operations/MCP_SERVER_NODE_MAP.md:13`). #3403 builds a container on host port 8209 (loopback) to container port 8092. The A0 project config separately points at a TitanMail MCP on loopback port 8765 that is not running (`pmoves/docs/handoffs/A0_DARKXSIDE_STABILIZE_2026-11-18.md:14`). Those three endpoints are not yet reconciled.

## 2. Proposed table shape

Fields a durable store must keep, per `models.py:64-80`, `dedup.py`, and `threads.py`: raw and normalized Message-ID, in_reply_to, references, thread_id, UTC instant plus the sender's offset, date_source, from, to, cc, subject, body text or body hash, transport, and the transport-native id. Subject similarity is deliberately not used for threading (`threads.py:2`), so no subject-derived thread column is proposed.

**Shape 1, one table.** One row per transport copy. Threads are computed at read time by the existing union-find in `threads.py:29`.

```sql
-- SKETCH ONLY. Not a migration. Conventions from 20260804000000_ingested_videos.sql,
-- 20260728100000_cipher_agent_tokens.sql, 20260420000000_rls_hardening.sql.
CREATE TABLE IF NOT EXISTS pmoves_core.mail_messages (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    transport            TEXT NOT NULL
                         CHECK (transport IN ('mailpit','composio:gmail','composio:outlook','memory')),
                                               -- 'memory': CI/eval only (memory.py:11)
                                               -- the transport's own `name` (composio.py:120);
                                               -- config aliases gmail/outlook canonicalized
    transport_message_id TEXT NOT NULL,            -- EmailMessage.id (mailpit ID, Gmail id, Graph id)
    message_id_raw       TEXT,                     -- header as received
    message_id_norm      TEXT CHECK (message_id_norm <> ''),  -- NULLIF(normalize_message_id(),'')
    in_reply_to          TEXT,
    references_hdr       TEXT,                     -- "references" is an SQL reserved word
    thread_id            TEXT,                     -- provider thread id, if any
    date_utc             TIMESTAMPTZ NOT NULL,
    date_offset_minutes  INTEGER NOT NULL,         -- sender's UTC offset; timestamptz drops it
    date_source          TEXT NOT NULL,            -- e.g. 'header:Date'
    from_addr            TEXT,
    from_addr_norm       TEXT NOT NULL DEFAULT '', -- normalize_address()
    to_addrs             TEXT[] NOT NULL DEFAULT '{}',
    cc_addrs             TEXT[] NOT NULL DEFAULT '{}',
    subject              TEXT,
    subject_norm         TEXT NOT NULL DEFAULT '', -- normalize_subject(); Re/Fwd kept
    body_text            TEXT,                     -- NULL under the hash-only option (section 3D)
    body_sha256          TEXT NOT NULL CHECK (body_sha256 ~ '^[0-9a-f]{64}$'),
    fallback_key         TEXT,                     -- dedup.fallback_key(); set only when message_id_norm IS NULL
    extra                JSONB NOT NULL DEFAULT '{}'::jsonb,
    status               TEXT NOT NULL DEFAULT 'stored'
                         CHECK (status IN ('stored','duplicate','conflict','ambiguous','purged')),
    canonical_id         UUID REFERENCES pmoves_core.mail_messages (id),
    room_id              TEXT,                     -- ingested_videos convention; default not decided
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (transport, transport_message_id)       -- idempotent re-ingest of the same copy
);

-- Pass-1 key: one canonical row per (normalized Message-ID, sender, subject).
CREATE UNIQUE INDEX IF NOT EXISTS uq_mail_messages_pass1_canonical
    ON pmoves_core.mail_messages (message_id_norm, from_addr_norm, subject_norm)
    WHERE message_id_norm IS NOT NULL AND status = 'stored';

CREATE INDEX IF NOT EXISTS idx_mail_messages_date     ON pmoves_core.mail_messages (date_utc);
CREATE INDEX IF NOT EXISTS idx_mail_messages_fallback ON pmoves_core.mail_messages (fallback_key, date_utc)
    WHERE fallback_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_mail_messages_thread   ON pmoves_core.mail_messages (thread_id)
    WHERE thread_id IS NOT NULL;

ALTER TABLE pmoves_core.mail_messages ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mail_messages_service_all ON pmoves_core.mail_messages;
CREATE POLICY mail_messages_service_all ON pmoves_core.mail_messages
    FOR ALL TO service_role USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON pmoves_core.mail_messages TO service_role;
-- Default privileges (20250104000000_pmoves_core_rest_grants.sql:17) grant SELECT on every
-- new pmoves_core table to anon and authenticated; revoke explicitly. The ingested_videos
-- GRANT SELECT ... TO anon line is deliberately not copied (it postdates the 20260420
-- rls_hardening anon revoke).
REVOKE ALL ON pmoves_core.mail_messages FROM anon, authenticated;
```

**Shape 2, messages plus threads.** Add `pmoves_core.mail_threads (id, thread_key, first_utc, last_utc, message_count, created_at)` and a `thread_ref` column on messages. This makes thread listing a plain query. The cost is that a new message can union two existing threads (`threads.py` union-find), so the writer must re-key rows on merge. Shape 1 avoids that by computing threads per query.

**Why the pass-1 constraint is partial and three-column.** Pass 1 merges a shared normalized Message-ID only when normalized sender and subject agree. A shared ID with a different sender or subject is a collision and is kept as separate messages (`dedup.py` module docstring). A plain `UNIQUE (message_id_norm)` would reject those colliding rows, which is the false merge in reverse. The partial index allows one canonical row per agreeing triple. Mirror copies land as `status = 'duplicate'` with `canonical_id` set. Pass 1 is all-or-nothing per Message-ID group (`dedup.py:122-127`). The writer sets every member of a disagreeing group to 'conflict' (excluded from the index), demotes earlier duplicates when a disagreeing copy arrives, and picks canonical by min(date_utc, transport_message_id) (`dedup.py:78`), not first-stored.

**Why the key columns are not nullable.** `normalize_message_id` returns an empty string, not NULL, for a missing header (`models.py:36-37`), and the `@mailpit` synthetic-ID drop happens in the transport (`transports/mailpit.py:101-105`), not the normalizer. Stored as-is, every ID-less mail from one sender and subject would share the key '' and falsely merge, so the writer stores NULLIF and the CHECK rejects ''. Sender and subject default to '' because NULLs are distinct under a unique index, so a NULL in either column would stop the pass-1 key from ever firing.

**Why pass 2 cannot be a DB constraint.** Pass 2 applies only to messages without a Message-ID. It chains copies with the same `fallback_key` by single linkage when consecutive copies are at most 120 s apart (`dedup.py:37`). Copies at 0 s, 100 s and 200 s form one cluster even though the first and last are 200 s apart. Membership depends on neighbours, so no equality on fixed columns can express it. Time bucketing would split pairs at bucket edges, which the module rejects explicitly (`dedup.py:15`). An exclusion constraint over a time range is pairwise, so it would reject the second copy instead of chaining it. Gaps up to 24 h must be reported as ambiguous and never merged (`dedup.py:38`). Pass 2 therefore stays in application code. The store only supplies the indexed `fallback_key` so the writer can fetch neighbours.

**Hash parity.** `body_sha256` must be computed exactly as `models.body_hash` does (`models.py:54`): whitespace collapsed, then sha256 of UTF-8. `fallback_key` hashes `body_text or snippet` (`dedup.py:100`). A store that hashes raw bytes, or hashes after redaction, would produce keys that never match the service's own.

**Not measured:** whether PostgREST `on_conflict` can target a partial unique index. If it cannot, upserts must go through the `(transport, transport_message_id)` constraint, with canonical selection done by the writer.

## 3. Options

### 3A. Placement of the TitanMail service

| Option | Pros | Cons | Needs measuring |
|---|---|---|---|
| KVM2, per node map | Matches the merged node map (#3327). Loopback bind plus tailnet is the documented fleet access model | Public port 22 was blocked; tailnet SSH replaces it (`pmoves/docs/TAC/TAC_TAILSCALE.md:10`). Current reachability not measured. KVM2 would need tailnet access to the data-hub Supabase | KVM2 reachability today. Whether KVM2 can reach the data-hub PostgREST |
| Beside the DARKXSIDE A0 on the 5090 | The A0 consumer is here. The A0 project config already expects a loopback TitanMail | Contradicts the node map. Docker is down on the 5090. C: drive headroom not measured | Which Supabase the 5090's services write to (not stated in CATALOG). Disk headroom |
| Data-hub node | Co-located with the 13-service Supabase stack and the NATS fleet hub (`.claude/CATALOG.md:124`), so the write path is in-network Kong (`CATALOG.md:107`) | Not in the node map. Puts provider-facing mail egress on the data hub | Composio egress from the data hub. Whether the node map should change |

### 3B. Supabase instance

| Option | Pros | Cons | Needs measuring |
|---|---|---|---|
| Fleet instance on the data-hub node | Single durable copy. Canonical consumer URL exists. Other `pmoves_core` tables live there | Cross-node write from KVM2 or the 5090. Mail bodies leave the node they were fetched on | Tailnet path and latency from the chosen placement |
| Local `supabase-local` profile | Data stays on one node. No cross-node dependency | Per-node copies diverge. Backups and retention become per-node | Whether the local profile runs on the chosen node at all |

### 3C. Write path

| Option | Pros | Cons | Needs measuring |
|---|---|---|---|
| Direct PostgREST write from TitanMail | Fewest moving parts. Same client shape as `pmoves/services/yt-cookie-refresher/supabase_client.py:95,105` | TitanMail stops being stateless and gains a service-role key. Writes couple to request latency | PostgREST exposure of `pmoves_core` from the chosen node |
| NATS event sink plus a small writer | Matches the repo pattern of NATS events consumed by a service. TitanMail holds no DB key | Message content crosses the bus. JetStream retention holds a second copy | Bus reachability. JetStream retention settings for the stream |

Candidate subject, **proposal only**: `mail.titanmail.message.observed.v1`, following the `<category>.<service>.<event>.<version>` convention in `.claude/context/nats-subjects.md`. No `mail.*` family exists in that catalog today. A hash-only payload (ids, headers, `body_sha256`) would keep bodies off the bus. Registration would go through the subject audit before use.

**Trigger is a separate question.** TitanMail only sees mail inside a requested window, and `get_message` never marks mail read. Write-through on tool calls stores only what agents happened to query. A full mailbox mirror needs a sync loop, which does not exist.

### 3D. Body storage

| Option | Pros | Cons | Needs measuring |
|---|---|---|---|
| Full `body_text` | Store can serve `search_messages` (`matches_query` scans body text, `models.py:116`) | Largest PII surface. Bodies at rest are a new decision (section 4) | Row sizes on a real mailbox |
| Hash only | Pass-2 dedup needs only the body hash. Smallest PII surface | Store cannot answer body search. The transport stays the body source | Whether agents need body search from the store |
| Hash plus MinIO object | Bodies kept outside Postgres. Object can carry its own lifecycle | Second system to secure and back up | MinIO availability on the chosen node (not measured) |

**Posture against `email_companion`.** That plugin's README states it logs every action without storing mail bodies or credentials, in a JSONL audit log (section 3G). Full `body_text` in Supabase would be a looser posture than that plugin; hash only, or hash plus pointer, keeps parity. This is a trade-off to surface, not a decision.

### 3E. Retention

| Option | Pros | Cons | Needs measuring |
|---|---|---|---|
| None | Simplest | Unbounded growth of PII. No sampled migration has a TTL or purge | n/a |
| TTL purge job | Bounded. `status = 'purged'` keeps a tombstone for dedup | Needs a scheduler. Purge must also cover any MinIO object | Whether pg_cron or another scheduler exists on the instance (not measured) |
| Per-bucket | Legal or finance mail kept longer than marketing or spam | Depends on the email organizer's buckets, which are spec only | Bucket assignment source |

Mailpit itself prunes at 500 messages by default (`MP_MAX_MESSAGES`, per `eval/run_harness.py:9`; not measured on a running mailpit).

### 3F. Access

| Option | Pros | Cons | Needs measuring |
|---|---|---|---|
| `service_role` only | Matches `ingested_videos` and the hardening pass | Every holder of the key reads every mailbox row | Which services would hold the key |
| Per-agent tokens, `cipher_agent_tokens` style | Agent id, scopes, revocation, and an access log per read | `service_role` bypasses RLS, so scoping lives in the service layer as cipher does it. More code | Token provisioning path for mail readers (not measured) |

Hardening covers existing tables only; new tables inherit the 20250104 default grant. Creating role not measured.

### 3G. Ingress: TitanMail MCP vs the Agent Zero email plugins

The operator pointed at the submodule, verbatim: "the a0 email prs are in PMOVES-a0-plugins, check there". `PMOVES-a0-plugins` is a fork of agent0ai/a0-plugins and is a marketplace index: each `plugins/<name>/index.yaml` points at an external source repo, and no plugin code is vendored. None of the fork's own PRs (#1 to #16) is email-titled. The email entries came from upstream PRs #438 `email_companion` (merged 2026-08-08), #238 `agentmail` (merged 2026-07-28; #221 was its closed first attempt) and #74 Google Suite including Gmail (merged 2026-03-20). They reached the fork through sync PRs #12 (upstream snapshot 2026-08-28, merged 2026-08-30) and #15 (2026-09-25). All three are mail clients and none stores mail, so a Supabase store would sit behind any of them as it would behind TitanMail. Source: 5090-CLAUDE read-only measurement 2026-12-03 (GitHub API, local submodule); nothing was installed or run.

| Option | What it is | Stores mail? | Pros | Cons | Needs measuring |
|---|---|---|---|---|---|
| TitanMail MCP (#3403) | This lane's MCP server: mailpit and Composio Gmail/Outlook transports, time-window search, dedup, threads | No, stateless (section 1) | Synthetic harness with 99% date and 99.9% dedup bars (`README.md:36-39`); store sketch mirrors its dedup | Composio transports not run live. Composio is a third-party relay. Three unreconciled endpoints (section 1) | A live Composio run. Which endpoint is canonical |
| A0 `email_companion` | Hardened Himalaya CLI wrapper with a bundled mail agent and skill (Jehu/email-companion v0.4.0). Send, delete, move, flag and archive wait for user approval in a modal | No. README: actions logged "without storing mail bodies or credentials" | IMAP-native, no relay. Matches the Himalaya path in the email-organizer spec. Approval gate | Not in the pinned index. Himalaya reads IMAP/SMTP credentials from its own config file, outside the funnel | How that credential file would be fed. Whether tool output carries the Message-ID and Date headers the store needs |
| A0 `agentmail` | Client for the hosted AgentMail API, with an inbound processing endpoint and per-agent config (Raleksand/agentmail v1.2.0) | No. Config only, kept by the web UI | Per-agent mailboxes. Inbound webhook-style path | Mail lives with a third-party mailbox provider. Not in the pinned index | Provider data residency. Whether the inbound path could feed the NATS sink in 3C |
| A0 `google` | Gmail, Calendar, Drive, Contacts, Tasks and Sheets over one shared OAuth2 grant, with a sanitize helper (spinnakergit/a0-google v1.1.0) | No | Already in the pinned index. Direct Gmail API, no relay | Gmail only. One grant spans far more than mail | Whether a mail-only consent scope works. How its token is fed through the funnel |

Several options can coexist. The schema is ingress-agnostic while each row keeps `transport` and the transport-native id; a plugin ingress would add its own `transport` value to the CHECK.

**Fold-in prerequisites:**

- **Gitlink pin.** This repo pins `PMOVES-a0-plugins` at `03ad00d` (fork `main`, authored 2026-06-21, committed 2026-09-26), whose index has `plugins/google` only. `email_companion` and `agentmail` exist only on the hardened branch head `3f656e7` (`PMOVES.AI-Edition-Hardened`), the branch `.gitmodules` tracks.
- **Diverged branches.** Neither commit is an ancestor of the other (measured with `git merge-base --is-ancestor` both ways). A gitlink promotion PR through the fleet-fork-sync route and the submodule-gitlink-gate is required first. The fork's integration dossier has no plugin pin or install guidance.
- **Not installed.** None of the three plugins is installed on the 5090 A0 instance. Installed: pmoves_notes, file_browser_ssh, docker_terminal, welcome_files. Installation is operator-apply.
- **Key rotation first.** Item C of the A0 stabilize handoff (section 5) precedes any mail ingress wiring.

## 4. PII and redaction

The `darkxsides.room` floor (`pmoves/config/rooms/darkxsides.room.json:499`) sets `enforce_on: public-egress`, `fail_closed: true`, and three rules: operator PII, collaborator PII, and no literal LAN or tailnet IPs. It governs egress only. It says nothing about storage. **Storing mail bodies at rest is a new decision**, not one the floor already covers.

Minimum proposed for any store option:

- RLS enabled, no `anon` grant, as in the sketch.
- No body column populated until section 3D is decided.
- No store row is published to any public surface without passing the egress floor.

"No literal LAN or tailnet IPs in any stored field" is **not enforceable at store time without a scrubber**. Quoted bodies and forwarded headers can carry addresses. Today the mailpit transport passes only `X-Titanmail-Fixture-Id` into `extra` (`transports/mailpit.py:40`), but widening that passthrough list would widen the exposure. A scrubber would need:

1. Field coverage: subject, `body_text`, snippet, every `extra` header, and address display names.
2. Patterns for IPv4, IPv6, the fleet's LAN ranges, the tailnet's address range, and tailnet DNS names.
3. A definition of operator and collaborator PII. None exists in the inventory.
4. Fail-closed behaviour matching the floor: a row that cannot be scrubbed is not stored.
5. Hashing before scrubbing, so `body_sha256` and `fallback_key` keep parity with the service (section 2). Redacted text then no longer matches its own hash, which must be documented.
6. A versioned rule set, so a row records which scrubber version touched it.

## 5. Secrets

- The Supabase service-role credential reaches the service only through the env tier and the secrets funnel (`.claude/context/credentials-workflow.md`). Option: reuse the service-role key and REST URL variable names that `pmoves/services/yt-cookie-refresher/supabase_client.py:95,105` already reads, with their documented fallbacks, rather than minting new ones.
- TitanMail's own credentials: the optional inbound bearer for the MCP endpoint and the Composio API credential for the composio transports, both named in the branch's `pmoves/env.shared.example` TITANMAIL block.
- No value is ever pasted into chat, a commit, a handoff, or this note.
- **Precondition for folding A0 email tooling in:** item C of `pmoves/docs/handoffs/A0_DARKXSIDE_STABILIZE_2026-11-18.md`. The A0 project's `mcp_servers.json` holds plaintext provider keys, and the composio key there already returns "Invalid API key". Per handoff item C (line 21), keys would move to secrets placeholders, and the operator would rotate the listed keys, before any A0 email tool is wired to a store.

## 6. Open decisions for the operator

1. Ingress (section 3G): TitanMail MCP, A0 `email_companion`, A0 `agentmail`, A0 `google`, or a combination.
2. Placement: KVM2, the 5090 beside the DARKXSIDE A0, or the data-hub node.
3. Supabase instance: fleet data-hub instance or the local profile.
4. Schema: `pmoves_core` per convention, or a `public` view for the MCP pinned to `public`.
5. Table shape: one table, or messages plus threads.
6. Write path: direct PostgREST, or a NATS sink with a writer.
7. Trigger: write-through on tool calls, or a mailbox sync loop.
8. Body storage: full text, hash only, or hash plus MinIO object.
9. Retention: none, TTL purge, or per-bucket.
10. Access: `service_role` only, or per-agent tokens.
11. Whether storing mail bodies at rest is permitted at all, and the PII definition a scrubber enforces.
12. Which of the three TitanMail endpoints (node map, #3403 port 8209, A0 config port 8765) is canonical.

## 7. Verification plan (before any migration lands)

1. **Instance.** Measure which Supabase the 5090's services write to. CATALOG does not say, and Docker was down when this was drafted.
2. **Schema exposure.** Confirm PostgREST serves `pmoves_core` on that instance (`PGRST_DB_SCHEMAS=${SUPABASE_SCHEMA:-public,pmoves_core}`, `pmoves/docker-compose.core.yml:754`). Confirm the `pmoves-supabase` MCP (`.claude/mcp.json:139`, `@supabase/mcp-server-postgrest@0.1.1`, `--schema public`) can read the table through a schema override or a `public` view.
3. **Upsert semantics.** Prove on a sandbox instance whether PostgREST `on_conflict` can target the partial pass-1 index. Never prove it against the fleet instance.
4. **Dedup precision with the store as transport.** Run the 468-message, 182-query fixture (counts per `README.md:36-37`) through a store-backed transport. The bars stay at least 99% date accuracy and at least 99.9% dedup precision, with exit 3 meaning could-not-measure (`make -C pmoves titanmail-eval`).
5. **Hash parity.** Assert that `body_sha256` and `fallback_key` read back from the store equal the service's own values for every fixture message.
6. **Offset round trip.** Assert that `date_utc` plus `date_offset_minutes` reproduces the fixture's +05:30, +13:00 and DST cases exactly.
7. **RLS and grants.** Assert `anon` and `authenticated` read zero rows and `service_role` reads all. Also assert `has_table_privilege` is false for `anon` and `authenticated` on SELECT, since RLS alone returns zero rows and would mask a leftover default grant.
8. **Secrets.** Confirm item C of the A0 stabilize handoff is closed before any A0 email tool points at the store.
9. **Gitlink divergence.** Before any plugin fold-in, re-check that `03ad00d` and `3f656e7` are still diverged and that the chosen plugin's index entry is in the promoted pin.
