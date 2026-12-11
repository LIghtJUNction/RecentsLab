#!/usr/bin/env bash
# One disposable GitHub-hosted emulator. Only a disposable marker inside the verified AVD.
set -euo pipefail
mkdir -p evidence
exec > >(tee evidence/avd.log) 2>&1
stop() { echo "blocked=$1"; exit 1; }
[[ ${GITHUB_ACTIONS:-} == true && -n ${RUNNER_TEMP:-} ]] || stop github_runner_required
sdk=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}
export PATH="$sdk/cmdline-tools/latest/bin:$sdk/platform-tools:$sdk/emulator:$PATH"
[[ -c /dev/kvm ]] || stop kvm_missing
tmp=$(mktemp -d "$RUNNER_TEMP/recents.XXXXXXXX")
export ANDROID_AVD_HOME="$tmp/avd"
mkdir "$ANDROID_AVD_HOME"
name="recents_${tmp##*.}"
launch=()
if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
    [[ $(stat -c %G /dev/kvm) == kvm ]] || stop kvm_inaccessible
    launch=(sudo -n runuser -u "$USER" -g kvm -- env "ANDROID_AVD_HOME=$ANDROID_AVD_HOME" "ANDROID_HOME=$sdk" "HOME=$HOME" "PATH=$PATH")
fi
for variant in default google_apis; do
    image="system-images;android-36;$variant;x86_64"
    echo "trying=$image"
    if sdkmanager emulator platform-tools "$image" >"$tmp/sdk.log" 2>&1 &&
       avdmanager create avd -n "$name" -k "$image" -d pixel_6 <<<no >"$tmp/create.log" 2>&1; then
        echo "image=$image"
        break
    fi
    [[ $variant == default ]] || stop api36_sdk_or_avd_unavailable
done
serial=emulator-5554
device() { timeout 15 adb -s "$serial" "$@" 2>/dev/null | tr -d '\r'; }
ours() { device emu avd name | grep -Fx "$name" >/dev/null; }
cleanup() {
    if ours; then device emu kill >/dev/null || :; fi
}
trap cleanup EXIT
"${launch[@]}" "$sdk/emulator/emulator" -avd "$name" -port 5554 -accel on \
    -no-window -no-audio -no-boot-anim -no-snapshot-load -no-snapshot-save \
    -gpu swiftshader -feature -Vulkan -cores 2 -memory 2048 >"$tmp/emulator.log" 2>&1 &
pid=$!
ready() {
    for ((i=0; i<55; i++)); do
        kill -0 "$pid" 2>/dev/null || { tail -20 "$tmp/emulator.log"; stop emulator_exit; }
        if ours && [[ $(device shell getprop sys.boot_completed) == 1 ]]; then
            [[ $(device shell getprop ro.build.version.sdk) == 36 ]] || stop wrong_sdk
            [[ $(device shell getprop ro.kernel.qemu) == 1 || $(device shell getprop ro.boot.qemu) == 1 ]] || stop wrong_target
            return
        fi
        if (( i % 8 == 3 )); then
            adb devices
            device emu avd status || :
            if device emu avd status | grep -qi stopped; then device emu avd start || :; fi
            timeout 5 adb reconnect offline || :
        fi
        sleep 2
    done
    tail -22 "$tmp/emulator.log"
    stop boot_timeout
}
snapshot() {
    local reply
    ours || stop wrong_emulator
    reply=$(timeout 120 adb -s "$serial" emu avd snapshot "$@" | tr -d '\r') || stop "snapshot_$1"
    echo "$reply"
    if grep -q '^KO' <<<"$reply" || ! grep -qx OK <<<"$reply"; then stop "snapshot_$1"; fi
    if [[ $1 == list ]]; then grep -qw clean36 <<<"$reply" || stop snapshot_not_listed; fi
}
ready
# Let the Launcher and SystemUI finish their first boot before freezing the VM.
sleep 15
for attempt in 1 2 3; do
    sleep 5
    echo "probe_attempt=$attempt"
    timeout 45 adb -s "$serial" shell sh -s < module/core/probe.sh | tr -d '\r' | tee "$tmp/probe" || stop probe_failed
    if grep -q '^binding=connected$' "$tmp/probe"; then break; fi
done
if ! grep -q '^binding=connected$' "$tmp/probe"; then
    echo 'blocked=stock_binding_unconfirmed'
    timeout 30 adb -s "$serial" shell dumpsys -t 20 activity service com.android.systemui/.SystemUIService |
        grep -E 'ProxyService state:|mRecentsComponentName=|mQuickStepIntent=|mCurrentBoundedUserId=|mBound=|isConnected=|DUMP TIMEOUT|Permission Denial' | head -n 16 || :
fi
echo "navigation_mode=$(device shell settings get secure navigation_mode)"
echo "selinux=$(device shell getenforce)"
if device shell test -e /product/overlay/config/config.xml; then echo 'product_overlay_config=present'; else echo 'product_overlay_config=absent'; fi
services=$(device shell cmd package query-services --components --query-flags 1048576 --user 0 -a android.intent.action.QUICKSTEP_SERVICE) || stop service_query
count=$(awk -F/ '/^[a-zA-Z0-9_.]+\/[a-zA-Z0-9_.$]+$/ {if (!seen[$1]++) n++} END {print n+0}' <<<"$services")
echo "system_quickstep_packages=$count"
printf "services=%s\n" "$services"
if ((count<2)); then echo 'blocked=no_second_system_quickstep'; fi
if device shell 'command -v magisk' >/dev/null; then
    echo 'magisk_cli=visible_module_support_unverified'
else
    echo 'magisk_cli=not_visible'
fi
echo 'switch=not_attempted_clean_sdk_image'

marker="/data/local/tmp/$name"
ours && device shell "test ! -e '$marker'" || stop marker_preflight
snapshot save clean36
snapshot list
ours && device shell "mkdir '$marker' && test -d '$marker'" || stop marker_failed
snapshot load clean36
sleep 4
timeout 8 adb reconnect offline || :
ready
device shell "test ! -e '$marker'" || stop marker_not_restored
echo 'snapshot=verified_marker_reverted'
ours || stop wrong_avd_after_restore
echo "post_restore_home=$(device shell cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.HOME | tail -n1)"
