"""Runs the shipped guard script against stub Android tools.

Uses mksh, the head unit's shell, when installed; otherwise sh.
"""
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "package/src/guard/safeplex-guard.sh"
SHELL = shutil.which("mksh") or "/bin/sh"


@unittest.skipUnless(Path("/proc/self/stat").exists(), "needs Linux /proc")
class GuardScriptTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="safeplex-guard-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.dir = self.root / "state-dir"
        guard = self.root / "pkg/guard"
        guard.mkdir(parents=True)
        (self.root / "bin").mkdir()
        for name in ("auto.jar", "hcan.jar", "pkg/guard/safeplex-guard.jar"):
            (self.root / name).touch()
        # Every stub guard notes its pid, so none escapes the teardown.
        self.pids = self.root / "pids"
        self.pids.touch()
        self.stub("app_process", f"""case "$*" in
*WifiNotice*) echo "$*" >> "{self.root}/notices"; exit 1 ;;
esac
echo $$ >> "{self.pids}"
exec sleep 60""")
        self.stub("getprop", "echo 19")
        self.stub("am", "exit 0")
        # Records each call; "-C" fails, as when the rule is not there yet.
        self.calls = self.root / "iptables-calls"
        self.calls.touch()
        for name in ("iptables", "ip6tables"):
            self.stub(name, f'echo "{name} $*" >> "{self.calls}"\n[ "$1" != -C ]')
        self.packages = self.root / "packages.list"
        self.packages.write_text("com.other 10001 0 /x\ncom.plexapp.android 10214 0 /y default 3003\n")
        # Wi-Fi is connected and Plex is not running, unless a test says otherwise.
        self.notices = self.root / "notices"
        self.notices.touch()
        self.routes = self.root / "routes"
        self.wifi(True)
        self.procs = self.root / "procs"
        self.procs.mkdir()
        text = SCRIPT.read_text()
        for key, value in {
            "export PATH": f"{self.root}/bin:/usr/bin:/bin",
            "DIR": self.dir,
            "APP_PROCESS": f"{self.root}/bin/app_process",
            "AUTOMOTIVE_JAR": f"{self.root}/auto.jar",
            "HCAN_JAR": f"{self.root}/hcan.jar",
            "PACKAGES": self.packages,
            "ROUTES": self.routes,
            "PROCS": self.procs,
        }.items():
            lines = text.splitlines(True)
            hits = [i for i, line in enumerate(lines) if line.startswith(f"{key}=")]
            self.assertEqual(len(hits), 1, key)
            lines[hits[0]] = f"{key}={value}\n"
            text = "".join(lines)
        self.script = guard / "safeplex-guard.sh"
        self.script.write_text(text)
        self.shells = []
        self.addCleanup(self.kill_all)

    def stub(self, name, body):
        path = self.root / "bin" / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def wifi(self, connected):
        """/proc/net/route, always with a cellular default route."""
        self.routes.write_text(
            "Iface\tDestination\tGateway\nrmnet0\t00000000\t0100000A\n"
            + ("wlan0\t0001A8C0\t00000000\n" if connected else ""))

    def process(self, pid, command, oom_score_adj):
        path = self.procs / str(pid)
        path.mkdir(exist_ok=True)
        (path / "cmdline").write_bytes(command.encode() + b"\0" * 20)
        (path / "oom_score_adj").write_text(f"{oom_score_adj}\n")

    def speed_up(self):
        """Makes the 5 second check run every half second."""
        text = self.script.read_text()
        self.assertEqual(text.count("    sleep 1\n"), 1)
        self.script.write_text(text.replace("    sleep 1\n", "    sleep 0.1\n"))

    def shown(self):
        return self.notices.read_text().splitlines()

    def kill_all(self):
        for shell in self.shells:
            shell.kill()
            shell.wait()
        for pid in self.pids.read_text().split():
            if self.alive(int(pid)):
                os.kill(int(pid), signal.SIGKILL)

    @staticmethod
    def alive(pid):
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            return False
        return stat.rsplit(") ", 1)[1][0] not in "ZX"

    def until(self, check, what):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.02)
        self.fail(f"timed out: {what}")

    def start(self):
        """Starts the service; returns its shell and the guard's pid."""
        before = len(self.pids.read_text().split())
        shell = subprocess.Popen([SHELL, str(self.script)], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        self.shells.append(shell)
        self.until(lambda: len(self.pids.read_text().split()) > before, "guard start")
        return shell, int(self.pids.read_text().split()[-1])

    def recorded(self, pid):
        state = self.dir / "state"
        self.until(lambda: state.is_file() and f"\npid={pid}\n" in state.read_text(), "state")

    def nemesis_stop(self, shell):
        """svc_stop() in NEMESIS: TERM, 200 ms, KILL."""
        shell.terminate()
        time.sleep(0.2)
        shell.kill()
        shell.wait()

    def cleanup(self):
        subprocess.run([SHELL, str(self.script), "cleanup"], check=True, timeout=10)

    def test_uninstall_ends_the_guard(self):
        shell, guard = self.start()
        self.recorded(guard)
        self.nemesis_stop(shell)
        self.assertTrue(self.alive(guard), "a stopped service must not leave Plex unguarded")
        self.cleanup()
        self.until(lambda: not self.alive(guard), "guard ended by cleanup")
        self.assertFalse(self.dir.exists())

    def test_restart_replaces_the_guard(self):
        shell, old = self.start()
        self.recorded(old)
        self.nemesis_stop(shell)
        _, new = self.start()
        self.until(lambda: not self.alive(old), "old guard replaced")
        self.assertTrue(self.alive(new))

    def test_leftovers_never_stop_the_guard(self):
        """Files a power loss cut short, and the lock of 1.2.1."""
        for state in ("", "pid=\n", "boot_id=x\npid=junk\nstarttime=\n"):
            with self.subTest(state=state):
                (self.dir / "lock").mkdir(parents=True, exist_ok=True)
                (self.dir / "lock/pid").write_text("")
                (self.dir / "state").write_text(state)
                shell, guard = self.start()
                self.recorded(guard)
                self.assertIsNone(shell.poll())

    def test_unwritable_state_never_stops_the_guard(self):
        self.dir.write_text("a file where the directory belongs")
        shell, guard = self.start()
        time.sleep(0.5)
        self.assertIsNone(shell.poll())
        self.assertTrue(self.alive(guard))

    def test_plex_is_limited_to_wifi(self):
        self.start()
        for tool in ("iptables", "ip6tables"):
            self.until(lambda: f"{tool} -I OUTPUT -j safeplex_net\n" in self.calls.read_text(), tool)
            rules = [line for line in self.calls.read_text().splitlines()
                     if line.startswith(f"{tool} -A ")][:3]
            self.assertEqual(rules, [
                f"{tool} -A safeplex_net -o lo -j RETURN",
                f"{tool} -A safeplex_net -o wlan0 -j RETURN",
                f"{tool} -A safeplex_net -m owner --uid-owner 10214 -j REJECT"])
        self.cleanup()
        self.assertIn("iptables -X safeplex_net\n", self.calls.read_text())

    def test_firewall_trouble_never_stops_the_guard(self):
        for name in ("iptables", "ip6tables"):
            self.stub(name, "exit 1")
        for packages in ("com.plexapp.android 10214 0 /y\n", "com.plexapp.android junk\n", None):
            with self.subTest(packages=packages):
                self.packages.unlink(missing_ok=True)
                if packages is not None:
                    self.packages.write_text(packages)
                shell, guard = self.start()
                time.sleep(1.5)
                self.assertIsNone(shell.poll())
                self.assertTrue(self.alive(guard))

    def test_notice_when_plex_is_open_without_wifi(self):
        self.speed_up()
        self.wifi(False)
        self.process(50, "/system/bin/other", 0)
        self.process(60, "com.plexapp.android", 0)
        shell, guard = self.start()
        self.until(self.shown, "message")
        self.assertRegex(self.shown()[0], r"dev\.geekd4dlabs\.safeplex\.WifiNotice 60$")
        time.sleep(1.5)
        self.assertEqual(len(self.shown()), 1, "must not repeat at every check")
        self.until(lambda: len(self.shown()) == 2, "reminder")
        # The stub message fails each time; the guard must not care.
        self.assertIsNone(shell.poll())
        self.assertTrue(self.alive(guard))

    def test_notice_follows_wifi(self):
        self.speed_up()
        self.process(60, "com.plexapp.android", 0)
        self.start()
        time.sleep(1.5)
        self.assertEqual(self.shown(), [])
        self.wifi(False)
        self.until(self.shown, "message after Wi-Fi dropped")
        self.wifi(True)
        time.sleep(4)
        self.assertEqual(len(self.shown()), 1, "must stop once Wi-Fi is back")

    def test_no_notice_unless_plex_is_on_screen(self):
        self.speed_up()
        self.wifi(False)
        self.process(60, "com.plexapp.android", 529)
        self.process(61, "com.plexapp.android:background", 0)
        self.process(62, "com.plexapp.android.other", 0)
        (self.procs / "63").mkdir()  # ended between the listing and the read
        self.start()
        time.sleep(2)
        self.assertEqual(self.shown(), [])

    def test_no_notice_if_wifi_is_unknown(self):
        self.speed_up()
        self.routes.unlink()
        self.process(60, "com.plexapp.android", 0)
        self.start()
        time.sleep(2)
        self.assertEqual(self.shown(), [])

    def test_no_notice_while_the_guard_blocks_plex(self):
        """A blocked Plex never lives long enough to be seen twice."""
        self.speed_up()
        self.wifi(False)
        self.start()
        for pid in range(100, 125):
            self.process(pid, "com.plexapp.android", 0)
            time.sleep(0.1)
            shutil.rmtree(self.procs / str(pid))
        self.assertEqual(self.shown(), [])

    def test_reused_pid_is_not_killed(self):
        other = subprocess.Popen(["sleep", "60"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        start = int(Path(f"/proc/{other.pid}/stat").read_text().rsplit(") ", 1)[1].split()[19])
        for boot_id, starttime in ((boot, start + 1), ("earlier-boot", start), (boot, "")):
            with self.subTest(boot_id=boot_id, starttime=starttime):
                self.dir.mkdir(exist_ok=True)
                (self.dir / "state").write_text(
                    f"boot_id={boot_id}\npid={other.pid}\nstarttime={starttime}\n")
                self.cleanup()
                self.assertIsNone(other.poll())


if __name__ == "__main__":
    unittest.main()
