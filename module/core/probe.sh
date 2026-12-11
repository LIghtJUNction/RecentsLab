#!/system/bin/sh
# Self-contained so a host can stream this file to adb shell without installing.
component() {
    case "$1" in
        */.*) printf '%s/%s%s\n' "${1%/*}" "${1%/*}" "${1#*/}" ;;
        */*) printf '%s\n' "$1" ;;
        *) echo unknown ;;
    esac
}

# Only flattened component names may leave a Package Manager query.
names() {
    sed -n 's/^[[:space:]]*\([a-zA-Z0-9_.][a-zA-Z0-9_.]*\/[.a-zA-Z0-9_$][.a-zA-Z0-9_$]*\)[[:space:]]*$/\1/p' |
    while IFS= read -r c; do component "$c"; done
}

services() {
    cmd package query-services --components --query-flags 1048576 --user "$user" \
        -a android.intent.action.QUICKSTEP_SERVICE "$@" 2>/dev/null | names
}

proxy_field() {
    printf '%s\n' "$proxy" | sed -n "s/^[[:space:]]*$1=//p" | head -n 1
}

read_probe() {
    model=$(getprop ro.product.model)
    sdk=$(getprop ro.build.version.sdk)
    rom=$(getprop ro.build.version.oplusrom)
    [ -n "$rom" ] || rom=$(getprop ro.build.version.opporom)
    build=$(getprop ro.build.fingerprint)
    user=$(am get-current-user 2>/dev/null)
    case "$user" in ''|*[!0-9]*) user=unknown ;; esac
    home=unknown recents=unknown framework=unknown bound_component=unknown
    connected=unknown bound=unknown bound_user=unknown intent_pkg=unknown binding=unknown
    [ "$user" != unknown ] || return 0
    home=$(cmd package resolve-activity --brief --user "$user" -a android.intent.action.MAIN \
        -c android.intent.category.HOME 2>/dev/null | names | head -n 1)
    recents=$(cmd overlay lookup --user "$user" android android:string/config_recentsComponentName \
        2>/dev/null | names | head -n 1)
    framework=$(dumpsys activity recents 2>/dev/null |
        sed -n 's/^[[:space:]]*mRecentsComponent=ComponentInfo{\([^}]*\)}.*/\1/p' | names | head -n 1)
    home=${home:-unknown} recents=${recents:-unknown} framework=${framework:-unknown}
    for tag in LauncherProxyService OverviewProxyService; do
        proxy=$(dumpsys activity service com.android.systemui/.SystemUIService "$tag" 2>/dev/null |
            sed -n "/^[[:space:]]*$tag state:/,/^[[:space:]]*mCurrentBoundedUserId=/p" | head -n 12)
        [ -n "$proxy" ] && break
    done
    [ -n "$proxy" ] || return 0
    connected=$(proxy_field isConnected)
    bound=$(proxy_field mBound)
    bound_user=$(proxy_field mCurrentBoundedUserId)
    bound_component=$(proxy_field mRecentsComponentName | sed -n 's/^ComponentInfo{\([^}]*\)}$/\1/p' | names)
    intent_pkg=$(proxy_field mQuickStepIntent |
        sed -n 's/.*act=android\.intent\.action\.QUICKSTEP_SERVICE .*pkg=\([_a-zA-Z0-9.]*\).*/\1/p')
    bound_component=${bound_component:-unknown} intent_pkg=${intent_pkg:-unknown}
    case "$connected/$bound" in
        false/*|*/false) binding=disconnected ;;
        true/true)
            if [ "$bound_user" = "$user" ] && [ "$bound_component" != unknown ] &&
               [ "$intent_pkg" = "${bound_component%/*}" ]; then
                binding=connected
            elif [ -n "$bound_user" ] && [ "$bound_component" != unknown ] && [ "$intent_pkg" != unknown ]; then
                binding=mismatch
            fi ;;
    esac
}

print_probe() {
    printf '%s\n' "android=$(getprop ro.build.version.release)" "sdk=$sdk" "model=$model" \
        "oplus_rom=${rom:-unknown}" "build=$build" "user=$user" "home=$home" \
        "recents=$recents" "framework=$framework" "bound_component=$bound_component" \
        "quickstep_package=$intent_pkg" "bound_user=${bound_user:-unknown}" \
        "isConnected=${connected:-unknown}" "mBound=${bound:-unknown}" "binding=$binding"
}
read_probe
[ "${RECENTSLAB_EMBED:-0}" = 1 ] || print_probe
