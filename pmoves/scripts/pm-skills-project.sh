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

# 0 when git tracks anything under ROOT/REL (a native skill, never a copy).
pm_skills_tracked() {
  command -v git >/dev/null 2>&1 || return 1
  [ -n "$(git -C "$1" ls-files -- "$2" 2>/dev/null | head -n 1)" ]
}

# Keep the clone-local ignore list in step with the Claude copies. No git, or
# a ROOT that is not a work tree: nothing to do.
pm_skills_exclude() {
  local root="$1" name="$2" ex prefix line
  command -v git >/dev/null 2>&1 || return 0
  ex="$(git -C "$root" rev-parse --git-path info/exclude 2>/dev/null)" || return 0
  [ -n "$ex" ] || return 0
  case "$ex" in /*|?:*) ;; *) ex="$root/$ex" ;; esac
  prefix="$(git -C "$root" rev-parse --show-prefix 2>/dev/null)"
  line="/${prefix}${PM_SKILLS_LOCAL_REL}/${name}/"
  mkdir -p "${ex%/*}" 2>/dev/null || return 0
  grep -qxF -- "$line" "$ex" 2>/dev/null || printf '%s\n' "$line" >>"$ex"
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

pm_skills_project() {
  local root="$1" force="${2:-0}"
  PM_SKILLS_OK=0
  PM_SKILLS_LINE=""

  local stamp="$root/$PM_SKILLS_STAMP_REL" owned_file="$root/$PM_SKILLS_OWNED_REL" rel
  # Claude copies made from the catalog by an earlier run: catalog content,
  # so they are not part of the .claude/skills source.
  local owned=""
  [ -f "$owned_file" ] && owned="$(cat "$owned_file" 2>/dev/null)"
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
    PM_SKILLS_LINE="skills=fresh ($srclabel unchanged since the last projection, $PM_SKILLS_STAMP_REL)"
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
    PM_SKILLS_LINE="WARN: skills=NO-CLI -- neither a built skills/PMOVES-skills (pnpm -C skills/PMOVES-skills install && pnpm -C skills/PMOVES-skills build) nor npx on PATH; the other harnesses keep their last projection"
    return 0
  fi

  local -a agents=()
  local agent name src_dir
  for agent in $PM_SKILLS_AGENTS; do
    agents+=(-a "$agent")
  done

  # Claude Code: copy every catalog-only skill into .claude/skills. A name
  # the repo already has there is never touched; copies from an earlier run
  # are refreshed, and dropped once the catalog no longer has them. This runs
  # BEFORE the CLI: the CLI projects .claude/skills after the catalog, so a
  # stale copy here would overwrite the fresh catalog projection in every
  # harness dir (Codex on #3594).
  local new_owned=""
  if [ -n "$owned" ]; then
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      if [ -d "$root/$PM_SKILLS_LOCAL_REL/$name" ] && ! pm_skills_tracked "$root" "$PM_SKILLS_LOCAL_REL/$name"; then
        rm -r -- "${root:?}/$PM_SKILLS_LOCAL_REL/$name" 2>/dev/null || true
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
      if [ -e "$root/$PM_SKILLS_LOCAL_REL/$name" ]; then
        continue
      fi
      mkdir -p "$root/$PM_SKILLS_LOCAL_REL" 2>/dev/null \
        && cp -R -- "$src_dir" "$root/$PM_SKILLS_LOCAL_REL/$name" 2>/dev/null || continue
      pm_skills_exclude "$root" "$name"
      new_owned="${new_owned}${name}
"
    done <<EOF
$(find "$root/$PM_SKILLS_CATALOG_REL" -mindepth 2 -maxdepth 3 -name SKILL.md -print 2>/dev/null | LC_ALL=C sort)
EOF
  fi
  local claude_n=0
  if [ -n "$new_owned" ]; then
    mkdir -p "$root/.agents" 2>/dev/null && printf '%s' "$new_owned" | LC_ALL=C sort -u >"$owned_file"
    claude_n="$(printf '%s' "$new_owned" | grep -c .)"
  else
    rm -f -- "$owned_file" 2>/dev/null || true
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
    local removed=0 name dir
    if [ -n "$old_names" ]; then
      while IFS= read -r name; do
        [ -n "$name" ] || continue
        if printf '%s\n' "$names" | grep -qxF -- "$name"; then
          continue
        fi
        for dir in $PM_SKILLS_DIRS; do
          if [ -d "$root/$dir/$name" ] && ! pm_skills_tracked "$root" "$dir/$name"; then
            rm -r -- "$root/$dir/$name" 2>/dev/null && removed=$((removed + 1))
          fi
        done
      done <<EOF
$old_names
EOF
    fi

    mkdir -p "$root/.agents" 2>/dev/null && printf '%s\n%s\n' "$fp" "$names" >"$stamp"
    local n
    n="$(printf '%s\n' "$names" | grep -c . | tr -d ' ')"
    PM_SKILLS_OK=1
    PM_SKILLS_LINE="skills=projected (${n} skills from ${srclabel} -> ${PM_SKILLS_AGENTS// /, }"
    if [ "$claude_n" -gt 0 ]; then
      PM_SKILLS_LINE="${PM_SKILLS_LINE}; ${claude_n} catalog-only to claude-code"
    fi
    if [ "$removed" -gt 0 ]; then
      PM_SKILLS_LINE="${PM_SKILLS_LINE}; ${removed} stale copies removed"
    fi
    PM_SKILLS_LINE="${PM_SKILLS_LINE})"
    rm "$log" 2>/dev/null || true
  else
    PM_SKILLS_LINE="WARN: skills=FAILED -- projection did not complete; the other harnesses keep their last projection (log: $log)"
  fi
  return 0
}
