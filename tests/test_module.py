"""Run the packaged shell on synthetic Android command responses in a temporary directory."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

DIST = Path(__file__).resolve().parents[1] / "dist"
STUB = r"""#!/bin/sh
case "${0##*/}" in
  getprop)
    case "$1" in
      ro.product.model) echo "${MODEL:-PHK110}" ;;
      ro.build.version.sdk) echo 36 ;;
      ro.build.version.release) echo 16 ;;
      ro.build.version.oplusrom) [ "${MODEL:-PHK110}" != PHK110 ] || echo V16.0.0 ;;
      ro.build.fingerprint) echo fixture ;;
      ro.build.type) echo userdebug ;;
      ro.hardware) [ "$MODEL" != avd ] || echo ranchu ;;
      ro.kernel.qemu) echo 1 ;;
    esac ;;
  am) echo 0 ;;
  getenforce) echo Enforcing ;;
  cmd)
    case "$*" in
      "package resolve-activity"*"-n "*) echo "${*##* -n }" ;;
      "package resolve-activity"*) echo 'dev.home/.MainActivity' ;;
      "overlay lookup"*) echo "${CONFIG:-com.android.launcher}/com.android.quickstep.RecentsActivity" ;;
      "package query-services"*)
        case "$*" in
            *"-p app.lawnchair") [ -n "$MISSING" ] || echo app.lawnchair/com.android.quickstep.TouchInteractionService ;;
            *"-p com.android.launcher3") [ -z "$BOTH" ] || echo com.android.launcher3/com.android.quickstep.TouchInteractionService ;;
            *) echo com.android.launcher/com.android.quickstep.TouchInteractionService ;;
        esac ;;
      "package path"*) echo package:/product/priv-app/Quickstep/Quickstep.apk ;;
      *) exit 92 ;;
    esac ;;
  dumpsys)
    case "$*" in
      "activity recents") echo "mRecentsComponent=ComponentInfo{com.android.launcher/com.android.quickstep.RecentsActivity}" ;;
      *"service "*)
        echo 'isConnected=true'
        [ "$ABSENT" != yes ] || exit 0
        [ "${*##* }" = "${TAG:-LauncherProxyService}" ] || exit 0
        echo " ${TAG:-LauncherProxyService} state:"
        echo "  isConnected=${CONNECTED:-true}"
        echo "  mRecentsComponentName=ComponentInfo{com.android.launcher/com.android.quickstep.RecentsActivity}"
        echo "  mQuickStepIntent=Intent { act=android.intent.action.QUICKSTEP_SERVICE pkg=${PKG:-com.android.launcher} }"
        echo "  mBound=${BOUND:-true}"
        echo "  mCurrentBoundedUserId=${USERID:-0}" ;;
    esac ;;
esac
"""


class Module(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.mod = self.root / "recentslab"
        for tool in ("getprop", "cmd", "am", "dumpsys", "getenforce"):
            path = self.root / tool
            path.write_text(STUB)
            path.chmod(0o755)
        self.unpack("probe")

    def unpack(self, flavor):
        with zipfile.ZipFile(next(DIST.glob(f"*-{flavor}.zip"))) as z:
            self.assertIsNone(z.testzip())
            z.extractall(self.mod)
        if flavor != "probe":
            (self.mod / "skip_mount").unlink()

    def call(self, *command, fail=False, **env):
        p = subprocess.run(["sh", str(self.mod / "ctl.sh"), *command], capture_output=True, text=True,
                           env=dict(PATH=f"{self.root}:/usr/bin:/bin", **env))
        self.assertEqual(p.returncode, int(fail), p.stdout + p.stderr)
        return p.stdout + p.stderr

    def ticket(self):
        (self.mod / "lab-ticket").write_text("clean " + Path("/proc/sys/kernel/random/boot_id").read_text())

    def test_probe_is_read_only(self):
        snapshot = lambda: {p: p.read_bytes() for p in self.mod.rglob("*") if p.is_file()}
        before = snapshot()
        self.assertTrue((self.mod / "skip_mount").exists())
        self.assertFalse(any(p.suffix == ".apk" or p.name in ("service.sh", "lab.sh", "customize.sh", "system.prop")
                             for p in before))
        self.assertIn("binding=connected", self.call("probe"))
        self.assertIn("selected=coloros16", self.call("status"))
        self.assertIn("home=dev.home/dev.home.MainActivity", self.call("probe"))
        self.assertIn("blocked=read-only-build", self.call("stage", "auto", "clean", fail=True))
        self.assertEqual(before, snapshot())

    def test_binding_requires_direct_evidence(self):
        for case, status in [({"ABSENT": "yes"}, "unknown"), ({"TAG": "OverviewProxyService"}, "connected"),
                             ({"CONNECTED": "false"}, "disconnected"), ({"BOUND": "false"}, "disconnected"),
                             ({"PKG": "elsewhere"}, "mismatch"), ({"USERID": "10"}, "mismatch")]:
            self.assertIn("binding=" + status, self.call("probe", **case))

    def test_unverified_config(self):
        self.assertIn("observe-unconfirmed", self.call("list", CONFIG="com.other"))

    def test_choice(self):
        self.call("select", "../foo", fail=True)
        self.call("select", "aosp36-launcher3", fail=True)
        self.call("select", "coloros16")
        self.assertIn("preference=coloros16", self.call("list"))
        self.assertIn("preference=auto", self.call("select", "auto"))

    def test_coloros_blocked_even_with_lab_payload(self):
        self.unpack("avd-only")
        self.ticket()
        self.assertIn("not-a-lab-avd", self.call("stage", "auto", "clean", fail=True))
        self.assertFalse((self.mod / "system").exists())

    def test_snapshot_guard_and_stale_ticket(self):
        self.unpack("avd-only")
        for snap in ["clean", "other"]:
            self.assertIn("need-verified-snapshot", self.call("stage", "auto", snap, fail=True, MODEL="avd"))
            self.ticket()

    def test_no_service_or_multiple_candidates(self):
        self.unpack("avd-only")
        self.assertIn("selected=none", self.call("list", MODEL="avd", MISSING="1"))
        self.assertIn("selected=ambiguous", self.call("list", MODEL="avd", BOTH="1"))
        self.assertIn("selected=aosp36-launcher3", self.call("select", "aosp36-launcher3", MODEL="avd", BOTH="1"))

    def test_missing_service_or_binding_stops_stage(self):
        self.unpack("avd-only")
        for extra in (dict(MISSING="1"), dict(CONNECTED="false"), dict(CONFIG="other.pkg")):
            self.ticket()
            self.call("stage", "auto", "clean", fail=True, MODEL="avd", **extra)
            self.assertFalse((self.mod / "system").exists())

    def test_tampered_overlay(self):
        self.unpack("avd-only")
        self.ticket()
        (self.mod / "adapters/aosp36-lawnchair/recents.apk").write_bytes(b"invalid")
        self.assertIn("overlay-mismatch", self.call("stage", "auto", "clean", fail=True, MODEL="avd"))

    def test_stage_and_rollback_in_tempdir(self):
        self.unpack("avd-only")
        self.ticket()
        self.assertIn("state=pending-reboot", self.call("stage", "auto", "clean", MODEL="avd"))
        overlay = self.mod / "system/product/overlay/RecentsLab.apk"
        self.assertEqual(overlay.read_bytes(), (self.mod / "adapters/aosp36-lawnchair/recents.apk").read_bytes())
        self.assertNotIn("lab-ticket", [p.name for p in self.mod.iterdir()])
        self.assertIn("binding=connected", (self.mod / "baseline").read_text())
        self.call("rollback", MODEL="avd", ABSENT="yes")
        self.call("rollback", MODEL="avd")
        self.assertFalse(overlay.exists())
        self.assertFalse((self.mod / "baseline").exists())
