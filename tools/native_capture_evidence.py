"""Native audit-only screenshots; never generate or alter the application UI.

On Windows, HWND-based WebEngine grabs have returned cached Home frames
after real navigation. Use the actual composited desktop, cropped to the
visible client, and explicitly reject repeated captures of distinct states.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication


def capture_distinct(window, out: Path, name: str, report: dict, route: str, *,
                     desktop: bool = False):
    """Yield to the native event loop while acquiring actual on-screen pixels.

    Only used by tours whose named screenshots represent distinct states.
    Keep failed visual evidence and do not weaken the scenario assertions.
    """
    windows = QApplication.instance().platformName() == "windows"
    if windows and not desktop:
        window.raise_()
        window.activateWindow()
    yield 1000 if windows else 400
    path = out / (name + ".png")
    captures = report.setdefault("capture_evidence", [])
    for attempt in range(1, 5 if windows else 2):
        screen = window.screen()
        bounds = QRect(window.mapToGlobal(QPoint()), window.size())
        visible = screen.geometry().contains(bounds)
        crop = bounds.intersected(screen.geometry())
        if not window.isVisible() or crop.isEmpty():
            raise RuntimeError("Capture window not visible: " + name)
        if desktop:
            method = "composited desktop"
            pixmap = screen.grabWindow(0)
        elif windows:
            method = "composited desktop client crop"
            origin = screen.geometry().topLeft()
            pixmap = screen.grabWindow(0, crop.x() - origin.x(),
                                       crop.y() - origin.y(), crop.width(), crop.height())
        else:
            method = "native window"
            pixmap = screen.grabWindow(int(window.winId()))
        if pixmap.isNull() or not pixmap.save(str(path)):
            raise RuntimeError("Native capture failed: " + name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        duplicate = next((entry["file"] for entry in captures
                          if entry["sha256"] == digest), None)
        if not windows or not duplicate or attempt == 4:
            entry = {"file": path.name, "route": route, "method": method,
                     "fully_on_screen": visible, "active": window.isActiveWindow(),
                     "bounds": str(bounds), "screen": str(screen.geometry()),
                     "width": pixmap.width(), "height": pixmap.height(),
                     "attempt": attempt, "sha256": digest, "duplicate_of": duplicate}
            captures.append(entry)
            if windows and duplicate:
                raise RuntimeError(f"Stale/identical capture: {name} matches {duplicate}")
            if windows and not desktop and not visible:
                raise RuntimeError("Native client clipped by desktop: " + name)
            return
        yield 600
