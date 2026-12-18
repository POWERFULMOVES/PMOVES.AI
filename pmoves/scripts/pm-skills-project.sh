#!/usr/bin/env bash
# pm-skills-project.sh — project the PMOVES-skills catalog and .claude/skills
# into every harness's skills dir.
# ===========================================================================
# WHY THIS EXISTS
# ---------------
# Operator canon, 2026-10-11 (verbatim): "parrity across AGInTZ skills cant
# only work for one". Measured the same day with `make -C pmoves skills-parity`:
# 36 skills under .claude/skills/ reached ONE of seven harnesses. Codex,
# OpenCode and Kimi Code read `.agents/skills/`; Kilo reads `.kilocode/skills/`;
# Crush `.crush/skills/`; Hermes `.hermes/skills/`. Claude Code reads only its
# own directory, so parity needs a projection step in every direction.
#
# The projector is the PMOVES-skills CLI (fork of vercel-labs/skills), which
# already knows every harness's directory (`src/agents.ts`). Projections are
# COPIES and are gitignored: git symlinks fail on Windows checkouts (measured
# three times on 2026-10-11) and tracked copies drift. Each launcher calls this
# once at launch; a stamp file makes the call free when nothing changed.
#
# TWO SOURCES, CATALOG FIRST
# --------------------------
# Operator direction, 2026-12-18: skills come from the PMOVES-skills catalog
# (the skills/PMOVES-skills submodule, POWERFULMOVES/PMOVES-skills on the
# PMOVES.AI-Edition-Hardened branch); Archon and the other providers consume
# it like every harness. The catalog's skills/<category>/<name>/ tree is
# projected first, then the repo's own .claude/skills/, so a repo copy of the
# same name wins while skills finish moving into the catalog
# (PMOVES-skills #10). A checkout whose submodule is not populated projects
# .claude/skills alone and says so.
#
# THE STAMP IS A CONTENT FINGERPRINT, NOT AN MTIME
# -----------------------------------------------
# Review finding on #3351 (kilo, 2026-10-11): an mtime stamp (`find -newer`)
# sees files that appeared or changed and is blind to files that vanished, so
# a deleted skill would keep its ghost copies in every harness dir forever.
# The stamp therefore records a checksum over every file under both sources
# (relative path + cksum), plus the list of skill names that were projected.
# Any difference re-runs the CLI; names that were projected last time and no
# longer exist in the source are removed from each projection dir, so the
# projections track deletions the same way they track edits.
#
# THE CONTRACT
# ------------
# pm_skills_project ROOT [FORCE]
#
#   ALWAYS returns 0. A failed projection costs the other harnesses their
#   skills for this session, not the launch (same doctrine as pm-brv-check.sh:
#   losing it must never cost you the launch). Loud, never silent.
#
# On return, ALWAYS set:
#   PM_SKILLS_OK     1 projected, 2 skipped (fingerprint unchanged since the
#                    last projection), 3 nothing to project (neither source
#                    exists), 0 not projected (no CLI, or it failed)
#   PM_SKILLS_LINE   one line for stderr, prefixed by the caller
#
# Overrides:
#   PM_SKILLS_CLI    path to a CLI to run instead of the discovered one (tests)
#   FORCE=1 (2nd arg) ignore the stamp
#
#   PM_SKILLS_NPX    npm spec for the npx fallback (default skills@1.6.0)
#
# CLAUDE CODE GETS THE CATALOG TOO
# --------------------------------
# Review finding on #3594 (CodeRabbit, 2026-12-18): Claude Code is not in
# PM_SKILLS_AGENTS, because .claude/skills is the repo's own source, so a
# skill that lives only in the catalog (pr-monitor, for one) never reached
# Claude. After the CLI runs, every catalog skill whose name has no directory
# under .claude/skills is copied there. A name that already has one is never
# touched, so the repo's own Claude skills are not overwritten. The copied
# names are listed in .agents/.pmoves-skills-claude-owned and added to this
# clone's .git/info/exclude (node-local, never committed); they are refreshed
# on every projection, left out of the .claude/skills fingerprint and names
# (they are catalog content), and removed when the catalog drops them.
#
# ONLY PROJECTED COPIES ARE EVER REMOVED
# --------------------------------------
# Review finding on #3594 (CodeRabbit, 2026-12-18): the catalog now carries
# Kilo's own tracked skills (kilocode-*, minimax-*), so a pin rolled back to a
# catalog without them would have made the stale-name sweep delete
# .kilocode/skills/kilocode-agent-trails and the rest. Projections are
# gitignored copies; anything git tracks is a native skill and the sweep
# skips it, whatever the stamp says.
#
# CLI RESOLUTION, in order: PM_SKILLS_CLI; the built local fork
# (skills/PMOVES-skills/bin/cli.mjs and the dist/cli.mjs it loads, run with
# node); `npx -y $PM_SKILLS_NPX`, PINNED to the upstream release the fork is
# based on (review finding: an unpinned `npx -y skills` runs whatever npm
# serves that day on every node). No node and no npx -> WARN, OK=0.

PM_SKILLS_AGENTS="codex opencode kimi-code-cli kilo crush hermes-agent"
# Project-level dirs those agents read (skills/PMOVES-skills/src/agents.ts;
# the same table pmoves/tools/skills_parity.py pins). Only names this script
# projected are ever removed from them.
PM_SKILLS_DIRS=".agents/skills .kilocode/skills .crush/skills .hermes/skills"
PM_SKILLS_STAMP_REL=".agents/.pmoves-skills-stamp"
# The catalog's skills live under skills/<category>/<name>/, and the CLI only
# walks categories when it is pointed at the catalog's repo root (pointed at
# skills/ itself it stops at the few category dirs that carry a SKILL.md of
# their own; measured 2026-12-18: 3 skills instead of 95). So the CLI gets the
# root and the fingerprint reads skills/.
PM_SKILLS_CATALOG_ROOT_REL="skills/PMOVES-skills"
PM_SKILLS_CATALOG_REL="$PM_SKILLS_CATALOG_ROOT_REL/skills"
PM_SKILLS_LOCAL_REL=".claude/skills"
PM_SKILLS_OWNED_REL=".agents/.pmoves-skills-claude-owned"
# Names whose ignore line could not be taken out yet; retried every launch.
PM_SKILLS_UNEXCLUDE_REL=".agents/.pmoves-skills-claude-unexclude"

# git, aimed at ROOT and nowhere else: repository-location variables a caller
# inherited (GIT_DIR from a hook, GIT_INDEX_FILE from a commit) would point
# `git -C` at another repository or index (CodeRabbit on #3594).
pm_skills_git() {
  (
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY \
      GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_NAMESPACE GIT_PREFIX
    git "$@"
  )
}

# 0 when git tracks anything under ROOT/REL (a native skill, never a copy).
pm_skills_tracked() {
  command -v git >/dev/null 2>&1 || return 1
  [ -n "$(pm_skills_git -C "$1" ls-files -- "$2" 2>/dev/null | head -n 1)" ]
}

# Keep the clone-local ignore list in step with the Claude copies. No git, or
# a ROOT that is not a work tree: nothing to do.
pm_skills_exclude() {
  local root="$1" name="$2" ex prefix line
  command -v git >/dev/null 2>&1 || return 0
  ex="$(pm_skills_git -C "$root" rev-parse --git-path info/exclude 2>/dev/null)" || return 0
  [ -n "$ex" ] || return 0
  case "$ex" in /*|?:*) ;; *) ex="$root/$ex" ;; esac
  prefix="$(pm_skills_git -C "$root" rev-parse --show-prefix 2>/dev/null)"
  line="/${prefix}${PM_SKILLS_LOCAL_REL}/${name}/"
  # A line that cannot be written returns 1, so the caller retries the copy
  # (CodeRabbit on #3594).
  mkdir -p "${ex%/*}" 2>/dev/null || return 1
  local rc=0
  grep -qxF -- "$line" "$ex" 2>/dev/null || rc=$?
  [ "$rc" -eq 0 ] && return 0
  [ "$rc" -eq 1 ] || [ ! -e "$ex" ] || return 1
  { printf '%s\n' "$line" >>"$ex"; } 2>/dev/null
}

# Take a Claude copy's line back out of the clone-local ignore list once the
# projector no longer owns that path, so a later native skill there shows in
# git status (CodeRabbit on #3594).
pm_skills_unexclude() {
  local root="$1" name="$2" ex prefix line
  command -v git >/dev/null 2>&1 || return 0
  ex="$(pm_skills_git -C "$root" rev-parse --git-path info/exclude 2>/dev/null)" || return 0
  [ -n "$ex" ] || return 0
  case "$ex" in /*|?:*) ;; *) ex="$root/$ex" ;; esac
  [ -f "$ex" ] || return 0
  prefix="$(pm_skills_git -C "$root" rev-parse --show-prefix 2>/dev/null)"
  line="/${prefix}${PM_SKILLS_LOCAL_REL}/${name}/"
  # 1 is a confirmed absent line; a file that cannot be read is a failure, so
  # the name stays queued (CodeRabbit on #3594)
  local found=0
  grep -qxF -- "$line" "$ex" 2>/dev/null || found=$?
  [ "$found" -eq 1 ] && return 0
  [ "$found" -eq 0 ] || return 1
  # Linked worktrees share this file but each keeps its own ledger: leave the
  # line while another worktree still owns a copy at that name (Codex on #3594).
  local top wt
  top="$(pm_skills_git -C "$root" rev-parse --show-toplevel 2>/dev/null)"
  while IFS= read -r wt; do
    case "$wt" in "worktree "*) wt="${wt#worktree }" ;; *) continue ;; esac
    [ -n "$top" ] && [ "$wt" -ef "$top" ] && continue
    grep -qxF -- "$name" "$wt/${prefix}$PM_SKILLS_OWNED_REL" 2>/dev/null && return 0
  done <<EOF
$(pm_skills_git -C "$root" worktree list --porcelain 2>/dev/null)
EOF
  # grep exits 1 when no line is left; an empty exclude file is still the
  # right result (Codex on #3594). Only 2 and above are errors. A failed
  # rewrite returns 1 so the caller keeps the name for a retry.
  local rc=0
  { grep -vxF -- "$line" "$ex" >"$ex.pmoves-tmp"; } 2>/dev/null || rc=$?
  if [ "$rc" -le 1 ] && mv -f -- "$ex.pmoves-tmp" "$ex" 2>/dev/null; then
    return 0
  fi
  rm -f -- "$ex.pmoves-tmp" 2>/dev/null || true
  return 1
}

# Retry ignore lines that an earlier launch could not take out. Runs before
# the freshness check, so it does not wait for a source change.
pm_skills_unexclude_pending() {
  local root="$1" file="$1/$PM_SKILLS_UNEXCLUDE_REL" name left=""
  [ -f "$file" ] || return 0
  # a queue that cannot be read stays as it is (CodeRabbit on #3594)
  [ -r "$file" ] || return 1
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    # owned again (the skill came back): its copy still needs the ignore line
    # (CodeRabbit on #3594)
    grep -qxF -- "$name" "$root/$PM_SKILLS_OWNED_REL" 2>/dev/null && continue
    pm_skills_unexclude "$root" "$name" || left="${left}${name}"$'\n'
  done <"$file"
  if [ -n "$left" ]; then
    # temp file and rename: the old queue stays whole if this is interrupted
    if ! { printf '%s' "$left" | LC_ALL=C sort -u >"$file.pmoves-tmp" \
      && mv -f -- "$file.pmoves-tmp" "$file"; } 2>/dev/null; then
      rm -f -- "$file.pmoves-tmp" 2>/dev/null || true
    fi
    return 1
  fi
  rm -f -- "$file" 2>/dev/null || true
  return 0
}

# Names (one per line) git tracks directly under ROOT/.claude/skills: the
# repo's own Claude skills. One git call.
pm_skills_tracked_local() {
  local f
  command -v git >/dev/null 2>&1 || return 0
  pm_skills_git -C "$1" ls-files -- "$PM_SKILLS_LOCAL_REL" 2>/dev/null | while IFS= read -r f; do
    f="${f#*"$PM_SKILLS_LOCAL_REL"/}"
    case "$f" in */*) printf '%s\n' "${f%%/*}" ;; esac
  done | LC_ALL=C sort -u
}

# Checksum over every file under the source tree: "relative-path crc size" per
# file, sorted, then one cksum over that listing. cksum is POSIX, so this runs
# wherever the launchers do (Git Bash, Linux, macOS).
# A second argument lists top-level names (one per line) to leave out.
pm_skills_fingerprint() {
  local src="$1" skip="
${2:-}
" f rel
  find "$src" -type f -print 2>/dev/null | LC_ALL=C sort | while IFS= read -r f; do
    rel="${f#"$src"/}"
    case "$skip" in *"
${rel%%/*}
"*) continue ;; esac
    printf '%s %s\n' "$rel" "$(cksum < "$f")"
  done | cksum | tr -d ' \t'
}

# One skill name per line (directories holding a SKILL.md), sorted. The
# catalog nests skills one level deeper (skills/<category>/<name>/SKILL.md),
# so both depths count.
pm_skills_names() {
  local src="$1" skip="
${2:-}
" f
  find "$src" -mindepth 2 -maxdepth 3 -name SKILL.md -print 2>/dev/null | while IFS= read -r f; do
    f="${f%/SKILL.md}"
    case "$skip" in *"
${f##*/}
"*) continue ;; esac
    printf '%s\n' "${f##*/}"
  done | LC_ALL=C sort
}

# Mark the stamp "incomplete" (keeping its names for the sweep) so the
# freshness shortcut cannot skip the next launch.
pm_skills_stamp_incomplete() {
  local stamp="$1"
  [ -f "$stamp" ] || return 0
  if { { printf 'incomplete\n'; tail -n +2 "$stamp"; } >"$stamp.pmoves-tmp"; } 2>/dev/null \
    && mv -f -- "$stamp.pmoves-tmp" "$stamp" 2>/dev/null; then
    return 0
  fi
  rm -f -- "$stamp.pmoves-tmp" 2>/dev/null || true
  return 1
}

# The line for a launch that leaves every copy as it is, because the stamp
# could not be marked incomplete first (CodeRabbit on #3594).
PM_SKILLS_STAMP_STUCK_LINE="WARN: skills=NOT-PROJECTED -- could not mark the projection stamp incomplete; skill copies left as they were"

# Claude Code: copy every catalog-only skill into ROOT/.claude/skills. A name
# the repo already has there is never touched; copies from an earlier run
# (OWNED, one name per line) are refreshed, and dropped once the catalog no
# longer has them. A copy or removal that fails is reported and keeps its
# ownership, so the next launch retries it (CodeRabbit on #3594).
# The ledger gains a name BEFORE its copy is made, so an interrupted run never
# leaves a copy nobody owns. LEDGER (third argument) is the ledger as read,
# names the repo has since started tracking included: every one of them that
# is no longer owned comes out of the ignore list.
# Sets PM_SKILLS_CLAUDE_N (copies made), PM_SKILLS_CLAUDE_FAIL (0/1) and
# PM_SKILLS_CLAUDE_STALE (1 when an old or partial copy would not go).
pm_skills_claude_sync() {
  local root="$1" owned="$2" ledger="${3:-$2}" owned_file="$1/$PM_SKILLS_OWNED_REL"
  local name src_dir dest keep="" made="" all
  PM_SKILLS_CLAUDE_N=0
  PM_SKILLS_CLAUDE_FAIL=0
  PM_SKILLS_CLAUDE_STALE=0
  if [ -n "$owned" ]; then
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      dest="${root:?}/$PM_SKILLS_LOCAL_REL/$name"
      # leftover of a copy that failed before its rename
      rm -rf -- "$dest.pmoves-tmp" 2>/dev/null
      if [ -e "$dest.pmoves-tmp" ]; then
        keep="${keep}${name}"$'\n'
        PM_SKILLS_CLAUDE_FAIL=1
        PM_SKILLS_CLAUDE_STALE=1
        continue
      fi
      [ -e "$dest" ] || continue
      # now tracked: the repo made it its own skill, so it is not ours any more
      pm_skills_tracked "$root" "$PM_SKILLS_LOCAL_REL/$name" && continue
      rm -r -- "$dest" 2>/dev/null
      if [ -e "$dest" ]; then
        keep="${keep}${name}"$'\n'
        PM_SKILLS_CLAUDE_FAIL=1
        PM_SKILLS_CLAUDE_STALE=1
      fi
    done <<EOF
$owned
EOF
  fi
  if [ -d "$root/$PM_SKILLS_CATALOG_REL" ]; then
    while IFS= read -r src_dir; do
      [ -n "$src_dir" ] || continue
      src_dir="${src_dir%/SKILL.md}"
      name="${src_dir##*/}"
      dest="${root:?}/$PM_SKILLS_LOCAL_REL/$name"
      [ -e "$dest" ] && continue
      if ! grep -qxF -- "$name" "$owned_file" 2>/dev/null; then
        { mkdir -p "$root/.agents" && printf '%s\n' "$name" >>"$owned_file"; } 2>/dev/null || {
          PM_SKILLS_CLAUDE_FAIL=1
          continue
        }
      fi
      # Copy beside the destination, then rename: Claude Code never sees a
      # half-written skill (CodeRabbit on #3594).
      if mkdir -p "$root/$PM_SKILLS_LOCAL_REL" 2>/dev/null && cp -R -- "$src_dir" "$dest.pmoves-tmp" 2>/dev/null \
        && mv -- "$dest.pmoves-tmp" "$dest" 2>/dev/null; then
        pm_skills_exclude "$root" "$name" || PM_SKILLS_CLAUDE_FAIL=1
        made="${made}${name}"$'\n'
      else
        rm -rf -- "$dest.pmoves-tmp" "$dest" 2>/dev/null
        # a partial copy that would not go stays ours, and keeps the CLI from
        # passing it to the other harnesses (CodeRabbit on #3594)
        if [ -e "$dest" ] || [ -e "$dest.pmoves-tmp" ]; then
          keep="${keep}${name}"$'\n'
          PM_SKILLS_CLAUDE_STALE=1
        fi
        PM_SKILLS_CLAUDE_FAIL=1
      fi
    done <<EOF
$(find "$root/$PM_SKILLS_CATALOG_REL" -mindepth 2 -maxdepth 3 -name SKILL.md -print 2>/dev/null | LC_ALL=C sort)
EOF
  fi
  all="$(printf '%s%s' "$made" "$keep" | grep . | LC_ALL=C sort -u)"
  # Ignore lines come out before the ledger drops their names. A name whose
  # line can be neither removed nor queued stays in the ledger, so the next
  # launch tries again (CodeRabbit on #3594).
  if [ -n "$ledger" ]; then
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      printf '%s\n' "$all" | grep -qxF -- "$name" && continue
      if ! pm_skills_unexclude "$root" "$name"; then
        PM_SKILLS_CLAUDE_FAIL=1
        # kept apart from the ledger: a ledger name's directory gets deleted
        { mkdir -p "$root/.agents" && printf '%s\n' "$name" >>"$root/$PM_SKILLS_UNEXCLUDE_REL"; } 2>/dev/null \
          || keep="${keep}${name}"$'\n'
      fi
    done <<EOF
$ledger
EOF
    all="$(printf '%s%s' "$made" "$keep" | grep . | LC_ALL=C sort -u)"
  fi
  if [ -n "$all" ]; then
    # temp file and rename: an interrupted launch keeps the old ledger whole
    # (CodeRabbit on #3594)
    if ! { mkdir -p "$root/.agents" && printf '%s\n' "$all" >"$owned_file.pmoves-tmp" \
      && mv -f -- "$owned_file.pmoves-tmp" "$owned_file"; } 2>/dev/null; then
      rm -f -- "$owned_file.pmoves-tmp" 2>/dev/null || true
      PM_SKILLS_CLAUDE_FAIL=1
    fi
  else
    rm -f -- "$owned_file" 2>/dev/null || true
  fi
  PM_SKILLS_CLAUDE_N="$(printf '%s' "$made" | grep -c .)"
  return 0
}

# Unfinished cleanup is not a success on any path: `make skills-project`
# fails on it, and the launchers only print the line (CodeRabbit on #3594).
pm_skills_project() {
  PM_SKILLS_UNFINISHED=0
  pm_skills_project_run "$@"
  if [ "$PM_SKILLS_UNFINISHED" = 1 ]; then
    PM_SKILLS_OK=0
  fi
  return 0
}

pm_skills_project_run() {
  local root="$1" force="${2:-0}"
  PM_SKILLS_OK=0
  PM_SKILLS_LINE=""

  local stamp="$root/$PM_SKILLS_STAMP_REL" owned_file="$root/$PM_SKILLS_OWNED_REL" rel
  local pending_warn=""
  if ! pm_skills_unexclude_pending "$root"; then
    pending_warn="; WARN: .git/info/exclude still lists removed claude-code copies, retried next launch"
    PM_SKILLS_UNFINISHED=1
  fi
  # Claude copies made from the catalog by an earlier run: catalog content,
  # so they are not part of the .claude/skills source.
  local owned="" ledger="" tracked
  if [ -f "$owned_file" ]; then
    # An unreadable ledger would make every generated copy look like the
    # repo's own: leave copies and ledger alone (CodeRabbit on #3594).
    if ! ledger="$(cat "$owned_file" 2>/dev/null)"; then
      PM_SKILLS_LINE="WARN: skills=NOT-PROJECTED -- $PM_SKILLS_OWNED_REL cannot be read; skill copies left as they were${pending_warn}"
      return 0
    fi
  fi
  owned="$ledger"
  # A name the repo now tracks under .claude/skills is the repo's own skill:
  # it is local source again, not a copy (CodeRabbit on #3594).
  if [ -n "$ledger" ]; then
    tracked="$(pm_skills_tracked_local "$root")"
    if [ -n "$tracked" ]; then
      owned="$(printf '%s\n' "$ledger" | while IFS= read -r name; do
        [ -n "$name" ] || continue
        printf '%s\n' "$tracked" | grep -qxF -- "$name" || printf '%s\n' "$name"
      done)"
    fi
  fi
  local -a srcs=()
  local skip
  for rel in "$PM_SKILLS_CATALOG_REL" "$PM_SKILLS_LOCAL_REL"; do
    skip=""
    [ "$rel" = "$PM_SKILLS_LOCAL_REL" ] && skip="$owned"
    if [ -d "$root/$rel" ] && [ -n "$(pm_skills_names "$root/$rel" "$skip")" ]; then
      srcs+=("$rel")
    fi
  done
  if [ "${#srcs[@]}" -eq 0 ]; then
    PM_SKILLS_OK=3
    PM_SKILLS_LINE="skills=SKIP (no $PM_SKILLS_CATALOG_REL and no $PM_SKILLS_LOCAL_REL under $root)"
    # Claude copies of skills the catalog has since dropped still go
    # (CodeRabbit on #3594).
    # The stamp goes "incomplete" first: copies are about to change, so it no
    # longer describes the tree. Its names stay for the harness sweep.
    if [ -n "$ledger" ]; then
      if pm_skills_stamp_incomplete "$stamp"; then
        pm_skills_claude_sync "$root" "$owned" "$ledger"
        if [ "$PM_SKILLS_CLAUDE_FAIL" = 1 ]; then
          PM_SKILLS_UNFINISHED=1
          PM_SKILLS_LINE="WARN: skills=incomplete (no $PM_SKILLS_CATALOG_REL and no $PM_SKILLS_LOCAL_REL under $root); WARN: stale claude-code copies not removed, retried next launch"
        fi
      else
        PM_SKILLS_UNFINISHED=1
        PM_SKILLS_LINE="WARN: skills=incomplete (no $PM_SKILLS_CATALOG_REL and no $PM_SKILLS_LOCAL_REL under $root); $PM_SKILLS_STAMP_STUCK_LINE"
      fi
    fi
    PM_SKILLS_LINE="${PM_SKILLS_LINE}${pending_warn}"
    return 0
  fi
  local srclabel="${srcs[*]}"
  srclabel="${srclabel// / + }"

  local fp names
  # The harness list is part of the fingerprint, so adding a harness re-projects.
  fp="$(
    printf 'agents %s\n' "$PM_SKILLS_AGENTS"
    for rel in "${srcs[@]}"; do
      skip=""
      [ "$rel" = "$PM_SKILLS_LOCAL_REL" ] && skip="$owned"
      printf '%s %s\n' "$rel" "$(pm_skills_fingerprint "$root/$rel" "$skip")"
    done
  )"
  fp="$(printf '%s\n' "$fp" | cksum | tr -d ' \t')"
  names="$(for rel in "${srcs[@]}"; do
    skip=""
    [ "$rel" = "$PM_SKILLS_LOCAL_REL" ] && skip="$owned"
    pm_skills_names "$root/$rel" "$skip"
  done | LC_ALL=C sort -u)"

  local old_fp="" old_names=""
  if [ -f "$stamp" ]; then
    old_fp="$(head -n 1 "$stamp" 2>/dev/null)"
    old_names="$(tail -n +2 "$stamp" 2>/dev/null)"
  fi

  if [ "$force" != "1" ] && [ -n "$old_fp" ] && [ "$old_fp" = "$fp" ]; then
    PM_SKILLS_OK=2
    PM_SKILLS_LINE="skills=fresh ($srclabel unchanged since the last projection, $PM_SKILLS_STAMP_REL)${pending_warn}"
    return 0
  fi

  local -a agents=()
  local agent
  for agent in $PM_SKILLS_AGENTS; do
    agents+=(-a "$agent")
  done

  # Claude Code first: the CLI projects .claude/skills after the catalog, so a
  # stale Claude copy would overwrite the fresh catalog projection in every
  # harness dir (Codex on #3594). The stamp goes "incomplete" first, so a CLI
  # failure after the copies changed cannot leave the old fingerprint fresh
  # (Codex on #3594).
  if ! pm_skills_stamp_incomplete "$stamp"; then
    PM_SKILLS_LINE="${PM_SKILLS_STAMP_STUCK_LINE}${pending_warn}"
    return 0
  fi
  pm_skills_claude_sync "$root" "$owned" "$ledger"
  # An old Claude copy that would not go would reach every harness through the
  # CLI, over the catalog version. Skip the CLI this launch; the stamp is
  # already "incomplete", so the next launch retries (CodeRabbit on #3594).
  if [ "$PM_SKILLS_CLAUDE_STALE" = 1 ]; then
    PM_SKILLS_LINE="WARN: skills=NOT-PROJECTED -- an old or partial claude-code copy could not be removed; the other harnesses keep their last projection, retried next launch${pending_warn}"
    return 0
  fi

  local -a cmd
  if [ -n "${PM_SKILLS_CLI:-}" ]; then
    cmd=("$PM_SKILLS_CLI")
  elif [ -f "$root/skills/PMOVES-skills/bin/cli.mjs" ] && [ -f "$root/skills/PMOVES-skills/dist/cli.mjs" ] \
    && command -v node >/dev/null 2>&1; then
    cmd=(node "$root/skills/PMOVES-skills/bin/cli.mjs")
  elif command -v npx >/dev/null 2>&1; then
    cmd=(npx -y "${PM_SKILLS_NPX:-skills@1.6.0}")
  else
    # Claude Code was synced above; it does not need the CLI (CodeRabbit on #3594).
    PM_SKILLS_LINE="WARN: skills=NO-CLI -- neither a built skills/PMOVES-skills (pnpm -C skills/PMOVES-skills install && pnpm -C skills/PMOVES-skills build) nor npx on PATH; the other harnesses keep their last projection${pending_warn}"
    return 0
  fi

  # One CLI call per source, catalog first; the run fails if any call fails.
  local log
  log="$(mktemp 2>/dev/null || printf '%s/pm-skills-project.%s.log' "${TMPDIR:-/tmp}" "$$")"
  if (
    cd "$root" || exit 1
    for rel in "${srcs[@]}"; do
      [ "$rel" = "$PM_SKILLS_CATALOG_REL" ] && rel="$PM_SKILLS_CATALOG_ROOT_REL"
      DISABLE_TELEMETRY=1 DO_NOT_TRACK=1 "${cmd[@]}" add "./$rel" -s '*' -y --copy "${agents[@]}" || exit 1
    done
  ) >"$log" 2>&1; then
    # Sync removals: a name we projected last time that is gone from the
    # source loses its copy in every projection dir. Anything git tracks is a
    # native skill and stays. Nothing else is touched.
    local removed=0 name dir unremoved=""
    if [ -n "$old_names" ]; then
      while IFS= read -r name; do
        [ -n "$name" ] || continue
        if printf '%s\n' "$names" | grep -qxF -- "$name"; then
          continue
        fi
        for dir in $PM_SKILLS_DIRS; do
          if [ -d "$root/$dir/$name" ] && ! pm_skills_tracked "$root" "$dir/$name"; then
            rm -r -- "$root/$dir/$name" 2>/dev/null
            if [ -e "$root/$dir/$name" ]; then
              unremoved="${unremoved}${name}"$'\n'
            else
              removed=$((removed + 1))
            fi
          fi
        done
      done <<EOF
$old_names
EOF
    fi

    # Unfinished work (a Claude copy, or a stale harness copy that would not
    # go) stamps "incomplete" so the next launch retries, and keeps the
    # unremoved names so the sweep can find them again (CodeRabbit on #3594).
    local stamp_fp="$fp" stamp_names="$names"
    if [ "$PM_SKILLS_CLAUDE_FAIL" = 1 ] || [ -n "$unremoved" ]; then
      stamp_fp="incomplete"
      stamp_names="$(printf '%s\n%s' "$names" "$unremoved" | grep . | LC_ALL=C sort -u)"
    fi
    mkdir -p "$root/.agents" 2>/dev/null && printf '%s\n%s\n' "$stamp_fp" "$stamp_names" >"$stamp"
    local n
    n="$(printf '%s\n' "$names" | grep -c . | tr -d ' ')"
    # Unfinished work is not a success: `make skills-project` fails on it
    # (CodeRabbit on #3594). The launchers only print the line.
    if [ "$stamp_fp" = "incomplete" ]; then
      PM_SKILLS_OK=0
      PM_SKILLS_LINE="WARN: skills=incomplete (${n} skills from ${srclabel} -> ${PM_SKILLS_AGENTS// /, }"
    else
      PM_SKILLS_OK=1
      PM_SKILLS_LINE="skills=projected (${n} skills from ${srclabel} -> ${PM_SKILLS_AGENTS// /, }"
    fi
    if [ "$PM_SKILLS_CLAUDE_N" -gt 0 ]; then
      PM_SKILLS_LINE="${PM_SKILLS_LINE}; ${PM_SKILLS_CLAUDE_N} catalog-only to claude-code"
    fi
    if [ "$PM_SKILLS_CLAUDE_FAIL" = 1 ]; then
      PM_SKILLS_LINE="${PM_SKILLS_LINE}; WARN: claude-code copies incomplete, retried next launch"
    fi
    if [ "$removed" -gt 0 ]; then
      PM_SKILLS_LINE="${PM_SKILLS_LINE}; ${removed} stale copies removed"
    fi
    if [ -n "$unremoved" ]; then
      PM_SKILLS_LINE="${PM_SKILLS_LINE}; WARN: stale copies not removed ($(printf '%s' "$unremoved" | LC_ALL=C sort -u | tr '\n' ' ' | sed 's/ $//')), retried next launch"
    fi
    PM_SKILLS_LINE="${PM_SKILLS_LINE}${pending_warn})"
    rm "$log" 2>/dev/null || true
  else
    PM_SKILLS_LINE="WARN: skills=FAILED -- projection did not complete; the other harnesses keep their last projection (log: $log)"
  fi
  return 0
}
