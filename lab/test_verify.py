"""Host unit tests. These use synthetic records and never connect to Android."""
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import verify as v
else:
    import verify as v


def args(**changes):
    options = dict(serial="emulator-5554", snapshot="clean", stock="com.stock/.Recents",
                   target="dev.test/.Recents", adapter="auto")
    return SimpleNamespace(**{**options, **changes})


class Checks(unittest.TestCase):
    def test_reject_before_adb(self):
        for bad in ({"serial": "PHK110"}, {"serial": "emulator-5555"}, {"snapshot": "default_boot"},
                    {"snapshot": "foo;echo"}, {"adapter": "$(true)"}, {"target": "com.stock/.Other"}):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                v.Lab(args(**bad))

    def test_physical_device_rejected(self):
        lab = v.Lab(args())
        lab.report["avd"] = "demo"
        lab.console = lambda *a: "demo"
        lab.sh = lambda cmd: "[ro.build.version.sdk]: [36]\n[ro.hardware]: [qcom]"
        with self.assertRaisesRegex(RuntimeError, "debug emulator"):
            lab.guard()

    def test_no_ticket_without_snapshot_preflight(self):
        lab = v.Lab(args())
        lab.sh = lambda cmd: self.fail("unexpected shell call")
        with self.assertRaisesRegex(RuntimeError, "snapshot restore unverified"):
            lab.stage()

    def test_no_partial_snapshot_name_match(self):
        with TemporaryDirectory() as out:
            lab = v.Lab(args(out=Path(out)))
            lab.console = lambda *a: "demo" if a == ("name",) else "1 clean-old 500M"
            lab.guard = lambda: None
            lab.restore = lambda: self.fail("unexpected snapshot load")
            with self.assertRaisesRegex(RuntimeError, "snapshot absent"):
                lab.run()

    def test_no_stale_foreground(self):
        a = "topResumedActivity=ActivityRecord{abc u0 com.settings/.Main t21}"
        self.assertEqual(v.resumed(a), ("com.settings/com.settings.Main", "21"))
        for invalid in (a + "\n" + a.replace("t21", "t22"), a.replace("u0", "u10"),
                        a.replace("topResumedActivity", "lastResumedActivity")):
            with self.assertRaises(RuntimeError):
                v.resumed(invalid)

    def test_no_blind_tap(self):
        xml = ('<hierarchy rotation="0"><node package="dev.test" bounds="[30,300][980,1800]" '
               'resource-id="dev.test:id/snapshot"/></hierarchy>')
        self.assertEqual(v.card_center(xml, "dev.test", 1080, 2100), (505, 1050))
        for bad in (xml.replace("dev.test", "dev.other"), xml.replace("snapshot", "button")):
            with self.assertRaises(RuntimeError):
                v.card_center(bad, "dev.test", 1080, 2100)

    @patch("time.sleep")
    def test_config_alone_is_insufficient(self, _):
        with TemporaryDirectory() as out:
            lab = v.Lab(args(out=Path(out)))
            lab.sh = lambda cmd: ("home=dev.home/.Main\nuser=0\nrecents=dev.test/.Recents\n"
                                  "binding=connected\nbound_component=com.stock/.Recents\nbound_user=0")
            result = {}
            with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                lab.check(result, "enabled", lab.a.target)
            self.assertEqual(result, dict(home=True, configuration=True, framework=None, systemui=False))

    def test_wrong_target_stopped_before_ticket(self):
        lab = v.Lab(args())
        lab.report["restore_preflight"] = True
        lab.guard = lambda: None
        def shell(cmd):
            self.assertEqual(cmd, v.CTL + " list")
            return "adapter=sample target=com.other/com.other.Recents status=lab-candidate"
        lab.sh = shell
        with self.assertRaisesRegex(RuntimeError, "uniquely match"):
            lab.stage()

    def test_disabled_and_snapshot_attempted_on_failed_gesture(self):
        with TemporaryDirectory() as out:
            lab = v.Lab(args(out=Path(out)))
            events = []
            lab.console = lambda *a: "demo" if a == ("name",) else "1 clean 500M"
            def shell(cmd):
                events.append(cmd)
                if cmd == v.CTL + " list":
                    return "adapter=sample status=lab-candidate target=dev.test/dev.test.Recents"
                if cmd == v.CTL + " stage auto clean":
                    return "staged=dev.test/dev.test.Recents"
                return ""

            lab.sh = shell
            lab.guard = lambda: None
            lab.check = lambda *a: None
            lab.restore = lambda: events.append("restore")
            lab.reboot = lambda: events.append("reboot")

            def trial(phase, expected):
                events.append(phase)
                if phase == "enabled":
                    raise RuntimeError("simulated gesture failure")

            lab.trial = trial
            with self.assertRaisesRegex(RuntimeError, "simulated gesture failure"):
                lab.run()
            self.assertEqual(events.count("restore"), 3)
            stage = events.index(v.CTL + " stage auto clean")
            self.assertIn("test -f " + v.MOD + "/lab.sh", events[stage - 1])
            self.assertIn("'clean' \"$(cat /proc/sys/kernel/random/boot_id)\"", events[stage - 1])
            self.assertTrue(events[stage - 1].endswith("> " + v.MOD + "/lab-ticket"))
            self.assertEqual(events[stage + 1], "test ! -e " + v.MOD + "/lab-ticket")
            self.assertIn("reboot", events[:events.index("enabled")])
            self.assertTrue(events[-5].startswith("touch " + v.MOD + "/disable"))
            self.assertEqual(events[-2:], ["disabled", "restore"])


if __name__ == "__main__":
    unittest.main()
