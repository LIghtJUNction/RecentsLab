# Sourced by ctl.sh. Excluded entirely from the distributable probe ZIP.
overlay="$mod/system/product/overlay/RecentsLab.apk"
if [ "$1" = rollback ]; then
    # Removing our own staged file must work even if SystemUI is already dead.
    rm -f "$overlay" "$mod/baseline" "$mod/lab-ticket" || die rollback
    echo 'rollback=pending-reboot'
    exit 0
fi
is_emulator || die not-a-lab-avd
case "$#" in
    2) request=$preference; snap=$2 ;;
    3) request=$2; snap=$3 ;;
    *) die 'stage [auto|ID] SNAPSHOT' ;;
esac
case "$snap" in ''|default_boot|[.-]*|*[!a-zA-Z0-9_.-]*) die snapshot-name ;; esac
boot=$(cat /proc/sys/kernel/random/boot_id) || die boot-id
[ -n "$boot" ] && [ -f "$mod/lab-ticket" ] &&
    [ "$(cat "$mod/lab-ticket")" = "$snap $boot" ] || die need-verified-snapshot
rm "$mod/lab-ticket" || die ticket
[ ! -e "$mod/disable" ] && [ ! -e "$mod/remove" ] && [ ! -e "$mod/skip_mount" ] || die inactive-module
[ ! -e "$mod/baseline" ] && [ ! -e "$overlay" ] || die rollback-first
[ ! -e /product/overlay/config/config.xml ] && [ ! -e /system/product/overlay/config/config.xml ] || die product-overlay-config
[ ! -e /product/overlay/RecentsLab.apk ] || die overlay-conflict
[ "$home" != unknown ] && [ "$recents" != unknown ] && aligned "$recents" || die baseline-unconfirmed
case "${home%/*}" in android|com.android.settings|"${recents%/*}") die independent-home-required ;; esac
choose "$request" quiet
case "$chosen" in none|ambiguous) die "$chosen" ;; esac
load_profile "$chosen" && [ "$platform/$mode" = aosp/snapshot ] && [ "$(assess)" = lab-candidate ] || die invalid-adapter
# A pre-provisioned, privileged Quickstep implementation must already exist.
base=$(cmd package path --user 0 "$pkg" 2>/dev/null | head -n 1)
case "$base" in package:/system/priv-app/*|package:/system_ext/priv-app/*|package:/product/priv-app/*|package:/system/product/priv-app/*) ;; *) die preinstalled-priv-app-required ;; esac
apk="${profile%/*}/recents.apk"
hash=$(sha256sum "$apk") || die overlay-hash
[ "${hash%% *}" = "$(cat "${profile%/*}/recents.sha256")" ] || die overlay-mismatch
# Only write inside the module. The systemless module manager supplies the mount.
mkdir -p "${overlay%/*}" || die module-dir
umask 077
trap 'rm -f "$mod/.overlay" "$mod/.baseline"' EXIT
{ print_probe; echo "adapter=$chosen"; echo "target=$target"; echo "snapshot=$snap"; } > "$mod/.baseline" || die baseline
cp "$apk" "$mod/.overlay" && chmod 0644 "$mod/.overlay" && mv "$mod/.baseline" "$mod/baseline" || die copy
mv "$mod/.overlay" "$overlay" || die stage
echo "staged=$target"
echo "state=pending-reboot"
