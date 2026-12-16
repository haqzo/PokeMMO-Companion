"""Native window shell: PySide6 + QtWebEngine hosting the same local UI.

Only window-management lives here (main window, frameless popouts, custom
toasts, tray, OS notifications). All data and logic stay in the backend so the
browser fallback behaves the same.

Platform honesty (docs/design/00, research phase-3/07):
  * On native Wayland, compositors decide window position and usually ignore
    "always on top"; capabilities are reported as unavailable instead of faked.
    The launcher defaults to XWayland on KDE so pinning and placement work.
  * Toasts never take keyboard focus (WindowDoesNotAcceptFocus +
    WA_ShowWithoutActivating) and only cover their own small rectangle.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import sys
import time
import threading
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QGuiApplication, QIcon, QPixmap
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QProgressDialog, QSizeGrip, QSlider, QSystemTrayIcon, QToolButton, QVBoxLayout,
                               QWidget, QWidgetAction)

from .. import APP_NAME, __version__
from ..config import UI_DIR, BUNDLED_DATA_DIR
from .hover_art import resolve_hover_art
from ..localization import native_text
from ..data.window_presets import clamp, target_size
from ..services.external_links import open_external_url

log = logging.getLogger("companion.qt")

TOOL_TITLES = {"storyline": "Storyline", "pokedex": "Pokédex", "reports": "Alpha & Swarm reports",
               "typechart": "Type matchups", "breeding": "Breeding", "legendaries": "Legendaries",
               "phenomena": "Phenomena", "cave": "Altering Cave", "natures": "Natures", "notes": "Notes", "items": "Item Library",
               "showcase": "Showcase", "customguide": "My guide", "locations": "Locations", "timers": "Timers", "box": "My Box",
               "calculator": "Calculator", "events": "Event Hub", "market": "Market Hub"}

QSS = """
QWidget#bar { background: rgba(30, 36, 55, 242); border-top-left-radius: 10px; border-top-right-radius: 10px;
              border: 1px solid #4f525d; border-bottom: 1px solid #2b2d3b; }
QLabel#title { color: #ebecf1; font-weight: 600; padding-left: 6px; }
QToolButton { color: #b6b9c4; background: transparent; border: 1px solid transparent; border-radius: 5px;
              padding: 2px 6px; min-width: 22px; min-height: 22px; }
QToolButton:hover { background: #30344a; color: #ffffff; }
QToolButton:checked { background: #2c2f44; border-color: #4f525d; color: #ffffff; }
QToolButton::menu-indicator { image: none; width: 0; }
QMenu { background: #161924; color: #ebecf1; border: 1px solid #4f525d; padding: 4px; }
QMenu::item { padding: 5px 18px; border-radius: 4px; }
QMenu::item:selected { background: #30344a; }
QFrame#toast { background: rgba(22, 25, 36, 250); border: 1px solid #4f525d; border-radius: 10px; }
QFrame#toast[test="true"] { border-color: #4fb3b8; }
QLabel#tkind { color: #e8b04b; font-size: 10px; font-weight: 700; letter-spacing: 1px; }
QFrame#toast[kind="alpha"] QLabel#tkind { color: #e7a3a8; }
QFrame#toast[kind="swarm"] QLabel#tkind { color: #92d2c5; }
QLabel#tkind[test="true"] { color: #4fb3b8; }
QLabel#ttitle { color: #ebecf1; font-weight: 600; }
QLabel#tline { color: #b6b9c4; }
QLabel#tmeta { color: #8d909b; font-size: 11px; }
QPushButton { background: #383a48; color: #ebecf1; border: 1px solid #2b2d3b; border-radius: 5px; padding: 3px 10px; }
QPushButton:hover { background: #42455a; }
QSlider::groove:horizontal { height: 4px; background: #0b0c13; border-radius: 2px; }
QSlider::handle:horizontal { background: #eef1f4; width: 12px; margin: -5px 0; border-radius: 6px; }
"""


def _settings_set(ctx, values: dict) -> None:
    try:
        clean = ctx.settings.update(values)
        ctx.bus.publish("settings", clean, origin="qt-shell")
    except Exception:  # pragma: no cover
        log.exception("could not save settings %s", values)


# ----------------------------------------------------------------- web pages
class CompanionPage(QWebEnginePage):
    """Keeps navigation inside the local UI; external links open in the system browser."""

    def __init__(self, profile, parent, base: str, open_external):
        super().__init__(profile, parent)
        self._base = base
        self._open_external = open_external

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802 (Qt API)
        if url.toString().startswith(self._base) or url.scheme() in ("data", "blob", "about"):
            return True
        if is_main_frame and url.scheme() in ("http", "https"):
            self._open_external(url)
        return False

    def createWindow(self, _type):  # noqa: N802 - target=_blank → external browser
        return _ExternalOpener(self.profile(), self, self._open_external)


class _ExternalOpener(QWebEnginePage):
    def __init__(self, profile, parent, open_external):
        super().__init__(profile, parent)
        self._open_external = open_external

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802 (Qt API)
        if url.toString() == "about:blank":
            return True
        if is_main_frame:
            if url.scheme() in ("http", "https"):
                self._open_external(url)
            self.deleteLater()
        return False


def _make_view(shell, url: str, transparent: bool) -> QWebEngineView:
    view = QWebEngineView()
    page = CompanionPage(shell.profile, view, shell.server.base_url, shell.open_external)
    if transparent:
        page.setBackgroundColor(Qt.transparent)
    # A genuine native view uses the shell's single existing event subscription.
    # Browser pages retain EventSource; never infer native support from a URL flag.
    bridge = QWebEngineScript()
    bridge.setName("companion-native-event-bridge")
    bridge.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    bridge.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    bridge.setRunsOnSubFrames(False)
    bridge.setSourceCode("window.__companionNativeEventBridge = true;")
    page.scripts().insert(bridge)
    view.setPage(page)
    view.setContextMenuPolicy(Qt.NoContextMenu)
    view.load(QUrl(url))
    return view


# --------------------------------------------------------------------- toast
class Toast(QWidget):
    def __init__(self, shell: "QtShell", payload: dict):
        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
        super().__init__(None, flags)
        self.shell, self.payload = shell, payload
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setFocusPolicy(Qt.NoFocus)
        frame = QFrame(self)
        frame.setObjectName("toast")
        test = "true" if payload.get("is_test") else "false"
        frame.setProperty("test", test)
        frame.setProperty("kind", payload.get("kind", "other"))
        compact = payload.get("style") == "compact"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        row = QHBoxLayout(frame)
        row.setContentsMargins(10, 7, 8, 7) if compact else row.setContentsMargins(12, 10, 10, 10)
        icon = self.report_icon = QLabel()
        icon.setFixedSize(40, 40)
        pix = self._icon(payload.get("species_icon"))
        if pix is not None:
            icon.setPixmap(pix)
        row.addWidget(icon, 0, Qt.AlignTop)
        icon.setVisible(pix is not None and payload.get("art", True))
        col = QVBoxLayout()
        col.setSpacing(2)
        kind = QLabel(shell.tr_ui("TEST · NOT A REAL REPORT") if payload.get("is_test") else shell.tr_ui(str(payload.get("kind", "report")).upper()))
        kind.setObjectName("tkind")
        kind.setProperty("test", test)
        title = QLabel(payload.get("compact_title") or payload.get("title", "") if compact else payload.get("title", ""))
        title.setObjectName("ttitle")
        title.setWordWrap(True)
        title.setTextFormat(Qt.PlainText)
        line = QLabel(payload.get("compact_line") or payload.get("line", "") if compact else payload.get("line", ""))
        line.setObjectName("tline")
        line.setWordWrap(True)
        line.setTextFormat(Qt.PlainText)
        meta = QLabel(payload.get("meta") or shell.tr_ui("Reported {time}").format(time=_rel(payload.get("reported"), shell.tr_ui)))
        meta.setObjectName("tmeta")
        btns = QHBoxLayout()
        open_b = QPushButton(payload.get("open_label") or shell.tr_ui("Open in Live"))
        open_b.setFocusPolicy(Qt.NoFocus)
        open_b.clicked.connect(self._open)
        btns.addWidget(open_b)
        btns.addStretch(1)
        for w in (kind, title, line, meta):
            col.addWidget(w)
        col.addLayout(btns)
        row.addLayout(col, 1)
        close = QToolButton()
        close.setText("✕")
        close.setAccessibleName(shell.tr_ui("Dismiss notification"))
        close.setToolTip(shell.tr_ui("Dismiss notification"))
        close.setFocusPolicy(Qt.NoFocus)
        close.clicked.connect(self.close)
        row.addWidget(close, 0, Qt.AlignTop)
        self.setFixedWidth(320 if compact else 380)
        self.setWindowOpacity(max(0.6, min(1.0, (payload.get("opacity") or 94) / 100)))
        QTimer.singleShot(int(max(3, min(60, payload.get("duration") or 8)) * 1000), self.close)

    def _icon(self, url: str | None):
        path = resolve_hover_art(url,library_root=self.shell.ctx.sprite_library.root,
                                 private_root=self.shell.ctx.paths.assets_dir,item_root=BUNDLED_DATA_DIR/"item-icons")
        if not path:
            return None
        pix = QPixmap(str(path))
        return pix.scaled(QSize(40, 40), Qt.KeepAspectRatio, Qt.FastTransformation) if not pix.isNull() else None

    def _open(self):
        route = self.payload.get("route")
        self.shell.navigate_main(route if isinstance(route, str) and route.startswith("#/") else f"#/live/reports/{self.payload.get('id')}")
        self.close()

    def closeEvent(self, e):  # noqa: N802
        if self in self.shell.toasts:
            self.shell.toasts.remove(self)
        self.shell.layout_toasts()
        super().closeEvent(e)


def _rel(iso: str | None, tr) -> str:
    if not iso:
        return tr("at an unknown time")
    try:
        from datetime import datetime, timezone
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        s = (datetime.now(timezone.utc) - t).total_seconds()
        if s < 60:
            return tr("just now")
        if s < 3600:
            return tr("{count} min ago").format(count=int(s // 60))
        if s < 86400:
            return tr("{count} h ago").format(count=int(s // 3600))
        return t.strftime("%Y-%m-%d")
    except ValueError:
        return iso


# ---------------------------------------------------------------- main window
def _ui_zoom(settings) -> float:
    """Interface scale for the main window (Settings › Layout & scaling). Qt's zoom factor works in CSS pixels on top
    of the desktop's own scaling, so the two multiply once — the page never sees a second device-pixel ratio."""
    try:
        return max(0.75, min(1.5, int(settings.get("appearance.ui_scale") or 100) / 100))
    except (TypeError, ValueError):
        return 1.0


class MainWindow(QMainWindow):
    def __init__(self, shell: "QtShell"):
        super().__init__()
        self.shell = shell
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        icon_path = UI_DIR / "img" / "pokeball.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        route = shell.ctx.settings.get("app.last_route") if shell.ctx.settings.get("app.restore_last_page") else "#/home"
        self.view = _make_view(shell, shell.server.url(route or "#/home"), transparent=False)
        self.setCentralWidget(self.view)
        self.apply_ui_scale()
        self.view.loadFinished.connect(lambda _ok: self.apply_ui_scale())   # Qt can drop the factor on reload
        self.setMinimumSize(800, 560)
        g = shell.ctx.settings.get("window.main.geometry") or {}
        w, h = int(g.get("w", 1180)), int(g.get("h", 780))
        primary = QGuiApplication.primaryScreen()
        if primary is not None:                      # never bigger than the screen it opens on
            av = primary.availableGeometry()
            w, h = min(w, av.width()), min(h, av.height())
        self.resize(w, h)
        if shell.caps["position"] and "x" in g and "y" in g:
            from .geometry import fit_window
            screens = [(s.availableGeometry().x(), s.availableGeometry().y(), s.availableGeometry().width(), s.availableGeometry().height())
                       for s in QGuiApplication.screens()]
            x, y, w, h = fit_window((int(g["x"]), int(g["y"]), int(g.get("w", w)), int(g.get("h", h))), screens)
            self.setGeometry(x, y, w, h)
        self._hint_shown = False

    def apply_ui_scale(self) -> None:
        z = _ui_zoom(self.shell.ctx.settings)
        if abs(self.view.zoomFactor() - z) > 0.001:
            self.view.setZoomFactor(z)

    def save_geometry(self) -> None:
        g = {"w": self.width(), "h": self.height()}
        if self.shell.caps["position"]:
            g.update(x=self.x(), y=self.y())
        _settings_set(self.shell.ctx, {"window.main.geometry": g})

    def closeEvent(self, e):  # noqa: N802
        self.save_geometry()
        if self.shell.workspace is not None and self.shell.workspace.isVisible() and not self.shell.quitting:
            e.ignore()
            self.hide()
            return
        if self.shell.ctx.settings.get("app.close_behavior") == "tray" and self.shell.tray is not None and not self.shell.quitting:
            e.ignore()
            self.hide()
            if not self._hint_shown:
                self.shell.tray.showMessage(APP_NAME, self.shell.tr_ui("Still running in the tray (popouts and alerts stay active). "
                                            "Use the tray menu → Quit to exit."), QSystemTrayIcon.MessageIcon.Information, 5000)
                self._hint_shown = True
            return
        e.accept()
        self.shell.quit()


# ----------------------------------------------------------------- the shell
class QtShell:
    def __init__(self, ctx, server, app: QApplication):
        self.ctx, self.server, self.app = ctx, server, app
        self.popouts: dict[str, object] = {}  # docked tool views, not top-level windows
        self.workspace = None
        self.toasts: list[Toast] = []
        self.quitting = False
        self.update_dialog = None
        self.install_progress = None
        self.install_cancel = None
        platform = QGuiApplication.platformName()
        wayland = platform.startswith("wayland")
        tray_ok = QSystemTrayIcon.isSystemTrayAvailable()
        self.caps = {
            "native_windows": True, "platform": platform, "pin": not wayland, "position": not wayland,
            "window_opacity": not wayland, "toast_window": True, "toast_position": not wayland, "tray": tray_ok,
            "qt": __import__("PySide6").__version__,
            "notes": [n for n in [
                "Native Wayland: the compositor controls window position and stacking, so Pin and position "
                "restore are disabled. Relaunch with ./run.sh --xwayland (or Settings › Window backend) to enable them."
                if wayland else None,
                "Pin keeps a popout above normal windows. Exclusive-fullscreen games may still cover it — "
                "use windowed/borderless PokeMMO." if not wayland else None,
                None if tray_ok else "No system tray found: closing the main window quits the Companion.",
            ] if n]}
        ctx.shell.attach(self.caps)
        self.profile = QWebEngineProfile(app)  # off-the-record: state lives in the backend
        self.profile.downloadRequested.connect(self._download)
        self.tray = self._make_tray() if tray_ok else None
        if self.tray is not None:
            ctx.notifier.shell_backend = self._queue_os_notification
        ctx.live.toast_backend = self._queue_toast
        ctx.timers.toast_backend = self._queue_toast
        self.main = MainWindow(self)
        self.sid, self.events = ctx.bus.subscribe()
        self.timer = QTimer()
        self.timer.timeout.connect(self._pump)
        self.timer.start(50)
        QTimer.singleShot(1400, self.offer_app_update)

    def offer_app_update(self):
        # Never restore a hidden main window just to interrupt gameplay. A visible
        # workspace can own the same one-per-session native notification.
        if self.quitting or self.update_dialog is not None:
            return
        parent = self.main if self.main.isVisible() and not self.main.isMinimized() else self.workspace
        if parent is None or not parent.isVisible() or parent.isMinimized():
            return
        status = self.ctx.app_updates.claim_prompt()
        if status is None:
            return
        dialog = QMessageBox(parent)
        dialog.setObjectName("app-update-prompt")
        dialog.setWindowTitle(APP_NAME)
        dialog.setIcon(QMessageBox.Icon.Information)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(self.tr_ui("A new Companion update is available"))
        dialog.setInformativeText(self.tr_ui("Installed version") + ": " + status["current"] + "\n" +
                                  self.tr_ui("Available version") + ": " + status["latest"]["version"])
        view = dialog.addButton(self.tr_ui("Review update"), QMessageBox.ButtonRole.AcceptRole)
        later = dialog.addButton(self.tr_ui("Later"), QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(view)
        dialog.setEscapeButton(later)
        self.update_dialog = dialog
        def closed(_result):
            self.update_dialog = None
            if dialog.clickedButton() is view and not self.quitting:
                self.navigate_main("#/settings/updates")
            dialog.deleteLater()
        dialog.finished.connect(closed)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.show()

    def begin_update_install(self):
        from ..services.update_launch import install_supported, prepare_launch, discard_unstarted_launch
        from ..services.install_guard import packaged_location
        if self.quitting or self.install_cancel is not None or not install_supported():
            return
        status = self.ctx.app_updates.status()
        if (not status.get("available") or not status.get("download_ready")
                or (status.get("download") or {}).get("state") != "verified"):
            QMessageBox.warning(self.main, APP_NAME, self.tr_ui("Download the verified package for the selected release first."))
            return
        versions = (self.tr_ui("Installed version") + ": " + status["current"] + "\n" +
                    self.tr_ui("Available version") + ": " + status["latest"]["version"])
        answer = QMessageBox.question(self.main, APP_NAME,
            self.tr_ui("Prepare the signed update? Companion may download the current release for recovery. Nothing is installed until you confirm restart.") + "\n\n" + versions,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        cancel = threading.Event()
        self.install_cancel = cancel
        dialog = QProgressDialog(self.tr_ui("Preparing verified update…"), self.tr_ui("Cancel"), 0, 0, self.main)
        dialog.setWindowTitle(APP_NAME)
        dialog.setObjectName("app-update-preparation")
        dialog.setMinimumWidth(420)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.canceled.connect(cancel.set)
        self.install_progress = dialog
        dialog.show()
        def worker():
            try:
                plan = prepare_launch(self.ctx.app_updates, self.ctx.paths.root, packaged_location(),
                    "windows" if sys.platform == "win32" else "linux", cancel,
                    lambda got, total: self.ctx.shell.queue.put({"action": "_update_install_progress", "bytes": got, "total": total}))
                if cancel.is_set():
                    discard_unstarted_launch(self.ctx.paths.root, plan)
                    plan = None
                self.ctx.shell.queue.put({"action": "_update_install_ready", "plan": plan})
            except Exception:
                if not cancel.is_set():
                    log.exception("Verified update preparation failed")
                self.ctx.shell.queue.put({"action": "_update_install_ready", "plan": None})
        threading.Thread(target=worker, name="update-helper-prepare", daemon=True).start()

    def finish_update_install(self, plan):
        from ..services.update_launch import discard_unstarted_launch

        def discard():
            if plan and not discard_unstarted_launch(self.ctx.paths.root, plan):
                log.warning("Unused update helper could not be removed; retained for review")

        cancel, dialog = self.install_cancel, self.install_progress
        self.install_cancel = self.install_progress = None
        if dialog is not None:
            dialog.hide()
            dialog.deleteLater()
        if self.quitting or cancel is None or cancel.is_set():
            discard()
            return
        if not plan:
            QMessageBox.warning(self.main, APP_NAME,
                self.tr_ui("Update preparation failed. Your installation is unchanged. You can use the verified package and manual release instructions."))
            return
        status = self.ctx.app_updates.status()
        if status["channel"] != plan["channel"] or (status.get("latest") or {}).get("version") != plan["target"]:
            discard()
            QMessageBox.warning(self.main, APP_NAME, self.tr_ui("The selected release changed. Review the update again. Your installation is unchanged."))
            return
        versions = (self.tr_ui("Installed version") + ": " + status["current"] + "\n" +
                    self.tr_ui("Available version") + ": " + plan["target"])
        answer = QMessageBox.question(self.main, APP_NAME,
            self.tr_ui("Install and restart Companion now? Your current package and database will be backed up. PokeMMO will not be closed.") + "\n\n" + versions,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes or self.quitting:
            discard()
            return
        from ..services.update_coordinator import start_detached
        try:
            start_detached(plan["argv"], Path(plan["argv"][0]).parent)
        except OSError:
            discard()
            QMessageBox.warning(self.main, APP_NAME,
                self.tr_ui("Could not start the update helper. Your installation is unchanged."))
            return
        self.quit()

    # ---------------------------------------------------------- threading
    def _queue_toast(self, payload: dict) -> bool:
        self.ctx.shell.queue.put({"action": "_toast", "payload": payload})
        return True

    def _queue_os_notification(self, title: str, body: str) -> bool:
        self.ctx.shell.queue.put({"action": "_os_notify", "title": title, "body": body})
        return True

    def _pump(self) -> None:
        for _ in range(20):
            try:
                cmd = self.ctx.shell.queue.get_nowait()
            except queue.Empty:
                break
            try:
                self.handle(cmd)
            except Exception:  # pragma: no cover
                log.exception("shell command failed: %s", cmd)
        events = []
        for _ in range(50):
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                break
            events.append(ev)
            if ev.get("topic") == "app_update" and (ev.get("data") or {}).get("version"):
                self.offer_app_update()
            if ev.get("topic") == "live.phenomena.thumbnail":
                self._thumbnail(ev["data"]["mid"])
            if ev.get("topic") == "settings":
                data = ev.get("data") or {}
                keys = set(data)
                # Reset/restore events may lack individual keys. Otherwise only
                # update native controls whose actual preferences changed.
                full_refresh = not keys or "reset" in keys
                language_changed = full_refresh or "app.language" in keys
                if self.tray is not None and language_changed:
                    for action, label in self._tray_labels:
                        action.setText(self.tr_ui(label))
                if self.workspace is not None:
                    if full_refresh or any(k.startswith("window.workspace.") and k not in ("window.workspace.geometry","window.workspace.layout","window.workspace.pages") for k in keys) or any(k.startswith("window.") and k.endswith(".panel_size") for k in keys) or keys.intersection({"appearance.ui_scale","appearance.text_scale","appearance.theme","appearance.high_contrast","appearance.reduced_motion"}):
                        self.workspace.apply_prefs()
                    elif self.workspace.separate:
                        for tool, pane in self.popouts.items():
                            if f"window.{tool}.window_opacity" in keys:
                                self.workspace.apply_floating_pin(pane)
                    if language_changed:
                        self.workspace.refresh_language()
                if full_refresh or "appearance.ui_scale" in keys:
                    self.main.apply_ui_scale()
        if events and not self.quitting:
            # Deliver the same bus payloads, in order, to each actual native
            # view. One JS call per view per pump, no HTTP SSE connection per
            # widget. Closed pages are removed from popouts by the workspace.
            script = "window.__companionReceiveEvents?.(" + json.dumps(events) + ");"
            views = [self.main.view]
            if self.workspace is not None:
                views.append(self.workspace.toolbar)
            views.extend(p.view for p in list(self.popouts.values()))
            for view in views:
                try:
                    view.page().runJavaScript(script)
                except RuntimeError:
                    log.debug("Native event recipient was closed")

    def open_external(self, url: QUrl) -> None:
        def failed():
            self.ctx.bus.publish("external.open_failed")

        if not open_external_url(url.toString(QUrl.FullyEncoded),
                                 desktop_open=lambda address: QDesktopServices.openUrl(QUrl(address)),
                                 on_failure=failed):
            failed()

    def tr_ui(self, source: str) -> str:
        return native_text(source, self.ctx.settings.get("app.language"))

    # ----------------------------------------------------------- commands
    def handle(self, cmd: dict) -> None:
        a = cmd.get("action")
        tool = cmd.get("tool")
        if a == "open_popout" and tool in TOOL_TITLES:
            self.open_popout(tool, cmd.get("mode") or self.ctx.settings.get(f"window.{tool}.mode"), cmd.get("hash") or "")
        elif a == "close_popout" and tool in self.popouts:
            self.popouts[tool].close()
        elif a == "raise_popout" and tool in self.popouts:
            p = self.popouts[tool]
            self.open_popout(tool,p.mode,"")
        elif a == "toggle_popout" and tool in TOOL_TITLES:
            p = self.popouts.get(tool)
            if p is not None and p.isVisible() and self.workspace is not None and not self.workspace.collapsed:
                p.close()
            else:
                self.open_popout(tool, self.ctx.settings.get(f"window.{tool}.mode"), cmd.get("hash") or "")
        elif a == "workspace_preview" and tool in ("timers","events","legendaries","cave","reports"):
            self.ensure_workspace().show_preview(tool)
        elif a == "workspace_content_size" and self.workspace is not None:
            self.workspace.content_size_hint(tool, cmd.get("fit_id"))
        elif a == "workspace_hover_label" and self.workspace is not None:
            self.workspace.show_hover_label(tool,cmd.get("rect"),cmd.get("report_label"),cmd.get("report_art"),cmd.get("photo_id"))
        elif a == "workspace_toolbar_layout" and self.workspace is not None:
            self.workspace._drag_timer.start(50)
        elif a == "open_workspace":
            self.ensure_workspace().show()
            self.workspace.raise_()
            self.workspace.publish()
        elif a in ("workspace_menu","workspace_controls","workspace_active","workspace_collapse","workspace_pages","workspace_page_add"):
            w=self.ensure_workspace()
            if a=="workspace_menu": w.menu()
            elif a=="workspace_controls": w.menu(controls=True)
            elif a=="workspace_active": w.active_menu()
            elif a=="workspace_pages": w.pages_menu()
            elif a=="workspace_page_add": w.add_page()
            else: w.toggle()
        elif a == "open_url":
            from ..services.bookmarks import BookmarkError, normalize_url
            try:
                url = normalize_url(cmd.get("url", ""))
            except BookmarkError:
                return
            self.open_external(QUrl(url))
        elif a == "minimize" and tool in self.popouts:
            if self.workspace is not None:
                self.workspace.collapse()
        elif a in ("focus_main", "navigate_main"):
            self.navigate_main(cmd.get("route"))
        elif a == "pick_folder":
            path = QFileDialog.getExistingDirectory(self.main, self.tr_ui("Choose folder"), str(Path.home() / "Documents"))
            self.ctx.bus.publish("shell.folder", {"purpose": cmd.get("purpose"), "path": path or None})
        elif a == "pick_file":
            path, _ = QFileDialog.getOpenFileName(self.main, self.tr_ui("Choose your ROM file (opened read-only)"), str(Path.home()),
                                                  self.tr_ui("Game Boy Advance / Nintendo DS ROMs") + " (*.gba *.nds);;" + self.tr_ui("All files") + " (*)")
            self.ctx.bus.publish("shell.file", {"purpose": cmd.get("purpose"), "path": path or None})
        elif a == "prepare_app_install":
            self.begin_update_install()
        elif a == "_update_install_progress":
            if self.install_progress is not None:
                got, total = max(0, cmd.get("bytes", 0)), max(0, cmd.get("total", 0))
                amount = f"{got / 1048576:.1f} MB"
                if total:
                    amount += f" / {total / 1048576:.1f} MB ({min(100, got * 100 // total)}%)"
                # This percentage is the recovery transfer, not the entire preparation.
                self.install_progress.setLabelText(self.tr_ui("Downloading recovery package…") + "\n" + amount)
        elif a == "_update_install_ready":
            self.finish_update_install(cmd.get("plan"))
        elif a == "open_update_folder":
            # User-initiated local directory only; never execute downloaded code.
            folder = self.ctx.paths.root / "updates"
            if folder.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder.resolve())))
        elif a == "minimize_main":
            if self.tray is not None and self.ctx.settings.get("app.close_behavior") == "tray":
                self.main.hide()
            else:
                self.main.showMinimized()
        elif a == "pick_launcher":
            filt = "PokeMMO (PokeMMO.exe *.exe *.lnk *.bat *.cmd)" if sys.platform.startswith("win") else self.tr_ui("PokeMMO launcher") + " (*.sh PokeMMO*);;" + self.tr_ui("All files") + " (*)"
            path, _ = QFileDialog.getOpenFileName(self.main, self.tr_ui("Choose the PokeMMO launcher"), str(Path.home()), filt)
            self.ctx.bus.publish("shell.file", {"purpose": cmd.get("purpose") or "launcher", "path": path or None})
        elif a == "quit":
            self.quit()
        elif a == "_toast":
            self.show_toast(cmd["payload"])
        elif a == "_os_notify" and self.tray is not None:
            self.tray.showMessage(cmd["title"], cmd["body"], QSystemTrayIcon.MessageIcon.Information, 8000)

    def ensure_workspace(self):
        if self.workspace is None:
            from .workspace import Workspace
            self.workspace=Workspace(self)
        return self.workspace

    def open_popout(self, tool: str, mode: str, hash_: str):
        if tool not in TOOL_TITLES:
            raise ValueError("Unknown workspace tool")
        return self.ensure_workspace().open_tool(tool,mode,hash_)

    def navigate_main(self, route: str | None) -> None:
        self.main.showNormal()
        self.main.raise_()
        self.main.activateWindow()
        QTimer.singleShot(300, self.offer_app_update)
        if route and route.startswith("#/"):
            self.main.view.page().runJavaScript(f"location.hash = {json.dumps(route)};")

    # -------------------------------------------------------------- toasts
    def show_toast(self, payload: dict) -> None:
        kind = payload.get("report_kind") or payload.get("kind")
        if (kind in ("alpha", "swarm", "phenomena") and
                self.ctx.settings.get("notify.live_presentation") == "workspace" and
                self.workspace is not None and self.workspace.show_live_alert(payload)):
            return
        t = Toast(self, payload)
        self.toasts.append(t)
        while len(self.toasts) > 4:  # stack limit; remove first so the loop never depends on closeEvent timing
            self.toasts.pop(0).close()
        t.adjustSize()
        self.layout_toasts()
        t.show()

    def _thumbnail(self, mid):
        rid = "phenomena-" + mid
        icons = [t.report_icon for t in self.toasts if t.payload.get("id")==rid and t.payload.get("art")]
        if self.workspace:
            alert = self.workspace._alert_payload or {}
            if alert.get("id")==rid and alert.get("art"):
                icons.append(self.workspace.alert_art)
        if not icons:
            return
        photo = self.ctx.live.phenomena.picture(mid, cached_only=True)
        pix = QPixmap()
        if photo and pix.loadFromData(photo[2],"PNG"):
            for icon in icons:
                icon.setPixmap(pix.scaled(icon.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
                icon.show()
            self.layout_toasts()

    def layout_toasts(self) -> None:
        if not self.toasts:
            return
        p = self.toasts[-1].payload
        corner = p.get("corner") or "top-right"
        screen = QGuiApplication.primaryScreen()
        target = self.workspace if p.get("screen") == "workspace" and self.workspace is not None and self.workspace.isVisible() else self.main if p.get("screen") in ("workspace", "main-window") and self.main.isVisible() else None
        if target is not None and target.windowHandle() is not None:
            screen = target.windowHandle().screen() or screen
        area: QRect = screen.availableGeometry()
        margin, gap = 16, 8
        y_cursor = area.top() + margin if corner.startswith("top") else area.bottom() - margin
        for t in reversed(self.toasts):
            t.adjustSize()
            w, h = t.width(), t.height()
            x = area.left() + margin if corner.endswith("left") else area.right() - margin - w
            if corner.startswith("top"):
                y = y_cursor
                y_cursor += h + gap
            else:
                y = y_cursor - h
                y_cursor -= h + gap
            t.move(x, y)

    # ---------------------------------------------------------------- tray
    def _make_tray(self) -> QSystemTrayIcon:
        icon = self.main_icon()
        tray = QSystemTrayIcon(icon, self.app)
        tray.setToolTip(f"{APP_NAME} {__version__}")
        menu = QMenu()
        show = QAction(self.tr_ui("Show Companion"), menu)
        show.triggered.connect(lambda: self.navigate_main(None))
        story = QAction(self.tr_ui("Open workspace"), menu)
        story.triggered.connect(lambda: self.handle({"action":"open_workspace"}))
        quit_a = QAction(self.tr_ui("Quit (stops alerts)"), menu)
        quit_a.triggered.connect(self.quit)
        for a in (show, story):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(quit_a)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.navigate_main(None) if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        self._tray_menu = menu
        self._tray_labels = [(show, "Show Companion"), (story, "Open workspace"), (quit_a, "Quit (stops alerts)")]
        return tray

    @staticmethod
    def main_icon() -> QIcon:
        p = UI_DIR / "img" / "pokeball.svg"
        icon = QIcon(str(p)) if p.exists() else QIcon()
        if icon.isNull():
            pix = QPixmap(32, 32)
            pix.fill(Qt.darkRed)
            icon = QIcon(pix)
        return icon

    # ------------------------------------------------------------ downloads
    def _download(self, req) -> None:
        name = req.downloadFileName() or "pokemmo-companion-export.json"
        target, _ = QFileDialog.getSaveFileName(self.main, self.tr_ui("Save file"), str(Path.home() / name), "JSON (*.json);;" + self.tr_ui("All files") + " (*)")
        if not target:
            req.cancel()
            return
        req.setDownloadDirectory(str(Path(target).parent))
        req.setDownloadFileName(Path(target).name)
        req.accept()

    # ----------------------------------------------------------------- quit
    def recover_windows(self) -> None:
        """After a monitor was removed or a resolution changed: move any window whose title bar is no longer on a
        screen back onto the nearest one, and shrink it to fit. Uses the pure helper in shell/geometry.py."""
        from .geometry import fit_window
        screens = [(s.availableGeometry().x(), s.availableGeometry().y(), s.availableGeometry().width(), s.availableGeometry().height())
                   for s in QGuiApplication.screens()]
        if not screens or not self.caps["position"]:
            return
        for w in [self.main, self.workspace, *(p for p in self.popouts.values() if p.isFloating())]:
            if w is None or not w.isVisible():
                continue
            g = w.geometry()
            x, y, ww, hh = fit_window((g.x(), g.y(), g.width(), g.height()), screens)
            if (x, y, ww, hh) != (g.x(), g.y(), g.width(), g.height()):
                w.setGeometry(x, y, ww, hh)

    def quit(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        if self.install_cancel is not None:
            self.install_cancel.set()
        if self.install_progress is not None:
            self.install_progress.hide()
        if self.update_dialog is not None:
            self.update_dialog.close()
        try:
            self.main.save_geometry()
            if self.workspace is not None:
                self.workspace.save_layout()
            _settings_set(self.ctx, {"window.open_popouts": list(self.popouts)})
        except Exception:  # pragma: no cover
            pass
        for p in list(self.popouts.values()):
            p.close()
        if self.workspace is not None:
            self.workspace.hide()
        for t in list(self.toasts):
            t.close()
        if self.tray is not None:
            self.tray.hide()
        self.ctx.bus.unsubscribe(self.sid)
        self.app.quit()


def run_qt(ctx, server, spike: bool = False, qpa: str | None = None, minimized: bool = False) -> int:
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qt_args = [sys.argv[0], "-platform", qpa] if qpa else sys.argv[:1]
    app = QApplication.instance() or QApplication(qt_args)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("pokemmo-companion")
    app.setQuitOnLastWindowClosed(False)  # explicit quit semantics (tray/quit policy)
    app.setStyleSheet(QSS)
    shell = QtShell(ctx, server, app)
    log.info("Native shell: Qt platform=%s caps=%s", shell.caps["platform"], shell.caps)
    start_hidden = (minimized or ctx.settings.get("app.start_minimized")) and shell.tray is not None
    # Both surfaces belong to one Companion; legacy startup modes no longer
    # select which surface exists. An explicit minimized launch still wins.
    if start_hidden:
        log.info("Started minimised to the tray")
    elif minimized or ctx.settings.get("app.start_minimized"):
        shell.main.showMinimized()
    else:
        shell.main.show()
        shell.ensure_workspace().show()
    if ctx.settings.get("app.restore_popouts") and not (minimized or ctx.settings.get("app.start_minimized")):
        def restore_workspace():
            if ctx.settings.get("window.workspace.pages") or ctx.settings.get("window.workspace.layout"):
                shell.ensure_workspace().restore_tools()
                shell.workspace.show()
            else:
                for tool in ctx.settings.get("window.open_popouts") or []:
                    if tool in TOOL_TITLES:
                        shell.open_popout(tool,ctx.settings.get(f"window.{tool}.mode"),"")
        QTimer.singleShot(400,restore_workspace)
    # monitors added/removed or resolution changes: bring every window back onto a screen
    app.screenRemoved.connect(lambda _s: QTimer.singleShot(300, shell.recover_windows))
    app.screenAdded.connect(lambda _s: QTimer.singleShot(300, shell.recover_windows))
    for s in app.screens():
        s.availableGeometryChanged.connect(lambda _g: QTimer.singleShot(300, shell.recover_windows))
    ctx.start_background()
    if spike:
        QTimer.singleShot(1500, lambda: _spike(shell))
    code = app.exec()
    server.stop()
    ctx.shutdown()
    return code


def _spike(shell: QtShell) -> None:
    """Feasibility test: opens a pinned popout, a TEST toast + OS notification, then writes a report."""
    ctx = shell.ctx
    report: dict = {"app": __version__, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "caps": shell.caps,
                    "env": {k: os.environ.get(k) for k in ("XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "WAYLAND_DISPLAY",
                                                           "DISPLAY", "QT_QPA_PLATFORM")},
                    "screens": [{"name": s.name(), "geometry": [s.geometry().x(), s.geometry().y(), s.geometry().width(),
                                                                s.geometry().height()], "dpr": s.devicePixelRatio()}
                                for s in QGuiApplication.screens()], "checks": {}}
    shell.open_popout("storyline", "standard", "")
    pop = shell.workspace
    if shell.caps["pin"]:
        pop.setWindowFlag(Qt.WindowStaysOnTopHint,True)
        pop.show()
    target = QPoint(80, 80)
    pop.move(target)

    def finish() -> None:
        report["checks"]["popout_visible"] = pop.isVisible()
        report["checks"]["popout_stays_on_top_flag"] = bool(pop.windowFlags() & Qt.WindowStaysOnTopHint)
        report["checks"]["popout_moved_to_requested_xy"] = (pop.x(), pop.y()) == (target.x(), target.y())
        report["checks"]["popout_pos"] = [pop.x(), pop.y()]
        if shell.caps["window_opacity"]:
            pop.setWindowOpacity(0.85)
            report["checks"]["window_opacity_after_set"] = round(pop.windowOpacity(), 2)
        test = ctx.live.create_test("alpha")
        report["checks"]["test_delivery"] = test.get("delivery")
        QTimer.singleShot(900, lambda: write(report))

    def write(report: dict) -> None:
        report["checks"]["toast_windows_open"] = len(shell.toasts)
        report["checks"]["toast_has_focus"] = any(t.isActiveWindow() for t in shell.toasts)
        out = ctx.paths.root / "spike-report.json"
        out.write_text(json.dumps(report, indent=1), encoding="utf-8")
        print("\n=== PokeMMO Companion window feasibility spike ===")
        print(json.dumps(report, indent=1))
        print(f"\nReport saved to {out}")
        print("Now check by eye: (1) the Storyline popout stays above other windows when pinned, "
              "(2) the TEST toast appeared in the chosen corner without taking keyboard focus, "
              "(3) a desktop notification appeared. Close the main window to finish.\n")
    QTimer.singleShot(1200, finish)
