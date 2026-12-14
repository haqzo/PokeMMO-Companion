"""Run existing native qualification workloads and retain original desktop recordings.
Synthetic profiles only. Suite success is not a claim of exhaustive product coverage.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "regression": [
        ("hub", "hub_native_check.py", [], {}),
        ("market-phenomena", "beta_market_phenomena_check.py", [], {}),
        ("events-widget", "native_surface_audit.py", [], {"PMC_FULL_SHOWCASE": "0", "PMC_FIXED_PANELS_ONLY": "1", "PMC_EVENT_WIDGET_ONLY": "1"}),
    ],
    "surfaces": [
        ("all-surfaces", "native_surface_audit.py", [],
         {"PMC_FULL_SHOWCASE": "1", "PMC_STAGE4_WIDGET_ACTIONS": "0"}),
    ],
    "widgets": [
        ("independent-widgets", "native_surface_audit.py", [],
         {"PMC_FULL_SHOWCASE": "0", "PMC_STAGE4_WIDGET_ACTIONS": "1"}),
        ("workspace", "native_workspace_check.py", [],
         {"PMC_REQUIRE_NATIVE_POINTER": "1"} if sys.platform != "win32" else {}),
    ],
    # Separate orientations in coordinated CI. Each shard retains every tool
    # and every original preference/action assertion for its orientation.
    # The workspace scenario runs once per OS, not once per shard.
    "widgets-horizontal": [
        ("independent-widgets-horizontal", "native_surface_audit.py", [],
         {"PMC_FULL_SHOWCASE": "0", "PMC_STAGE4_WIDGET_ACTIONS": "1", "PMC_AUDIT_WIDGET_ORIENTATION": "horizontal"}),
        ("workspace", "native_workspace_check.py", [],
         {"PMC_REQUIRE_NATIVE_POINTER": "1"} if sys.platform != "win32" else {}),
    ],
    "widgets-vertical": [
        ("independent-widgets-vertical", "native_surface_audit.py", [],
         {"PMC_FULL_SHOWCASE": "0", "PMC_STAGE4_WIDGET_ACTIONS": "1", "PMC_AUDIT_WIDGET_ORIENTATION": "vertical"}),
    ],
    "connected-only": [("connected", "native_connected_check.py", [], {})],
    "domains": [
        ("library-storyline", "native_library_storyline_check.py", [], {}),
        ("qol-items", "native_qol_check.py", ["items"], {}),
        ("qol-tools", "native_qol_check.py", ["tools"], {}),
        ("gameplay", "native_gameplay_check.py", [], {}),
        ("connected", "native_connected_check.py", [], {}),
    ],
}


def run_workload(name, script, args, extra, out, env):
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    env = {**env, **extra, "PMC_RECORD_EPOCH": str(time.time())}
    video = folder / "desktop.mp4"
    source = (["-f", "gdigrab", "-framerate", "12", "-i", "desktop"]
              if sys.platform == "win32" else
              ["-f", "x11grab", "-framerate", "12", "-video_size", "1600x1000",
               "-i", os.environ["DISPLAY"]])
    command = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-y", *source,
               "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)]
    result = {"workload": name, "script": script, "status": "FAIL",
              "native_exit": None, "recording": "FAIL", "report": None}
    print(f"::group::{name} — native desktop", flush=True)
    with (folder / "recording.log").open("wb") as recording_log:
        recorder = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=recording_log,
                                    stderr=subprocess.STDOUT, cwd=ROOT, env=env)
        try:
            time.sleep(2)
            if recorder.poll() is not None:
                raise RuntimeError("Desktop recorder exited before native workload")
            with (folder / "native.log").open("w", encoding="utf-8") as log:
                proc = subprocess.Popen([sys.executable, "-X", "faulthandler", "-u",
                    str(ROOT / "tools" / script), str(folder), *args], cwd=ROOT, env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    encoding="utf-8", errors="replace", bufsize=1)
                def tee():
                    for line in proc.stdout:
                        log.write(line)
                        log.flush()
                        print(line, end="", flush=True)
                worker = threading.Thread(target=tee, daemon=True)
                worker.start()
                try:
                    result["native_exit"] = proc.wait(timeout=6600 if name == "all-surfaces" else 3300)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    result["error"] = "Native workload timeout"
                finally:
                    worker.join(timeout=10)
        except Exception as exc:
            result["error"] = repr(exc)
        finally:
            if recorder.poll() is None:
                try:
                    recorder.stdin.write(b"q\n")
                    recorder.stdin.flush()
                    recorder.wait(timeout=45)
                except (OSError, subprocess.TimeoutExpired):
                    recorder.kill()
                    recorder.wait()
            result["recorder_exit"] = recorder.returncode
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,nb_frames,duration", "-of", "json", str(video)],
            capture_output=True, text=True, check=True, timeout=30)
        stream = json.loads(probe.stdout)["streams"][0]
        if (result["recorder_exit"] == 0 and int(stream.get("nb_frames", "0")) >= 12
                and int(stream["width"]) >= 1024 and int(stream["height"]) >= 768
                and float(stream["duration"]) >= 1):
            frames = []
            for fraction in (0.25, 0.5, 0.75):
                frame = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(float(stream["duration"]) * fraction),
                    "-i", str(video), "-frames:v", "1", "-vf", "scale=160:100", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                    capture_output=True, check=True, timeout=30).stdout
                if len(frame) == 48000 and len(set(frame)) > 8:
                    frames.append(hashlib.sha256(frame).hexdigest())
            result["recording_sample_hashes"] = frames
            if len(set(frames)) >= 2:
                result["recording"] = "PASS"
        result["video_stream"] = stream
    except Exception as exc:
        result["video_error"] = repr(exc)
    reports = sorted(folder.rglob("report.json"))
    if reports:
        report = json.loads(reports[0].read_text(encoding="utf-8"))
        result["report"] = str(reports[0].relative_to(out))
        result["native_report_status"] = report.get("status")
    if result["native_exit"] == 0 and result.get("native_report_status") == "passed" and result["recording"] == "PASS":
        result["status"] = "PASS"
    print(json.dumps(result, ensure_ascii=False), flush=True)
    print("::endgroup::", flush=True)
    return result


def write_inventory(out, metadata, results):
    # The existing assertions are grouped by scenarios. Do not equate
    # discovered controls or screenshot presence with tested behavior.
    with (out / "audit-inventory.csv").open("w", newline="", encoding="utf-8") as fp:
        fields = ["commit", "platform", "suite", "surface", "kind", "control_or_action",
                  "status", "observed", "evidence"]
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        def add(surface, kind, control, status, observed, evidence):
            writer.writerow(dict(commit=metadata["commit"], platform=metadata["platform"],
                suite=metadata["suite"], surface=surface, kind=kind,
                control_or_action=control, status=status, observed=observed, evidence=evidence))
        for item in results:
            name = item["workload"]
            add(name, "workload", item["script"], item["status"],
                json.dumps(item, ensure_ascii=False), item.get("report") or name + "/native.log")
            if not item.get("report"):
                continue
            report = json.loads((out / item["report"]).read_text(encoding="utf-8"))
            for check in report.get("checks", []):
                add(name, "checkpoint", str(check), "PASS" if item["status"] == "PASS" else "NOT_RUN",
                    "Completed native checkpoint; failed workload requires review" if item["status"] != "PASS" else
                    "Native workload assertions completed", item["report"])
            for case in report.get("cases", []):
                surface = case.get("name", name)
                actions = case.get("actions", [])
                outcome = case.get("status")
                for action in actions:
                    add(surface, "asserted scenario", str(action), "PASS" if outcome == "passed" else "NOT_RUN",
                        "Recorded by native scenario; review original assertions", item["report"])
                if outcome != "passed":
                    add(surface, "case", surface, "FAIL", str(case.get("error", case.get("failures", outcome))), item["report"])
                for limit in case.get("coverage_limits", []):
                    add(surface, "coverage limit", str(limit), "NOT_RUN", "Explicit remaining coverage gap", item["report"])
                for gate in case.get("gated", []):
                    add(surface, "gate", str(gate), "BLOCKED", "Requires separate fixture or actual OS behavior", item["report"])
                for control in case.get("controls", []):
                    add(surface, "control inventory", control.get("label") or control.get("id") or control.get("tag"),
                        "NOT_RUN", json.dumps(control, ensure_ascii=False),
                        item["report"] + "; individual assertion mapping still required")
            runtime = out / name / "runtime-controls.jsonl"
            if runtime.is_file():
                seen = set()
                for line in runtime.open(encoding="utf-8"):
                    snapshot = json.loads(line)
                    for control in snapshot["controls"]:
                        identity = (snapshot["route"], json.dumps(control, sort_keys=True, ensure_ascii=False))
                        if identity in seen:
                            continue
                        seen.add(identity)
                        add(snapshot["route"], "runtime state control", control.get("label") or control.get("id") or control.get("tag"),
                            "NOT_RUN", identity[1], name + "/" + snapshot["capture"])
        add("Phenomena", "production gate", "Authorized hosted HTTPS relay and live embed/image validation",
            "BLOCKED", "Synthetic native QA is not production relay qualification", "Maintainer deployment and authorized real-source validation required")
        add("desktop", "production gate", "Actual user KDE Wayland/multi-monitor or consumer Windows desktop",
            "BLOCKED", "Hosted CI native desktop is not an owner workstation", "Owner review / applicable native environment required")


def main():
    suite, target = sys.argv[1:]
    out = Path(target).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if suite not in SUITES:
        raise SystemExit("Unknown suite")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("FFmpeg and FFprobe required for original native video")
    from PySide6 import __version__ as qt_version
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if os.getenv("GITHUB_SHA") and os.environ["GITHUB_SHA"] != sha:
        raise SystemExit("Candidate SHA mismatch")
    metadata = {"commit": sha, "tree": subprocess.check_output(["git","rev-parse","HEAD^{tree}"],
        cwd=ROOT, text=True).strip(), "platform": platform.platform(), "suite": suite,
        "qt": qt_version, "python": sys.version, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "coverage": "Native scenario results and control inventory; unresolved individual controls remain NOT_RUN."}
    env = {**os.environ, "PYTHONUTF8": "1", "COMPANION_NO_SPAWN": "1",
           "PMC_FULL_PRODUCT_AUDIT": "1", "PMC_STAGE4_SCREENSHOTS": "1",
           "PMC_REAL_ALPHAPEDIA": "0", "PMC_AUDIT_VIDEO": "1",
           "QT_QPA_PLATFORM": "windows" if sys.platform == "win32" else "xcb",
           "PMC_FULL_SHOWCASE": "0", "PMC_STAGE4_WIDGET_ACTIONS": "0"}
    results = []
    for name, script, args, extra in SUITES[suite]:
        try:
            results.append(run_workload(name, script, args, extra, out, env))
        except Exception as exc:
            results.append({"workload": name, "script": script, "status": "FAIL",
                            "error": repr(exc), "report": None})
        (out / "suite-report.json").write_text(json.dumps({**metadata, "results": results}, indent=2), encoding="utf-8")
    write_inventory(out, metadata, results)
    with (out / "SHA256SUMS").open("w", encoding="utf-8") as fp:
        for path in sorted(out.rglob("*")):
            if path.is_file() and path.name != "SHA256SUMS":
                with path.open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").hexdigest()
                fp.write(f"{digest}  {path.relative_to(out).as_posix()}\n")
    if any(item["status"] != "PASS" for item in results):
        raise SystemExit("One or more native workloads or original recordings failed")


if __name__ == "__main__":
    main()
