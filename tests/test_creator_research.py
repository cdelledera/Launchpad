import io
import json
import os
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from launchpad import jobs, post_media, providers
from launchpad.db import initialize
from launchpad.scoring import score, IG_PROFILE
from launchpad.security import Problem
from tests.apify_fixtures import MEDIA, fetch_media, mock_apify
from tests.test_workflows import Client


class CreatorResearch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"LAUNCHPAD_DATA":tmp.name,"LAUNCHPAD_ENV_FILE":str(Path(tmp.name)/"missing"),
            "DATABASE_URL":"","APIFY_TOKEN":"fixture_test_only","APIFY_BACKUP_TOKENS":"",
            "LAUNCHPAD_REQUIRE_CREDITS":"0","LAUNCHPAD_ORIGIN":""})
        env.start(); self.addCleanup(env.stop)
        initialize()
        self.client=Client()
        self.client.guest()

    def test_large_collection_and_snapshots_before_post_filters(self):
        handles = [f"creator{i}" for i in range(32)]
        cfg = {"platform":"TikTok","handles":handles,"limit":1,"budget":0.01,"mode":"live"}
        q = self.client.request("/api/credits/quote","POST",cfg)
        self.assertTrue(q["ready"] and q["unlimited"])
        self.assertGreater(q["estimated_credits"],0)
        self.assertNotIn("cap_micros",q)
        job, posts = self.client.fixture_run(platform="Instagram",handles=handles,start="2000-01-01",end="2000-01-02",limit=1)
        self.assertEqual((job["status"],len(posts)),("Complete",0))
        profiles=self.client.request("/api/competitors")["profiles"]
        self.assertEqual(len(profiles),32)
        self.assertEqual((profiles[0]["following"],profiles[0]["followers"],profiles[0]["joined"]),(240,5000,"March 2021"))
        self.assertTrue(all("caption" not in p and "latestPosts" not in p for p in profiles))
        self.assertEqual(len(self.client.request("/api/jobs/"+job["id"]+"/results")["profiles"]),32)
        self.client.fixture_run(handles=handles[:1],limit=1)
        self.assertEqual(len(self.client.request("/api/competitors")["profiles"]),32)
        other=Client();other.guest()
        self.assertEqual(other.request("/api/competitors")["profiles"],[])

    def test_post_downloads_and_workspace_boundary(self):
        _,posts=self.client.fixture_run(limit=1)
        p=posts[0]
        self.assertEqual((p["audio"],p["breakdown"]["score_max"]),("Original sound",10))
        for key,signature in (("post",b"ftyp"),("audio",b"ID3"),("thumbnail",bytes.fromhex("ffd8ff"))):
            with patch.object(post_media, "fetch_file", side_effect=fetch_media):
                content=self.client.request(p["downloads"][key])
            self.assertIn(signature,content[:20])
        visitor=Client();visitor.guest()
        visitor.request(p["downloads"]["audio"],expected=404)
        self.assertEqual(post_media.media_url("https://not-a-cdn.example/file.mp4"),"")
        self.assertEqual(post_media.media_url("https://127.0.0.1/local"),"")
        self.assertFalse(post_media.record_in_store("https://api.apify.com/v2/key-value-stores/other/records/file","mine"))

    def test_archived_posts_do_not_offer_or_fetch_sample_media(self):
        archived = {"mode":"demo", "snapshot_id":"old", "video_url":"https://cdninstagram.com/sample.mp4"}
        result = post_media.present(dict(archived))
        self.assertEqual((result["downloads"], result["thumbnail"]), ({}, ""))
        with patch.object(post_media, "fetch_file") as fetch:
            for kind in ("preview", "thumbnail", "post", "audio"):
                with self.assertRaises(Problem) as error:
                    post_media.download(json.dumps(archived), kind)
                self.assertEqual(error.exception.status, 410)
            fetch.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required for media extraction")
    def test_expired_media_fallbacks_and_carousel_archive(self):
        sample = MEDIA
        post = {"mode":"live", "handle":"test", "external_id":"example", "media":"Reel",
                "video_url":"https://v.tiktokcdn.com/video.mp4", "thumbnail":"https://v.tiktokcdn.com/expired.jpg",
                "audio_url":"https://v.tiktokcdn.com/expired.mp3"}

        def fetch(url, target, room, authorization):
            if "expired" in url:
                raise Problem(410, "Expired fixture")
            source = sample / ("sample.mp4" if url.endswith(".mp4") else "sample.jpg")
            target.write_bytes(source.read_bytes())

        def read(kind):
            status, headers, stream = post_media.download(json.dumps(post), kind)
            self.assertEqual(status, 200)
            return dict(headers)["Content-Type"], b"".join(stream)

        with patch.object(post_media, "fetch_file", side_effect=fetch):
            kind, preview = read("thumbnail")
            self.assertEqual((kind, preview[:3]), ("image/jpeg", bytes.fromhex("ffd8ff")))
            kind, track = read("audio")
            self.assertEqual((kind, track[:3]), ("audio/mpeg", b"ID3"))
            post.update(media="Carousel", media_items=[{"kind":"image","url":"https://v.tiktokcdn.com/page.jpg"},
                                                     {"kind":"video","url":post["video_url"]}])
            kind, content = read("post")
            self.assertEqual(kind, "application/zip")
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                self.assertEqual(archive.namelist(), ["01.jpg", "02.mp4"])
                self.assertEqual(archive.read("02.mp4"), (sample/"sample.mp4").read_bytes())

    def test_queued_legacy_runs_retain_their_original_actor_options(self):
        for platform in ("Instagram", "TikTok"):
            with self.subTest(platform=platform):
                cfg = providers.config({"platform":platform, "handles":["creator"]})
                cfg["budget"] = 1
                payload = providers.actor_input(cfg, "creator", time.time())
                flag = "includeAboutSection" if platform=="Instagram" else "shouldDownloadVideos"
                self.assertIs(payload[flag], False)
                self.assertNotIn("shouldDownloadCovers", payload)

    def test_tracked_profile_and_logged_profile_visits(self):
        data={"handle":"test.creator","platform":"TikTok","profile_mode":"live"}
        with mock_apify():
            quote = self.client.request("/api/accounts/profile-quote","POST",data)
            data.update(funding=quote["source"],request_id="test-profile-request")
            acct=self.client.request("/api/accounts","POST",data,expected=201)
            while jobs.tick(): pass
        dashboard=self.client.request("/api/analytics")
        current=dashboard["accounts"][0]
        self.assertEqual(current["profile_status"],"Complete")
        self.assertEqual((current["profile"]["total_likes"],current["history"][0]["following_count"]),(68000,180))
        self.assertEqual(self.client.request("/api/competitors")["profiles"],[])
        published={"account_id":acct["id"],"media":"Video","url":"https://www.tiktok.com/@test.creator/video/123",
                   "published":time.time()-400,"observed":time.time()-60,"metrics":{"views":100},"profile_visits":0}
        saved=self.client.request("/api/published","POST",published)
        self.client.request("/api/published/"+saved["id"]+"/observations","POST",
                            dict(published,observed=time.time(),profile_visits=16))
        history=self.client.request("/api/analytics")["posts"][0]["history"]
        self.assertEqual([m["profile_visits"] for m in history],[0,16])
        self.client.request("/api/published/"+saved["id"]+"/observations","POST",dict(published,profile_visits=-1),expected=400)

    def test_hidden_counts_and_provider_media(self):
        g=score({"followers":10000,"likes":300,"comments":3,"views":999999},"Instagram",model=IG_PROFILE)
        self.assertEqual(g["score"],8.5)
        self.assertEqual(score({"likes":100,"comments":2},"Instagram",model=IG_PROFILE)["score"],3)
        self.assertIsNone(score({"likes":0,"comments":2},"Instagram",model=IG_PROFILE)["score"])
        row={"id":"100","authorMeta":{"name":"test","fans":50},"text":"","createTime":time.time()-600,
             "mediaUrls":["https://api.apify.com/v2/key-value-stores/abc/records/test.mp4"],
             "videoMeta":{"coverUrl":"https://a.tiktokcdn.com/cover.jpg"},
             "musicMeta":{"musicName":"original sound - creator","playUrl":"https://a.tiktok.com/sound.mp3"}}
        p=providers.normalize("TikTok",row,"test",time.time(),model=providers.TIKTOK)
        self.assertEqual((p["caption"],p["audio"]),("","Original sound"))
        result=post_media.present(dict(p,mode="live",snapshot_id="snapshot"))
        self.assertEqual(set(result["downloads"]),{"post","audio","thumbnail"})
        self.assertNotIn("key-value-stores",str(result))
