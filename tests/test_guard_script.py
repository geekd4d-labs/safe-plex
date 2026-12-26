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
        self.stub("app_process", f'echo $$ >> "{self.pids}"\nexec sleep 60')
        self.stub("getprop", "echo 19")
        self.stub("am", "exit 0")
        text = SCRIPT.read_text()
        for key, value in {
            "export PATH": f"{self.root}/bin:/usr/bin:/bin",
            "DIR": self.dir,
            "APP_PROCESS": f"{self.root}/bin/app_process",
            "AUTOMOTIVE_JAR": f"{self.root}/auto.jar",
            "HCAN_JAR": f"{self.root}/hcan.jar",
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
