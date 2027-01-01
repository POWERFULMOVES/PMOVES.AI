#!/usr/bin/env bash
# Called only by the isolated Make targets. Each role gets its own volume.
set -euo pipefail
action=$1; shift
dc=("$@" --progress quiet)
out=out/edge-chit
mkdir -p out
exec 9>"$out.lock"
flock -n 9 || { echo 'Sandbox CHIT operation already running' >&2; exit 1; }
if [[ $action == reset ]]; then
    [[ ${CONFIRM:-} == RESET-SANDBOX ]] || exit 2
    "${dc[@]}" --profile chit down --volumes
    if [[ -d $out ]]; then
        mv -T "$out" "$out-$(date -u +%Y%m%dT%H%M%SZ)"
    fi
    exit
fi
mkdir -p "$out"
role() {
    local name=$1; shift
    "${dc[@]}" run --rm --no-deps -T "$name" python -B - "$@" < tools/edge_chit.py
}
case "$action" in
    status) role observer status '' '' ''; exit ;;
    lookup) role observer lookup "$EDGE_QUERY"; exit ;;
    export)
        tmp=$(mktemp "$out/.export.XXXXXX")
        trap 'rm -f "$tmp"' EXIT
        role observer export "$EDGE_QUERY" > "$tmp"
        PYTHONPATH=.. "$EDGE_PYTHON" -B tools/edge_chit.py verify "$out" "$tmp"
        mv "$tmp" "$out/bundle.json"
        exit ;;
    check|recovery-check) ;;
    *) exit 2 ;;
esac
for name in source observer; do
    pin=$(role "$name" pin)
    [[ $pin =~ ^[0-9a-f]{64}$ ]] || exit 1
    if [[ ! -e $out/$name ]]; then
        (set -C; echo "$pin" > "$out/$name")
    elif [[ $(<"$out/$name") != "$pin" ]]; then
        echo "Sandbox $name pin changed; refusing to replace trust anchor" >&2
        exit 1
    fi
done
args=("$(tr -d '-' < /proc/sys/kernel/random/uuid)" "$(<"$out/source")" "$(<"$out/observer")")
role source send "${args[@]}"
role observer receive "${args[@]}"
if [[ $action == recovery-check ]]; then
    before=$("${dc[@]}" ps -q bus)
    "${dc[@]}" up --force-recreate --no-build --pull never --wait --wait-timeout 90 bus registry
    after=$("${dc[@]}" ps -q bus)
    [[ -n $before && -n $after && $before != "$after" ]] || exit 1
    echo 'Sandbox broker and registry recreated'
fi
role observer recover "${args[@]}"
role source confirm "${args[@]}"
