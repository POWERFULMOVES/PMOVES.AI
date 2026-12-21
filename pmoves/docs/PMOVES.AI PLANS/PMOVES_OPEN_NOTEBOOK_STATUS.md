# PMOVES-Open-Notebook — Status and plan
_Last updated: 2026-12-21_ (refreshed from the 2026-01-02 stub on the operator's ask: "ref existing notebook plan docs for refresh")

## Purpose
- Notebook UI and API for knowledge capture and review across PMOVES workflows.
- The notebook is also the right-hand panel of the DARKXSIDES room (`pmoves/config/rooms/darkxsides.room.json`, app `pub-gate-notebook`, workspace `darkxside`). The operator wants PR status, the CHIT map and the pipeline's worker results to show there and in the room, always.

## Where things stand (checked 2026-12-21 against `origin/main` `b86d53a`)

| Item | State | Source |
|---|---|---|
| Open Notebook on knuckles (B850) | Running again since #3575 (merged 2026-12-11): managed SurrealDB created, API `:5055` healthy, migrations to v23, through `make -C pmoves up-open-notebook` | #3575 |
| `notebook-mcp` wrapper | In the Claude roster and in `AGENT_SERVICES` (#3575) | `pmoves/services/notebook-mcp/`, `notebook-mcp-build-2026-09-02.md` |
| Writers into the notebook | `notebook-sync`, `deepresearch`, Agent Zero `notebook.search`, and the scripts `yt_transcripts_to_notebook.py`, `hirag_search_to_notebook.py` and `mindmap_to_notebook.py`, all on the shared `notebook_ingest_utils.NotebookClient` | `docs/services/open-notebook/INTEGRATION_AUDIT.md` |
| PR status note | Open in #3619: `make -C pmoves notebook-pr-status` posts a dated PR status note to the `darkxside` notebook, and `--html-out` writes the same status as a static page for the room | #3619 |
| Room panel showing a page | Open in PMOVES-OpenRoom #20: `"<room_id>/<app_id>"` iframe keys and nginx `/surfaces/`. After that come #3619's compose mount, a gitlink bump, `OPENROOM_ROOM_IFRAMES` and `make -C pmoves rebuild-svc SVC=openroom` on the 5090 | #3619 handoff `PR_STATUS_ROOM_AND_NOTEBOOK_2026-12-20.md` |
| Room panel showing Open Notebook itself | **Not possible as built.** The OpenRoom iframe sandbox is `allow-scripts allow-popups`, with no same-origin and no forms, so Open Notebook's sign-in cannot work inside the panel. The panel shows static pages instead | PMOVES-OpenRoom `StubApp` at `aec292e` |
| Supabase-JWT sign-in for Open Notebook | Designed in `OPEN_NOTEBOOK_JWT_AUTH.md` (finalized 2026-07-10), and the fork's JWT middleware merged in PMOVES-Open-Notebook #20. This doc doesn't check whether the knuckles instance runs with it | `pmoves/docs/integrations/OPEN_NOTEBOOK_JWT_AUTH.md` |
| PMOVES UI (`:4482`) notebook surfaces | `/dashboard/notebook` (recent sources through `/api/notebook/sources`), `/notebook-workbench` (Supabase chat threads), `/dashboard/github` (live PR list, 30 s refresh), `/dashboard/review`, `/dashboard/rooms` and `/dashboard/chit`. pmoves-ui was reported unhealthy on the 5090 on 2026-12-01 (#3547) | `pmoves/ui/app/` |
| Showtime live flip in the notebook UI | Planned in DL-3.2 (`docs/superpowers/plans/2026-07-04-dl-3-2-notebook-showtime.md`). Showtime still has no compose service or make target (#3547 § 2.3) | DL-3.2, #3547 |
| CHIT map | The CHIT tour: `make -C pmoves chit-tour-data` regenerates its live roster and subjects from the agent registry, and `up-chit-tour` serves it. It's a static page, so it can be a room surface | `chit-tour/`, `pmoves/Makefile` |
| CHIT map and ERP scoops as an A0 plugin | The operator says these live in an Agent Zero plugin on the A0 DARKXSIDE instance, with a PR. **No such PR is on GitHub.** Searched on 2026-12-21: POWERFULMOVES PRs and code, PMOVES-a0-plugins, PMOVES-Agent-Zero and the seven `Pmoves-a0-*` plugin repos. The old DARKXSIDE container's work was rescued to `D:/a0-dsx-rescue/` (21 repos) per `A0_DARKXSIDE_INSTANCE_REVIEW_2026-12-13.md` (#3584), so the plugin may be there, unpushed | #3584 |
| Worker results (shape workers on Spark, runner agents) | These are NATS events, not files. `spark-shape-worker` subscribes `mesh.gpu.inference.result.v1` and publishes `content.lexicon.shaped.v1` and `mesh.shape.handshake.v1` with an attestation. Nothing writes them into the notebook or the room | `docs/specs/spark-shape-worker-compose-wiring.md` |

## Plan

Each step is its own PR. Steps that run on a node belong to that node's Claude, and they go through Make targets only.

1. **Land the PR status feed (#3619 and PMOVES-OpenRoom #20).** Then bump the `PMOVES-OpenRoom` gitlink. Knuckles runs `make -C pmoves notebook-pr-status`, and the 5090 sets `OPENROOM_ROOM_IFRAMES` and rebuilds `openroom`. The steps are in the #3619 handoff.
2. **CHIT map as a second room surface.** Have `chit-tour-data`, or a sibling target, also write a self-contained copy to `pmoves/data/room-surfaces/chit-map.html`. Then map a second DARKXSIDES app to `/surfaces/chit-map.html`, which needs a manifest app entry (room-manifest Known Road). If the A0 plugin's CHIT map is the one intended, use its output instead, once its PR is found and pushed.
3. **Worker event digest.** Add a small NATS listener on knuckles: a `workers`-profile service with a make target that keeps a rolling digest of the shape-worker, handshake and other runner-worker subjects. It writes the digest two ways: (a) as a dated note through `NotebookClient`, and (b) as `room-surfaces/workers.html`. The subjects come from `pmoves/contracts/topics.json`, and any subject not registered there is registered first (contract Known Road). The listener publishes nothing back.
4. **ERP scoops.** Add these once the A0 plugin PR is located. Their output goes to the same two places as step 3: a notebook note and a room surface.
5. **PMOVES UI (`:4482`).** Once pmoves-ui is healthy on its node, add a pipeline-events view next to `/dashboard/chit` that reads the same digest. `/dashboard/github` already covers live PR status there.
6. **Refresh cadence.** The PR note, the CHIT map page and the digest are all snapshots. Each needs a scheduled run on each node (cron, n8n or a P7 job), and choosing one is an operator decision.

## Remaining items carried from the 2026-01-02 stub
- Document data sync expectations with the Archon and Hi-RAG pipelines. `hirag_search_to_notebook.py` exists, but no Archon sink does.

## Open questions for the operator
- Where is the A0 DARKXSIDE plugin PR with the CHIT map and ERP scoops? If it never reached GitHub, look in the rescued repos under `D:/a0-dsx-rescue/extracted/`.
- Which NATS subjects count as "the pipeline" for the digest, beyond the shape-worker pair?
- What refresh cadence do you want, and which scheduler should run it?

## Related docs
- `docs/services/open-notebook/INTEGRATION_AUDIT.md`: integration points, refreshed the same day
- `pmoves/docs/services/open-notebook/README.md`: service guide
- `pmoves/docs/infrastructure/UI_NOTEBOOK_WORKBENCH.md`: the `:4482` workbench
- `pmoves/docs/handoffs/OPEN_NOTEBOOK_COMPOSE_CONSOLIDATION.md`: compose and healthcheck
- `pmoves/docs/handoffs/DARKXSIDE_ROOM_RECONCILE_2026-12-01.md` (#3547, draft): room surface options
