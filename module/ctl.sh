#!/system/bin/sh
set -f
case "$0" in */*) mod=${0%/*} ;; *) mod=. ;; esac
mod=$(cd "$mod" && pwd -P) || exit 1
die() { echo "blocked=$*" >&2; exit 1; }
RECENTSLAB_EMBED=1
. "$mod/core/probe.sh"
case "${1:-status}" in probe) print_probe; exit 0 ;; esac

# Profiles are data. Never run shell code from an adapter.
field() { sed -n "s/^$1=//p" "$profile"; }
valid_id() { case "$1" in ''|[!a-z]*|*[!a-z0-9_-]*) return 1 ;; esac; }
load_profile() {
    valid_id "$1" || return 1
    profile="$mod/adapters/$1/profile"
    [ -f "$profile" ] || return 1
    target=$(field component)
    service=$(field service)
    pkg=${target%/*}
    [ "$(printf '%s\n' "$target" | names)" = "$target" ] && [ -n "$target" ] &&
    [ "$(printf '%s\n' "$service" | names)" = "$service" ] && [ -n "$service" ] &&
    [ "$pkg" = "${service%/*}" ] || return 1
    platform=$(field platform)
    mode=$(field mode)
}
is_emulator() {
    [ -z "$rom" ] && [ "$model" != PHK110 ] &&
    [ "$sdk" = 36 ] && [ "$user" = 0 ] &&
    { [ "$(getprop ro.kernel.qemu)" = 1 ] || [ "$(getprop ro.boot.qemu)" = 1 ]; } || return 1
    case "$(getprop ro.hardware)" in ranchu|goldfish) ;; *) return 1 ;; esac
    case "$(getprop ro.build.type)" in userdebug|eng) ;; *) return 1 ;; esac
    [ "$(getenforce)" = Enforcing ]
}
aligned() {
    [ "$recents" = "$1" ] && [ "$framework" = "$1" ] &&
    [ "$binding" = connected ] && [ "$bound_component" = "$1" ]
}
assess() {
    if [ "$sdk" != "$(field sdk)" ]; then echo sdk-mismatch; return; fi
    case "$platform/$mode" in
        coloros/observe)
            case "$rom" in V16.*|16.*) ;; *) echo rom-mismatch; return ;; esac
            if [ "$model" != "$(field model)" ]; then echo model-mismatch
            elif aligned "$target" && [ "$(services -p "$pkg")" = "$service" ]; then echo observe-only
            else echo observe-unconfirmed; fi ;;
        aosp/snapshot)
            if ! is_emulator; then echo requires-api36-debug-avd
            elif [ "$recents" = "$target" ]; then echo already-configured
            elif [ "${home%/*}" = "$pkg" ]; then echo is-home
            elif [ "$(services -p "$pkg")" != "$service" ]; then echo no-unique-system-service
            elif [ "$(cmd package resolve-activity --brief --user "$user" -n "$target" 2>/dev/null | names)" != "$target" ]; then echo no-activity
            elif [ ! -f "$mod/lab.sh" ] || [ ! -f "${profile%/*}/recents.apk" ]; then echo probe-build
            else echo lab-candidate; fi ;;
        *) echo unsupported ;;
    esac
}
choose() {
    requested=$1
    [ "$requested" = auto ] || valid_id "$requested" || die invalid-id
    chosen=none
    set +f
    for file in "$mod"/adapters/*/profile; do
        set -f
        id=${file%/*}; id=${id##*/}
        load_profile "$id" || continue
        reason=$(assess)
        if [ "$2" = show ]; then printf 'adapter=%s mode=%s target=%s status=%s\n' "$id" "$mode" "$target" "$reason"; fi
        [ "$requested" = auto ] || [ "$requested" = "$id" ] || continue
        case "$reason" in
            observe-only|observe-unconfirmed|lab-candidate)
                if [ "$chosen" = none ]; then chosen=$id; else chosen=ambiguous; fi ;;
        esac
    done
    set -f
}
preference=auto
if [ -f "$mod/selection" ]; then preference=$(cat "$mod/selection"); fi
case "${1:-status}" in
    list|status)
        [ "${1:-status}" = list ] || print_probe
        if [ "$user" != unknown ]; then services | sed 's/^/system_service=/'; fi
        choose "$preference" show
        printf 'preference=%s\nselected=%s\n' "$preference" "$chosen"
        [ ! -f "$mod/lab.sh" ] || { [ ! -f "$mod/baseline" ] || echo 'lab_state=staged'; }
        ;;
    select)
        [ "$#" = 2 ] || die 'select auto|ID'
        choose "$2" quiet
        [ "$2" = auto ] || [ "$chosen" = "$2" ] || die incompatible-adapter
        umask 077
        printf '%s\n' "$2" > "$mod/selection.new" && mv "$mod/selection.new" "$mod/selection" || die save
        printf 'preference=%s\nselected=%s\n' "$2" "$chosen" ;;
    stage|rollback)
        [ -f "$mod/lab.sh" ] || die read-only-build
        . "$mod/lab.sh" ;;
    *) die 'use probe | status | list | select auto|ID | stage [auto|ID] SNAPSHOT | rollback' ;;
esac
