"""Native workspace with independently resizable panels and connected compatibility."""
from __future__ import annotations

import base64
import json
import re
import copy
import uuid
from datetime import datetime, timezone
from time import monotonic

from PySide6.QtCore import QByteArray, QPoint, Qt, QTimer, QUrl, QSize, QVariantAnimation, QEasingCurve, QRectF, QRect, QEvent
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap, QPainterPath, QRegion, QPainter, QPen, QColor, QLinearGradient, QBrush
from PySide6.QtWidgets import QDockWidget, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QSizePolicy, QWidget, QVBoxLayout, QToolButton, QInputDialog, QMessageBox, QToolTip

from .qt_shell import TOOL_TITLES, _make_view, _settings_set, _ui_zoom
from .geometry import fit_window, anchored_tool, hover_label_rect, resize_panel_rect
from .hover_art import resolve_hover_art_list
from ..config import BUNDLED_DATA_DIR
from PySide6.QtGui import QImageReader
from ..data.window_presets import workspace_size, fixed_panel_size
from ..services.themes import catalog as theme_catalog

# Intrinsic-flow tools only; large grids/editors keep their scrollable viewport.
FIT_SELECTORS = {"timers": ".tm-wrap", "calculator": ".calc", "events": ".eventhub-compact", "legendaries": ".ws-roamer-widget", "cave": ".ws-cave-widget"}
FIT_LIMITS = {"timers": 520, "calculator": 640, "events": 440, "legendaries": 420, "cave": 360}
WIDGET_STACKS = {"timers", "events", "legendaries", "cave"}
PREVIEW_TOOLS = {"timers", "events", "legendaries", "cave", "reports"}


class ClockDragSurface(QWidget):
    """Invisible, local drag target; no application-level event filter."""
    def __init__(self, workspace):
        super().__init__(workspace.toolbar)
        self.workspace = workspace
        self.offset = None
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip(workspace.shell.tr_ui("Move workspace"))

    def event(self,e):
        if e.type()==QEvent.ToolTip:
            # Native drag overlay intercepts the web tooltip. Read the actual clock on demand.
            point=e.globalPos()
            def show(title):
                if isinstance(title,str) and title and self.isVisible() and self.rect().contains(self.mapFromGlobal(QCursor.pos())):
                    QToolTip.showText(point,title,self)
            self.workspace.toolbar.page().runJavaScript("document.querySelector('.ws-clock')?.title || ''",show)
            return True
        return super().event(e)

    def wheelEvent(self,e):
        if self.workspace.vertical_toolbar():
            delta=e.pixelDelta().y() or e.angleDelta().y()
            self.workspace.toolbar.page().runJavaScript("document.querySelector('.ws-bar')?.scrollBy(0,"+str(-delta)+")")
            e.accept()
        else:super().wheelEvent(e)

    def mousePressEvent(self, e):
        w = self.workspace
        if e.button() == Qt.LeftButton and not w.pref("locked"):
            # Same pointer-offset behavior as independent widgets on X11 and
            # Windows. Wayland keeps compositor-managed system movement.
            if w.shell.caps["position"]:
                self.offset = e.globalPosition().toPoint() - w.pos()
            else:
                handle = w.windowHandle()
                if handle is not None:handle.startSystemMove()
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.offset is not None and e.buttons() & Qt.LeftButton and not self.workspace.pref("locked"):
            self.workspace.move(e.globalPosition().toPoint() - self.offset)
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self.offset = None
        super().mouseReleaseEvent(e)


class GlassEdge(QWidget):
    """Lightweight specular edge; no screen capture, blur or input interception."""
    def __init__(self, workspace, target=None):
        super().__init__(target if target is not None else workspace)
        self.workspace = workspace
        self.target = target
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, event):
        w = self.workspace
        if not w.glass_enabled():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if r.width() <= 0 or r.height() <= 0:
            return
        radius = (self.target.panel_radius() if self.target is not None else w.shape_radius()) if w.pref("rounded") and w.shell.caps["position"] else 0
        edge = QPainterPath()
        edge.addRoundedRect(r, max(0, radius-1), max(0, radius-1))
        gradient = QLinearGradient(r.topLeft(), r.bottomRight())
        gradient.setColorAt(0, QColor(255,255,255,78))
        gradient.setColorAt(.28, QColor(255,255,255,26))
        gradient.setColorAt(.76, QColor(255,255,255,10))
        gradient.setColorAt(1, QColor(255,255,255,40))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QBrush(gradient),1.0))
        painter.drawPath(edge)


class HoverLabel(QLabel):
    """Paint a passive tooltip; only this label may scroll long text."""
    def __init__(self, *args):
        super().__init__(*args)
        self.scroll_enabled = False
        self.art = []
        self.art_size = 30
        self.phenomenon = False
        self.scroll_start = 0.0
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setInterval(33)
        self.scroll_timer.timeout.connect(self.update)

    def set_art(self, images, size=30):
        self.art_size=max(18,min(48,int(size)))
        self.art=[]
        for path in images:
            reader=QImageReader(str(path))
            dimensions=reader.size()
            if not dimensions.isValid() or max(dimensions.width(),dimensions.height())>1024:
                continue
            image=reader.read()
            if not image.isNull():
                self.art.append(QPixmap.fromImage(image).scaled(QSize(self.art_size,self.art_size),Qt.KeepAspectRatio,Qt.FastTransformation))
        self.update()

    def art_width(self):
        return sum(max(self.art_size,pix.width())+4 for pix in self.art)

    def configure_scroll(self, enabled):
        self.scroll_enabled = bool(enabled)
        self.scroll_start = monotonic()
        if self.scroll_enabled:
            self.scroll_timer.start()
        else:
            self.scroll_timer.stop()
        self.update()

    def hideEvent(self, event):
        self.scroll_timer.stop()
        super().hideEvent(event)

    def set_colors(self, surface, text, border, high_contrast, rounded):
        self.fill = QColor(surface)
        self.fill.setAlpha(255 if high_contrast else 238)
        self.ink = QColor(text)
        self.outline = QColor(border)
        self.radius = 5 if rounded else 0
        self.update()

    def paintEvent(self, event):
        # A QSS background alone is unreliable with WA_TranslucentBackground.
        # Keep a tiny shadow inside the window bounds; no extra child windows,
        # compositor blur, or effect on the launcher itself.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -3, -3)
        if r.width() <= 0 or r.height() <= 0:
            return
        radius = min(self.radius, r.width()/2, r.height()/2)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 65))
        painter.drawRoundedRect(r.translated(1, 2), radius, radius)
        painter.setBrush(self.fill)
        painter.setPen(QPen(self.outline, 1))
        painter.drawRoundedRect(r, radius, radius)
        art_x=r.x()+8
        for pix in self.art:
            slot=max(self.art_size,pix.width())
            if art_x+slot>r.right()-8:break
            painter.drawPixmap(round(art_x+(slot-pix.width())/2),round(r.center().y()-pix.height()/2),pix)
            art_x+=slot+4
        text_rect = r.adjusted(8+self.art_width(), 0, -8, 0)
        if text_rect.width() > 0:
            painter.setFont(self.font())
            painter.setPen(self.ink)
            metrics = self.fontMetrics()
            if self.phenomenon:
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap, self.text())
                return
            distance = max(0, metrics.horizontalAdvance(self.text()) - text_rect.width())
            if self.scroll_enabled and distance > 1:
                travel = distance / 38.0
                phase = (monotonic() - self.scroll_start) % (2 * travel + 2.4)
                offset = min(distance, max(0, (phase - 1.2) * 38.0,)) if phase < travel + 2.4 else max(0, distance - (phase - travel - 2.4) * 38.0)
                painter.save()
                painter.setClipRect(text_rect)
                full_rect = QRectF(text_rect.x() - offset, text_rect.y(), metrics.horizontalAdvance(self.text()) + 2, text_rect.height())
                painter.drawText(full_rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine, self.text())
                painter.restore()
            else:
                painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine,
                                 metrics.elidedText(self.text(), Qt.ElideRight, int(text_rect.width())))


class ActivityLabel(QLabel):
    """Keep long provider text legible in a narrow, user-sized workspace."""
    def __init__(self):
        super().__init__()
        self.full_text = ""
        self.setTextFormat(Qt.PlainText)

    def set_activity_text(self, text):
        self.full_text = str(text)
        self.setToolTip(self.full_text)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self.full_text, Qt.ElideRight, max(0, self.contentsRect().width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()


class WidgetDragSurface(QWidget):
    """Move a widget independently; never move or resize its launcher."""
    def __init__(self,pane):
        super().__init__(pane)
        self.pane=pane
        self.offset=None
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setCursor(Qt.SizeAllCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.translate()
        self.hide()

    def translate(self):
        tr = self.pane.workspace.shell.tr_ui
        self.setAccessibleName(tr("Move widget"))
        self.setToolTip(tr("Drag to move; right-click to return to toolbar"))

    def mousePressEvent(self,e):
        p=self.pane
        w=p.workspace
        if e.button()==Qt.LeftButton and w.separate and not w.pref("locked"):
            if w.shell.caps["position"]:
                self.offset=e.globalPosition().toPoint()-p.pos()
            else:
                handle=p.windowHandle()
                if handle is not None:handle.startSystemMove()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if self.offset is not None and e.buttons() & Qt.LeftButton and not self.pane.workspace.pref("locked"):
            self.pane.move(e.globalPosition().toPoint()-self.offset)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self,e):
        self.offset=None
        self.pane.workspace.schedule_save()
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self,e):
        w=self.pane.workspace
        if w.separate and not w.pref("locked") and w.shell.caps["position"]:
            menu=QMenu(self)
            menu.addAction(w.shell.tr_ui("Return widget to toolbar"),lambda:w.reanchor_widget(self.pane))
            menu.exec(e.globalPos())
            menu.deleteLater()

    def keyPressEvent(self,e):
        w=self.pane.workspace
        if not w.separate or w.pref("locked") or not w.shell.caps["position"]:
            return super().keyPressEvent(e)
        if e.key() in (Qt.Key_Return,Qt.Key_Enter):
            w.reanchor_widget(self.pane);e.accept();return
        delta={Qt.Key_Left:QPoint(-12,0),Qt.Key_Right:QPoint(12,0),
               Qt.Key_Up:QPoint(0,-12),Qt.Key_Down:QPoint(0,12)}.get(e.key())
        if delta is not None:
            self.pane.move(self.pane.pos()+delta);e.accept();return
        super().keyPressEvent(e)


class WidgetResizeSurface(QWidget):
    """Narrow native input target at a panel edge; no global event filter."""

    def __init__(self, pane, name, edges, cursor):
        super().__init__(pane)
        self.pane, self.edges = pane, edges
        self.setObjectName("panel-resize-" + name)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(cursor)
        self.origin = None
        self.hide()

    def paintEvent(self, e):
        # A nonzero alpha lets Windows layered windows receive edge input
        # even where a stacked widget has no visible content.
        if self.pane.tool in WIDGET_STACKS:
            painter = QPainter(self)
            painter.fillRect(self.rect(), QColor(0, 0, 0, 2))

    def mousePressEvent(self, e):
        p = self.pane
        w = p.workspace
        if e.button() != Qt.LeftButton or not w.separate or w.pref("locked"):
            return super().mousePressEvent(e)
        if w.shell.caps["position"]:
            g = p.geometry()
            self.origin = ((g.x(), g.y(), g.width(), g.height()), e.globalPosition().toPoint())
        else:
            # Native Wayland must let the compositor resize the window.
            flags = [flag for on, flag in zip(self.edges, (Qt.LeftEdge, Qt.TopEdge,
                                                          Qt.RightEdge, Qt.BottomEdge)) if on]
            edges = flags[0]
            for flag in flags[1:]:
                edges |= flag
            handle = p.windowHandle()
            if handle is not None:
                handle.startSystemResize(edges)
        e.accept()

    def mouseMoveEvent(self, e):
        p = self.pane
        if (self.origin is not None and e.buttons() & Qt.LeftButton
                and p.workspace.separate and not p.workspace.pref("locked")):
            initial, start = self.origin
            delta = e.globalPosition().toPoint() - start
            p.setGeometry(*resize_panel_rect(initial, (delta.x(), delta.y()), self.edges,
                                             (p.minimumWidth(), p.minimumHeight()),
                                             (p.maximumWidth(), p.maximumHeight())))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.origin is not None:
            self.origin = None
            self.pane.flush_panel_size()
            e.accept()
            return
        super().mouseReleaseEvent(e)


class ToolPane(QDockWidget):
    def __init__(self, workspace, tool, mode, route):
        super().__init__(workspace.shell.tr_ui(TOOL_TITLES[tool]), workspace)
        self.workspace, self.tool = workspace, tool
        self.saved_route = route if isinstance(route,str) and route.startswith("#/") else "#/"
        self.mode = mode if mode in ("compact", "standard", "expanded") else "standard"
        self.setObjectName("workspace-tool-" + tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAllowedAreas(Qt.AllDockWidgetAreas)
        self.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable)
        url = workspace.shell.server.url(route or "#/", popout=tool, mode=self.mode)
        self.fit_id = uuid.uuid4().hex
        self.floating_geometry = None
        self.panel_size_key = None
        self.panel_locked = None
        self._applying_panel_size = False
        self.panel_resize_timer = QTimer(self)
        self.panel_resize_timer.setSingleShot(True)
        self.panel_resize_timer.timeout.connect(self.remember_panel_size)
        self.widget_mask_timer = QTimer(self)
        self.widget_mask_timer.setSingleShot(True)
        self.widget_mask_timer.timeout.connect(self.update_widget_mask)
        url = url.replace("&popout=", "&workspace_panel=1&workspace_fit_id="+self.fit_id+"&popout=", 1)
        self.view = _make_view(workspace.shell, url, transparent=True)
        self.view.setMinimumSize(140, 100)
        self.setWidget(self.view)
        self.drag_handle=WidgetDragSurface(self)
        self.panel_edge=GlassEdge(workspace,self)
        self.panel_edge.hide()
        edges = {
            "left": ((True, False, False, False), Qt.SizeHorCursor),
            "top": ((False, True, False, False), Qt.SizeVerCursor),
            "right": ((False, False, True, False), Qt.SizeHorCursor),
            "bottom": ((False, False, False, True), Qt.SizeVerCursor),
            "top-left": ((True, True, False, False), Qt.SizeFDiagCursor),
            "top-right": ((False, True, True, False), Qt.SizeBDiagCursor),
            "bottom-left": ((True, False, False, True), Qt.SizeBDiagCursor),
            "bottom-right": ((False, False, True, True), Qt.SizeFDiagCursor),
        }
        self.resize_surfaces = {name: WidgetResizeSurface(self, name, sides, cursor)
                                for name, (sides, cursor) in edges.items()}
        self.view.titleChanged.connect(self.update_title)
        self.topLevelChanged.connect(self.prevent_float)
        self.dockLocationChanged.connect(lambda *_: workspace.schedule_save())
        self.view.urlChanged.connect(self.remember_route)

    def update_resize_surfaces(self):
        """Reserve a thin perimeter; interior transparent gaps remain click-through."""
        enabled = self.workspace.separate and self.isFloating() and not self.workspace.pref("locked")
        width, height = self.width(), self.height()
        edge, corner = 6, 10
        rects = {
            "left": (0, corner, edge, max(0, height-2*corner)),
            "right": (width-edge, corner, edge, max(0, height-2*corner)),
            "top": (corner, 0, max(0, width-2*corner), edge),
            "bottom": (corner, height-edge, max(0, width-2*corner), edge),
            "top-left": (0, 0, corner, corner),
            "top-right": (width-corner, 0, corner, corner),
            "bottom-left": (0, height-corner, corner, corner),
            "bottom-right": (width-corner, height-corner, corner, corner),
        }
        region = QRegion()
        for name, handle in self.resize_surfaces.items():
            handle.setGeometry(*rects[name])
            handle.setVisible(enabled)
            if enabled:
                handle.raise_()
                region = region.united(QRegion(handle.geometry()))
            else:
                handle.origin = None
        return region

    def remember_panel_size(self):
        w = self.workspace
        if (not w.separate or not self.isFloating() or self._applying_panel_size
                or self.panel_size_key is None or w.shell.popouts.get(self.tool) is not self):
            return
        # A delayed resize must not overwrite a newer explicit preset.
        if w.panel_size(self) != self.panel_size_key:
            return
        choice, old_size = self.panel_size_key
        size = (self.width(), self.height())
        if size == old_size:
            return
        self.panel_size_key = (choice, size)
        _settings_set(w.shell.ctx, {f"window.{self.tool}.panel_dimensions":
                                  {"preset": choice, "w": size[0], "h": size[1]}})
        if w.active_panel_tool == self.tool:
            w.sync_panel_width(self)
        w.schedule_save()

    def flush_panel_size(self):
        if self.panel_resize_timer.isActive():
            self.panel_resize_timer.stop()
            self.remember_panel_size()

    def panel_radius(self):
        return min(7, self.width()/2, self.height()/2)

    def apply_full_panel_shape(self):
        w=self.workspace
        if w.separate and w.pref("rounded") and w.shell.caps["position"]:
            path=QPainterPath()
            radius=self.panel_radius()
            path.addRoundedRect(QRectF(self.rect()),radius,radius)
            mask=QRegion(path.toFillPolygon().toPolygon())
            if self.mask()!=mask:self.setMask(mask)
        elif not self.mask().isEmpty():
            self.clearMask()
        self.panel_edge.setGeometry(self.rect())
        self.panel_edge.setVisible(w.separate and w.glass_enabled())
        if self.panel_edge.isVisible():
            self.panel_edge.raise_()
            self.panel_edge.update()
        self.update_resize_surfaces()

    def update_widget_mask(self):
        w=self.workspace
        if not w.separate:
            self.drag_handle.hide()
            self.panel_edge.hide()
            self.update_resize_surfaces()
            if not self.mask().isEmpty(): self.clearMask()
            return
        if not self.isVisible() or w.shell.popouts.get(self.tool) is not self:
            return
        # Visible rows receive input; interior gaps expose the game below.
        # An unlocked panel reserves a narrow perimeter for manual resize.
        expr="""(()=>{const b=document.querySelector('.popout-body[data-render-status=ready]');
        const d=document.querySelector('.ws-widget-drag-area');
        const rect=d?.getBoundingClientRect();
        const dialog=!!document.querySelector('[role=dialog],.modal');
        const drag=rect&&!dialog?[rect.x,rect.y,rect.width,rect.height]:null;
        if(!b||!document.body.classList.contains('workspace-widget-stack')||dialog)return {full:true,drag};
        const br=b.getBoundingClientRect();
        const rows=[...b.querySelectorAll('.tm-card,.tm-quick-actions,.tm-list>.empty,.eventhub-compact-row,.eventhub-widget-meta,.eventhub-widget-empty,.ws-roamer-widget > *, .ws-cave-widget')];
        if(!rows.length)return {full:true,drag};
        const els=[...rows,document.querySelector('.popout-foot')].filter(Boolean);
        const rects=els.map(e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.right,r.bottom];})
        .filter(r=>r[2]>r[0]&&r[3]>r[1]);
        if(b.scrollHeight>b.clientHeight+2)return {full:true,drag};
        return {rects,drag};})()"""
        # Qt WebEngine's QVariant transport is reliable for JSON strings.
        def measured(raw):
            if w.shell.popouts.get(self.tool) is not self or not w.separate or not self.isVisible():
                return
            try: result=json.loads(raw)
            except (TypeError,ValueError): return
            origin=self.view.mapTo(self,QPoint(0,0))
            zoom=self.view.zoomFactor()
            drag=(result or {}).get("drag")
            if drag and not w.pref("locked"):
                x,y,width,height=[round(v*zoom) for v in drag]
                self.drag_handle.setGeometry(QRect(origin.x()+x,origin.y()+y,width,height).intersected(self.rect()))
                self.drag_handle.setVisible(not self.drag_handle.geometry().isEmpty())
                self.drag_handle.raise_()
            else:
                self.drag_handle.hide()
            if not result or result.get("full") or self.tool not in WIDGET_STACKS or not w.shell.caps["position"]:
                self.apply_full_panel_shape()
                return
            self.panel_edge.hide()
            mask=QRegion()
            for rect in result.get("rects",[])[:200]:
                x,y,r,b=rect
                x,y,r,b=[round(v*zoom) for v in (x,y,r,b)]
                path=QPainterPath()
                radius= min(7, (r-x)/2, (b-y)/2) if w.pref("rounded") else 0
                path.addRoundedRect(QRectF(origin.x()+x,origin.y()+y,max(1,r-x),max(1,b-y)),radius,radius)
                mask=mask.united(QRegion(path.toFillPolygon().toPolygon()))
            mask=mask.intersected(QRegion(self.rect()))
            if not mask.isEmpty():
                self.setMask(mask.united(self.update_resize_surfaces()))
            else: self.apply_full_panel_shape()
        self.view.page().runJavaScript("JSON.stringify("+expr+")",measured)

    def use_panel_chrome(self, enabled):
        if enabled and self.workspace.shell.caps["window_opacity"]:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        if enabled and self.titleBarWidget() is None:
            # Custom dock title bars suppress the OS decorations when floating.
            # Unhandled mouse events propagate to Qt's dock drag handler.
            title=QWidget(self)
            title.setObjectName("workspace-panel-title")
            if self.tool in WIDGET_STACKS:
                # Widget stacks use their own accessible close control. An
                # empty title widget avoids Qt laying out hidden 22px buttons.
                title.setFixedHeight(0)
                title.setMinimumWidth(0)
                self.setTitleBarWidget(title)
                return
            row=QHBoxLayout(title)
            row.setContentsMargins(8,0,5,0)
            row.setSpacing(4)
            label=QLabel(self.windowTitle(),title)
            label.setAttribute(Qt.WA_TransparentForMouseEvents,True)
            label.setStyleSheet("font-size:12px; font-weight:650;")
            label.setObjectName("workspace-panel-label")
            row.addWidget(label,1)
            close=QToolButton(title)
            close.setText("×")
            close.setAccessibleName(self.workspace.shell.tr_ui("Close"))
            close.setFixedSize(24,24)
            close.setStyleSheet("QToolButton { border:0; background:transparent; font-size:16px; }")
            close.clicked.connect(self.close)
            row.addWidget(close)
            title.setFixedHeight(30)
            self.windowTitleChanged.connect(label.setText)
            self.setTitleBarWidget(title)
        elif not enabled and self.titleBarWidget() is not None:
            title=self.titleBarWidget()
            self.setTitleBarWidget(None)
            title.deleteLater()
        if not enabled:
            self.setStyleSheet("")
            self.widget_mask_timer.stop()
            self.drag_handle.hide()
            self.panel_edge.hide()
            self.update_resize_surfaces()
            if self.workspace.shell.caps["window_opacity"]:self.setWindowOpacity(1.0)
            self.clearMask()

    def remember_route(self, url):
        fragment = url.fragment()
        if fragment.startswith("/"):
            self.saved_route = "#"+fragment
            self.workspace.schedule_save()

    def prevent_float(self, floating):
        if floating and not self.workspace.separate:
            # Connected presentation retains its existing docking contract.
            self.setFloating(False)

    def moveEvent(self,e):
        super().moveEvent(e)
        if hasattr(self,"workspace") and self.workspace.separate and self.isFloating():
            self.workspace.schedule_save()

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,"workspace") and self.workspace.separate and self.isFloating():
            self.workspace.schedule_save()
            if hasattr(self,"resize_surfaces"):
                if self.tool not in WIDGET_STACKS:self.apply_full_panel_shape()
                else:self.update_resize_surfaces()
                self.widget_mask_timer.start(100)
                if (self.panel_size_key is not None and not self._applying_panel_size
                        and not self.workspace.pref("locked")):
                    self.panel_resize_timer.start(250)

    def update_title(self, title):
        if title.endswith(" — PokeMMO Companion"):
            self.setWindowTitle(title.removesuffix(" — PokeMMO Companion"))

    def closeEvent(self, e):
        self.flush_panel_size()
        self.workspace.shell.popouts.pop(self.tool, None)
        super().closeEvent(e)
        if not self.workspace.shell.quitting:
            QTimer.singleShot(0, self.workspace.after_close)


class Workspace(QMainWindow):
    """Qt docks supply real splitters, tab groups and movable panel headers."""
    def __init__(self, shell):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.shell = shell
        # Enable an alpha backing surface before the first native show. Only the
        # sole-Showcase presentation clears the normal opaque workspace backing.
        if shell.caps["window_opacity"]:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setObjectName("companion-workspace")
        self.setWindowTitle("PokeMMO Companion — " + shell.tr_ui("Workspace"))
        self.setDockOptions(QMainWindow.AllowNestedDocks | QMainWindow.AllowTabbedDocks |
                            QMainWindow.AnimatedDocks)
        self.setTabPosition(Qt.AllDockWidgetAreas, __import__("PySide6.QtWidgets", fromlist=["QTabWidget"]).QTabWidget.North)
        self.setMinimumWidth(310)
        self.collapsed = True
        self.separate = bool(self.pref('separate_tools'))
        self.active_panel_tool = None
        self.expanded_size = (720, 520)
        self.saved_docks = QByteArray()
        self._restoring = True
        self._page_loaded = True
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self.save_layout)
        self._fit_pane = None
        self._fit_size = None
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self.auto_fit)
        header = QWidget(self)
        header.setObjectName("workspace-header")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)
        strip = QWidget(header)
        header_layout.addWidget(strip)
        row = QHBoxLayout(strip)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._drag_rect = QRect()
        self.toolbar = _make_view(shell, shell.server.url("#/workspace-launcher"), transparent=False)
        self.toolbar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row.addWidget(self.toolbar, 1)
        self.clock_drag = ClockDragSurface(self)
        self.clock_drag.hide()
        self.hover_label = HoverLabel(self, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.hover_label.set_colors("#161924", "#ebecf1", "#4f525d", False, True)
        self.hover_label.setObjectName("workspace-hover-label")
        self.hover_label.setAttribute(Qt.WA_ShowWithoutActivating)
        self.hover_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hover_label.setAttribute(Qt.WA_TranslucentBackground)
        self.hover_label.setFocusPolicy(Qt.NoFocus)
        self.hover_label.setTextFormat(Qt.PlainText)
        self.hover_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.hover_label.hide()
        self.hover_animation=QVariantAnimation(self)
        self.hover_animation.setDuration(125)
        self.hover_animation.setEasingCurve(QEasingCurve.OutCubic)
        self.hover_animation.valueChanged.connect(self.hover_label.setGeometry)
        self._drag_timer = QTimer(self)
        self._drag_timer.setSingleShot(True)
        self._drag_timer.timeout.connect(self.update_drag_region)
        self._alert_payload = None
        self._alert_queue = []
        self._alert_extra = 0
        self._alert_animation = QVariantAnimation(self)
        self._alert_animation.setDuration(180)
        self._alert_animation.setEasingCurve(QEasingCurve.OutCubic)
        self._alert_animation.valueChanged.connect(self._set_alert_height)
        self._alert_animation.finished.connect(self._finish_alert_transition)
        self._alert_timer = QTimer(self)
        self._alert_timer.setSingleShot(True)
        self._alert_timer.timeout.connect(self.dismiss_live_alert)
        self.alert_frame = QFrame(header)
        self.alert_frame.setObjectName("workspace-live-activity")
        alert_row = QHBoxLayout(self.alert_frame)
        alert_row.setContentsMargins(10, 4, 6, 4)
        alert_row.setSpacing(6)
        self.alert_art = QLabel(self.alert_frame)
        self.alert_art.setFixedSize(38, 38)
        alert_row.addWidget(self.alert_art)
        alert_copy = QVBoxLayout()
        alert_copy.setSpacing(0)
        self.alert_kind = ActivityLabel()
        self.alert_kind.setObjectName("workspace-alert-kind")
        self.alert_title = ActivityLabel()
        self.alert_title.setObjectName("workspace-alert-title")
        self.alert_location = ActivityLabel()
        self.alert_location.setObjectName("workspace-alert-location")
        for label in (self.alert_kind, self.alert_title, self.alert_location):
            label.setTextFormat(Qt.PlainText)
            label.setMinimumWidth(0)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            alert_copy.addWidget(label)
        alert_row.addLayout(alert_copy, 1)
        self.alert_open = QToolButton(self.alert_frame)
        self.alert_open.setText("↗")
        self.alert_open.setFocusPolicy(Qt.NoFocus)
        self.alert_open.clicked.connect(self.open_live_alert)
        alert_row.addWidget(self.alert_open)
        self.alert_dismiss = QToolButton(self.alert_frame)
        self.alert_dismiss.setText("×")
        self.alert_dismiss.setFocusPolicy(Qt.NoFocus)
        self.alert_dismiss.clicked.connect(self.dismiss_live_alert)
        alert_row.addWidget(self.alert_dismiss)
        self.alert_frame.hide()
        header_layout.addWidget(self.alert_frame)
        self.setMenuWidget(header)
        self.glass_edge = GlassEdge(self)
        self.glass_edge.hide()
        self.toolbar.loadFinished.connect(lambda _: self.publish())
        self.toolbar.loadFinished.connect(lambda _: self.update_drag_region())
        self.statusBar().hide()
        self._chrome_key = None
        self._last_launcher_width = None
        self._recommended_widths = {}
        self._last_vertical = False
        self.apply_theme()
        g = self.pref("geometry") or {}
        self.expanded_size = (max(310, int(g.get("w",720))), max(180,int(g.get("h",520))))
        self.pages = copy.deepcopy(self.pref("pages") or {})
        if not self.pages:
            pid = uuid.uuid4().hex[:12]
            self.pages = {"active":pid,"pages":[{"id":pid,"name":"","size":{"w":self.expanded_size[0],"h":self.expanded_size[1]},"layout":self.pref("layout") or {}}]}
        initial = self.active_page()
        self.expanded_size = (initial["size"]["w"], initial["size"]["h"])
        # Startup with restoration disabled must not erase saved layouts.
        self._page_loaded = not bool(initial["layout"].get("tools"))
        launcher_width = int(self.pref("launcher_width") or 640)
        self.resize(launcher_width,32)
        if shell.caps["position"] and "x" in g and "y" in g:
            screens = [(s.availableGeometry().x(),s.availableGeometry().y(),s.availableGeometry().width(),s.availableGeometry().height()) for s in QGuiApplication.screens()]
            x,y,_,_=fit_window((int(g["x"]),int(g["y"]),launcher_width,32),screens)
            self.move(x,y)
        elif shell.caps["position"]:
            # First open follows the main window; saved workspace positions stay independent.
            main = shell.main
            screen = (QGuiApplication.screenAt(main.frameGeometry().center()) if main.isVisible()
                      else main.screen()) or QGuiApplication.primaryScreen()
            if screen is not None:
                area = screen.availableGeometry()
                self.move(area.x()+max(0,(area.width()-launcher_width)//2),
                          area.y()+min(60,max(0,area.height()-32)))
        self.apply_prefs()
        self._restoring = False

    def pref(self, key):
        return self.shell.ctx.settings.get("window.workspace."+key)

    def vertical_toolbar(self):
        # Connected compatibility retains its existing horizontal dock header.
        return self.separate and self.pref("orientation") == "vertical"

    def recommended_mode(self):
        return ("vertical" if self.vertical_toolbar() else "horizontal") + ":" + str(self.pref("toolbar_labels"))

    def full_label_fit(self):
        return (self.separate and not self.vertical_toolbar() and
                self.pref("toolbar_labels") == "full" and self.pref("full_labels_auto_fit"))

    def auto_toolbar_width(self):
        return self.separate and (self.pref("vertical_auto_width") if self.vertical_toolbar() else
                                  self.full_label_fit() or (self.pref("horizontal_auto_width") and not self.pref("follow_panel_width")))

    def vertical_dimensions(self):
        scale = max(1, (self.shell.ctx.settings.get("appearance.text_scale") or 100)/100)
        zoom = _ui_zoom(self.shell.ctx.settings)
        # Icon rail stays close to the horizontal bar's thickness; labels opt in to width.
        width = round(int(self.pref("rail_label_width") if self.pref("toolbar_labels") == "full" else self.pref("rail_width")) * zoom * scale)
        if self.auto_toolbar_width():
            width = self._recommended_widths.get(self.recommended_mode(), width)
        height = round(int(self.pref("launcher_height") or 430) * zoom * scale)
        if self.pref("vertical_auto_fit") and not self.pref("live_divider") and not self.pref("vertical_auto_width"):
            # Automatic rail is never longer than the independent horizontal preference.
            height = min(height, int(self.pref("launcher_width") or 640))
        if self.screen():
            a = self.screen().availableGeometry()
            width = min(width, a.width())
            height = min(height, max(1, a.height() - self._alert_extra))
        return width, height

    def publish(self):
        if not self.shell.quitting:
            self.shell.ctx.bus.publish("workspace.changed", {
                "tools":list(self.shell.popouts), "collapsed":self.collapsed,
                "pages":[{"id":p["id"],"name":p["name"]} for p in self.pages["pages"]], "active_page":self.pages["active"]})

    def apply_theme(self):
        # Resolve the same validated palette used by the web UI. No arbitrary
        # stylesheet text from settings; allow only opaque six-digit colors.
        settings = self.shell.ctx.settings
        theme = settings.get("appearance.theme") or {}
        high = bool(settings.get("appearance.high_contrast"))
        showcase_only = (not high and not self.collapsed and self.shell.caps["window_opacity"]
                         and set(self.shell.popouts) == {"showcase"})
        key = (json.dumps(theme, sort_keys=True), high, bool(self.pref("rounded")), self.glass_enabled(), showcase_only, self.separate)
        if key == self._chrome_key:
            return
        cat = theme_catalog()
        default = cat["presets"][cat["default"]]["colors"]
        base = cat["presets"].get(theme.get("base"), cat["presets"][cat["default"]])
        colors = {**default, **base["colors"], **(theme.get("colors") or {})}
        if high:
            colors = {**default, "card":"#12131a", "panel":"#05060a",
                      "text":"#ffffff", "text2":"#e4e6ee", "border_strong":"#c9ccd6",
                      "selected":"#171925"}
        def color(name):
            value = colors.get(name, default[name])
            return value[:7] if isinstance(value,str) and re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?",value) else default[name]
        panel, card, text, secondary, border, selected = map(color,("panel","card","text","text2","border_strong","selected"))
        glass = self.glass_enabled()
        # A continuous dark (or light-theme equivalent) capsule, not a
        # metallic title-bar gradient. Native window opacity is still user-owned.
        c, p = QColor(panel), QColor(card)
        surface = QColor(*(round(a*.82+b*.18) for a,b in zip(c.getRgb()[:3],p.getRgb()[:3]))).name() if glass else card
        quiet_border = QColor(*(round(a*.8+b*.2) for a,b in zip(QColor(surface).getRgb()[:3],QColor(border).getRgb()[:3]))).name() if glass else border
        backing = "transparent" if showcase_only and not self.separate else surface
        title_surface=f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {card},stop:1 {surface})" if glass else surface
        panel_rules = (f"QDockWidget {{ background:{surface}; border:0; }} QWidget#workspace-panel-title {{ background:{title_surface}; border:0; border-bottom:1px solid {quiet_border}; }} QLabel#workspace-panel-label {{ color:{text}; background:transparent; }}" if self.separate else "")
        self.setStyleSheet(f"""QMainWindow {{ background:{backing}; }}
          QDockWidget#workspace-tool-showcase {{ background:transparent; }}
          QStatusBar {{ background:{backing}; }}
          QWidget#workspace-header {{ background:{surface}; }}
          QFrame#workspace-live-activity {{ background:{surface}; border:0; border-top:1px solid {quiet_border}; border-radius:16px; margin:1px 10px 4px 10px; }}
          QLabel#workspace-alert-kind {{ color:{secondary}; font-size:10px; font-weight:700; }}
          QLabel#workspace-alert-title {{ color:{text}; font-size:14px; font-weight:650; }}
          QLabel#workspace-alert-location {{ color:{secondary}; font-size:11px; }}
          QToolButton {{ color:{text}; }}
          QDockWidget {{ color:{text}; font-size:11px; }}
          QDockWidget::title {{ background:{surface}; padding:4px 9px; border-bottom:1px solid {quiet_border}; }}
          QMainWindow::separator {{ background:{surface}; width:5px; height:5px; }}
          QMainWindow::separator:hover {{ background:{selected}; }}
          QTabBar::tab {{ background:{card}; color:{secondary}; padding:4px 8px; }}
          QTabBar::tab:selected {{ background:{selected}; color:{text}; }} {panel_rules}""")
        self.hover_label.set_colors(surface, text, quiet_border, high, bool(self.pref("rounded")))
        self._chrome_key = key
        self.sync_glass_edge()

    def glass_enabled(self):
        return bool(self.pref("glass")) and not self.shell.ctx.settings.get("appearance.high_contrast")

    def shape_radius(self):
        # A restrained game-like frame, not a fully rounded capsule.
        return min(self.width()/2, self.height()/2, 7 if self.collapsed or self.separate else 9)

    def sync_glass_edge(self):
        self.glass_edge.setGeometry(self.rect())
        self.glass_edge.setVisible(self.glass_enabled())
        if self.glass_enabled():
            self.glass_edge.raise_()
            self.glass_edge.update()

    def hide_hover_label(self):
        self.hover_animation.stop()
        self.hover_label.hide()
        self.hover_label.set_art([])
        if not self.shell.caps["position"]:QToolTip.hideText()

    def show_hover_label(self,tool,rect,report_label=None,report_art=None,photo_id=None):
        live=tool in ("reports", "events", "market", "phenomena") and isinstance(report_label,str) and bool(report_label.strip())
        # Full labels may need a passive reveal when the actual web layout
        # falls back to compact icons or elides a translated rail label.
        reveal = self.pref("toolbar_labels") in ("hover","full") or self.vertical_toolbar()
        # Settings has a hover label but is not a launchable tool.
        title = {"settings": "Settings", "all_tools": "All Tools"}.get(tool) or TOOL_TITLES.get(tool)
        if not title or (not live and not reveal) or not self.isVisible():
            self.hide_hover_label()
            return
        if not isinstance(rect,list) or len(rect)!=4:
            self.hide_hover_label()
            return
        try:
            zoom=self.toolbar.zoomFactor()
            bounds=QRect(*(round(float(n)*zoom) for n in rect))
        except (TypeError,ValueError,OverflowError):
            self.hide_hover_label()
            return
        if bounds.isEmpty() or not self.toolbar.rect().contains(bounds):
            self.hide_hover_label()
            return
        label="".join(c for c in report_label if c.isprintable())[:220] if live else self.shell.tr_ui(title)
        images=resolve_hover_art_list(report_art,library_root=self.shell.ctx.sprite_library.root,
                    private_root=self.shell.ctx.paths.assets_dir,item_root=BUNDLED_DATA_DIR/"item-icons") if live else []
        screen=self.screen()
        size=max(18,min(48,round(30*zoom)))
        if screen is not None:
            width=min(screen.availableGeometry().width(),round(420*zoom))
            images=images[:max(0,(width-max(90,round(100*zoom)))//(size+4))]
        self.hover_label.phenomenon=live and tool=="phenomena"
        if self.hover_label.phenomenon:
            images=images[:2]
        self.hover_label.set_art(images,size)
        if live and tool=="phenomena" and isinstance(photo_id,str) and photo_id.isdigit() and len(photo_id)<=20:
            picture=self.shell.ctx.live.phenomena.picture(photo_id,cached_only=True)
            if picture:
                thumb=QPixmap()
                if thumb.loadFromData(picture[2],"PNG"):
                    self.hover_label.art.insert(0,thumb.scaled(size*4,size*3,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        if not self.shell.caps["position"] or self.screen() is None:
            from html import escape
            # Use only already-decoded, bounded local image data, never a remote URL.
            art_html=""
            from PySide6.QtCore import QBuffer, QIODevice
            for pix in self.hover_label.art:
                buffer=QBuffer();buffer.open(QIODevice.WriteOnly)
                if pix.save(buffer,"PNG"):
                    encoded=base64.b64encode(bytes(buffer.data())).decode("ascii")
                    art_html+=f'<img src="data:image/png;base64,{encoded}" width="{pix.width()}" height="{pix.height()}"> '
            QToolTip.showText(QCursor.pos(),art_html+"<span>"+escape(label)+"</span>",self.toolbar,bounds,2500)
            return
        self.hover_animation.stop()
        self.hover_label.setTextFormat(Qt.PlainText)
        self.hover_label.setText(label)
        font=self.hover_label.font()
        font.setPixelSize(max(10,round(12*zoom*max(1,(self.shell.ctx.settings.get("appearance.text_scale") or 100)/100))))
        self.hover_label.setFont(font)
        a=self.screen().availableGeometry()
        g=self.toolbar.geometry()
        pt=self.toolbar.mapToGlobal(QPoint(0,0))
        b=self.toolbar.mapToGlobal(bounds.topLeft())
        full_width=self.hover_label.fontMetrics().horizontalAdvance(label)+24+self.hover_label.art_width()
        scroll=bool(self.pref("live_scroll_text")) and not self.shell.ctx.settings.get("appearance.reduced_motion")
        width=min(a.width(),full_width,round(420*zoom) if scroll else full_width)
        self.hover_label.configure_scroll(scroll and full_width>width)
        height=max(bounds.height(),self.hover_label.fontMetrics().height()+12,self.hover_label.art_size+8 if self.hover_label.art else 0)
        if self.hover_label.phenomenon:
            width=min(a.width(),round(500*zoom))
            inner=max(1,width-self.hover_label.art_width()-24)
            wrapped=self.hover_label.fontMetrics().boundingRect(QRect(0,0,inner,a.height()),
                Qt.TextWordWrap,label)
            height=min(a.height(),max(size*3+12,wrapped.height()+22))
            self.hover_label.configure_scroll(False)
        x,y,w,h=hover_label_rect((b.x(),b.y(),bounds.width(),bounds.height()),(pt.x(),pt.y(),g.width(),g.height()),(width,height),(a.x(),a.y(),a.width(),a.height()),self.vertical_toolbar())
        end=QRect(x,y,w,h)
        if self.shell.ctx.settings.get("appearance.reduced_motion"):
            self.hover_label.setGeometry(end)
            self.hover_label.show()
        else:
            start=QRect(x if x>=pt.x() else x+w-1,y,1,h)
            self.hover_label.setGeometry(start)
            self.hover_label.show()
            self.hover_animation.setStartValue(start)
            self.hover_animation.setEndValue(end)
            self.hover_animation.start()
        self.hover_label.raise_()

    def refresh_language(self):
        tr = self.shell.tr_ui
        self.hide_hover_label()
        self.setWindowTitle("PokeMMO Companion — " + tr("Workspace"))
        self.clock_drag.setToolTip(tr("Move workspace"))
        for pane in self.shell.popouts.values():
            pane.setWindowTitle(tr(TOOL_TITLES[pane.tool]))
            pane.drag_handle.translate()
            title = pane.titleBarWidget()
            if title and (close := title.findChild(QToolButton)):
                close.setAccessibleName(tr("Close"))

    def apply_prefs(self):
        self.hide_hover_label()
        if self._last_vertical and (not self.pref("separate_tools") or self.pref("orientation") != "vertical"):
            self.setMaximumWidth(16777215)
            self.setMinimumWidth(310)
        if self.separate != bool(self.pref("separate_tools")):
            self.switch_presentation(bool(self.pref("separate_tools")))
        self.apply_theme()
        # Compact at ordinary scale, grows only for accessibility.
        scale = max(1, (self.shell.ctx.settings.get("appearance.text_scale") or 100)/100)
        zoom = _ui_zoom(self.shell.ctx.settings)
        self.toolbar.setZoomFactor(zoom)
        vertical = self.vertical_toolbar()
        height = round(36 * zoom * scale * ((self.pref("toolbar_scale") or 100)/100 if self.separate else 1))
        if vertical:
            width, height = self.vertical_dimensions()
            self.setFixedWidth(width)
        self.toolbar.setFixedHeight(height)
        self._update_header_height()
        self.update_drag_region()
        desired = bool(self.pref("pinned")) and self.shell.caps["pin"]
        if desired != bool(self.windowFlags() & Qt.WindowStaysOnTopHint):
            visible = self.isVisible()
            geo = self.geometry()
            self.setWindowFlag(Qt.WindowStaysOnTopHint,desired)
            self.setGeometry(geo)
            if visible:
                self.show()
        if self.shell.caps["window_opacity"]:
            self.setWindowOpacity((self.pref("window_opacity") or 100)/100)
        for pane in self.shell.popouts.values():
            pane.setFeatures(QDockWidget.DockWidgetClosable |
                (QDockWidget.NoDockWidgetFeatures if self.pref("locked") else QDockWidget.DockWidgetMovable))
            if self.separate:
                self.apply_floating_pin(pane)
                self.apply_panel_size(pane)
                pane.widget_mask_timer.start(150)
        self.statusBar().setSizeGripEnabled(not self.pref("locked"))
        launcher_width = int(self.pref("launcher_width") or 640)
        if self.separate:
            self.setFixedHeight(self.menuWidget().height())
            self.sync_panel_width()
        elif self.collapsed:
            self.setFixedHeight(self.menuWidget().height())
            if self._last_launcher_width != launcher_width:
                self.resize(launcher_width,self.height())
        self._last_launcher_width = launcher_width
        self._last_vertical = vertical
        self._apply_shape()
        self.sync_glass_edge()

    def _apply_shape(self):
        # True rounded native silhouette on Windows and X11/XWayland.
        # Native Wayland retains the compositor-compatible rectangular fallback.
        if not self.pref("rounded") or not self.shell.caps["position"]:
            if not self.mask().isEmpty(): self.clearMask()
            return
        if self.width() <= 0 or self.height() <= 0:
            return
        radius = self.shape_radius()
        path = QPainterPath()
        path.addRoundedRect(QRectF(0,0,self.width(),self.height()),radius,radius)
        mask = QRegion(path.toFillPolygon().toPolygon())
        if self.mask() != mask:
            self.setMask(mask)

    def _set_alert_height(self, value):
        extra = max(0, int(value))
        self._alert_extra = extra
        self.alert_frame.setFixedHeight(extra)
        height = self.toolbar.height() + extra
        self.menuWidget().setFixedHeight(height)
        if self.collapsed or self.separate:
            self.setFixedHeight(height)

    def _finish_alert_transition(self):
        if self._alert_payload is None and self._alert_extra == 0:
            self.alert_frame.hide()
            self.schedule_save()
            if self._fit_pane is not None:
                self._fit_timer.start(150)

    def _update_header_height(self, animate=False):
        self._alert_animation.stop()
        target = max(60, self.alert_frame.sizeHint().height() + 4) if self._alert_payload is not None else 0
        # Animate only the collapsed surface: don't continuously resize
        # WebEngine docks, and honor the existing reduced-motion preference.
        if (animate and self.collapsed and self.isVisible()
                and not self.shell.ctx.settings.get("appearance.reduced_motion")
                and target != self._alert_extra):
            self._alert_animation.setStartValue(self._alert_extra)
            self._alert_animation.setEndValue(target)
            self._alert_animation.start()
        else:
            self._set_alert_height(target)
            self._finish_alert_transition()

    def show_live_alert(self, payload):
        """One activity attached to the existing workspace; never show or focus a hidden surface."""
        if self.vertical_toolbar() or not self.isVisible() or self.isMinimized() or not self.toolbar.url().fragment():
            return False
        # Avoid moving the user's chosen launcher position or overflowing the
        # bottom of a monitor. The caller uses the independent toast fallback.
        if self.collapsed and self.shell.caps["position"]:
            screen = self.screen()
            if screen and self.y() + self.toolbar.height() + 72 > screen.availableGeometry().bottom():
                return False
        if self._alert_payload is not None:
            if len(self._alert_queue) >= 4:
                self._alert_queue.pop(0)
            self._alert_queue.append(dict(payload))
            return True
        self._show_live_alert(payload)
        return True

    def _show_live_alert(self, payload):
        self._alert_payload = dict(payload)
        kind = payload.get("report_kind") or payload.get("kind")
        tr = self.shell.tr_ui
        label = tr("Phenomena" if kind == "phenomena" else "ALPHA" if kind == "alpha" else "SWARM")
        if payload.get("is_test"):
            label = tr("TEST · NOT A REAL REPORT") + " · " + label
        self.alert_kind.set_activity_text(label)
        # Theme-aware text for high contrast; otherwise use the established live colors.
        high = self.shell.ctx.settings.get("appearance.high_contrast")
        self.alert_kind.setStyleSheet("" if high else "color:" + ("#e7a3a8" if kind == "alpha" else "#92d2c5") + ";")
        title = payload.get("compact_title") or payload.get("title") or ""
        where = payload.get("compact_line") or payload.get("line") or ""
        self.alert_title.set_activity_text(title)
        self.alert_location.set_activity_text(where)
        self.alert_art.clear()
        self.alert_art.hide()
        url = payload.get("species_icon") or ""
        if payload.get("art", True):
            paths=resolve_hover_art_list([url],library_root=self.shell.ctx.sprite_library.root,
                        private_root=self.shell.ctx.paths.assets_dir,item_root=BUNDLED_DATA_DIR/"item-icons")
            if paths:
                pix = QPixmap(str(paths[0]))
                if not pix.isNull():
                    self.alert_art.setPixmap(pix.scaled(QSize(38,38), Qt.KeepAspectRatio, Qt.FastTransformation))
                    self.alert_art.show()
        self.alert_open.setAccessibleName(tr("Open report in workspace"))
        self.alert_open.setToolTip(self.alert_open.accessibleName())
        self.alert_dismiss.setAccessibleName(tr("Dismiss notification"))
        self.alert_dismiss.setToolTip(self.alert_dismiss.accessibleName())
        self.alert_frame.show()
        self._update_header_height(animate=True)
        self._alert_timer.start(int(max(3,min(60,payload.get("duration") or 8))*1000))

    def dismiss_live_alert(self):
        self._alert_timer.stop()
        self._alert_payload = None
        if self._alert_queue and self.isVisible():
            self._show_live_alert(self._alert_queue.pop(0))
        else:
            self._update_header_height(animate=True)

    def open_live_alert(self):
        payload = self._alert_payload or {}
        rid = payload.get("id")
        self.dismiss_live_alert()
        if payload.get("kind")=="phenomena" and re.fullmatch(r"phenomena-\d{17,20}",str(rid)):
            self.open_tool("phenomena","standard","#/report/"+rid.split("-",1)[1])
        elif rid:
            self.open_tool("reports", "standard", "#/report/"+str(rid))

    def apply_floating_pin(self,pane):
        desired=bool(self.pref("pinned")) and self.shell.caps["pin"]
        if desired != bool(pane.windowFlags() & Qt.WindowStaysOnTopHint):
            visible=pane.isVisible()
            geo=pane.geometry()
            pane.setWindowFlag(Qt.WindowStaysOnTopHint,desired)
            pane.setGeometry(geo)
            if visible:
                pane.show()

        # Independent widgets use their own background alpha, not the
        # launcher's whole-window opacity. Keep text and sprites opaque by
        # default; an explicit per-tool window opacity still works.
        if self.shell.caps["window_opacity"]:
            glass=self.glass_enabled()
            pane.setStyleSheet(f"QDockWidget#workspace-tool-{pane.tool} {{ background:transparent; }}" if glass else "")
            opacity=(self.shell.ctx.settings.get(f"window.{pane.tool}.window_opacity") or 100)/100 if glass and pane.tool!="showcase" else 1.0
            pane.setWindowOpacity(opacity)

    def sync_panel_width(self, pane=None, width=None):
        if not self.separate:
            return
        if pane is not None:
            self.active_panel_tool=pane.tool
        else:
            pane=self.shell.popouts.get(self.active_panel_tool)
            if pane is None and self.shell.popouts:
                pane=list(self.shell.popouts.values())[-1]
                self.active_panel_tool=pane.tool
        if self.vertical_toolbar():
            target,_ = self.vertical_dimensions()
            if self.width()!=target:
                self.setFixedWidth(target)
            if self.shell.caps["position"] and self.screen():
                a=self.screen().availableGeometry()
                self.move(min(max(self.x(),a.left()),max(a.left(),a.right()-self.width()+1)),
                          min(max(self.y(),a.top()),max(a.top(),a.bottom()-self.height()+1)))
            return
        target=int(self.pref("launcher_width") or 640)
        if self.auto_toolbar_width() and not self.full_label_fit():
            target=self._recommended_widths.get(self.recommended_mode(),target)
        if self.pref("follow_panel_width") and not self.collapsed and pane is not None:
            target=width if width is not None else pane.width()
        if self.full_label_fit() or (self.pref("toolbar_labels") == "full" and self.pref("follow_panel_width")):
            # Full labels may grow the launcher without changing the saved icon
            # width, panel geometry, or the explicit manual sizing preference.
            zoom = _ui_zoom(self.shell.ctx.settings)
            scale = max(1,(self.shell.ctx.settings.get("appearance.text_scale") or 100)/100)
            minimum = round(850*zoom*scale)
            if self.full_label_fit():
                minimum = self._recommended_widths.get(self.recommended_mode(), minimum)
            target=max(target,minimum)
        if self.screen():target=min(target,self.screen().availableGeometry().width())
        if self.width()!=target:
            self.resize(target,self.height())
        if self.shell.caps["position"] and self.screen():
            a=self.screen().availableGeometry()
            self.move(min(max(self.x(),a.left()),max(a.left(),a.right()-self.width()+1)),self.y())

    def position_floating(self,pane,size,restored=None):
        screen=self.screen()
        if screen is None:
            pane.resize(*size)
            return
        if restored and self.shell.caps["position"]:
            # Preserve a deliberately placed tool on another monitor rather than
            # moving it back to the toolbar's monitor during restoration.
            screens=[(a.x(),a.y(),a.width(),a.height())
                     for a in (s.availableGeometry() for s in QGuiApplication.screens())]
            x,y,w,h=fit_window((restored["x"],restored["y"],size[0],size[1]),screens)
            pane.resize(w,h)
            pane.move(x,y)
            return
        a=screen.availableGeometry()
        # Leave room for native platform decorations as well as the gap.
        size=(min(size[0],max(220,a.width()-16)),min(size[1],max(120,a.height()-16)))
        pane.resize(*size)
        if not self.shell.caps["position"]:
            return
        g=self.frameGeometry()
        occupied=[]
        for other in self.shell.popouts.values():
            if other is not pane and other.isVisible() and other.isFloating():
                f=other.frameGeometry()
                occupied.append((f.x(),f.y(),f.width(),f.height()))
        bounds=(a.x(),a.y(),a.width(),a.height())
        x,y,w,h=anchored_tool((g.x(),g.y(),g.width(),g.height()),size,bounds,occupied,6,
                              "vertical" if self.vertical_toolbar() else "horizontal")
        pane.move(x,y)

    def reanchor_widget(self,pane):
        if self.separate and not self.pref("locked") and self.shell.caps["position"] and self.shell.popouts.get(pane.tool) is pane:
            self.position_floating(pane,(pane.width(),pane.height()))
            self.schedule_save()

    def panel_bounds(self,pane,screen=None):
        screen=screen or pane.screen() or self.screen()
        available=None
        if screen:
            a=screen.availableGeometry()
            available=(a.width(),a.height())
        maximum=(min(4000,max(220,available[0]-16)), min(3000,max(120,available[1]-16))) if available else (4000,3000)
        minimum=fixed_panel_size(pane.tool,"small",available)
        return minimum,maximum,available

    def panel_size(self,pane,screen=None):
        choice=self.shell.ctx.settings.get(f"window.{pane.tool}.panel_size")
        if choice not in ("small","medium","large"):
            choice=self.pref("panel_size") or "medium"
        minimum,maximum,available=self.panel_bounds(pane,screen)
        size=fixed_panel_size(pane.tool,choice,available)
        custom=self.shell.ctx.settings.get(f"window.{pane.tool}.panel_dimensions")
        if isinstance(custom,dict) and custom.get("preset")==choice and all(type(custom.get(k)) is int for k in ("w","h")):
            size=tuple(max(lo,min(hi,custom[k])) for k,lo,hi in zip(("w","h"),minimum,maximum))
        return choice,size

    def configure_panel_size(self,pane,choice,size,screen=None):
        minimum,maximum,_=self.panel_bounds(pane,screen)
        pane.panel_resize_timer.stop()
        pane._applying_panel_size=True
        try:
            pane.setMinimumSize(0,0)
            pane.setMaximumSize(*maximum)
            pane.setMinimumSize(*minimum)
            pane.resize(*size)
            if self.pref("locked"):
                pane.setFixedSize(*size)
            pane.panel_size_key=(choice,size)
            pane.panel_locked=bool(self.pref("locked"))
        finally:
            pane._applying_panel_size=False
        pane.update_resize_surfaces()

    def apply_panel_size(self,pane):
        pane.flush_panel_size()
        key,size=self.panel_size(pane)
        changed=pane.panel_size_key!=(key,size)
        if changed or pane.panel_locked!=bool(self.pref("locked")):
            self.configure_panel_size(pane,key,size)
            if changed and self.shell.caps["position"] and pane.screen():
                a=pane.screen().availableGeometry()
                pane.move(min(max(pane.x(),a.left()),max(a.left(),a.right()-pane.width()+1)),
                          min(max(pane.y(),a.top()),max(a.top(),a.bottom()-pane.height()+1)))
            if self.active_panel_tool==pane.tool: self.sync_panel_width(pane)
            pane.widget_mask_timer.start(150)
            self.schedule_save()

    def float_tool(self,pane,restored=None):
        pane.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetFloatable |
                         (QDockWidget.NoDockWidgetFeatures if self.pref("locked") else QDockWidget.DockWidgetMovable))
        pane.use_panel_chrome(True)
        pane.setFloating(True)
        pane.setAllowedAreas(Qt.NoDockWidgetArea)
        self.apply_floating_pin(pane)
        screen=self.screen()
        if restored and self.shell.caps["position"]:
            screen=QGuiApplication.screenAt(QPoint(restored["x"],restored["y"])) or screen
        key,size=self.panel_size(pane,screen)
        self.configure_panel_size(pane,key,size,screen)
        self.sync_panel_width(pane,size[0])
        pane._applying_panel_size=True
        try:
            self.position_floating(pane,size,restored)
        finally:
            pane._applying_panel_size=False
        pane.widget_mask_timer.start(250)

    def switch_presentation(self,separate):
        """Switch existing views, not their data; retain the connected dock arrangement."""
        self.stop_auto_fit()
        panes=list(self.shell.popouts.values())
        for pane in panes:
            pane.flush_panel_size()
        if separate and not self.collapsed:
            self.expanded_size=(self.width(),self.height())
            self.saved_docks=self.saveState(1)
        self.separate=separate
        if separate:
            self.statusBar().hide()
            self.setFixedHeight(self.menuWidget().height())
            self.sync_panel_width()
            for pane in panes:
                self.float_tool(pane,pane.floating_geometry)
                pane.setVisible(not self.collapsed)
            self.sync_panel_width()
        else:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            for pane in panes:
                pane.panel_size_key=None
                pane.panel_locked=None
                pane.panel_resize_timer.stop()
                pane.setMinimumSize(0,0)
                pane.setMaximumSize(16777215,16777215)
                pane.use_panel_chrome(False)
                if pane.isFloating() and self.shell.caps["position"]:
                    g=pane.geometry()
                    pane.floating_geometry={"x":g.x(),"y":g.y(),"w":g.width(),"h":g.height()}
                pane.setAllowedAreas(Qt.AllDockWidgetAreas)
                self.addDockWidget(Qt.LeftDockWidgetArea,pane)
                pane.setFloating(False)
            if not self.saved_docks.isEmpty():
                self.restoreState(self.saved_docks,1)
            if self.collapsed:
                for pane in panes: pane.hide()
                self.statusBar().hide()
                self.setFixedHeight(self.menuWidget().height())
            else:
                self.setMinimumHeight(180)
                self.resize(*self.expanded_size)
                self.statusBar().show()
                for pane in panes: pane.show()
        self._apply_shape()
        self.publish()
        self.schedule_save()

    def natural_size(self, tool, mode, use_saved=True):
        settings = self.shell.ctx.settings
        mode = mode or settings.get(f"window.{tool}.mode") or "standard"
        sizes = settings.get(f"window.{tool}.sizes") if use_saved else None
        count = len(self.shell.ctx.timers.list()["timers"]) if tool == "timers" else 0
        screen = self.screen()
        available = None
        if screen is not None:
            area = screen.availableGeometry()
            available = (area.width(), area.height())
        return workspace_size(tool, mode, sizes, count, available)

    def stop_auto_fit(self):
        self._fit_timer.stop()
        self._fit_pane = None
        self._fit_size = None

    def begin_auto_fit(self, pane):
        self._fit_pane = pane
        self._fit_size = (self.width(), self.height())
        self._fit_timer.start(150)

    def content_size_hint(self, tool, fit_id):
        # The renderer sends a change hint, not trusted geometry. Ignore
        # stale/different views and debounce changes on the Qt thread.
        if self.separate:
            pane=self.shell.popouts.get(tool)
            if pane is not None and pane.fit_id==fit_id:
                pane.widget_mask_timer.start(100)
            return  # independent panels never resize on content changes
        pane = self._fit_pane
        if pane is not None and pane.tool == tool and pane.fit_id == fit_id:
            self._fit_timer.start(150)

    def auto_fit(self):
        pane = self._fit_pane
        if (pane is None or self._restoring or self.collapsed or not self.isVisible()
                or self._alert_payload or self._alert_extra or self.pref("locked")):
            return
        if (not self.pref("adaptive_size") or self.shell.ctx.settings.get(f"window.{pane.tool}.keep_size")
                or len(self.shell.popouts) != 1 or self.shell.popouts.get(pane.tool) is not pane
                or (self.width(), self.height()) != self._fit_size):
            # A user resize or layout change wins over content fitting.
            self.stop_auto_fit()
            return
        self.fit_content(pane, FIT_SELECTORS[pane.tool], self._fit_size, self.pages["active"], automatic=True)

    def fit_single_tool(self):
        if self.pref("locked") or self._alert_payload or self._alert_extra or len(self.shell.popouts) != 1:
            return
        pane = next(iter(self.shell.popouts.values()))
        if self.separate:
            return  # independent panels use manual edges or Settings presets
        self.stop_auto_fit()
        self.expand()
        self.resize(*self.natural_size(pane.tool, pane.mode, use_saved=False))
        self.schedule_save()
        selector=FIT_SELECTORS.get(pane.tool)
        if selector:
            if self.pref("adaptive_size") and not self.shell.ctx.settings.get(f"window.{pane.tool}.keep_size"):
                self.begin_auto_fit(pane)
            else:
                target=(self.width(),self.height())
                pid=self.pages["active"]
                QTimer.singleShot(100,lambda:self.fit_content(pane,selector,target,pid))

    def fit_content(self,pane,selector,target,pid,automatic=False):
        def current():
            return (self.shell.workspace is self and self.isVisible() and not self.collapsed
                    and not self.pref("locked") and not self._alert_payload and not self._alert_extra
                    and self.pages["active"]==pid and len(self.shell.popouts)==1
                    and self.shell.popouts.get(pane.tool) is pane
                    and (self.width(),self.height())==target
                    and (not automatic or (self._fit_pane is pane and self._fit_size == target
                        and self.pref("adaptive_size") and not self.shell.ctx.settings.get(f"window.{pane.tool}.keep_size"))))
        if not current():
            return
        expr="""(()=>{const b=document.querySelector('.popout-body[data-render-status=ready]');
        const c=b?.querySelector(%s);if(!c||!b.clientHeight)return null;
        const s=getComputedStyle(b),r=c.getBoundingClientRect();
        const needed=r.height+parseFloat(s.paddingTop||0)+parseFloat(s.paddingBottom||0);
        return Math.ceil(needed-b.clientHeight);})()""" % json.dumps(selector)
        def measured(delta):
            if not isinstance(delta,(int,float)) or not current():
                return
            screen=self.screen()
            limit=FIT_LIMITS[pane.tool]
            if screen is not None:
                area=screen.availableGeometry()
                room=area.bottom()-self.y()+1 if self.shell.caps["position"] else area.height()
                if room<180:
                    return
                limit=min(limit,room)
            # Convert CSS pixels to native logical pixels; cap growth so the
            # game remains visible and long content uses the normal scrollbar.
            wanted=max(180,min(limit,round(self.height()+delta*pane.view.zoomFactor()+4)))
            if abs(wanted-self.height())>4:
                self.resize(self.width(),wanted)
                if automatic:
                    self._fit_size=(self.width(),self.height())
                self.schedule_save()
        pane.view.page().runJavaScript(expr,measured)

    def remember_single_tool(self):
        if self.collapsed or self.pref("locked") or self._alert_payload or self._alert_extra or len(self.shell.popouts) != 1:
            return
        pane = next(iter(self.shell.popouts.values()))
        self.stop_auto_fit()
        key = f"window.{pane.tool}.sizes"
        sizes = dict(self.shell.ctx.settings.get(key) or {})
        if self.separate:
            return
        sizes[pane.mode] = {"w":self.width(), "h":self.height()}
        _settings_set(self.shell.ctx,{key:sizes})

    def open_tool(self, tool, mode, route=""):
        if not self._restoring and not self._page_loaded:
            self.restore_tools()
        self._page_loaded = True
        pane = self.shell.popouts.get(tool)
        mode = mode or self.shell.ctx.settings.get(f"window.{tool}.mode") or "standard"
        custom=(self.shell.ctx.settings.get(f"window.{tool}.sizes") or {}).get(mode)
        start_fit=(not self.separate and pane is None and not self.shell.popouts and not self._restoring
                   and tool in FIT_SELECTORS and self.pref("adaptive_size") and not self.pref("locked")
                   and not custom and not self.shell.ctx.settings.get(f"window.{tool}.keep_size"))
        if pane is None and self.shell.popouts:
            self.stop_auto_fit()
        if self.collapsed:
            # Natural sizes on first opening only; never resize a populated
            # workspace, a restored layout, or a locked/manual-size tool.
            if (not self.shell.popouts and not self._restoring and self.pref('adaptive_size')
                    and not self.pref('locked') and not self.shell.ctx.settings.get(f'window.{tool}.keep_size')):
                self.expanded_size = self.natural_size(tool, mode)
            self.expand()
        if pane is None:
            previous = next(iter(self.shell.popouts.values()), None)
            pane = ToolPane(self,tool,mode,route)
            self.shell.popouts[tool] = pane
            self.addDockWidget(Qt.LeftDockWidgetArea,pane)
            if self.separate:
                saved=next((r.get("floating") for r in self.active_page()["layout"].get("tools",[]) if r.get("tool")==tool),None) if self._restoring else None
                self.float_tool(pane,saved)
            elif previous is not None:
                if len(self.shell.popouts)==2 and self.width()>=600:
                    self.splitDockWidget(previous,pane,Qt.Horizontal)
                else:
                    self.tabifyDockWidget(previous,pane)
            self.apply_prefs()
        elif route:
            if route.startswith("#/"):
                pane.saved_route = route
            pane.view.page().runJavaScript("location.hash = "+json.dumps(route)+";")
        pane.show()
        pane.raise_()
        self.sync_glass_edge()
        self.show()
        self.raise_()
        if self.separate:
            self.sync_panel_width(pane)
            pane.raise_()
            pane.widget_mask_timer.start(150)
        self.publish()
        self.schedule_save()
        if start_fit:
            self.begin_auto_fit(pane)
        return pane

    def expand(self):
        if not self.collapsed:
            return
        self.collapsed=False
        self._update_header_height()
        if self.separate:
            for pane in self.shell.popouts.values():
                pane.show()
                pane.widget_mask_timer.start(150)
            self.sync_panel_width()
            self.publish()
            return
        self.setMinimumHeight(180)
        self.setMaximumHeight(16777215)
        self.statusBar().show()
        self.statusBar().setSizeGripEnabled(not self.pref("locked"))
        self.resize(*self.expanded_size)
        self._apply_shape()
        self.apply_theme()
        for pane in self.shell.popouts.values():
            pane.show()
        if not self.saved_docks.isEmpty():
            self.restoreState(self.saved_docks,1)
        self.publish()
        if self._fit_pane is not None and len(self.shell.popouts)==1:
            self._fit_size=(self.width(),self.height())
            self._fit_timer.start(150)

    def collapse(self):
        if self.collapsed:
            return
        if self.separate:
            self.collapsed=True
            for pane in self.shell.popouts.values(): pane.hide()
            self.sync_panel_width()
            self.publish()
            self.schedule_save()
            return
        if self._fit_pane is not None and (self.width(),self.height()) != self._fit_size:
            self.stop_auto_fit()
        # Remove transient header space before remembering the dock layout.
        pending=self._alert_payload
        self._alert_payload=None
        self._update_header_height()
        self.expanded_size=(self.width(),self.height())
        self.saved_docks=self.saveState(1)
        self._alert_payload=pending
        self.collapsed=True
        if pending:
            self.alert_frame.show()
            self._update_header_height()
        for pane in self.shell.popouts.values():
            pane.hide()
        self.statusBar().hide()
        self.setFixedHeight(self.menuWidget().height())
        self.resize(int(self.pref("launcher_width") or 640),self.menuWidget().height())
        self._apply_shape()
        self.apply_theme()
        self.publish()
        self.schedule_save()

    def toggle(self):
        if self.collapsed:
            if not self._page_loaded:
                self.restore_tools()
            if self.shell.popouts:
                self.expand()
            else:
                self.menu()
        else:
            self.collapse()

    def after_close(self):
        if self.separate: self.sync_panel_width()
        if not self.shell.popouts:
            self.stop_auto_fit()
            self.collapse()
        self.apply_theme()
        self.publish()
        self.schedule_save()

    def menu_position(self,menu):
        # Vertical controls/pages and overflow should open beside the rail,
        # never at an unrelated pointer location after keyboard activation.
        if not self.vertical_toolbar() or self.screen() is None:
            return QCursor.pos()
        g=self.frameGeometry();a=self.screen().availableGeometry();size=menu.sizeHint()
        x,y,_,_=anchored_tool((g.x(),g.y(),g.width(),g.height()),(size.width(),size.height()),
                            (a.x(),a.y(),a.width(),a.height()),gap=6,orientation="vertical")
        return QPoint(x,y)

    def populate_toolbar_size_menu(self, menu):
        """Keep manual sizing local to the toolbar, with the original panel-follow mode optional."""
        tr=self.shell.tr_ui
        def number(label,key,lo,hi,step=1,extra=None):
            def choose():
                value,ok=QInputDialog.getInt(self,tr(label),tr(label),int(self.pref(key)),lo,hi,step)
                if ok:_settings_set(self.shell.ctx,{"window.workspace."+key:value,**(extra or {})})
            menu.addAction(tr(label)+" · "+str(self.pref(key)),choose)
        if self.vertical_toolbar():
            key="rail_label_width" if self.pref("toolbar_labels")=="full" else "rail_width"
            number("Vertical toolbar width",key,120 if key=="rail_label_width" else 44,260 if key=="rail_label_width" else 96,2)
            number("Vertical toolbar height","launcher_height",280,760,10)
            number("Live divider position (0 = automatic)","live_divider",0,85,5)
        else:
            number("Horizontal toolbar width","launcher_width",380,1400,10,{"window.workspace.follow_panel_width":False})
            if self.separate:
                follow=menu.addAction(tr("Follow open widget width"))
                follow.setCheckable(True);follow.setChecked(bool(self.pref("follow_panel_width")))
                follow.toggled.connect(lambda v:_settings_set(self.shell.ctx,{"window.workspace.follow_panel_width":v}))
        menu.addSeparator()
        glance=menu.addAction(tr("Information-first idle mode"));glance.setCheckable(True);glance.setChecked(bool(self.pref("live_glance")))
        glance.triggered.connect(lambda checked:_settings_set(self.shell.ctx,{"window.workspace.live_glance":checked}))
        for value,label in (("all","All live reports"),("alpha","Alpha reports"),("swarm","Swarm reports")):
            action=menu.addAction(tr(label));action.setCheckable(True);action.setChecked(self.pref("live_filter")==value)
            action.triggered.connect(lambda _=False,v=value:_settings_set(self.shell.ctx,{"window.workspace.live_filter":v}))

    def menu(self, controls=False):
        menu=QMenu(self)
        if controls:
            menu.addAction(self.shell.tr_ui("Show Companion"),lambda:self.shell.navigate_main(None))
            menu.addAction(self.shell.tr_ui("Settings"),lambda:self.shell.navigate_main("#/settings/windows"))
            self.populate_pages_menu(menu.addMenu(self.shell.tr_ui("Workspace pages")))
            sizing=menu.addMenu(self.shell.tr_ui("Toolbar size and live feed"))
            self.populate_toolbar_size_menu(sizing)
            pin=menu.addAction(self.shell.tr_ui("Always on top"))
            pin.setCheckable(True)
            pin.setChecked(bool(self.pref("pinned")))
            pin.setEnabled(self.shell.caps["pin"])
            pin.toggled.connect(lambda v:_settings_set(self.shell.ctx,{"window.workspace.pinned":v}))
            lock=menu.addAction(self.shell.tr_ui("Lock workspace"))
            lock.setCheckable(True)
            lock.setChecked(bool(self.pref("locked")))
            lock.toggled.connect(lambda v:_settings_set(self.shell.ctx,{"window.workspace.locked":v}))
            if len(self.shell.popouts)==1 and not self.separate and not self.pref("locked") and not self._alert_payload and not self._alert_extra:
                menu.addAction(self.shell.tr_ui("Fit to tool"),self.fit_single_tool)
                if not self.collapsed:
                    menu.addAction(self.shell.tr_ui("Remember tool size"),self.remember_single_tool)
            if len(self.shell.popouts)>1 and not self.separate:
                menu.addAction(self.shell.tr_ui("Tile tools horizontally"),lambda:self.tile(Qt.Horizontal))
                menu.addAction(self.shell.tr_ui("Tile tools vertically"),lambda:self.tile(Qt.Vertical))
            menu.addAction(self.shell.tr_ui("Close workspace"),self.close)
            menu.addAction(self.shell.tr_ui("Quit (stops alerts)"),self.shell.quit)
        else:
            for tool,label in TOOL_TITLES.items():
                action=menu.addAction(self.shell.tr_ui(label))
                action.setCheckable(True)
                action.setChecked(tool in self.shell.popouts)
                action.triggered.connect(lambda _=False,t=tool:self.shell.open_popout(t,self.shell.ctx.settings.get(f"window.{t}.mode"),""))
        menu.exec(self.menu_position(menu))
        menu.deleteLater()

    def tile(self, orientation):
        if self.pref("locked") or self.separate:
            return
        self.expand()
        panes=list(self.shell.popouts.values())
        for p in panes:
            self.removeDockWidget(p)
        if panes:
            self.addDockWidget(Qt.LeftDockWidgetArea,panes[0])
            panes[0].show()
            for a,p in zip(panes,panes[1:]):
                self.addDockWidget(Qt.LeftDockWidgetArea,p)
                self.splitDockWidget(a,p,orientation)
                p.show()
            self.resizeDocks(panes,[1]*len(panes),orientation)
        self.schedule_save()

    def preview_menu(self,tool):
        """Short read-only snapshot; never creates or changes a persistent widget."""
        menu=QMenu(self)
        ctx=self.shell.ctx
        tr=self.shell.tr_ui
        def info(label):
            action=menu.addAction(str(label).replace("&","&&"));action.setEnabled(False)
        def open_widget(route="#/"):
            self.shell.open_popout(tool,ctx.settings.get(f"window.{tool}.mode"),route)
        try:
            if tool=="legendaries":
                data=ctx.live.legendaries(ctx.settings.get("guides.active_run"))
                for region in ("kanto","johto"):
                    info(f"{tr(region.title())} · {data['current'][region]['name']}")
                info(tr("Community rotation estimate"))
            elif tool=="cave":
                data=ctx.live.cave()
                info(tr(data["current"]["label"]))
            elif tool=="events":
                rows=[e for e in ctx.news.listing()["events"] if e.get("status",{}).get("code") in ("upcoming","window_open")]
                for e in sorted(rows,key=lambda x:x.get("starts") or "")[:4]:
                    action=menu.addAction(str(e["title"]).replace("&","&&"))
                    action.triggered.connect(lambda _=False,eid=e["id"]:self.shell.navigate_main("#/events/"+eid))
                if not rows:info(tr("No ongoing or upcoming official events"))
            elif tool=="timers":
                rows=ctx.timers.list()["timers"]
                for timer in rows[:6]:
                    remaining=max(0,int(timer["remaining"]))
                    info(f"{timer['name']} · {remaining//60}:{remaining%60:02d}")
                if not rows:info(tr("No timers"))
            elif tool=="reports":
                rows=[r for r in ctx.live.current(datetime.now(timezone.utc))["current"] if r["kind"] in ("alpha","swarm") and r["status"]["state"]=="recent" and not r.get("is_test")]
                for r in rows[:8]:
                    label=f"{tr(r['kind'].title())} · {r.get('species_name') or r.get('title') or '?'} · {r.get('location') or '—'}"
                    action=menu.addAction(label.replace("&","&&"))
                    action.triggered.connect(lambda _=False,rid=r["id"]:open_widget("#/report/"+rid))
                if not rows:info(tr("No recent reports"))
        except (KeyError,ValueError,TypeError):
            info(tr("Preview unavailable"))
        menu.addSeparator()
        menu.addAction(tr("Open widget"),lambda:open_widget())
        return menu

    def show_preview(self,tool):
        if tool not in PREVIEW_TOOLS:return
        menu=self.preview_menu(tool)
        # Native transient menu anchors to the toolbar, unlike movable widgets.
        pos=self.mapToGlobal(QPoint(0,self.height()+6))
        if self.screen():
            a=self.screen().availableGeometry()
            size=menu.sizeHint()
            if self.vertical_toolbar():
                g=self.frameGeometry()
                occupied=[]
                for pane in self.shell.popouts.values():
                    if pane.isVisible() and pane.isFloating():
                        f=pane.frameGeometry()
                        occupied.append((f.x(),f.y(),f.width(),f.height()))
                x,y,_,_=anchored_tool((g.x(),g.y(),g.width(),g.height()),(size.width(),size.height()),
                                     (a.x(),a.y(),a.width(),a.height()),occupied,6,"vertical")
                pos=QPoint(x,y)
            else:
                x=min(max(pos.x(),a.left()),max(a.left(),a.right()-size.width()+1))
                y=pos.y()
                if y+size.height()>a.bottom():y=max(a.top(),self.y()-size.height()-6)
                pos=QPoint(x,y)
        # Do not enter a nested event loop inside the shell's command pump.
        # Other widgets must keep receiving shared updates while this transient
        # popup is visible. Qt owns dismissal; the parent owns its lifetime.
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)

    def active_menu(self):
        if self.separate:
            self.show_preview("reports")
            return
        menu=QMenu(self)
        now=datetime.now(timezone.utc)
        try:
            snapshot=self.shell.ctx.live.current(now)
            rows=[r for r in snapshot["current"] if r["kind"] in ("alpha","swarm") and
                  r["status"]["state"]=="recent" and not r.get("is_test")]
        except Exception:
            rows=[]
        for r in rows:
            name=r.get("species_name") or r.get("title") or "?"
            label=f'{self.shell.tr_ui(r["kind"].title())} · {name} · {r.get("location") or "—"}'
            menu.addAction(label,lambda _=False,rid=r["id"]:self.shell.open_popout("reports","standard","#/report/"+rid))
        menu.addAction(self.shell.tr_ui("Alpha & Swarm reports"),lambda:self.shell.open_popout("reports","standard","#/"))
        menu.exec(self.menu_position(menu))
        menu.deleteLater()

    def active_page(self):
        return next(p for p in self.pages["pages"] if p["id"] == self.pages["active"])

    def pages_editable(self):
        return not self.pref("locked") and not self._alert_payload and not self._alert_extra and not self._restoring

    def persist_pages(self):
        active=self.active_page()
        g={"w":active["size"]["w"],"h":active["size"]["h"]}
        if self.shell.caps["position"]:
            g.update(x=self.x(),y=self.y())
        _settings_set(self.shell.ctx,{"window.workspace.pages":copy.deepcopy(self.pages),
                                     "window.workspace.geometry":g,
                                     "window.workspace.layout":active["layout"]})

    def add_page(self):
        if not self.pages_editable() or len(self.pages["pages"]) >= 6:
            return
        self.save_layout()
        pid=uuid.uuid4().hex[:12]
        self.pages["pages"].append({"id":pid,"name":"","size":{"w":720,"h":520},"layout":{"tools":[],"dock":"","collapsed":True}})
        self.switch_page(pid,save=False)

    def unload_page_views(self):
        """Retire the current page views without firing user-close callbacks."""
        self._save_timer.stop()
        for pane in list(self.shell.popouts.values()):
            pane.hide()
            self.removeDockWidget(pane)
            # restoreState identifies docks by objectName; retire the old
            # identity immediately before the next page creates its views.
            pane.setObjectName("retired-workspace-tool-"+uuid.uuid4().hex)
            pane.deleteLater()
        self.shell.popouts.clear()

    def switch_page(self,pid,save=True):
        if not self.pages_editable() or pid not in [p["id"] for p in self.pages["pages"]]:
            return
        if pid == self.pages["active"]:
            if not self._page_loaded:
                self.restore_tools()
            return
        if save:
            self.save_layout()
        self._save_timer.stop()
        self._restoring=True
        try:
            # Remove old views without their close callbacks racing the next page.
            self.stop_auto_fit()
            self.unload_page_views()
            self.saved_docks=QByteArray()
            self.collapse()
            self.saved_docks=QByteArray()
            self.pages["active"]=pid
            self._page_loaded=False
        finally:
            self._restoring=False
        self.restore_tools()
        self.persist_pages()
        self.publish()

    def rename_page(self,name):
        if not self.pages_editable() or not isinstance(name,str) or len(name)>40 or any(ord(c)<32 for c in name):
            return
        self.active_page()["name"]=name.strip()
        self.save_layout()
        self.persist_pages()
        self.publish()

    def move_page(self,delta):
        if not self.pages_editable():
            return
        rows=self.pages["pages"]
        i=rows.index(self.active_page())
        j=i+delta
        if 0<=j<len(rows):
            rows[i],rows[j]=rows[j],rows[i]
            self.save_layout()
            self.persist_pages()
            self.publish()

    def remove_page(self):
        if not self.pages_editable() or len(self.pages["pages"])<=1:
            return
        old=self.active_page()
        rows=self.pages["pages"]
        index=rows.index(old)
        other=rows[index-1] if index else rows[1]
        self.switch_page(other["id"])
        rows.remove(old)
        self.persist_pages()
        self.publish()

    def populate_pages_menu(self,menu):
        tr=self.shell.tr_ui
        allowed=self.pages_editable()
        rows=self.pages["pages"]
        for i,p in enumerate(rows):
            action=menu.addAction(str(i+1)+(f" · {p['name']}" if p["name"] else ""))
            action.setCheckable(True)
            action.setChecked(p["id"]==self.pages["active"])
            action.setEnabled(allowed)
            action.triggered.connect(lambda _=False,pid=p["id"]:self.switch_page(pid))
        menu.addSeparator()
        add=menu.addAction(tr("Add workspace page"),self.add_page)
        add.setEnabled(allowed and len(rows)<6)
        def rename():
            value,ok=QInputDialog.getText(self,tr("Rename workspace page"),tr("Page name"),text=self.active_page()["name"])
            if ok:self.rename_page(value)
        menu.addAction(tr("Rename workspace page"),rename).setEnabled(allowed)
        index=rows.index(self.active_page())
        menu.addAction(tr("Move page left"),lambda:self.move_page(-1)).setEnabled(allowed and index>0)
        menu.addAction(tr("Move page right"),lambda:self.move_page(1)).setEnabled(allowed and index<len(rows)-1)
        def remove():
            if QMessageBox.question(self,tr("Remove workspace page"),tr("Remove this layout? Shared timers, notes and collection data are kept."))==QMessageBox.Yes:
                self.remove_page()
        menu.addAction(tr("Remove workspace page"),remove).setEnabled(allowed and len(rows)>1)

    def pages_menu(self):
        menu=QMenu(self)
        self.populate_pages_menu(menu)
        menu.exec(self.menu_position(menu))
        menu.deleteLater()

    def schedule_save(self):
        if not self._restoring and not self.shell.quitting:
            self._save_timer.start(500)

    def save_layout(self):
        if self._restoring or self._alert_payload is not None or self._alert_extra:
            return
        if self._page_loaded:
            if not self.collapsed and not self.separate:
                self.expanded_size=(self.width(),self.height())
                self.saved_docks=self.saveState(1)
            tools=[]
            for t,p in self.shell.popouts.items():
                p.flush_panel_size()
                row={"tool":t,"mode":p.mode,"route":p.saved_route}
                if self.separate and p.isFloating() and self.shell.caps["position"]:
                    g=p.geometry()
                    p.floating_geometry={"x":g.x(),"y":g.y(),"w":g.width(),"h":g.height()}
                if p.floating_geometry:
                    row["floating"]=p.floating_geometry
                tools.append(row)
            page=self.active_page()
            page["size"]={"w":self.expanded_size[0],"h":self.expanded_size[1]}
            page["layout"]={"tools":tools,"dock":base64.b64encode(bytes(self.saved_docks)).decode("ascii"),"collapsed":self.collapsed}
        self.persist_pages()

    def restore_tools(self):
        if self.shell.popouts:
            return
        page=self.active_page()
        layout=page["layout"]
        self.expanded_size=(page["size"]["w"],page["size"]["h"])
        self._page_loaded=True
        self._restoring=True
        try:
            for row in layout.get("tools",[]):
                if row.get("tool") in TOOL_TITLES:
                    self.open_tool(row["tool"],row.get("mode","standard"),row.get("route","#/"))
            if self.shell.popouts and layout.get("dock"):
                try:
                    self.saved_docks=QByteArray(base64.b64decode(layout["dock"],validate=True))
                    if not self.separate:
                        self.restoreState(self.saved_docks,1)
                except (ValueError,TypeError):
                    pass
            if layout.get("collapsed",True):
                self.collapse()
        finally:
            self._restoring=False
        self.publish()

    def update_drag_region(self):
        # The clock is already a non-interactive status area. Use its actual
        # DOM bounds, including locale and zoom, as the native drag surface.
        if not hasattr(self,"toolbar"):
            return
        def received(raw):
            if self.shell.workspace is not self or not isinstance(raw,str):
                return
            try:
                data=json.loads(raw)
                rect=data.get('rect') if isinstance(data,dict) else None
                if not isinstance(rect,list) or len(rect)!=4:
                    return
                zoom=self.toolbar.zoomFactor()
                recommended=data.get('recommendedWidth')
                if (self.auto_toolbar_width() and data.get('recommendedMode')==self.recommended_mode()
                        and isinstance(recommended,(int,float)) and 0<recommended<10000):
                    target=max(44 if self.vertical_toolbar() else 380,round(recommended*zoom))
                    self._recommended_widths[self.recommended_mode()]=target
                    before=self.width()
                    self.sync_panel_width()
                    if self.width()!=before:
                        self._drag_timer.start(100)
                        return
                natural=data.get('compactHeight')
                if (self.vertical_toolbar() and self.pref('vertical_auto_fit') and not self.pref('live_divider')
                        and isinstance(natural,(int,float)) and 0<natural<4000):
                    _,maximum=self.vertical_dimensions()
                    # Respect the configured height cap; never modify saved geometry or widget sizes.
                    target=min(maximum,max(round(120*zoom),round(natural*zoom)))
                    if abs(self.toolbar.height()-target)>2:
                        self.toolbar.setFixedHeight(target)
                        self._update_header_height()
                        self.sync_panel_width()
                        self._drag_timer.start(100)
                        return
                bounds=QRect(*(round(float(n)*zoom) for n in rect))
            except (TypeError,ValueError,OverflowError):
                return
            self._drag_rect=bounds.intersected(self.toolbar.rect())
            self.clock_drag.setGeometry(self._drag_rect.intersected(self.toolbar.rect()))
            self.clock_drag.setVisible(not self.pref('locked') and not self.clock_drag.geometry().isEmpty())
            self.clock_drag.raise_()
        self.toolbar.page().runJavaScript("(()=>{const e=document.querySelector('.ws-clock');if(!e)return null;const r=e.getBoundingClientRect();return JSON.stringify({rect:[r.x,r.y,r.width,r.height],compactHeight:Number(document.querySelector('.ws-bar')?.dataset.compactHeight)||null,recommendedWidth:Number(document.querySelector('.ws-bar')?.dataset.recommendedWidth)||null,recommendedMode:document.querySelector('.ws-bar')?.dataset.recommendedMode});})()",received)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,"hover_label"):self.hide_hover_label()
        if hasattr(self,"_alert_extra"):
            self._apply_shape()
            if hasattr(self,"glass_edge"):
                self.sync_glass_edge()
            self._drag_timer.start(100)
        if hasattr(self,"_save_timer"):
            self.schedule_save()

    def moveEvent(self,e):
        super().moveEvent(e)
        if hasattr(self,"hover_label"):self.hide_hover_label()
        if hasattr(self,"_save_timer"):
            self.schedule_save()

    def hideEvent(self,e):
        if hasattr(self,"hover_label"):self.hide_hover_label()
        super().hideEvent(e)

    def closeEvent(self,e):
        self.hide_hover_label()
        self.stop_auto_fit()
        self._alert_queue.clear()
        self.dismiss_live_alert()
        self._update_header_height()
        if self.separate:
            # Closing the launcher hides all its independent tools. Mark them
            # logically collapsed so the next toolbar toggle restores them.
            self.collapse()
        self.save_layout()
        e.accept()
        if not self.shell.quitting and not self.shell.main.isVisible() and self.shell.tray is None:
            self.shell.quit()
