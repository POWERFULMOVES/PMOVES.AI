# Handoff: PR status in the DARKXSIDES room and its notebook (2026-12-20)

**Raised by:** CLAUDE-OPUS (a Claude Duet cloud thread), on the operator's ask. **Branch:** `feat/notebook-pr-status` (register CLAIM 2026-12-20T21:00:08Z). **Fork companion:** PMOVES-OpenRoom PR #20.
**Status:** code ready in the two PRs. The on-node steps below belong to each node's own Claude. Nothing was run on a node.

## Operator ask (verbatim)

> "And id like to see this in my room and notebook i think open code or gemini started work on"

"This" is the PMOVES.AI open-PR status. The operator then chose "Build both" (room and notebook), 2026-12-20.

## What was found

| Fact | Where |
|---|---|
| The room is `darkxsides.room`. Its right panel `pub-gate-notebook` is an Open Notebook app (workspace `darkxside`) | `pmoves/config/rooms/darkxsides.room.json` panels, apps, `notebook.workspace_ref` |
| Open Notebook runs on knuckles (B850), restored by #3575 through `make -C pmoves up-open-notebook` | #3575 |
| OpenRoom runs on the 5090 (:5173). Every room route 404s and the cards are stubs until `OPENROOM_ROOM_IFRAMES` is set | `DARKXSIDE_ROOM_RECONCILE_2026-12-01.md` (#3547, draft) |
| `VITE_PMOVES_ROOM_IFRAMES` was keyed by **room id only**: one URL for every window in the room. The compose comment saying `panel_id|kind` was wrong | `PMOVES-OpenRoom apps/webuiapps/src/pages/StubApp/index.tsx` at the pin `aec292e` |
| The room iframe sandbox is `allow-scripts allow-popups`, with no same-origin and no forms. Open Notebook's sign-in UI cannot work inside it, so the panel cannot embed Open Notebook directly | same file |
| No OpenCode or Gemini work on a room or notebook PR view was found on `origin`: PRs, issues, commits, the 260 branches, or the OpenRoom and Open Notebook forks. If it exists, it is local to a node or laptop and unpushed | searches 2026-12-20 |

## What the two PRs add

- **Notebook:** `pmoves/scripts/pr_status_to_notebook.py` and `make -C pmoves notebook-pr-status`. They post a dated text source, "PMOVES PR status, <UTC time>", to the notebook named by the room's `workspace_ref` (`darkxside`), or to `PR_STATUS_NOTEBOOK_ID`. The note has these groups: ready, waiting on checks, required check failing, conflicts, behind main, drafts, and still computing. It also lists close-after pairs from `pmoves/config/notebook/pr_close_after.json` and from "Supersedes #N" in PR bodies. Required checks come from the base branch's rules, so advisory bots don't hold a PR out of "ready".
- **Room:** `--html-out PATH` writes the same status as a static page with no scripts and no forms. Fork PR #20 adds `"<room_id>/<app_id>"` iframe keys and an nginx `/surfaces/<name>.html` location. This PR mounts `./data/room-surfaces` read-only into `openroom` at `/etc/pmoves/room-surfaces`. The notebook panel then iframes `/surfaces/pr-status.html` same-origin, and the persona and manifold panels stay as they are.

## On-node steps

### knuckles / B850 (B850-CLAUDE): the notebook

1. Check that `env.shared` has `OPEN_NOTEBOOK_API_TOKEN`, and that `OPEN_NOTEBOOK_API_URL` reaches the API from the host. The script runs on the host, where `http://open-notebook:5055` does not resolve, so use `http://localhost:5055`, set in the shell or with `ARGS='--api-url http://localhost:5055'`.
2. GitHub read access: `GITHUB_TOKEN` or `GH_TOKEN`, or a signed-in `gh`.
3. `make -C pmoves notebook-pr-status ARGS='--dry-run'` prints the note. Then run `make -C pmoves notebook-pr-status ARGS='--api-url http://localhost:5055'`.
4. If no notebook named `darkxside` exists, the script stops with "no Open Notebook notebook named 'darkxside'". Ask the operator whether to create it or to point `PR_STATUS_NOTEBOOK_ID` at an existing notebook. Don't create one unasked.

### 5090 (5090-CLAUDE): the room panel, after fork PR #20 merges and the gitlink bump lands

1. Set the node-local value `OPENROOM_ROOM_IFRAMES={"darkxsides.room/pub-gate-notebook":"/surfaces/pr-status.html"}`.
2. Write the page: `make -C pmoves notebook-pr-status ARGS='--dry-run --html-out data/room-surfaces/pr-status.html'`. `--dry-run` posts nothing to the notebook. It only needs GitHub read access.
   - **Ownership matters here**: the page must be readable by the OpenRoom container's runtime user (`65532` in the standard image). Your umask normally gives `644`, which is enough — verify with `ls -l data/room-surfaces/pr-status.html` and `chmod 644` if a restrictive umask (e.g. `077`) produced `600`. If the group is wrong for your mount, `chown :65532` also works. The compose mount source for `/etc/pmoves/room-surfaces` is defined in the OpenRoom compose — follow that line, not this doc, if your node's layout differs.
3. Rebuild: `make -C pmoves rebuild-svc SVC=openroom`. The iframe map is a build arg.
4. Check: `curl -sI http://localhost:5173/surfaces/pr-status.html` returns 200 `text/html`. Then open the room, where the right panel shows the PR status.

## Not done, needs an operator decision

- **Refresh cadence.** Each run is one snapshot. Keeping the note and page current needs a scheduled run (cron, n8n or a P7 job) on each node. None is set up.
- **Gitlink bump.** `PMOVES-OpenRoom` stays at `aec292e` until fork PR #20 merges onto `PMOVES.AI-Edition-Hardened`. The submodule gate needs an on-branch commit.
