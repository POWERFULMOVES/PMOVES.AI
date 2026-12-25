# A0 DARKXSIDE instance review and convergence map (2026-12-13)

> **POINT-IN-TIME REVIEW — NOT A STATEMENT OF CURRENT STATE.**
>
> This reviews the old DARKXSIDE Agent Zero instance and the surrounding lanes
> **as they stood on 2026-12-13**. File paths, counts, PR numbers and verdicts are
> as of that date. Reviewer: A0-D44 (`a0-inst-A0-D44-mxhzw52p`, upstream Agent Zero
> v2.16), working for the operator. PR states below were read live on that date.

## Scope

| Item | Value |
|---|---|
| Instance reviewed | `a0-inst-PMOVES-AGInTZeR0-DARKXSIDE-mufqkw20`, container `8b7cd2387a19`, port 60937, upstream v2.16 |
| usr bind mount | `C:/Users/russe/agent-zero/PMOVES-AGInTZeR0-DARKXSIDE/usr` |
| Instance state during review | exited (0) since 2026-12-11, except the disclosed incident below |
| Repo state | `origin/main` `ebd5750bc66` (2026-12-12) |

## Incident disclosure

A faulty host command run by the reviewer ran `docker start` on the old container
on 2026-12-13 from 03:48:18 to 03:52:59 EST. Scheduler, port mapping, sshd, tunnel
and the WhatsApp bridge process were live for 4.7 minutes. Checked afterwards:
supervisor startups, pip checks and the bridge QR stage only; no scheduler, task or
update activity; only `usr/.env` rewritten by the framework at startup; the
WhatsApp store is identical before and after (932 entries). The container was
stopped by the reviewer and has not been started again.

## Rescue of PR material (container `/tmp`, 14.5 GB, 21 repos)

| Artifact | Location |
|---|---|
| Container `/tmp`, full tar | `D:/a0-dsx-rescue/container-root-tmp-20261213.tar` (136,777 entries, GNU tar reads it with zero errors) |
| Container `/a0/tmp` before the incident | `<old usr>/rescue-container-tmp-20261213.tar` |
| Per-repo patches, bundles, diffs, untracked files | `D:/a0-dsx-rescue/extracted/<repo>/` |
| Container-layer files (three `usr` backup zips, supervisor crash-loop fix, self-update files, framework diff) | `D:/a0-dsx-rescue/container-layer/` |

The tar contains the WhatsApp session store, so it must stay off any repo or cloud sync.

## Verdicts on the rescued work

| Item | Verdict | Evidence (2026-12-13) |
|---|---|---|
| `docs/acl-t2-elder-tag-note`, 1 commit | PR as-is | comment-only; policy JSON identical to main; the one test reading it passes (7) |
| `feat/review-tooling-deterministic-layer`, 5 commits | 4-commit stack on #3561 | #3561 already held the auditor's first version; the stack reproduces the orphan head blob for blob on all six files |
| `fix/merge-wave-followup`, uncommitted compose edit | not PR material | adds fallback `SECRET_KEY` and `CHIT_PASSPHRASE`; main requires both |
| `feat/chit-tour-regen-20261011`, uncommitted doc edit | not PR material | auto-generated header on a doc already marked stale |

Resulting PRs, both opened 2026-12-13: **#3583** (ACL comment, against `main`) and
**#3582** (review-audit stack, draft on `feat/local-review-infra-2026-12-05`).

A first report claimed 11 of 14 branches were absent from the remote. That came
from stale remote refs inside the clones; checked against GitHub it is 2 branches.

## Local worktrees (Documents repo, 113 at review time)

62 of 82 flagged worktrees map to merged PRs (squash leftovers), 3 are open PRs
(#3472, #3338, #3346), 13 branches have no PR, 20 are detached checkouts. The main
checkout carries 43 drifted submodule gitlinks and 29 untracked files, including
env backups and a tarball that are not ignored.

## Model presets: measured, not judged

The reviewer first called embeddings "broken" because `nomic-embed-text` was absent
from host Ollama. **That was wrong and is withdrawn.** Embeddings are swapable per
node capability and per lane (`pmoves/config/models_by_tier.yaml` scales
`qwen3-embedding` by VRAM), `nomic-embed-text` is one small catalog entry, and the
registry is the config authority (`pmoves/docs/MODEL_PRESET_LIFECYCLE.md`).

The repo's own check road, run on 2026-12-13, reached the live registry:

| Instance preset file | `make -C pmoves a0-model-sync-check` |
|---|---|
| compose live (docked) | drifted (exit 1), file unchanged |
| old DARKXSIDE instance | drifted (exit 1), file unchanged |
| D44 instance | drifted (exit 1), file unchanged |

The registry output names chat lanes (`qwen3:8b`, `qwen2.5:32b`) that are not on
this host's Ollama (13 tags), which points at registry content per node rather
than at a broken instance. Applying is the operator road.

## Website

The live site (`pmoves.ai`) is **not** at `main`. Its home page matches the
2026-10-10 state, so the rooms page and Rooms nav link from 2026-10-18 are not
deployed. `/rooms/` and `/persona/` serve the homepage (no `index.html` on main
for persona), and `www.pmoves.ai` returns 403. `/youtube` and `/yt` redirect to the
operator's playlist and work.

## Open PR picture (102 open on 2026-12-13)

49 merge-ready, 53 conflicting, 31 drafts, 4 updated in the last three days,
the oldest from 2026-09-21. By topic: a0 17, identity 17, models 12, secrets 10,
nats and network 7, website 3, data 8, ci 9, other 19.

## Local node state

99 containers running, 1 unhealthy (`pmoves-pmoves-ui-1`). `env.shared` carries
`SECRET_KEY`, `CHIT_PASSPHRASE` and `CHIT_PROD_PASSPHRASE` as empty values; there
is no `.env.local`, so the local stack runs without CHIT signing. Fork registry:
86 forks, 35 auto-sync, 51 marked no auto-sync. Launcher profiles exist for 5090
and z890 only.

## Convergence layers (bottom up, each gate uses the layer below)

| Layer | Owns | Gate |
|---|---|---|
| L0 identity | register, identity vocabulary, signing cards | lanes claimed under a registered identity |
| L1 base | CI, guards, ratchets | required checks green on main |
| L2 secrets | env.shared, secrets funnel, CHIT signing | secrets set, signing on |
| L3 data | Supabase, NATS, MinIO, Neo4j, Qdrant | each healthy |
| L4 models | model registry, Ollama, TensorZero, presets | `a0-model-sync-check` exits 0 |
| L5 services | workers, gateway, flute | stack healthy |
| L6 agents | Agent Zero instances, harness configs, skills | each instance probes, preset in place |
| L7 rooms and mesh | P7, NATS inbox, agent-to-agent | room checklist gate |
| L8 fork fold | fork registry, gitlinks, launcher fork | 0 drifted gitlinks, fork tagged |
| L9 website | site, rooms, persona, lane index | pages equal main, www fixed |
| L10 launch | launch readiness TAC, signoff checklist | signoff gate |

## Reviewer errors recorded for the trail

1. The accidental `docker start` above.
2. Secret material (body lines of a GitHub App private key, full phone numbers)
   appeared in tool output when a settings dump was printed; the dump file was
   redacted and the key should be rotated by the operator.
3. The withdrawn embeddings finding above.
4. A first report said the live site equalled `main`; the check above corrected it.
5. A first report said the commits carried a wrong author; the identity vocabulary
   resolves `agent0-sidecar` to the operator, so the authorship was correct.

## Sources

- Rescue and measurement logs: `D:/a0-dsx-rescue/`, reviewer notes
  `/a0/usr/workdir/dsx-review-notes.md` and `/a0/usr/workdir/dsx/` (D44 instance).
- `pmoves/docs/operations/PR_CLOSEOUT.md`, `pmoves/docs/MODEL_PRESET_LIFECYCLE.md`,
  `pmoves/config/models_by_tier.yaml`, `pmoves/configs/living_docs_registry.yaml`.
- `gh pr view` and `gh pr list` output read on 2026-12-13.
