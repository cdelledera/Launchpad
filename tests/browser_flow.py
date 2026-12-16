"""Real Chromium user journey. Run separately where the app can listen on localhost."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class BrowserFlow(unittest.TestCase):
    def test_creator_journey_and_settings(self):
        from playwright.sync_api import sync_playwright, expect
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            env=dict(os.environ,LAUNCHPAD_REQUIRE_CREDITS="0",APIFY_TOKEN="",APIFY_BACKUP_TOKENS="",LAUNCHPAD_DATA=str(Path(temp)/"data"),LAUNCHPAD_KEY_DIR=str(Path(temp)/"keys"),
                     LAUNCHPAD_ENV_FILE=str(Path(temp)/"absent"),DATABASE_URL="",LAUNCHPAD_ORIGIN="",LAUNCHPAD_MASTER_KEY="",LAUNCHPAD_MASTER_KEY_FILE="")
            server=subprocess.Popen([sys.executable,"-m","tests.apify_fixtures","--port","0"],cwd=root,env=env,stdout=subprocess.PIPE,text=True)
            try:
                url=server.stdout.readline().strip().split()[-1]
                with sync_playwright() as playwright:
                    browser=playwright.chromium.launch(channel=os.getenv("LAUNCHPAD_TEST_BROWSER") or None)
                    try:
                        page=browser.new_page(viewport={"width":1300,"height":900}); errors=[]
                        page.on("pageerror",lambda err: errors.append(str(err))); page.goto(url)
                        expect(page.get_by_label("Data source")).to_have_count(0)
                        expect(page.get_by_role("button",name="Try sample scrape")).to_have_count(0)
                        page.on("dialog",lambda dlg: dlg.accept())
                        expect(page.get_by_text("Unlimited credits",exact=True)).to_be_visible()
                        page.get_by_label("Creator usernames").fill(", ".join(f"tester{i}" for i in range(25)))
                        expect(page.locator("#start-credit-estimate")).to_have_text("480 estimated credits")
                        expect(page.locator("#estimate")).not_to_contain_text("Estimated Apify usage")
                        expect(page.get_by_label("Live payment source")).to_have_count(0)
                        page.get_by_label("Creator usernames").fill("sample.creator, sample.two")
                        page.get_by_label("Posts per creator").fill("2")
                        page.get_by_role("button",name="Start collection").click()
                        expect(page.get_by_role("link",name="Download thumbnail").first).to_be_visible()
                        with page.expect_download() as download:
                            page.get_by_role("link",name="Download thumbnail").first.click()
                        self.assertTrue(download.value.suggested_filename.endswith(".jpg"))
                        self.assertFalse(page.locator("#result-cards").get_by_text("Independent plays",exact=True).count())
                        page.get_by_role("link",name="Creator Groups",exact=True).click()
                        expect(page.get_by_role("heading",name="@sample.two")).to_be_visible()
                        page.get_by_role("link",name="Content Scraper",exact=True).click()
                        page.get_by_role("button",name="Plan Content From This Post").first.click()
                        dlg=page.get_by_role("dialog")
                        expect(dlg.get_by_role("textbox", name="Reference concept", exact=True)).to_be_visible()
                        a=dlg.locator(".reference-fields").bounding_box(); b=dlg.locator(".plan-fields").bounding_box()
                        self.assertLess(a["x"],b["x"]); self.assertLess(abs(a["y"]-b["y"]),20)
                        dlg.get_by_role("textbox", name="Reference link", exact=True).fill("link to add tomorrow")
                        dlg.get_by_role("textbox", name="Reference concept", exact=True).fill("Reference concept notes")
                        expect(dlg.get_by_role("group", name="Reference idea").get_by_role("textbox", name="Caption", exact=True)).to_be_visible()
                        dlg.get_by_role("textbox", name="Overall idea", exact=True).fill("My reference plan")
                        dlg.get_by_role("button",name="Add reference field").click()
                        dlg.get_by_label("Field name",exact=True).fill("Shot notes")
                        dlg.get_by_label("Shot notes",exact=True).fill("Hold for the reveal")
                        dlg.get_by_role("button",name="Save draft").click()
                        expect(page.get_by_role("heading",name="My reference plan")).to_be_visible()
                        page.get_by_role("link",name="Account Analytics",exact=True).click()
                        page.get_by_role("button",name="Add account",exact=True).click()
                        dlg.get_by_label("Creator handle").fill("my.workspace")
                        dlg.get_by_label("Account data").select_option("live")
                        dlg.get_by_role("button",name="Save account").click()
                        expect(page.get_by_role("heading",name="@my.workspace")).to_be_visible()
                        page.get_by_role("link",name="Content Organizer",exact=True).click()
                        organizer = page.locator("#organizer")
                        expect(organizer).to_be_visible()
                        log_btn = organizer.get_by_role("button", name="Log published post").first
                        log_btn.scroll_into_view_if_needed()
                        expect(log_btn).to_be_visible()
                        log_btn.click()
                        dlg.get_by_label("Published URL").fill("https://www.instagram.com/p/example/")
                        dlg.get_by_label("Profile visits",exact=True).fill("32")
                        dlg.get_by_label("Views",exact=True).fill("1000")
                        dlg.get_by_label("Followers",exact=True).fill("500")
                        dlg.get_by_label("Comments availability").select_option("disabled")
                        dlg.get_by_role("button",name="Save measurement").click()
                        expect(page.get_by_role("button",name="Details",exact=True)).to_be_visible()
                        page.get_by_role("link",name="Settings",exact=True).click()
                        page.get_by_role("button",name="Dark mode").click();page.reload()
                        expect(page.locator("html")).to_have_attribute("data-theme","dark")
                        expect(page.get_by_role("heading",name="Scrape credits")).to_be_visible()
                        expect(page.get_by_text("Unlimited credits",exact=True)).to_be_visible()
                        expect(page.get_by_label("Apify token")).to_have_count(0)
                        page.get_by_role("link",name="YouTube",exact=True).click()
                        expect(page.get_by_role("button",name="Connect with YouTube (OAuth)")).to_be_visible()
                        page.get_by_role("link",name="Script Analyzer",exact=True).click()
                        page.get_by_placeholder("Paste your script here...").fill("An example with at least twenty characters.")
                        page.get_by_role("button",name="Analyze Script").click()
                        expect(page.get_by_role("heading", name="Hook Rewrites")).to_be_visible()
                        page.get_by_role("link",name="Video Editor",exact=True).click()
                        page.locator("#upload-video").set_input_files(str(root/"tests/media/sample.mp4"))
                        expect(page.locator('#editor input[name="rights"]')).to_have_count(0)
                        with page.expect_response(lambda r: "/api/" in r.url and r.request.method == "POST") as resp_info:
                            page.get_by_role("button",name="Upload original").click()
                        resp = resp_info.value
                        if resp.status not in (200, 201):
                            try:
                                body = resp.text()
                            except Exception:
                                body = "<unavailable>"
                            self.fail(f"Upload failed ({resp.status}) at {resp.url}: {body}")
                        add_clip_btn = page.get_by_role("button", name=re.compile(r"add clip", re.I)).first
                        expect(add_clip_btn).to_be_visible(timeout=15000)
                        add_clip_btn.click()
                        seek=page.get_by_role("slider",name="Timeline playhead")
                        seek.fill("0.8")
                        page.get_by_role("button",name="Split at playhead").click()
                        expect(page.locator(".timeline-clip")).to_have_count(2)
                        clips = page.locator(".timeline-clip")
                        initial_order = clips.all_text_contents()
                        clips.first.drag_to(clips.last)
                        self.assertEqual(clips.all_text_contents(), initial_order[::-1])
                        page.get_by_role("button",name="Cut range",exact=True).click()
                        dlg.get_by_role("button",name="Cut range",exact=True).click()
                        expect(page.locator(".timeline-clip")).to_have_count(3)
                        page.get_by_role("button",name="Delete clip").click()
                        expect(page.locator(".timeline-clip")).to_have_count(2)
                        page.get_by_role("button",name="Randomize framing").click()
                        self.assertGreater(float(page.locator('[name="v-zoom"]').input_value()),1)
                        seek.fill("0")
                        page.get_by_role("button",name="Add text",exact=True).click()
                        dlg.get_by_label("Overlay, hook or ending text").fill("First line\nSecond line")
                        dlg.get_by_role("combobox",name="Style",exact=True).select_option("Snapchat")
                        dlg.get_by_label("Horizontal",exact=False).fill("0.35")
                        dlg.get_by_role("button",name="Save overlay").click()
                        frame=page.locator("#player-wrap").bounding_box()
                        strip=page.locator("#live-text .preview-text")
                        expect(strip).to_be_visible()
                        band=strip.bounding_box()
                        self.assertAlmostEqual(band["x"],frame["x"],delta=0.5)
                        self.assertAlmostEqual(band["width"],frame["width"],delta=0.5)
                        page.get_by_role("textbox", name="Project name").fill("Edited sample")
                        page.get_by_role("button",name="Save project").click()
                        expect(page.get_by_text("Edited sample",exact=True)).to_be_visible()
                        page.get_by_role("button",name="Queue export").click()
                        expect(page.get_by_role("link",name="Download 1")).to_be_visible(timeout=35000)
                        page.set_viewport_size({"width":390,"height":844})
                        page.get_by_role("button",name="Toggle feature menu").click()
                        page.get_by_role("link",name="Content Scraper",exact=True).click()
                        expect(page.get_by_role("button",name="Start collection")).to_be_visible()
                        self.assertFalse(errors,errors)
                    finally:
                        browser.close()
            finally:
                server.terminate();server.wait(timeout=10)

if __name__=="__main__":
    unittest.main()
