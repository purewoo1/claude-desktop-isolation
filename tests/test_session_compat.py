"""Regressions for Ubuntu 22.04 private D-Bus rules and ibus 1.5.26 engine switching."""
from pathlib import Path
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET

from session import rime_engine_ready

ROOT = Path(__file__).resolve().parents[1]


class TestSessionCompat(unittest.TestCase):
    def test_dbus_session_conf_allows_replies_and_eavesdrop(self):
        tree = ET.parse(ROOT / "share/session.conf")
        policies = tree.findall("./policy[@context='default']")
        self.assertEqual(len(policies), 1)
        allows = [elem.attrib for elem in policies[0].findall("allow")]
        self.assertIn({"send_destination": "*", "eavesdrop": "true"}, allows)
        self.assertIn({"eavesdrop": "true"}, allows)
        self.assertIn({"own": "*"}, allows)

    def test_dbus_run_session_accepts_method_replies(self):
        dbus_run = shutil.which("dbus-run-session")
        dbus_send = shutil.which("dbus-send")
        if not dbus_run or not dbus_send:
            self.skipTest("dbus-run-session or dbus-send not installed")
        result = subprocess.run(
            [
                dbus_run,
                f"--config-file={ROOT / 'share/session.conf'}",
                "--",
                dbus_send,
                "--session",
                "--print-reply",
                "--dest=org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus.GetId",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertNotIn("Rejected receive message", result.stderr)
        self.assertIn("string", result.stdout)

    def test_rime_engine_ready_direct_success(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        self.assertTrue(rime_engine_ready(run=fake_run))
        self.assertEqual(calls, [["/usr/bin/ibus", "engine", "rime"]])

    def test_rime_engine_ready_accepts_ibus_1_5_26_nonzero_after_switch(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd == ["/usr/bin/ibus", "engine", "rime"]:
                return subprocess.CompletedProcess(
                    cmd,
                    1,
                    stdout="",
                    stderr="portal is not running: org.freedesktop.portal.IBus",
                )
            if cmd == ["/usr/bin/ibus", "engine"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="rime\n", stderr="")
            raise AssertionError(f"unexpected command: {cmd}")

        self.assertTrue(rime_engine_ready(run=fake_run))
        self.assertEqual(
            calls,
            [["/usr/bin/ibus", "engine", "rime"], ["/usr/bin/ibus", "engine"]],
        )

    def test_rime_engine_ready_false_when_not_switched(self):
        def fake_run(cmd, **kwargs):
            if cmd == ["/usr/bin/ibus", "engine", "rime"]:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="xkb:us::eng\n", stderr="")

        self.assertFalse(rime_engine_ready(run=fake_run))

    def test_rime_engine_ready_false_when_query_fails(self):
        def fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="not ready")

        self.assertFalse(rime_engine_ready(run=fake_run))


if __name__ == "__main__":
    unittest.main()


class TestBrowserIsolationConfig(unittest.TestCase):
    def test_chrome_managed_policy_enforces_proxy_only(self):
        import json
        from guard import PROXY_PORT

        policy = json.loads((ROOT / "share/chrome-policy.json").read_text(encoding="utf-8"))
        self.assertEqual(policy["ProxyMode"], "fixed_servers")
        self.assertEqual(policy["ProxyServer"], f"http://127.0.0.1:{PROXY_PORT}")
        self.assertIs(policy["QuicAllowed"], False)
        self.assertEqual(policy["DnsOverHttpsMode"], "off")
        self.assertEqual(policy["WebRtcIPHandling"], "disable_non_proxied_udp")
        self.assertEqual(policy["BrowserSignin"], 0)
        self.assertIs(policy["SyncDisabled"], True)

    def test_guard_mounts_chrome_policy_and_xdg_open(self):
        source = (ROOT / "guard.py").read_text(encoding="utf-8")
        self.assertIn("/etc/opt/chrome/policies/managed/claude-browser.json", source)
        self.assertIn("/usr/bin/xdg-open", source)
