#!/usr/bin/env python3
"""Exercise the module on a dedicated cloud AVD. Loading the named snapshot discards live AVD state."""
import argparse
import json
from pathlib import Path
import re
import secrets
import signal
import subprocess
import time
import xml.etree.ElementTree as ET

MOD = "/data/adb/modules/recentslab"
CTL = f"sh {MOD}/ctl.sh"
NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}"
COMPONENT = r"[A-Za-z][\w.]+/\.?[A-Za-z_][\w.$]*"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def canonical(value):
    if not re.fullmatch(COMPONENT, value, re.ASCII):
        return None
    pkg, cls = value.split("/")
    return pkg + "/" + (pkg + cls if cls.startswith(".") else cls)


def validate(args):
    require(re.fullmatch(r"emulator-\d{4}", args.serial), "explicit emulator serial required")
    port = int(args.serial.split("-")[1])
    require(5554 <= port <= 5584 and not port % 2, "not a standard emulator console port")
    require(re.fullmatch(NAME, args.snapshot) and args.snapshot != "default_boot", "need a named snapshot")
    require(re.fullmatch(NAME, args.adapter), "invalid adapter")
    args.stock, args.target = canonical(args.stock), canonical(args.target)
    require(args.stock and args.target and args.stock.split("/")[0] != args.target.split("/")[0],
            "supply two distinct Quickstep packages")


def resumed(text):
    rows = set(re.findall(
        rf"(?im)^\s*(?:m?topResumedActivity|m?ResumedActivity|Resumed)\s*[:=]\s*"
        rf"ActivityRecord\{{[^\n]*?\bu0 ({COMPONENT}) t(\d+)\b", text))
    require(len(rows) == 1, "foreground activity/task ambiguous or missing")
    activity, task = rows.pop()
    return canonical(activity), task


def card_center(xml, pkg, width, height):
    # AOSP Launcher3 single-task overview. Never tap an unrecognised foreground.
    root = ET.fromstring(xml)
    require(root.get("rotation") == "0", "requires portrait rotation 0")
    for node in root.iter("node"):
        if node.get("package") != pkg:
            continue
        rid = node.get("resource-id", "").split("/")[-1]
        cls = node.get("class", "").split(".")[-1]
        if rid not in ("snapshot", "task_thumbnail", "task_view") and cls not in ("TaskView", "TaskThumbnailView"):
            continue
        bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
        if bounds:
            x, y, r, b = map(int, bounds.groups())
            if 0 <= x < width // 2 < r <= width and 0 <= y < height // 2 < b <= height:
                return (x + r) // 2, (y + b) // 2
    raise RuntimeError("no central task card in UI tree, inspect screenshot")


class Lab:
    def __init__(self, args):
        validate(args)
        self.a = args
        self.marker = "/data/local/tmp/recentslab-" + secrets.token_hex(12)
        self.home = None
        self.report = dict(serial=args.serial, snapshot=args.snapshot, adapter=args.adapter,
                           stock=args.stock, target=args.target, restored="not attempted")

    def adb(self, *args, binary=False):
        p = subprocess.run(["adb", "-s", self.a.serial, *args], capture_output=True, timeout=60)
        require(p.returncode == 0, f"adb {args[0]} failed: " + (p.stderr or p.stdout)[:300].decode(errors="replace"))
        return p.stdout if binary else p.stdout.decode(errors="replace").strip()

    def sh(self, command):
        return self.adb("shell", command)

    def console(self, *args):
        reply = self.adb("emu", "avd", *args)
        lines = reply.splitlines()
        require(lines and lines[-1].strip() == "OK" and not re.search(r"(?im)^KO", reply),
                f"console refused {args}: {reply[:300]}")
        return "\n".join(lines[:-1]).strip()

    def guard(self):
        require(self.console("name") == self.report["avd"], "AVD changed")
        props = dict(re.findall(r"(?m)^\[([^]]+)\]: \[([^\n]*)\]$", self.sh("getprop")))
        require("1" in (props.get("ro.boot.qemu"), props.get("ro.kernel.qemu")) and
                props.get("ro.hardware") in ("ranchu", "goldfish") and
                props.get("ro.build.type") in ("userdebug", "eng") and
                props.get("ro.build.version.sdk") == "36", "requires AOSP API 36 debug emulator")
        fp = props.get("ro.build.fingerprint")
        require(fp and fp == self.report.setdefault("fingerprint", fp), "build changed")
        require(self.sh("am get-current-user") == "0" and self.sh("getenforce") == "Enforcing",
                "require user 0 and SELinux Enforcing")

    def ready(self, previous=None):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            time.sleep(2)
            try:
                boot = self.sh("cat /proc/sys/kernel/random/boot_id")
                if boot and boot != previous and self.sh("getprop sys.boot_completed") == "1":
                    break
            except (RuntimeError, subprocess.TimeoutExpired):
                pass
        else:
            raise RuntimeError("boot incomplete or boot ID unchanged")
        self.guard()
        if self.sh("id -u") != "0":
            self.adb("root")
            self.adb("wait-for-device")
            self.guard()
        require(self.sh("id -u") == "0", "debug image must support adb root")
        self.report.setdefault("boots", []).append(boot)

    def reboot(self):
        self.guard()
        old = self.sh("cat /proc/sys/kernel/random/boot_id")
        require(bool(old), "missing boot ID")
        self.adb("reboot")
        self.ready(old)

    def restore(self):
        require(self.console("name") == self.report["avd"], "AVD changed")
        self.console("snapshot", "load", self.a.snapshot)
        self.ready()
        self.sh(f"test ! -e {self.marker} && test ! -e {MOD}/disable && test ! -e {MOD}/remove"
                f" && test -f {MOD}/lab.sh && test -f {MOD}/ctl.sh && test ! -e {MOD}/lab-ticket")

    def stage(self):
        require(self.report.get("restore_preflight"), "snapshot restore unverified")
        self.guard()
        listing = self.sh(CTL + " list")
        matches = [dict(part.split("=", 1) for part in line.split() if "=" in part)
                   for line in listing.splitlines() if line.startswith("adapter=")]
        valid = [row for row in matches if row.get("status") == "lab-candidate" and
                 self.a.adapter in ("auto", row.get("adapter"))]
        require(len(valid) == 1 and valid[0].get("target") == self.a.target,
                "adapter selection does not uniquely match requested target")
        self.sh(f"test -f {MOD}/lab.sh && test ! -e {MOD}/lab-ticket && test ! -L {MOD}/lab-ticket"
                f" && umask 077 && printf '%s %s\\n' '{self.a.snapshot}' "
                f'"$(cat /proc/sys/kernel/random/boot_id)" > {MOD}/lab-ticket')
        stage = self.sh(f"{CTL} stage {self.a.adapter} {self.a.snapshot}")
        (self.a.out / "stage.txt").write_text(stage + "\n")
        require(f"staged={self.a.target}" in stage.splitlines(), "unexpected staged component")
        self.sh(f"test ! -e {MOD}/lab-ticket")

    def check(self, result, phase, expected):
        for _ in range(12):
            probe = self.sh(CTL + " probe")
            (self.a.out / f"{phase}.txt").write_text(probe + "\n")
            rows = [line.split("=", 1) for line in probe.splitlines() if "=" in line]
            d = dict(rows)
            require(len(rows) == len(d), "duplicate probe fields")
            if self.home is None:
                home = canonical(d.get("home", ""))
                require(home and home.split("/")[0] not in
                        (self.a.stock.split("/")[0], self.a.target.split("/")[0], "android", "com.android.settings"),
                        "preconfigure an independent HOME in the snapshot")
                self.home = self.report["home"] = home
            result["home"] = canonical(d.get("home", "")) == self.home and d.get("user") == "0"
            for field, key in (("recents", "configuration"), ("framework", "framework")):
                actual = canonical(d.get(field, ""))
                result[key] = None if not actual else actual == expected
            result["systemui"] = None if d.get("binding") in (None, "unknown") else (
                d.get("binding") == "connected" and d.get("bound_user") == "0"
                and canonical(d.get("bound_component", "")) == expected)
            if (result["home"] and result["configuration"] and result["systemui"]
                    and result["framework"] is True):
                return
            time.sleep(2)
        raise RuntimeError(f"{phase}: HOME, configuration or binding unconfirmed")

    def capture(self, phase, step):
        time.sleep(1.3)
        name = self.a.out / f"{phase}-{step}"
        png = self.adb("exec-out", "screencap", "-p", binary=True)
        require(png.startswith(b"\x89PNG\r\n\x1a\n"), "screenshot unavailable")
        name.with_suffix(".png").write_bytes(png)
        active = self.sh("dumpsys activity activities | grep -iE 'Resumed(Activity)?[ :=]'")
        name.with_suffix(".txt").write_text(active + "\n")
        return resumed(active)

    def trial(self, phase, expected):
        r = self.report[phase] = {k: None for k in ("home", "configuration", "systemui", "overview",
                                                     "same_task", "home_swipe")}
        self.check(r, phase, expected)
        require(self.sh("settings get secure navigation_mode") == "2", "gesture navigation required")
        sizes = re.findall(r"size: (\d+)x(\d+)", self.sh("wm size"))
        require(sizes, "no display size")
        w, h = map(int, sizes[-1])
        require(h > w > 0, "requires portrait phone AVD")
        x = w // 2
        self.sh("input keyevent KEYCODE_WAKEUP")
        self.sh("am start -W --user 0 -a android.settings.SETTINGS -p com.android.settings")
        before = self.capture(phase, "settings")
        require(before[0].startswith("com.android.settings/"), "Settings not on top")
        moves = [f"cmd input motionevent MOVE {x} {h - 2 - h * i // 24}" for i in range(1, 11)]
        y = h - 2 - h * 10 // 24
        self.sh(" && ".join([f"cmd input motionevent DOWN {x} {h - 2}", *moves,
                             "sleep 0.75", f"cmd input motionevent UP {x} {y}"]))
        require(self.capture(phase, "overview")[0] == expected, "expected RecentsActivity not on top")
        path = f"{self.marker}/{phase}.xml"
        self.sh(f"uiautomator dump {path}")
        xml = self.sh(f"cat {path}")
        (self.a.out / f"{phase}.xml").write_text(xml)
        cx, cy = card_center(xml, expected.split("/")[0], w, h)
        r["overview"] = True
        self.sh(f"input tap {cx} {cy}")
        r["same_task"] = self.capture(phase, "returned") == before
        require(r["same_task"], "tap did not resume original Settings task")
        self.sh(f"input swipe {x} {h - 2} {x} {h // 3} 170")
        r["home_swipe"] = self.capture(phase, "home")[0] == self.home
        require(r["home_swipe"], "HOME swipe failed")
        self.check(r, phase + "-after", expected)

    def run(self):
        self.report["avd"] = self.console("name")
        require(self.report["avd"], "missing AVD name")
        self.guard()
        listing = self.console("snapshot", "list")
        (self.a.out / "snapshots.txt").write_text(listing + "\n")
        require(any(self.a.snapshot in row.split()[:2] for row in listing.splitlines()), "snapshot absent")
        try:
            self.restore()
            self.sh(f"mkdir {self.marker} && test -d {self.marker}")
            self.restore()  # Verify that loading actually reverted /data before staging anything.
            self.report["restore_preflight"] = True
            self.sh(f"mkdir {self.marker} && test -d {self.marker}")
            self.trial("baseline", self.a.stock)
            self.stage()
            self.reboot()
            try:
                self.trial("enabled", self.a.target)
            finally:
                self.guard()
                self.sh(f"touch {MOD}/disable && test -f {MOD}/disable")
                self.reboot()
                self.sh(f"test -f {MOD}/disable && test -d {self.marker}")
                self.trial("disabled", self.a.stock)
        finally:
            self.report["restored"] = "unconfirmed"
            self.restore()
            self.report["restored"] = "marker absent"
            self.check(self.report.setdefault("final", {}), "final", self.a.stock)
            self.report["restored"] = "snapshot, HOME and stock binding verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("serial", "snapshot", "stock", "target"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--adapter", default="auto")
    parser.add_argument("--out", required=True, type=Path, help="new private evidence directory")
    lab = Lab(parser.parse_args())
    lab.a.out.mkdir(mode=0o700, parents=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        lab.run()
        lab.report["complete"] = True
    except (Exception, KeyboardInterrupt) as e:
        lab.report.update(complete=False, error=f"{type(e).__name__}: {e}")
    finally:
        text = json.dumps(lab.report, indent=2)
        (lab.a.out / "report.json").write_text(text + "\n")
        print(text)
    return 0 if lab.report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
