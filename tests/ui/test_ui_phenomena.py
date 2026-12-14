"""Offline reference and conditionally available Phenomenon relay history."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path

import pytest

from companion import __version__
from tests.ui.test_ui_flows import Running, app, browser, data_dir, go, page, pw  # noqa: F401
from test_community import observation
from test_phenomena import LOCAL, fixture_at, read, snapshot

pytestmark = pytest.mark.ui

@pytest.fixture(autouse=True)
def no_real_phenomena_images(monkeypatch):
    from companion.services import phenomena
    def unavailable(_url):
        raise OSError("Synthetic UI fixture; no real image request")
    monkeypatch.setattr(phenomena, "fetch_image", unavailable)


def test_automatic_picture_respects_relay_readiness(tmp_path, page, monkeypatch):
    from io import BytesIO
    from PIL import Image, ImageDraw
    from companion.services import phenomena
    running = Running(tmp_path)
    try:
        running.ctx.settings.update({"app.onboarded": True, "app.language": "en",
                                     "live.phenomena.enabled": False})
        provider = running.ctx.live.phenomena
        now = datetime.now(timezone.utc)
        mid = "1574893888588615793"
        report = {**fixture_at(0, now - timedelta(seconds=30)), "message_id": mid}
        provider.poll(LOCAL, 0, fetch=read(snapshot(now, report)))
        assert report["image_url"]
        requests = []
        page.on("request", lambda req: requests.append(req.url) if "/api/live/phenomena/picture?" in req.url else None)
        go(page, running, "#/live/phenomena")
        photo = page.locator(f'[data-relay="{mid}"] .ph-photo')
        photo.wait_for()
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        assert requests == []
        assert not page.errors
        # Stub the service preference boundary, never start a live relay.
        monkeypatch.setattr(provider, "_preferences", lambda: (True, LOCAL))
        buffer = BytesIO()
        image = Image.new("RGB", (320, 180), "#253347")
        ImageDraw.Draw(image).text((12, 12), "Synthetic QA picture", fill="white")
        image.save(buffer, format="PNG")
        monkeypatch.setattr(phenomena, "fetch_image", lambda _url: ("image/png", buffer.getvalue()))
        with page.expect_response(lambda r: "/api/live/phenomena/picture?id=" + mid in r.url) as received:
            page.reload()
            photo.locator("img").wait_for()
        assert received.value.status == 200
        assert photo.locator("img").evaluate("e => e.complete && e.naturalWidth > 0")
        photo.click()
        viewer = page.locator("dialog.ph-viewer")
        viewer.wait_for()
        assert "Alphapedia" in viewer.inner_text()
        viewer.get_by_role("button", name="Close", exact=True).click()
        assert not page.errors
    finally:
        running.stop()

WEBSITE = "https://alpha.pokemmotools.org/"
COMPANION_DISCORD = "https://discord.gg/5Wbh28M3gu"
ALPHAPEDIA_DISCORD = "https://discord.gg/Qeuc9k4yMw"


def test_phenomena_reference_on_home_live_and_popouts(app, page):
    now = datetime.now(timezone.utc)
    old = {**fixture_at(0, now - timedelta(hours=2)), "location": "Obsolete cached report"}
    app.ctx.live.phenomena.poll(LOCAL, 0, fetch=read(snapshot(now, old)))
    relay_requests = []
    page.on("request", lambda req: relay_requests.append(req.url) if "/api/live/phenomena" in req.url else None)
    go(page, app, "#/home")
    home = page.locator(".home-phenomena")
    assert home.get_by_role("link", name="Alphapedia", exact=True).get_attribute("href") == WEBSITE
    assert home.get_by_role("link", name="PokeMMO Companion Discord").get_attribute("href") == COMPANION_DISCORD
    assert "#phenomenon-callouts" in home.inner_text()
    home.get_by_role("button", name="Encounter reference").click()
    page.get_by_role("heading", name="Unova Phenomena").wait_for()
    assert page.get_by_role("link", name="Alphapedia", exact=True).get_attribute("href") == WEBSITE
    assert page.get_by_role("link", name="PokeMMO Companion Discord").get_attribute("href") == COMPANION_DISCORD
    page.locator(".phenomenon-card").nth(7).wait_for()
    text = page.locator(".main").inner_text()
    for value in ("Emolga", "Village Bridge", "Alomomola", "Excadrill", "Surf", "#phenomenon-callouts"):
        assert value in text
    assert "Obsolete cached report" not in text
    assert page.get_by_text("More relay history").is_visible()
    assert page.locator(".main img").count() == 0
    assert page.get_by_role("button", name="Enlarge location screenshot").count() == 0
    assert relay_requests and all(url.startswith(app.srv.base_url) for url in relay_requests)

    search = page.get_by_role("searchbox", name="Search location")
    search.fill("Cueva Manantial")
    assert page.locator(".phenomenon-card").count() == 8
    assert page.get_by_text("Lower section", exact=True).is_visible()
    if output := os.environ.get("BATCH05_SCREENSHOTS"):
        page.get_by_text("Lower section", exact=True).scroll_into_view_if_needed()
        page.screenshot(path=Path(output) / "phenomena-wellspring.png", animations="disabled")
    search.fill("三草")
    assert page.locator(".phenomenon-card").count() == 1
    assert "exact spot unverified" in page.locator(".phenomenon-card").inner_text()
    search.fill("")

    with page.expect_popup() as pending:
        page.get_by_role("button", name="Pop out", exact=True).click()
    popout = pending.value
    try:
        popout.get_by_role("heading", name="Unova Phenomena").wait_for()
        popout.locator('button[title="Compact view"]').click()
        popout.get_by_text("Excadrill in Victory Road.").wait_for()
        assert popout.locator(".phenomenon-card img").count() == 0
        popout.locator('button[title="Expanded view"]').click()
        popout.get_by_role("link", name="Alphapedia Pheno List").wait_for()
    finally:
        popout.close()
    assert not page.errors


def test_verified_provider_links_and_no_relay_setup(app, page):
    go(page, app, "#/live/reports")
    assert page.get_by_role("link", name="Alphapedia", exact=True).get_attribute("href") == WEBSITE
    assert page.get_by_role("link", name="Alphapedia Discord").get_attribute("href") == ALPHAPEDIA_DISCORD
    go(page, app, "#/tools/links")
    assert WEBSITE in page.get_by_role("group", name="Alphapedia", exact=True).get_by_role("button").first.get_attribute("title")
    assert ALPHAPEDIA_DISCORD in page.get_by_role("group", name="Alphapedia Discord").get_by_role("button").first.get_attribute("title")
    go(page, app, "#/settings/sources")
    page.get_by_text("Alpha/Swarm report feed", exact=True).wait_for()
    assert page.get_by_role("checkbox", name="Enable Phenomenon reports").count() == 0
    pw.expect(page.get_by_text("Live callouts and pictures unavailable — relay not configured", exact=True)).to_be_visible()
    page.locator("[data-settings-group=system]").click()
    page.get_by_role("tab", name="Advanced", exact=True).click()
    page.get_by_role("heading", name="Advanced", exact=True).wait_for()
    assert page.get_by_label("Phenomenon relay override").count() == 0
    page.get_by_role("tab", name="About & credits", exact=True).click()
    page.get_by_role("heading", name="About the Developer").wait_for()
    pw.expect(page.locator(".settings-section-body dl.kv dd").first).to_have_text(__version__)
    assert page.get_by_role("link", name="GitHub", exact=True).get_attribute("href") == "https://github.com/haqzo"
    assert page.get_by_role("link", name="Alphapedia", exact=True).get_attribute("href") == WEBSITE
    assert page.get_by_role("link", name="Alphapedia Discord").get_attribute("href") == ALPHAPEDIA_DISCORD


@pytest.fixture
def reporting_app(data_dir):
    running = Running(data_dir, internal_reporting=True)
    yield running
    running.stop()


def test_reference_prefills_exact_spot_and_keeps_location_search_during_refresh(reporting_app, page):
    app = reporting_app
    app.ctx.settings.update({"live.community.enabled": True, "app.language": "en"})
    go(page, app, "#/live/phenomena")
    search = page.get_by_role("searchbox", name="Search location")
    search.fill("Puente Villa")
    card = page.locator(".phenomenon-card", has_text="Lower left of Village Bridge")
    card.get_by_text("Lower left of Village Bridge", exact=False).wait_for()
    provider = app.ctx.live.phenomena
    instant = datetime.now(timezone.utc)
    callout = {**fixture_at(0, instant - timedelta(seconds=30)), "message_id": "1574893888588615793"}
    provider.poll(LOCAL, 0, fetch=read(snapshot(instant, callout)))
    page.locator(f'[data-relay="{callout["message_id"]}"]').wait_for()
    assert search.input_value() == "Puente Villa"
    card.get_by_role("button", name="Report here").click()
    dialog = page.get_by_role("dialog")
    assert dialog.get_by_label("Exact spot").input_value() == "village-bridge-southwest"
    assert dialog.get_by_label("Choose a location", exact=True).input_value() == "unova:255"
    dialog.get_by_role("button", name="Cancel").click()
    card.get_by_role("button", name="Open in Location Explorer").click()
    page.locator(".loc-page").wait_for()
    assert page.url.endswith("#/tools/locations/unova%3A255")
    assert not page.errors


def test_local_reports_keep_species_and_spot_precision_after_restart(tmp_path, page):
    app = Running(tmp_path, internal_reporting=True)
    app.ctx.settings.update({"app.onboarded": True, "app.language": "en",
                             "live.community.enabled": True, "live.ntfy.enabled": False})
    try:
        for note, spot in [("Area only", ""), ("Documented spot", "village-bridge-southwest")]:
            go(page, app, "#/live/phenomena")
            page.get_by_role("searchbox", name="Search location").fill("Village Bridge")
            reference = page.locator(".phenomenon-card", has_text="Lower left of Village Bridge")
            reference.get_by_role("button", name="Report here").click()
            dialog = page.get_by_role("dialog")
            dialog.get_by_label("Exact spot").select_option(spot)
            dialog.get_by_role("combobox", name="When observed").select_option("already_active")
            dialog.get_by_role("combobox", name="Source of observation").select_option("firsthand")
            dialog.get_by_role("textbox", name="Short details (optional)").fill(note)
            dialog.get_by_role("button", name="Save report").click()
            pw.expect(dialog).to_have_count(0)
        reports = {row["body"]: row["id"] for row in app.ctx.live.community.phenomena()}
        assert set(reports) == {"Area only", "Documented spot"}
        encounters = {
            kind: app.ctx.live.community.submit(observation(app.ctx, kind=kind))["id"]
            for kind in ("alpha", "swarm")
        }
    finally:
        app.stop()

    restarted = Running(tmp_path)
    try:
        for kind, report_id in encounters.items():
            row = restarted.ctx.live.get(report_id)
            assert row["kind"] == kind and row["species_id"] == 25 and row["is_own"]
        area, exact = (restarted.ctx.live.get(reports[note]) for note in ("Area only", "Documented spot"))
        assert area["community"]["location_id"] == exact["community"]["location_id"] == "unova:255"
        assert not area["community"].get("spot_id")
        assert exact["community"]["spot_id"] == "village-bridge-southwest"
        assert area["status"]["ends_at"] is None and exact["status"]["ends_at"] is None
        go(page, restarted, "#/live/phenomena/" + exact["id"])
        pw.expect(page.get_by_text("Documented spot", exact=True).first).to_be_visible()
        if folder := os.environ.get("POKEMMO_COMMUNITY_SCREENSHOTS"):
            page.screenshot(path=Path(folder) / "qa02-phenomena-restart.png", animations="disabled")
    finally:
        restarted.stop()


@pytest.fixture
def isolated_report_app(tmp_path):
    running = Running(tmp_path)
    try:
        running.ctx.settings.update({"app.onboarded": True, "app.language": "en", "live.ntfy.enabled": False, "live.phenomena.enabled": False})
        yield running
    finally:
        running.stop()


def test_report_filter_detail_and_attribution(isolated_report_app, page):
    app = isolated_report_app
    now = datetime.now(timezone.utc)
    grass = {**fixture_at(0, now - timedelta(minutes=3)), "publisher":"Jamie",
             "description":"No Pheno exclusives here", "possible_pokemon":None, "image_url":None}
    dust = {**fixture_at(1, now - timedelta(minutes=4)), "type":"Dust", "location":"Victory Road",
            "publisher":"marianne","notes":"6F","required_hms":"Strength","image_url":None,
            "description":"Possibly found here: Excadrill","possible_pokemon":["Excadrill"]}
    app.ctx.live.phenomena.poll(LOCAL,0,fetch=read(snapshot(now,grass,dust)))
    go(page,app,"#/live/phenomena")
    search=page.get_by_role("searchbox",name="Search callouts")
    search.fill("marianne")
    card=page.locator(".phenomenon-report-card")
    pw.expect(card).to_have_count(1)
    pw.expect(card).to_contain_text("Strength")
    pw.expect(card.locator(".phenomenon-species img")).to_have_count(1)
    card.locator("button").first.click()
    pw.expect(page.locator(".phenomenon-report-card").first).to_have_attribute("data-relay",dust["message_id"])
    grass_card = page.locator(f'.phenomenon-report-card[data-relay="{grass["message_id"]}"]')
    pw.expect(grass_card).to_have_count(1)
    pw.expect(grass_card).to_have_attribute("data-kind", "grass")
    pw.expect(grass_card).to_contain_text("No Pheno exclusives here")
    pw.expect(grass_card.locator(".phenomenon-species")).to_have_count(0)
    assert not page.errors
