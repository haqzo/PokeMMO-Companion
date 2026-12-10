# This snippet is appended ONLY to the ephemeral, runner-local GUI QA builds.
# Never import or ship it in ordinary builds. Real native Qt interactions,
# a local signed release fixture transport, and an isolated synthetic profile.

def _packaged_gui_qa(shell):
    import io
    import json
    import os
    import time
    from pathlib import Path
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
    from .. import __version__
    from ..services.appupdate import APPROVED_DOWNLOAD_PREFIXES, RELEASES_URL
    from ..services.update_launch import API

    case = Path(os.environ["COMPANION_PACKAGED_GUI_QA"]).resolve()
    temp = Path(os.environ["RUNNER_TEMP"]).resolve()
    if os.environ.get("GITHUB_ACTIONS") != "true" or not case.is_relative_to(temp):
        raise RuntimeError("GUI fixture is runner-only")
    config = json.loads(case.read_text(encoding="utf-8"))
    evidence = Path(config["evidence"]).resolve()
    packages = Path(config["packages"]).resolve()
    if (not evidence.is_relative_to(temp) or not packages.is_relative_to(temp)
            or shell.ctx.paths.root.resolve() != Path(config["profile"]).resolve()
            or __version__ not in ("0.8.2", "0.9.0")):
        raise RuntimeError("Unexpected GUI fixture paths or version")

    def record(name, value):
        path = evidence / name
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps(value, sort_keys=True, indent=2), encoding="utf-8")
        tmp.replace(path)

    def capture(widget, name):
        if not widget.isVisible() or not widget.grab().save(str(evidence / name)):
            raise RuntimeError("Native widget capture failed")

    state = {"phase": 0, "started": False, "first": False, "cancel": False,
             "second": False, "ready": False, "query": False}
    phases = ("decline_initial", "cancel_preparation", "decline_restart", "accept_restart")
    checks = []
    timer = QTimer(shell.app)
    timer.setInterval(250)
    shell._packaged_gui_timer = timer

    def finish(ok, reason=None):
        timer.stop()
        record("gui-" + __version__ + ".json", {"version": __version__,
               "result": "pass" if ok else "fail", "checks": checks,
               "reason": reason, "qt_platform": shell.app.platformName()})
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QMessageBox):
            dialog.reject()
        shell.quit()

    def fail(reason):
        finish(False, reason)

    def ready(value):
        state["query"] = False
        state["ready"] = (value is True and shell.main.isVisible()
                          and shell.main.view.page().renderProcessPid() > 0
                          and shell.app.platformName() not in ("offscreen", "minimal"))

    if __version__ == "0.8.2":
        # The real checker reads and verifies the actual signed package bytes.
        # Only its network transport is substituted; no signature/health bypass.
        checker = shell.ctx.app_updates
        suffix = "windows-x86_64.zip" if sys.platform == "win32" else "x86_64.AppImage"
        files = {}
        releases = {}
        for version in ("0.8.2", "0.9.0"):
            name = "PokeMMO-Companion-" + version + "-" + suffix
            package = packages / name
            prefix = APPROVED_DOWNLOAD_PREFIXES[0] + "v" + version + "/"
            assets = []
            for label, path in ((name, package), ("SHA256SUMS", package.with_name(name + ".SHA256SUMS")),
                                ("SHA256SUMS.sig", package.with_name(name + ".SHA256SUMS.sig"))):
                files[prefix + label] = path
                assets.append({"name": label, "browser_download_url": prefix + label,
                               "size": path.stat().st_size, "state": "uploaded"})
            releases[version] = {"tag_name": "v" + version, "name": "Signed QA fixture",
                                 "published_at": "2026-01-01", "draft": False,
                                 "prerelease": False, "body": "Runner-local test only", "assets": assets}

        def opener(url, timeout):
            if url == RELEASES_URL:
                return io.BytesIO(json.dumps([releases["0.9.0"], releases["0.8.2"]]).encode())
            if url == API + "v0.8.2":
                if state["phase"] == 1:
                    # Make the real Cancel control exercisable without racing fast local IO.
                    deadline = time.monotonic() + 10
                    while (time.monotonic() < deadline and shell.install_cancel is not None
                           and not shell.install_cancel.is_set()):
                        time.sleep(0.1)
                return io.BytesIO(json.dumps(releases["0.8.2"]).encode())
            return files[url].open("rb")

        checker.opener = opener
        result = checker.check()
        if not result["available"] or not result["download_ready"] or not result["install_supported"]:
            raise RuntimeError("Expected fixture update offer")
        name = result["latest"]["packages"][0]["name"]
        if not checker.download(name, shell.ctx.paths.root / "updates")["verified"]:
            raise RuntimeError("Fixture target download failed")
        checks.append("signed_download_via_real_checker")

    def poll():
        try:
            if not state["ready"]:
                if not state["query"]:
                    state["query"] = True
                    shell.main.view.page().runJavaScript(
                        "Boolean(location.hash === '#/home' && document.querySelector('.home-page')"
                        " && document.querySelector('.home-roamers img')"
                        " && [...document.querySelectorAll('.home-roamers img')].every(i => i.complete && i.naturalWidth > 0))",
                        ready)
                return
            if __version__ == "0.9.0":
                capture(shell.main, "restarted-native-home.png")
                checks.append("new_native_home_loaded")
                finish(True)
                return
            if not (evidence / "old-native-ready.json").exists():
                capture(shell.main, "old-native-home.png")
                record("old-native-ready.json", {"version": __version__, "native": True})
            if not (case.parent / "installation-lock-checked").is_file():
                return
            phase = state["phase"]
            mode = phases[phase]
            if not state["started"]:
                state["started"] = True
                # Schedule separately: the native question runs a nested Qt loop.
                QTimer.singleShot(0, shell.begin_update_install)
                return
            modal = QApplication.activeModalWidget()
            if isinstance(modal, QMessageBox) and modal.isVisible():
                text = modal.text()
                if "Prepare the signed update?" in text and not state["first"]:
                    capture(modal, mode + "-prepare.png")
                    state["first"] = True
                    button = modal.button(QMessageBox.StandardButton.No if phase == 0 else QMessageBox.StandardButton.Yes)
                    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
                elif "Install and restart Companion now?" in text and not state["second"]:
                    if phase not in (2, 3):
                        fail("Unexpected restart question after cancellation")
                        return
                    capture(modal, mode + "-restart.png")
                    state["second"] = True
                    if phase == 3:
                        # Old process exits through production shutdown; only the
                        # newly started target can produce the restart receipt.
                        checks.append("restart_consent_confirmed")
                        record("gui-0.8.2.json", {"version": __version__, "result": "pass",
                               "checks": checks, "qt_platform": shell.app.platformName()})
                        timer.stop()
                    button = modal.button(QMessageBox.StandardButton.Yes if phase == 3 else QMessageBox.StandardButton.No)
                    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
                elif "Prepare the signed update?" not in text and "Install and restart Companion now?" not in text:
                    capture(modal, mode + "-unexpected-dialog.png")
                    fail("Unexpected native warning")
                return
            if phase == 1 and not state["cancel"] and shell.install_progress is not None:
                dialog = shell.install_progress
                if dialog.isVisible():
                    capture(dialog, "cancel-preparation-progress.png")
                    buttons = [b for b in dialog.findChildren(QPushButton) if b.isVisible()]
                    if len(buttons) != 1:
                        fail("Expected one native Cancel button")
                        return
                    state["cancel"] = True
                    QTest.mouseClick(buttons[0], Qt.MouseButton.LeftButton)
                return
            complete = ((phase == 0 and state["first"]) or (phase == 1 and state["cancel"])
                        or (phase == 2 and state["second"]))
            if complete and shell.install_cancel is None:
                helpers = shell.ctx.paths.root / "updates" / "helpers"
                if helpers.exists() and any(helpers.iterdir()):
                    fail("Unused helper directory remained after " + mode)
                    return
                checks.append(mode + "_no_unused_helper")
                state.update(phase=phase + 1, started=False, first=False, cancel=False, second=False)
        except Exception as exc:
            fail(type(exc).__name__)

    timer.timeout.connect(poll)
    shell.main.view.page().renderProcessTerminated.connect(lambda *_: fail("Renderer terminated"))
    timer.start()
    QTimer.singleShot(480000, lambda: fail("Native GUI fixture deadline"))
