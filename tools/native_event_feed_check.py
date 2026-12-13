"""Native official-event feed integration using synthetic RSS and the existing local bus.

No external source requests, account access or public profile. Called by the
full native tour on both platforms; bundled historical tests remain separate.
"""
from datetime import datetime, timezone

from companion.services import event_feed as ef
from companion.shell.qt_shell import _settings_set
from tests.test_timers_news import event_rss, EVENT_PVP_HTML


def audit_live_event_feed(ctx, shell, workspace, js, ready, capture, record):
    entry = {"name": "tour-official-event-feed", "status": "failed", "actions": []}
    view, toolbar = shell.main.view, workspace.toolbar
    original_events = ctx.news.snapshot["events"]
    original_cache = ctx.news._event_cache
    original_tools = list(ctx.settings.get("window.workspace.toolbar") or [])
    cache = {"ok": True, "last_ok_at": datetime.now(timezone.utc).isoformat(), "items": []}
    selector = '[data-event-clock="forum-event-990602"]'
    clock = "document.querySelector(" + repr(selector) + ")"
    # repr(selector) creates a safe JS string since the selector is constant.
    toolbar_label = "document.querySelector('[data-tool=events]')?.getAttribute('aria-label')"
    pane = None
    clocks = []
    try:
        assert not ctx.settings.get("updates.auto_check"), "CI must not poll live sources"
        ctx.news.snapshot["events"] = []
        ctx.news._event_cache = lambda: cache
        _settings_set(ctx, {"window.workspace.toolbar": list(dict.fromkeys(original_tools + ["events"]))})
        yield from js(view, "location.hash='#/events'; true")
        yield from ready(view, "document.querySelector('.eventhub-filters')")
        yield from js(view, "location.hash='#/home'; true")
        yield from ready(view, "document.querySelector('.home-events') && document.querySelector('#main')?.dataset.renderedRoute==='#/home'")
        pane = shell.open_popout("events", "standard", "")
        yield from ready(pane.view, "document.querySelector('.eventhub-compact')")
        yield from ready(toolbar, "document.querySelector('[data-tool=events]')")
        for target in (view, pane.view, toolbar):
            yield from js(target, "window.qaEventRealNow=Date.now; Date.now=()=>Date.parse('2026-12-13T18:00:00Z'); true")
            clocks.append(target)
        yield from ready(pane.view, "document.querySelector('[data-event-feed-auto=off]')")
        assert not (yield from js(view, "Boolean(" + clock + ")"))
        assert not (yield from js(pane.view, "Boolean(" + clock + ")"))
        checked = cache["last_ok_at"]
        fresh = ef.parse_feed(event_rss(("990602", "[OU] QA live tournament", EVENT_PVP_HTML)), checked, {"pikachu": 25})
        cache["items"] = ef.merge_items([], fresh, checked)
        ctx.bus.publish("news", {"auto": True, "changed": True})
        yield from ready(view, clock + " && document.querySelector('.home-events').textContent.includes('QA live tournament')", 30)
        yield from ready(pane.view, clock + " && document.querySelector('.eventhub-compact-row').textContent.includes('QA live tournament')", 30)
        yield from ready(toolbar, toolbar_label + "?.includes('QA live tournament')", 30)
        entry["actions"].append("local parsed RSS publication refreshes Home, native Events widget and toolbar label without reload")
        yield from capture(pane, "event-feed-native-widget")
        yield from js(view, "location.hash='#/events/forum-event-990602'; true")
        yield from ready(view, "document.querySelector('.eventhub-placement') && document.querySelector('[data-event-feed-auto=off]')")
        yield from capture(shell.main, "event-feed-native-detail")
        postponed = ef.parse_feed(event_rss(("990602", "[Postponed] QA live tournament", EVENT_PVP_HTML)), checked, {"pikachu": 25})
        cache["items"] = ef.merge_items(cache["items"], postponed, checked)
        ctx.bus.publish("news", {"auto": True, "changed": True})
        yield from ready(view, "document.querySelector('.eventhub').textContent.includes('Schedule unconfirmed')", 30)
        yield from ready(view, "document.querySelector('.eventhub a[href*=\"topic/990602-qa\"]')")
        yield from ready(pane.view, "!" + clock, 30)
        yield from ready(toolbar, "!(" + toolbar_label + "||'').includes('QA live tournament')", 30)
        entry["actions"].append("source postponement suppresses active widget and toolbar countdowns; open detail retains source and shows unconfirmed")
        yield from capture(shell.main, "event-feed-native-postponed")
        yield from js(view, "location.hash='#/home'; true")
        yield from ready(view, "document.querySelector('.home-events') && !"+clock)
        entry["actions"].append("postponed event remains absent on Home; auto-disabled status visible on detail and widget")
        entry["status"] = "passed"
    except Exception as exc:
        entry["error"] = repr(exc)
    finally:
        for target in clocks:
            yield from js(target, "if(window.qaEventRealNow){Date.now=window.qaEventRealNow;delete window.qaEventRealNow;} true")
        if pane is not None:
            pane.close()
        ctx.news.snapshot["events"] = original_events
        ctx.news._event_cache = original_cache
        _settings_set(ctx, {"window.workspace.toolbar": original_tools})
        ctx.bus.publish("news", {"auto": False, "changed": True})
    record(entry)
