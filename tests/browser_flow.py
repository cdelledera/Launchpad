"""Real Chromium user journey. Run separately where the app can listen on localhost."""
import os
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
                     DATABASE_URL="",LAUNCHPAD_ORIGIN="",LAUNCHPAD_MASTER_KEY="",LAUNCHPAD_MASTER_KEY_FILE="")
            server=subprocess.Popen([sys.executable,"run.py","--port","0"],cwd=root,env=env,stdout=subprocess.PIPE,text=True)
            try:
                url=server.stdout.readline().strip().split()[-1]
                with sync_playwright() as playwright:
                    browser=playwright.chromium.launch()
                    try:
                        page=browser.new_page(viewport={"width":1300,"height":900}); errors=[]
                        page.on("pageerror",lambda err: errors.append(str(err))); page.goto(url)
                        page.get_by_label("Data source").select_option("live")
                        expect(page.get_by_text("0 credits during testing")).to_be_visible()
                        expect(page.get_by_label("Live payment source")).to_have_count(0)
                        page.get_by_label("Data source").select_option("demo")
                        page.get_by_label("Creator usernames").fill("sample.creator, sample.two")
                        page.get_by_label("Posts per creator").fill("2")
                        page.get_by_role("button",name="Start collection").click()
                        page.get_by_role("button",name="Plan Content From This Post").first.click()
                        dlg=page.get_by_role("dialog")
                        expect(dlg.get_by_label("Reference concept",exact=True)).to_be_visible()
                        dlg.get_by_label("Reference link",exact=True).fill("link to add tomorrow")
                        dlg.get_by_label("Overall idea",exact=True).fill("My reference plan")
                        dlg.get_by_role("button",name="Add reference field").click()
                        dlg.get_by_label("Field name",exact=True).fill("Shot notes")
                        dlg.get_by_label("Shot notes",exact=True).fill("Hold for the reveal")
                        dlg.get_by_role("button",name="Save draft").click()
                        expect(page.get_by_role("heading",name="My reference plan")).to_be_visible()
                        page.get_by_role("link",name="Account Analytics",exact=True).click()
                        page.get_by_role("button",name="Add account",exact=True).click()
                        dlg.get_by_label("Creator handle").fill("my.workspace")
                        dlg.get_by_role("button",name="Save account").click()
                        page.get_by_role("link",name="Content Organizer",exact=True).click()
                        page.get_by_role("button",name="Log Published Post").first.click()
                        dlg.get_by_label("Published URL").fill("https://www.instagram.com/p/example/")
                        dlg.get_by_label("Views",exact=True).fill("1000")
                        dlg.get_by_label("Followers",exact=True).fill("500")
                        dlg.get_by_label("Comments availability").select_option("disabled")
                        dlg.get_by_role("button",name="Save measurement").click()
                        expect(page.get_by_role("button",name="Details",exact=True)).to_be_visible()
                        page.get_by_role("link",name="Settings",exact=True).click()
                        page.get_by_role("button",name="Dark mode").click();page.reload()
                        expect(page.locator("html")).to_have_attribute("data-theme","dark")
                        expect(page.get_by_role("heading",name="Scrape credits")).to_be_visible()
                        expect(page.get_by_text("0 credits per scrape")).to_be_visible()
                        expect(page.get_by_label("Apify token")).to_have_count(0)
                        page.get_by_role("link",name="YouTube",exact=True).click()
                        page.get_by_role("button",name="Connect with YouTube (OAuth)").click()
                        expect(page.get_by_text("12,450",exact=True)).to_be_visible()
                        page.get_by_role("link",name="Script Analyzer",exact=True).click()
                        page.get_by_placeholder("Paste your script here...").fill("An example with at least twenty characters.")
                        page.get_by_role("button",name="Analyze Script").click()
                        expect(page.get_by_role("heading",name="Analysis Results")).to_be_visible()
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
