"""Focused native Qt evidence for note recovery and the five bundled walkthroughs.

Uses a disposable profile. The bundled storyline backend traversal remains in
tests/test_storyline_progress.py; this probe samples native checkpoints.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
import zipfile

from PySide6.QtCore import QPoint, QRect, QCoreApplication, QTimer, Qt, qVersion
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from companion.app import AppContext
from companion.data.reference import REGIONS
from companion.server import CompanionServer
from companion.services import backup, notes_zip
from companion.shell.qt_shell import QSS, QtShell, _settings_set


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)
    report = {"revision": os.getenv("GITHUB_SHA"), "qt": qVersion(), "platform": app.platformName(),
              "fixture": "Isolated profile and bundled walkthroughs", "status": "incomplete", "captures": []}
    epoch = float(os.getenv("PMC_RECORD_EPOCH", time.time()))
    with tempfile.TemporaryDirectory(prefix="library-storyline-qa-") as directory:
        ctx = AppContext(directory)
        ctx.settings.update({
            "app.onboarded": True, "app.language": "en", "appearance.nav": "vertical", "market.hub.enabled": False,
            "live.ntfy.enabled": False, "live.phenomena.enabled": False, "updates.auto_check": False,
            "reference.auto_update": False, "app_updates.auto_check": False, "backup.auto_hours": 0,
            "game.watch": False, "window.workspace.separate_tools": True,
        })
        ctx.market.configure(False)
        server = CompanionServer(ctx, 0).start()
        shell = QtShell(ctx, server, app)
        shell.main.resize(1140, 900)
        shell.main.move(12, 45)
        shell.main.show()
        view = shell.main.view

        def js(target, script):
            result = []
            target.page().runJavaScript(script, result.append)
            deadline = time.monotonic() + 8
            while not result:
                if time.monotonic() > deadline:
                    raise RuntimeError("Qt JavaScript probe timed out")
                yield 25
            return result[0]

        def ready(target, expression):
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if (yield from js(target, "Boolean(" + expression + ")")):
                    return
                yield 100
            raise RuntimeError("Native view condition failed: " + expression)

        def capture(window, label, *, focus_ring=None, **details):
            window.raise_()
            yield 750
            path = out / (label + ".png")
            screen = window.screen()
            bounds = QRect(window.mapToGlobal(QPoint()), window.size())
            crop = bounds.intersected(screen.geometry())
            assert window.isVisible() and not crop.isEmpty(), (label, bounds, screen.geometry())
            origin = screen.geometry().topLeft()
            # Windows screen grabs can lag Chromium's DOM and animation frames.
            # Require the actual computed inset ring on both sides of the target
            # in the same native pixmap that we save as evidence.
            deadline = time.monotonic() + 10
            while True:
                pixmap = screen.grabWindow(0, crop.x() - origin.x(), crop.y() - origin.y(), crop.width(), crop.height())
                assert not pixmap.isNull(), path
                if not focus_ring:
                    break
                x, y, width, height, red, green, blue, ratio = focus_ring
                image = pixmap.toImage()
                offset = view.mapToGlobal(QPoint()) - crop.topLeft()
                scale = pixmap.devicePixelRatio()
                def painted(edge):
                    for dy in (-2, 0, 2):
                        for dx in range(-4, 5):
                            px = round(offset.x() * scale + edge * ratio) + dx
                            py = round(offset.y() * scale + (y + height / 2) * ratio) + dy
                            if not image.valid(px, py):
                                continue
                            color = image.pixelColor(px, py)
                            if max(abs(color.red()-red), abs(color.green()-green), abs(color.blue()-blue)) <= 12:
                                return True
                    return False
                if painted(x + 2) and painted(x + width - 2):
                    details["verified_focus_pixels"] = True
                    break
                if time.monotonic() >= deadline:
                    pixmap.save(str(out / (label + "-stale.png")))
                    raise RuntimeError(f"Native focus ring not painted for {label}: {focus_ring}")
                yield 150
            assert pixmap.save(str(path)), path
            report["captures"].append({"file": path.name, "video_seconds": round(time.time() - epoch, 2), **details})

        def click(target, selector):
            yield from ready(target, f"document.querySelector({json.dumps(selector)})")
            yield from js(target, f"document.querySelector({json.dumps(selector)}).click(); true")

        def fixture_picker(target, filename, encoded):
            # Synthetic local file selection in real Qt; the browser regression
            # exercises the chooser event separately. Never open an OS dialog in CI.
            script = """(() => {
                const original = HTMLInputElement.prototype.click;
                HTMLInputElement.prototype.click = function() {
                    if (this.type !== 'file') return original.call(this);
                    HTMLInputElement.prototype.click = original;
                    const bytes = Uint8Array.from(atob(%s), c => c.charCodeAt(0));
                    const transfer = new DataTransfer();
                    transfer.items.add(new File([bytes], %s, {type: 'application/zip'}));
                    this.files = transfer.files;
                    this.dispatchEvent(new Event('change', {bubbles: true}));
                };
                return true;
            })()""" % (json.dumps(encoded), json.dumps(filename))
            assert (yield from js(target, script))

        def objective(target, selector, step):
            yield from ready(target, f"document.querySelector({json.dumps(selector)})?.dataset.objective === {json.dumps(step)}")

        def visible_workspace_objective(target):
            # Require timer controls to be loaded, not just the early objective ID.
            # An unusually tall objective may scroll, but its beginning must be readable.
            yield from ready(target, """(() => {
                const scroller = document.querySelector('.story-pop-scroll');
                const current = scroller?.querySelector('.step.current');
                if (!current || !current.closest('.pop-step')?.querySelector('.gx-add-step')) return false;
                const view = scroller.getBoundingClientRect();
                const row = current.getBoundingClientRect();
                return row.height > view.height - 4
                    ? Math.abs(row.top - view.top) <= 8
                    : row.top >= view.top - 1 && row.bottom <= view.bottom + 1;
            })()""")

        def workload():
            yield from ready(view, "document.querySelector('#main[data-render-status=ready]')")
            yield from js(view, "window.realNow=Date.now; Date.now=()=>Date.parse('2026-12-13T17:59:59Z'); location.hash='#/events'; true")
            clock = "document.querySelector('[data-event-clock=forum-event-202118]')"
            yield from ready(view, clock + "?.textContent.includes('00:00:01')")
            yield from js(view, "Date.now=()=>Date.parse('2026-12-13T18:00:00Z'); document.dispatchEvent(new Event('visibilitychange')); true")
            yield from ready(view, clock + "?.textContent.includes('Submissions close in 00:10:00')")
            yield from capture(shell.main, "event-submission")
            yield from js(view, "Date.now=()=>Date.parse('2026-12-13T18:10:00Z'); document.dispatchEvent(new Event('visibilitychange')); true")
            yield from ready(view, "!" + clock)
            yield from click(view, "[data-event-filter=archive]")
            yield from ready(view, clock + "?.textContent.includes('Ended by schedule')")
            yield from js(view, "Date.now=window.realNow; delete window.realNow; true")
            # Actual setup navigation in the native shell. Transport is stubbed so
            # automated checks never consume production provider quotas.
            ctx.live.apply_settings = lambda: None
            ctx.market.refresh = lambda manual=False: ctx.market.status()
            yield from js(view, "location.hash='#/settings/startup'; true")
            yield from ready(view, "[...document.querySelectorAll('#main button')].some(b=>b.textContent==='Open setup guide')")
            yield from js(view, "[...document.querySelectorAll('#main button')].find(b=>b.textContent==='Open setup guide').click(); true")
            yield from ready(view, "location.hash==='#/home?setup=1' && document.querySelector('[data-welcome-hub] input')")
            assert ctx.settings.get("app.onboarded")
            assert ctx.settings.get("guides.active_run") is None
            order = yield from js(view, "Array.from(document.querySelectorAll('.sidebar-middle nav .nav-item')).map(b=>b.dataset.nav).join(',')")
            assert order == "home,pokedex,collection,live,events,market,tools", repr(order)
            yield from capture(shell.main, "setup-reopened")
            yield from click(view, "[data-welcome-feed]")
            yield from ready(view, "document.querySelector('.modal-back:not(.home-setup-back) .m-foot .btn.ghost')")
            yield from capture(shell.main, "setup-alphapedia-consent")
            yield from click(view, ".modal-back:not(.home-setup-back) .m-foot .btn.ghost")
            yield from ready(view, "document.querySelector('.home-setup-back .get-started') && !document.querySelector('.modal-back:not(.home-setup-back)')")
            assert not ctx.settings.get("live.ntfy.consented")
            yield from click(view, "[data-welcome-feed]")
            yield from click(view, ".modal-back:not(.home-setup-back) .m-foot .btn.primary")
            yield from ready(view, "document.querySelector('.get-started')?.innerText.includes('Read-only community reports are enabled.')")
            assert ctx.settings.get("live.ntfy.enabled") and ctx.settings.get("live.ntfy.consented")
            yield from ready(view, "document.querySelector('[data-welcome-hub] input') && !document.querySelector('[data-welcome-hub] input').checked")
            yield from click(view, "[data-welcome-hub] input")
            yield from ready(view, "document.querySelector('[data-welcome-hub] input')?.checked && !document.querySelector('[data-welcome-hub] input').disabled")
            assert ctx.settings.get("market.hub.enabled")
            yield from ready(view, "document.querySelector('[data-welcome-hub] .hub-connection-status')?.textContent==='Unavailable' && !document.querySelector('[data-welcome-hub]').closest('.gs-step').classList.contains('done')")
            yield from ready(view, "document.querySelector('.home-personal') && !document.querySelector('.home-personal').innerText.includes('Connect ShinyBoard')")
            yield from capture(shell.main, "setup-provider-preferences")
            yield from click(view, "[data-welcome-hub] input")
            yield from ready(view, "document.querySelector('[data-welcome-hub] input') && !document.querySelector('[data-welcome-hub] input').checked && !document.querySelector('[data-welcome-hub] input').disabled")
            assert not ctx.settings.get("market.hub.enabled")
            yield from js(view, "[...document.querySelectorAll('.get-started button')].find(b=>b.textContent==='Done — hide setup').click(); true")
            yield from ready(view, "location.hash==='#/home' && !document.querySelector('.get-started')")
            ctx.settings.update({"live.ntfy.enabled":False,"live.ntfy.consented":False})
            note = ctx.notes.create({"title": "Route notes", "body": "Original plan"})
            path = f"#/tools/notes/{note['id']}"
            yield from js(view, f"location.hash={json.dumps(path)}; true")
            yield from ready(view, "document.querySelector('.note-body')?.value==='Original plan'")
            ctx.notes.update(note["id"], {"body": "Plan saved elsewhere"})
            yield from js(view, """(() => {
                const field = document.querySelector('.note-body');
                field.value = 'Draft from this window';
                field.dispatchEvent(new Event('input', { bubbles: true }));
                return true;
            })()""")
            yield from ready(view, "document.querySelector('.note-editor [aria-live]')?.textContent.includes('another window')")
            assert ctx.notes.drafts(note["id"])[0]["content"]["body"] == "Draft from this window"
            yield from capture(shell.main, "note-conflict")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Preview Notes widget').click(); true")
            yield from ready(view, "document.querySelector('.library-workspace-draft .tiptap[contenteditable=false]')?.textContent==='Draft from this window'")
            assert ctx.notes.get(note["id"])["body"] == "Plan saved elsewhere"
            yield from capture(shell.main, "notes-workspace-draft")
            yield from click(view, ".modal .m-foot .btn.primary")
            yield from ready(view, "!document.querySelector('.library-workspace-draft')")
            view.reload()
            yield from ready(view, "[...document.querySelectorAll('.note-editor strong')].some(e=>e.textContent==='Recovery drafts')")
            yield from capture(shell.main, "note-recovery-after-reload")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>!e.hidden && e.textContent==='Keep a copy').click(); true")
            yield from ready(view, "document.querySelector('.note-body')?.value==='Draft from this window'")
            assert ctx.notes.get(note["id"])["body"] == "Plan saved elsewhere"
            assert not ctx.notes.drafts(note["id"])
            yield from capture(shell.main, "note-recovered-copy")
            yield from js(view, "document.querySelector('.note-body').setSelectionRange(0, 5); true")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Focus editor').click(); true")
            yield from ready(view, "document.querySelector('.notes-layout.note-focused') && document.querySelector('.notes-side').inert")
            assert (yield from js(view, "document.querySelector('.note-body').selectionEnd")) == 5
            yield from capture(shell.main, "note-focus-editor")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Show note list').click(); true")
            yield from ready(view, "!document.querySelector('.notes-layout.note-focused')")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Formatted editor').click(); true")
            yield from ready(view, "document.querySelector('.tiptap[contenteditable=true]')")
            yield from js(view, """(() => {
                const editor = document.querySelector('.tiptap');
                editor.focus();
                const range = document.createRange();
                range.selectNodeContents(editor);
                document.getSelection().removeAllRanges();
                document.getSelection().addRange(range);
                return true;
            })()""")
            yield from click(view, '[aria-label="Text formatting"] button[aria-pressed=false]')
            yield from ready(view, "document.querySelector('.tiptap strong')?.textContent==='Draft from this window'")
            yield from capture(shell.main, "note-formatted-editor")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Preview').click(); true")
            yield from ready(view, "document.querySelector('.tiptap[contenteditable=false] strong')")
            yield from capture(shell.main, "note-formatted-preview")

            table_note = ctx.notes.create({"title": "Budget table", "body": "| Item | Price |\n| --- | --- |\n| Great Ball | 1200 |"})
            table_path = f"#/tools/notes/{table_note['id']}"
            yield from js(view, f"location.hash={json.dumps(table_path)}; true")
            yield from ready(view, "document.querySelector('.note-body')?.value.includes('Great Ball')")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Preview').click(); true")
            yield from ready(view, "document.querySelector('.note-preview .tiptap[contenteditable=false] td')?.textContent==='Great Ball'")
            assert ctx.notes.get(table_note["id"])["body"] == table_note["body"]
            yield from capture(shell.main, "note-markdown-table-reader")

            fixture = QImage(160, 96, QImage.Format_RGB32)
            fixture.fill(QColor("#537db1"))
            fixture_path = Path(directory) / "library-test-picture.png"
            assert fixture.save(str(fixture_path))
            image = ctx.media.add("library-test-picture.png", base64.b64encode(fixture_path.read_bytes()).decode(), "Local route reference")
            media_body = ("**Route reference**\n\n![Local route reference](/media/" + image["id"] + ")\n\n"
                          "![Rotom Wash](pokemmo-sprite:479/wash/shiny/static)\n\n"
                          "| Item | Count |\n| --- | --- |\n| Great Ball | 1 |")
            media_note = ctx.notes.create({"title": "Library media QA", "body": media_body})
            media_path = f"#/tools/notes/{media_note['id']}"
            yield from js(view, f"location.hash={json.dumps(media_path)}; true")
            yield from ready(view, "document.querySelector('.note-body')?.value.includes('pokemmo-sprite:479/wash')")
            rich = ctx.notes.create({"title": "Editable media", "body": media_body.split("| Item")[0] +
                                     "![Wash](pokemmo-sprite:479/wash/shiny/animated)\n\n" + media_body[media_body.index("| Item"):]})
            yield from js(view, f"location.hash='#/tools/notes/{rich['id']}'; true")
            yield from ready(view, "document.querySelector('.note-body')?.value.includes('shiny/animated')")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Formatted editor').click(); true")
            yield from ready(view, "document.querySelector('.tiptap[contenteditable=true] .note-inline-image')?.naturalWidth===160")
            yield from ready(view, "document.querySelector('.tiptap[contenteditable=true] td')?.textContent==='Great Ball'")
            # Motion is intentionally visibility-gated. A narrow or scaled editor
            # can put the second figure entirely below the scrollport.
            figure = ".tiptap[contenteditable=true] .note-sprite-figure:last-of-type"
            yield from ready(view, "document.querySelectorAll('.tiptap .note-sprite-figure').length===2")
            yield from js(view, f"document.querySelector('{figure}').scrollIntoView({{block:'center'}}); true")
            reduced = yield from js(view, "matchMedia('(prefers-reduced-motion: reduce)').matches")
            report["system_reduced_motion"] = reduced
            expected = "/static-shiny/479-wash.png" if reduced else "/ani-shiny/479-wash.gif"
            report["expected_editor_art"] = expected
            try:
                yield from ready(view, f"""(() => {{
                    const figure = document.querySelector('{figure}');
                    const img = figure?.querySelector('img');
                    if (!img?.complete || !img.naturalWidth || !img.src.includes('{expected}')) return false;
                    const rect = img.getBoundingClientRect();
                    const top = document.elementFromPoint(rect.x + rect.width/2, rect.y + rect.height/2);
                    return figure.contains(top);
                }})()""")
            except RuntimeError:
                report["observed_editor_art"] = yield from js(view, """[...document.querySelectorAll('.tiptap .note-sprite-figure')].map(el => ({
                    src: el.querySelector('img')?.getAttribute('src'), width: el.querySelector('img')?.naturalWidth,
                    y: el.getBoundingClientRect().y, hidden: document.hidden
                }))""")
                yield from capture(shell.main, "note-editor-art-failure")
                raise
            yield from capture(shell.main, "note-editable-sprites-and-picture", reduced_motion=reduced)
            yield from js(view, f"location.hash={json.dumps(media_path)}; true")
            yield from ready(view, "document.querySelector('.note-body')?.value.includes('| Great Ball |')")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Preview').click(); true")
            yield from ready(view, "document.querySelector('.note-preview .note-inline-image')?.naturalWidth===160")
            yield from ready(view, "document.querySelector('.note-preview .note-inline-sprite')?.naturalWidth>0")
            yield from ready(view, "document.querySelector('.note-preview .tiptap td')?.textContent==='Great Ball'")
            yield from capture(shell.main, "note-inline-media-and-sprite")
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Preview Notes widget').click(); true")
            yield from ready(view, "document.querySelector('.library-workspace-draft .note-inline-image')?.naturalWidth===160")
            yield from ready(view, "document.querySelector('.library-workspace-draft .note-inline-sprite')?.naturalWidth>0")
            yield from capture(shell.main, "note-inline-media-workspace-preview")
            yield from js(view, "[...document.querySelectorAll('.modal .m-foot button')].find(e=>e.textContent==='Close').click(); true")
            assert ctx.notes.get(media_note["id"])["body"] == media_body
            yield from ready(view, "!document.querySelector('.library-workspace-draft')")

            # Real native Notes ZIP preview and cancel, then import the same fixture.
            # All existing note IDs and image bytes remain unchanged.
            encoded = notes_zip.export_zip(ctx.notes, ctx.media)
            original_notes = ctx.notes.list(state="all")["notes"]
            original_media = ctx.storage.query("SELECT * FROM media")
            yield from js(view, "[...document.querySelectorAll('.page-head button')].find(e=>e.textContent.trim()==='Export').click(); true")
            yield from ready(view, "[...document.querySelectorAll('.modal button')].some(e=>e.textContent==='ZIP')")
            yield from capture(shell.main, "notes-zip-export-options")
            yield from js(view, "[...document.querySelectorAll('.modal .m-foot button')].find(e=>e.textContent==='Cancel').click(); true")
            yield from ready(view, "!document.querySelector('.modal-back')")
            for action in ("Cancel", "Import"):
                yield from fixture_picker(view, "notes-qa.zip", encoded)
                yield from js(view, "[...document.querySelectorAll('.page-head button')].find(e=>e.textContent.trim()==='Import').click(); true")
                yield from ready(view, "document.querySelector('.modal')?.innerText.includes('Verified pictures to copy: 1')")
                assert ctx.notes.list(state="all")["notes"] == original_notes
                assert ctx.storage.query("SELECT * FROM media") == original_media
                if action == "Cancel":
                    yield from capture(shell.main, "notes-zip-import-preview")
                yield from js(view, "[...document.querySelectorAll('.modal .m-foot button')].find(e=>e.textContent===" + json.dumps(action) + ").click(); true")
                yield from ready(view, "!document.querySelector('.modal-back')")
            deadline = time.monotonic() + 15
            while len(ctx.notes.list(state="all")["notes"]) != 2 * len(original_notes):
                if time.monotonic() > deadline:
                    raise RuntimeError("Notes ZIP import did not create copies")
                yield 100
            assert len(ctx.storage.query("SELECT * FROM media")) == len(original_media) + 1
            copy = next(n for n in ctx.notes.list(state="all")["notes"] if n["title"] == "Library media QA" and n["id"] != media_note["id"])
            assert image["id"] not in copy["body"] and "pokemmo-sprite:479/wash" in copy["body"]
            assert ctx.notes.get(media_note["id"])["body"] == media_body
            # The transaction is visible before the browser receives its response.
            # Let the import handler open its first copy before selecting the media
            # copy, which need not be first when the original timestamps differ.
            original_ids = {n["id"] for n in original_notes}
            imported_ids = [n["id"] for n in ctx.notes.list(state="all")["notes"] if n["id"] not in original_ids]
            yield from ready(view, """(() => {
                const id = document.querySelector('.note-editor')?.dataset.id;
                return """ + json.dumps(imported_ids) + """.includes(id)
                    && location.hash === '#/tools/notes/' + id
                    && document.querySelector('#main')?.dataset.renderedRoute === location.hash;
            })()""")
            yield from capture(shell.main, "notes-zip-first-imported-note")
            yield from js(view, "location.hash=" + json.dumps("#/tools/notes/" + copy["id"]) + "; true")
            yield from ready(view, "document.querySelector('.note-body')?.value===" + json.dumps(copy["body"]))
            yield from js(view, "[...document.querySelectorAll('.note-editor button')].find(e=>e.textContent==='Preview').click(); true")
            yield from ready(view, "document.querySelector('.note-preview .note-inline-image')?.naturalWidth===160")
            yield from capture(shell.main, "notes-zip-imported-picture")

            # Legacy full-profile ZIP without one registered image: warn before
            # any merge/replace. Keep the complete source and cancel the preview.
            complete = backup.write_archive(ctx.storage, ctx.paths.media, ctx.paths.backups)
            complete_bytes = complete.read_bytes()
            legacy = Path(directory) / "legacy-missing-picture.zip"
            omitted = "media/" + image["id"] + ".png"
            with zipfile.ZipFile(complete) as src, zipfile.ZipFile(legacy, "w") as dst:
                manifest = json.loads(src.read("manifest.json"))
                manifest.pop("media_complete")
                manifest["files"].pop(omitted)
                for name in src.namelist():
                    if name not in ("manifest.json", omitted):
                        dst.writestr(name, src.read(name))
                dst.writestr("manifest.json", json.dumps(manifest))
            yield from js(view, "location.hash='#/settings/backup'; true")
            yield from ready(view, "[...document.querySelectorAll('#main button')].some(e=>e.textContent.includes('Restore from a file'))")
            state_before = ctx.notes.list(state="all")["notes"]
            yield from fixture_picker(view, legacy.name, base64.b64encode(legacy.read_bytes()).decode())
            yield from js(view, "[...document.querySelectorAll('#main button')].find(e=>e.textContent.includes('Restore from a file')).click(); true")
            yield from ready(view, "document.querySelector('.modal')?.innerText.includes('missing 1 registered image')")
            yield from capture(shell.main, "backup-legacy-missing-picture-warning")
            yield from js(view, "[...document.querySelectorAll('.modal .m-foot button')].find(e=>e.textContent==='Cancel').click(); true")
            yield from ready(view, "!document.querySelector('.modal-back')")
            assert ctx.notes.list(state="all")["notes"] == state_before
            assert complete.read_bytes() == complete_bytes

            guide = ctx.cguides.create({"title": "Saved rerun guide", "recurring": True,
                                         "steps": [{"text": "Brock"}, {"text": "Misty"}]})
            before_guide = ctx.cguides.mark(guide["id"], guide["steps"][0]["id"], True)
            guide_path = f"#/guides/mine/{guide['id']}?edit=1"
            yield from js(view, f"location.hash={json.dumps(guide_path)}; true")
            yield from ready(view, "document.querySelector('.cg-edit-row input.grow')")
            yield from ready(view, "getComputedStyle(document.querySelector('.cg-recovery-status')).display === 'none'")
            assert (yield from js(view, "getComputedStyle(document.querySelector('.cg-editor button[hidden]')).display === 'none'"))
            yield from js(view, """(() => {
                const input = document.querySelectorAll('.cg-edit-row input.grow')[1];
                input.value = 'Draft route';
                input.dispatchEvent(new Event('input', {bubbles:true}));
                [...document.querySelectorAll('#main button')].find(e=>e.textContent==='Preview draft').click();
                return true;
            })()""")
            yield from ready(view, "document.querySelector('.cg-draft-preview input[disabled][aria-label=\"Draft route\"]')")
            assert (yield from js(view, "document.querySelector('.cg-draft-preview input[aria-label=Brock]').checked"))
            assert ctx.cguides.get(guide["id"]) == before_guide
            assert (yield from js(view, "document.querySelector('.cg-draft-preview .cg-progress').getBoundingClientRect().width > 40"))
            yield from ready(view, "[...document.querySelectorAll('#main span')].some(e=>e.textContent==='Recovery draft saved locally')")
            assert ctx.cguides.drafts(guide["id"])[0]["content"]["steps"][1]["text"] == "Draft route"
            yield from capture(shell.main, "guide-unsaved-draft-preview")
            yield from click(view, ".modal .m-foot .btn.primary")
            yield from ready(view, "!document.querySelector('.cg-draft-preview')")
            yield from js(view, "[...document.querySelectorAll('#main button')].find(e=>e.textContent==='Preview Guide widget').click(); true")
            mode_before = ctx.settings.get("window.customguide.mode")
            for mode in ("compact", "standard", "expanded"):
                yield from js(view, """(() => {
                    const mode = document.querySelector('.modal select[aria-label=Mode]');
                    mode.value = %s;
                    mode.dispatchEvent(new Event('change', {bubbles:true}));
                    return true;
                })()""" % json.dumps(mode))
                yield from ready(view, f"document.querySelector('.library-workspace-draft.mode-{mode} input[disabled][aria-label=\"Draft route\"]')")
                assert (yield from js(view, "Boolean(document.querySelector('.library-workspace-draft input[aria-label=Brock]')?.checked)")) == (mode != "compact")
                yield from capture(shell.main, "guide-workspace-draft-" + mode)
            yield from click(view, ".modal .m-foot .btn.primary")
            assert ctx.settings.get("window.customguide.mode") == mode_before
            assert ctx.cguides.get(guide["id"]) == before_guide
            assert not ctx.timers.list("cg:" + guide["id"])["timers"]
            assert (yield from js(view, "document.querySelectorAll('.cg-edit-row input.grow')[1].value")) == "Draft route"
            yield from js(view, "[...document.querySelectorAll('#main button')].find(e=>e.textContent==='Done editing').click(); true")
            yield from ready(view, "document.querySelector('.modal[aria-label=\"Leave without saving?\"]')")
            yield from capture(shell.main, "guide-discard-confirmation")
            yield from click(view, ".modal .m-foot .btn.danger")
            yield from ready(view, "!document.querySelector('.cg-edit-row')")
            assert ctx.cguides.get(guide["id"]) == before_guide
            assert not ctx.cguides.drafts(guide["id"])

            yield from js(view, f"location.hash={json.dumps(guide_path)}; true")
            yield from ready(view, "document.querySelector('.cg-edit-row input.grow')")
            yield from js(view, """(() => {
                const input = document.querySelectorAll('.cg-edit-row input.grow')[1];
                input.value = 'Recovered route';
                input.dispatchEvent(new Event('input', {bubbles:true}));
                return true;
            })()""")
            yield from ready(view, "[...document.querySelectorAll('#main span')].some(e=>e.textContent==='Recovery draft saved locally')")
            yield from js(view, "location.hash='#/guides/mine'; true")
            yield from ready(view, "!document.querySelector('.cg-editor')")
            yield from js(view, f"location.hash={json.dumps(guide_path)}; true")
            yield from ready(view, "[...document.querySelectorAll('.cg-editor button')].some(e=>e.textContent==='Keep a copy' && e.getBoundingClientRect().width>0)")
            yield from capture(shell.main, "guide-recovery-after-navigation")
            yield from js(view, "[...document.querySelectorAll('.cg-editor button')].find(e=>e.textContent==='Keep a copy').click(); true")
            yield from ready(view, "document.querySelectorAll('.cg-edit-row input.grow')[1]?.value === 'Recovered route'")
            assert ctx.cguides.get(guide['id']) == before_guide
            assert not ctx.cguides.drafts(guide['id'])
            yield from capture(shell.main, "guide-recovered-copy")

            _settings_set(ctx, {"nav.quick_access": [{"kind": "tool", "id": "typechart"}]})
            yield from js(view, "location.hash='#/pokedex'; true")
            yield from ready(view, "document.querySelector('.dex-card[data-entry=\"25\"]') && document.querySelector('.quick .qa-item')")
            shell.main.raise_()
            shell.main.activateWindow()
            # Run before a separate floating pane can own native keyboard focus.
            # An inactive WebEngine page still reports activeElement but will
            # never paint :focus. Verify the native focus chain independently.
            QApplication.setActiveWindow(shell.main)
            view.setFocus(Qt.TabFocusReason)
            yield from ready(view, "document.hasFocus()")
            for external in (False, True):
                yield from js(view, """(() => {
                    const card = document.querySelector('.dex-card[data-entry="25"]');
                    card.scrollIntoView({block:'center'});
                    card.focus();
                    card.click();
                    return true;
                })()""")
                yield from ready(view, "document.querySelector('.dex-summary .detail-head h2') && document.activeElement.closest('.dex-summary')")
                if external:
                    yield from js(view, "document.querySelector('.quick .qa-item').focus(); true")
                QTest.keyClick(view.focusProxy() or view, Qt.Key_Escape)
                target = '.quick .qa-item' if external else '.dex-card[data-entry="25"]'
                state = f"""!document.querySelector('.dex-summary-back,.dex-summary,.dex-card.selected') &&
                    document.querySelector('.dex-page:not([aria-hidden]) .dex-grid')?.offsetWidth > 0 &&
                    document.activeElement.matches({json.dumps(target)}) && document.activeElement.checkVisibility() &&
                    getComputedStyle(document.activeElement).outlineStyle === 'solid' &&
                    parseFloat(getComputedStyle(document.activeElement).outlineWidth) >= 2"""
                yield from ready(view, state)
                yield from js(view, "window.gridPainted=false; requestAnimationFrame(()=>requestAnimationFrame(()=>window.gridPainted=true)); true")
                yield from ready(view, "window.gridPainted && " + state)
                ring = yield from js(view, r"""(() => {
                    const el = document.activeElement;
                    const rect = el.getBoundingClientRect();
                    const rgb = getComputedStyle(el).outlineColor.match(/\d+/g).slice(0,3).map(Number);
                    return JSON.stringify([rect.x, rect.y, rect.width, rect.height, ...rgb, devicePixelRatio]);
                })()""")
                ring = json.loads(ring)
                assert len(ring) == 8
                yield from capture(shell.main, "pokedex-return-" + ("quick-access" if external else "card") + "-focus",
                                   focus_ring=ring)
                assert (yield from js(view, "Boolean(" + state + ")"))

            # Exercise the new main-window search in actual Qt WebEngine, including
            # keyboard activation and the review-only page reached via its canonical route.
            for orientation in ("vertical", "horizontal"):
                _settings_set(ctx, {"appearance.nav": orientation})
                yield from ready(view, "document.querySelector('.app.nav-" + orientation + "') && document.querySelector('[data-action=universal-search]')")
                yield from click(view, "[data-action=universal-search]")
                yield from ready(view, "document.querySelector('.modal input[type=search]') === document.activeElement")
                QTest.keyClicks(view.focusProxy() or view, "PvP tier changes")
                yield from ready(view, "document.querySelector('.modal [role=option]')?.dataset.ref==='#/news/review'")
                yield from capture(shell.main, "universal-search-" + orientation)
                QTest.keyClick(view.focusProxy() or view, Qt.Key_Return)
                yield from ready(view, "location.hash==='#/news/review' && document.querySelector('[data-review-filter=competitive]')")
                yield from click(view, "[data-review-filter=competitive]")
                yield from ready(view, "document.querySelector('[data-review-id=pvp-review-201327]')?.textContent.includes('current tier not confirmed')")
                yield from capture(shell.main, "game-update-intelligence-" + orientation)
            _settings_set(ctx, {"appearance.nav": "vertical"})
            yield from ready(view, "document.querySelector('.app.nav-vertical')")

            run = ctx.guides.create_run("Native walkthrough QA")["id"]
            ctx.settings.update({"guides.active_run": run})
            pane = None
            for region in REGIONS:
                steps = [s["id"] for s in ctx.guides.steps(region, "walkthrough")]
                ctx.guides.set_region_prefs(run, region, source="walkthrough")
                yield from js(view, f"location.hash='#/guides/storyline?region={region}'; true")
                yield from objective(view, ".story-page", steps[0])
                yield from capture(shell.main, f"{region}-main-start", region=region, step=steps[0], bundled_steps=len(steps))
                yield from click(view, ".step.current input.check")
                yield from objective(view, ".story-page", steps[1])

                if pane is None:
                    pane = shell.open_popout("storyline", "standard", "#/")
                    assert pane.isFloating()
                    pane.move(1148, 45)
                    pane.show()
                else:
                    pane.view.reload()
                yield from objective(pane.view, ".story-pop-scroll", steps[1])
                if region == REGIONS[0]:
                    # Verify display-only preference in both actual native windows.
                    done_before = ctx.guides.state(run, region)["done"]
                    yield from ready(view, "document.querySelector('.step.current .gx-add-step')?.checkVisibility()")
                    yield from capture(shell.main, "storyline-timers-visible")
                    yield from click(view, "[data-story-timers-toggle]")
                    yield from ready(view, "document.querySelector('[data-story-timers-toggle]')?.getAttribute('aria-pressed')==='false' && !document.querySelector('.step.current .gx-add-step')?.checkVisibility()")
                    yield from ready(pane.view, "document.querySelector('[data-story-timers-toggle]')?.getAttribute('aria-pressed')==='false' && !document.querySelector('.story-pop-timers')?.checkVisibility()")
                    assert ctx.settings.get("guides.show_timers") is False
                    yield from capture(shell.main, "storyline-timers-hidden")
                    yield from capture(pane, "storyline-floating-timers-hidden")
                    yield from click(pane.view, "[data-story-timers-toggle]")
                    yield from ready(view, "document.querySelector('[data-story-timers-toggle]')?.getAttribute('aria-pressed')==='true' && document.querySelector('.step.current .gx-add-step')?.checkVisibility()")
                    yield from ready(pane.view, "document.querySelector('[data-story-timers-toggle]')?.getAttribute('aria-pressed')==='true'")
                    assert ctx.settings.get("guides.show_timers") is True
                    assert ctx.guides.state(run, region)["done"] == done_before
                    yield from capture(pane, "storyline-floating-timers-restored")
                yield from click(pane.view, ".pop-step:has(.step.current) input.check")
                yield from objective(pane.view, ".story-pop-scroll", steps[2])
                assert set(steps[:2]).issubset(ctx.guides.state(run, region)["done"])

                midpoint = len(steps) // 2
                ctx.guides.progress_steps(run, region, steps[2:midpoint], True, source="walkthrough")
                pane.view.reload()
                yield from objective(pane.view, ".story-pop-scroll", steps[midpoint])
                yield from visible_workspace_objective(pane.view)
                yield from capture(pane, f"{region}-workspace-midpoint", region=region, step=steps[midpoint])
                ctx.guides.progress_steps(run, region, steps[midpoint:-1], True, source="walkthrough")
                pane.view.reload()
                yield from objective(pane.view, ".story-pop-scroll", steps[-1])
                yield from click(pane.view, ".pop-step:has(.step.current) input.check")
                yield from ready(pane.view, "document.querySelector('.story-pop-nav')?.textContent.includes('All displayed steps completed')")
                assert ctx.guides.state(run, region)["finished"]
                yield from visible_workspace_objective(pane.view)
                yield from capture(pane, f"{region}-workspace-complete", region=region, step=steps[-1])

            for locale, title in (("es", "¿Eres un Shuckle?"), ("zh", "你是壶壶吗？")):
                _settings_set(ctx, {"app.language": locale})
                route = f"#/events/forum-event-202118?audit_locale={locale}"
                yield from js(view, f"location.hash={json.dumps(route)}; true")
                yield from ready(view, f"document.querySelector('.eventhub h1')?.textContent === {json.dumps(title)}")
                source_link = ".eventhub a[href*='forums.pokemmo.com']"
                yield from ready(view, f"document.querySelector({json.dumps(source_link)})")
                yield from capture(shell.main, f"event-detail-{locale}", locale=locale)

        checks = workload()

        def advance():
            try:
                delay = next(checks)
            except StopIteration:
                report["status"] = "passed"
                shell.quit()
            except Exception:
                report["status"] = "failed"
                report["error"] = traceback.format_exc()
                print(report["error"], file=sys.stderr)
                shell.quit()
            else:
                QTimer.singleShot(delay, advance)

        QTimer.singleShot(0, advance)
        app.exec()
        server.stop()
        ctx.shutdown()
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
