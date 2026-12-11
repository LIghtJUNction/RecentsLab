#!/usr/bin/env bash
# One disposable GitHub-hosted emulator. No APK, root, UI input or device writes.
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
    for ((i=0; i<100; i++)); do
        kill -0 "$pid" 2>/dev/null || { tail -20 "$tmp/emulator.log"; stop emulator_exit; }
        if ours && [[ $(device shell getprop sys.boot_completed) == 1 ]]; then
            [[ $(device shell getprop ro.build.version.sdk) == 36 ]] || stop wrong_sdk
            [[ $(device shell getprop ro.kernel.qemu) == 1 || $(device shell getprop ro.boot.qemu) == 1 ]] || stop wrong_target
            return
        fi
        sleep 2
    done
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
snapshot save clean36
snapshot list
snapshot load clean36
ready
echo 'snapshot=save_list_load_acknowledged'
device shell sh -s < module/core/probe.sh || stop probe_failed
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
