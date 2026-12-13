"""Development-only owner launcher end-to-end smoke on an isolated Linux X11 runner."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request

def run():
    source = Path(__file__).resolve().parents[1]
    expected = (source / "docs/roadmap/owner-test-candidate.txt").read_text().strip()
    with tempfile.TemporaryDirectory(prefix="companion-owner-smoke-") as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        workspace = root / "workspace"
        env = dict(os.environ, HOME=str(home), COMPANION_DEV_WORKSPACE=str(workspace))
        subprocess.run(["bash", str(source / "scripts/owner-test.sh"), "--install"],
                       env=env, check=True, timeout=30)
        launcher = home / ".local/bin/pokemmo-companion-dev"
        assert launcher.is_file()
        assert (home / ".local/share/applications/pokemmo-companion-dev.desktop").is_file()
        subprocess.run([str(launcher), "--prepare"], env=env, check=True, timeout=300)
        assert (workspace / "prepared").read_text().strip() == expected
        profile = workspace / "profile"
        for cycle in (1, 2):
            # No debugging ports or external account credentials. Do not print instance.json.
            log = root / f"launch-{cycle}.log"
            with log.open("w") as stream:
                proc = subprocess.Popen([str(launcher), "--offline"], env=env, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    deadline = time.monotonic() + 60
                    window = None
                    while time.monotonic() < deadline:
                        if proc.poll() is not None:
                            raise RuntimeError(f"Launcher exited early: {proc.returncode}")
                        try:
                            info = json.loads((profile / "instance.json").read_text())
                            lines = subprocess.check_output(["wmctrl", "-lp"], text=True).splitlines()
                            window = next((line.split()[0] for line in lines if line.split()[2] == str(info["pid"]) and "PokeMMO Companion" in line), None)
                            if window:
                                request = urllib.request.Request(info["url"].rstrip("/") + "/api/bootstrap", headers={"X-Companion-Token": info["token"]})
                                with urllib.request.urlopen(request, timeout=3) as response:
                                    json.load(response)
                                break
                        except (OSError, ValueError, KeyError):
                            window = None
                        time.sleep(.5)
                    else:
                        raise RuntimeError("No matching native window and responding backend")
                    assert window
                    assert (profile / "companion.sqlite3").is_file()
                    # Closing the main window is not a quit when the workspace
                    # remains visible (or close-to-tray is enabled). Exercise the
                    # same explicit local shell command as the UI instead.
                    quit_request = urllib.request.Request(
                        info["url"].rstrip("/") + "/api/shell/command",
                        data=json.dumps({"action": "quit"}).encode("utf-8"),
                        headers={"X-Companion-Token": info["token"], "Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(quit_request, timeout=5) as response:
                        assert response.status == 200
                        json.load(response)
                    assert proc.wait(timeout=45) == 0
                    assert (workspace / "last-clean-exit").read_text().strip() == expected
                    print(f"Native owner launcher cycle {cycle} passed: exact pinned candidate, window, backend and clean exit.", flush=True)
                finally:
                    if proc.poll() is None:
                        import signal
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.wait(timeout=10)
        assert (profile / "companion.sqlite3").is_file()
        assert not (home / ".local/share/pokemmo-companion/companion.sqlite3").exists()
        print("Owner launcher smoke passed twice in the isolated workspace.")

if __name__ == "__main__":
    run()
