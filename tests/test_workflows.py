import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from launchpad import credential_files, providers
from launchpad.app import application
from launchpad.db import data_dir, db, initialize
from launchpad.jobs import tick
from launchpad.security import add_key, vault
from tests.apify_fixtures import fixtures, mock_apify


class Client:
    """Exercise the real WSGI entry point, cookies, headers and transactions."""
    def __init__(self):
        self.cookie = ""
        self.csrf = ""

    def request(self, route, method="GET", data=None, *, raw=None, headers=None, expected=200):
        path, _, query = route.partition("?")
        payload = raw if raw is not None else json.dumps(data or {}).encode() if method != "GET" else b""
        env = {"REQUEST_METHOD":method, "PATH_INFO":path, "QUERY_STRING":query,
               "HTTP_HOST":"127.0.0.1:8800", "HTTP_ORIGIN":"http://127.0.0.1:8800",
               "HTTP_X_LAUNCHPAD":"1", "HTTP_X_CSRF_TOKEN":self.csrf, "HTTP_COOKIE":self.cookie,
               "REMOTE_ADDR":"127.0.0.1", "wsgi.input":io.BytesIO(payload),
               "CONTENT_LENGTH":str(len(payload)), "CONTENT_TYPE":"application/json", **(headers or {})}
        captured = []
        result = b"".join(application(env, lambda status, head: captured.extend([int(status[:3]), head])))
        status, headers_out = captured
        meta = dict(headers_out)
        body = json.loads(result) if meta["Content-Type"].startswith("application/json") else result
        if status != expected:
            raise AssertionError(f"{method} {path}: expected {expected}, received {status}: {body if isinstance(body,dict) else 'binary'}")
        cookies = SimpleCookie(self.cookie)
        for name, value in headers_out:
            if name != "Set-Cookie": continue
            new_cookie = SimpleCookie(value)
            for key, entry in new_cookie.items():
                if not entry["httponly"] or entry["samesite"] != "Strict":
                    raise AssertionError("Session cookie flags missing")
                if entry["max-age"] == "0":
                    cookies.pop(key,None)
                else:
                    cookies[key] = entry.value
        self.cookie = "; ".join(f"{k}={v.value}" for k,v in cookies.items())
        if isinstance(body,dict) and body.get("user"):
            self.csrf = body["user"]["csrf"]
        return body

    def guest(self):
        return self.request("/api/auth/guest","POST",expected=201)

    def signup(self, email="owner@example.test"):
        return self.request("/api/auth/signup","POST",{"email":email,"password":"local fixture password 28"},expected=201)

    def run(self, **overrides):
        body = {"platform":"Instagram","handles":["@example","example"],"days":30,"limit":4, **overrides}
        q=self.request("/api/credits/quote","POST",body)
        body.update(funding=q["source"],price_version=q["version"],max_credits=q["max_credits"],request_id=os.urandom(16).hex())
        item = self.request("/api/jobs","POST",body,expected=202)["id"]
        while tick(): pass
        j = self.request("/api/jobs/"+item)
        return j, self.request("/api/jobs/"+item+"/results")["posts"]

    def fixture_run(self, **overrides):
        with mock_apify():
            return self.run(**overrides)


class Workflows(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        flags = {"LAUNCHPAD_REQUIRE_CREDITS":"0","APIFY_TOKEN":"","APIFY_BACKUP_TOKENS":"","LAUNCHPAD_DATA":str(self.directory/"data"),"LAUNCHPAD_KEY_DIR":str(self.directory/"keys"),
                 "DATABASE_URL":"","LAUNCHPAD_ORIGIN":"","LAUNCHPAD_MASTER_KEY":"","LAUNCHPAD_MASTER_KEY_FILE":""}
        self.env = patch.dict(os.environ,flags)
        self.env.start(); self.addCleanup(self.env.stop)
        initialize(); self.client = Client()

    def test_full_collection_to_published_history(self):
        c = self.client; c.guest()
        group = c.request("/api/groups","POST",{"name":"Studio","platform":"Instagram","handles":"@example, @creator example"})
        self.assertEqual(c.request("/api/groups")["groups"][0]["handles"],["creator","example"])
        c.request("/api/groups/"+group["id"],"PUT",{"name":"Updated","platform":"Instagram","handles":["example"]})
        job, posts = c.fixture_run(handles="example,creator",media=["Reel","Image"],limit=4)
        self.assertEqual(job["status"],"Complete")
        self.assertTrue(posts and all(p["mode"]=="live" and p["media"] in ("Image","Reel") for p in posts))
        self.assertTrue(all(sum(p["handle"]==h for p in posts)<=4 for h in ("example","creator")))
        chosen = next(p for p in posts if p["breakdown"]["states"]["likes"]=="hidden")
        self.assertIsNone(chosen["breakdown"]["metrics"]["likes"])
        again, repeated = c.fixture_run(handles=["example","creator"],media=["Reel","Image"])
        self.assertNotEqual(again["id"],job["id"])
        self.assertEqual({p["id"] for p in posts},{p["id"] for p in repeated})
        self.assertTrue({p["snapshot_id"] for p in posts}.isdisjoint({p["snapshot_id"] for p in repeated}))
        idea = c.request("/api/ideas/from-post","POST",{"snapshot_id":chosen["snapshot_id"]},expected=201)
        self.assertEqual(idea["reference"]["url"],chosen["url"])
        self.assertEqual(idea["source_mode"],"live")
        self.assertEqual(idea["breakdown"],chosen["breakdown"])
        changed = dict(idea, status="Complete", overall="Try a shorter opening.", metrics=idea["breakdown"]["metrics"], reasons=idea["breakdown"]["states"])
        newer = c.request("/api/ideas/"+idea["id"],"PUT",changed)
        c.request("/api/ideas/"+idea["id"],"PUT",changed,expected=409)
        self.assertEqual(newer["source_id"],chosen["id"])
        now=time.time()-2
        a=c.request("/api/accounts","POST",{"platform":"Instagram","handle":"mywork","label":"Main"},expected=201)["id"]
        for delta,followers in [(100,1000),(50,1010)]:
            c.request(f"/api/accounts/{a}/observations","POST",{"observed":now-delta,"followers":followers,"following":20})
        post=c.request("/api/published","POST",{"account_id":a,"idea_id":idea["id"],"url":"https://www.instagram.com/p/mypost/",
                       "media":"Reel","published":now-86400,"observed":now-10,
                       "metrics":{"views":20000,"followers":1000,"likes":4},"reasons":{"comments":"disabled"}})
        c.request("/api/published/"+post["id"]+"/observations","POST",{"observed":now,"metrics":{"views":24000,"followers":1010}})
        dashboard=c.request("/api/analytics")
        self.assertEqual(len(dashboard["accounts"][0]["history"]),2)
        published=dashboard["posts"][0]
        self.assertEqual((published["source_id"],published["idea_id"]),(chosen["id"],idea["id"]))
        self.assertEqual(len(published["history"]),2)
        c.request("/api/jobs/"+job["id"],"DELETE")
        retained=c.request("/api/ideas")["ideas"][0]
        self.assertEqual(retained["reference"]["url"],chosen["url"])
        self.assertEqual(retained["source_id"],chosen["id"])
        c.signup(); self.assertEqual(c.request("/api/ideas")["ideas"][0]["id"],idea["id"])

    def test_tiktok_date_selection_and_duplicates(self):
        self.client.guest()
        _,rows=self.client.fixture_run(platform="TikTok",media=["Slideshow"],limit=8)
        self.assertTrue(rows)
        for p in rows:
            self.assertEqual(p["media"],"Slideshow")
            self.assertEqual(p["breakdown"]["states"]["plays"],"not_applicable")
            self.assertIsNone(p["breakdown"]["play_adjustment"])
        _,none=self.client.fixture_run(start="2000-01-01",end="2000-01-02")
        self.assertFalse(none)
        self.client.request("/api/jobs","POST",{"platform":"Instagram","handles":["bad/handle"],"limit":1},expected=400)

    def test_vault_scope_session_and_plaintext_absence(self):
        c=self.client; c.guest()
        secret="apify_test_local_fixture_12345"
        c.request("/api/keys","POST",{"label":"Primary","key":secret},expected=405)
        ws=c.request("/api/credits")["workspace_id"]
        with db() as d:
            key=add_key(d,{"ws":ws},"Primary",secret)["id"]
            key2=add_key(d,{"ws":ws},"Backup","apify_test_local_fixture_67890")["id"]
        listing=c.request("/api/keys")["keys"]
        self.assertEqual([k["role"] for k in listing],["Primary","Backup 1"])
        self.assertTrue(all(set(k)=={"id","role","label","created"} for k in listing))
        with db() as d: rec=d.one("SELECT * FROM credentials WHERE id=?",(key,))
        self.assertNotIn(secret,rec["ciphertext"])
        self.assertEqual(rec["ciphertext"],credential_files.FILE_MARKER)
        file=credential_files.location(rec["ws"],key)
        self.assertEqual(file.stat().st_mode & 0o777,0o600)
        envelope=credential_files.read_file(file)
        self.assertNotIn(secret,envelope)
        self.assertEqual(vault("open",envelope,rec["ws"],key),secret)
        with self.assertRaises(Exception): vault("open",envelope,rec["ws"],key2)
        self.assertNotIn(secret.encode(),(data_dir()/"launchpad.sqlite").read_bytes())
        self.assertFalse((data_dir()/"master.key").exists())
        self.assertEqual(len(list((self.directory/"keys").glob("*.key"))),1)
        c.request("/api/keys/"+key2+"/primary","POST",expected=405)
        self.assertEqual(c.request("/api/keys")["keys"][0]["id"],key)
        other=Client(); other.guest(); self.assertEqual(other.request("/api/keys")["keys"],[])
        other.request("/api/keys/"+key,"DELETE",expected=404)
        c.request("/api/keys/"+key,"DELETE",headers={"HTTP_X_CSRF_TOKEN":"invalid"},expected=403)
        c.request("/api/keys/"+key,"DELETE",headers={"HTTP_ORIGIN":"https://other.example"},expected=403)
        c.request("/api/keys/"+key,"DELETE"); self.assertEqual(len(c.request("/api/keys")["keys"]),1)
        self.assertFalse(file.exists())
        previous=c.cookie
        c.request("/api/auth/logout","POST"); c.cookie=previous
        c.request("/api/keys",expected=401)

    def test_apify_certificate_roots_on_mac(self):
        missing = SimpleNamespace(cafile=None, capath=None)
        with (patch.object(providers.sys, "platform", "darwin"),
              patch.dict(os.environ, {}, clear=True),
              patch.object(providers.ssl, "get_default_verify_paths", return_value=missing),
              patch.object(providers.os.path, "isfile", return_value=True),
              patch.object(providers.ssl, "create_default_context") as create):
            providers.provider_tls_context()
            create.assert_called_once_with(cafile="/etc/ssl/cert.pem")
            for name in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
                with self.subTest(name=name), patch.dict(os.environ, {name: "explicit-trust-source"}):
                    create.reset_mock()
                    providers.provider_tls_context()
                    create.assert_called_once_with(cafile=None)
        context = providers.provider_tls_context()
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, providers.ssl.CERT_REQUIRED)

    def test_fallback_only_on_rejected_credentials(self):
        c=self.client; c.signup()
        tokens=["fixture_local_bad_primary","fixture_local_valid_backup"]
        os.environ.update(APIFY_TOKEN=tokens[0],APIFY_BACKUP_TOKENS=tokens[1])
        calls=[]
        def fake(method,path,key,body=None,query=None):
            calls.append((method,path,key))
            if path.startswith("actors/"):
                if key==tokens[0]: raise providers.ProviderError(401)
                self.assertNotIn("maxTotalChargeUsd",query)
                return {"data":{"id":"remote-fixture","defaultDatasetId":"dataset-fixture"}}
            self.assertEqual(key,tokens[1])
            if path.startswith("actor-runs/"): return {"data":{"status":"SUCCEEDED","usageTotalUsd":0.0026,"defaultDatasetId":"dataset-fixture"}}
            return [{"username":"example","followersCount":200,"latestPosts":list(fixtures("Instagram","example",time.time()-2,1))}]
        with patch.object(providers,"remote",side_effect=fake):
            j,rows=c.run(mode="live")
        self.assertEqual((j["status"],j["cost"],len(rows),j["credit_charged"]),("Complete",.0026,1,0))
        self.assertEqual([x[2] for x in calls[:2]],tokens)
        for failure in (providers.ProviderError(429),providers.ProviderError("network",True)):
            with patch.object(providers,"remote",side_effect=failure) as fn:
                j,_=c.run(mode="live")
            self.assertEqual(fn.call_count,1)
            self.assertEqual(j["status"],"Failed")

    def test_cross_workspace_records_and_drafts(self):
        c=self.client; c.guest(); j,posts=c.fixture_run(limit=1)
        i=c.request("/api/ideas","POST",{"type":"Original","platform":"TikTok","title":""})
        other=Client(); other.guest()
        other.request("/api/jobs/"+j["id"]+"/results",expected=404)
        other.request("/api/ideas/"+i["id"],"DELETE",expected=404)
        other.request("/api/ideas/from-post","POST",{"snapshot_id":posts[0]["snapshot_id"]},expected=404)
        self.assertEqual(other.request("/api/ideas")["ideas"],[])
        c.request("/api/jobs","POST",{"platform":"TikTok","handles":["t"],"mode":"live"},expected=400)

    def test_history_pagination_and_real_history_gate(self):
        c=self.client;c.guest()
        for label in ("First run","Second run","Third run"):
            c.fixture_run(name=label,limit=1)
        one=c.request("/api/jobs?limit=1");self.assertEqual(one["next_offset"],1)
        two=c.request("/api/jobs?limit=1&offset=1");self.assertNotEqual(one["jobs"][0]["id"],two["jobs"][0]["id"])
        pick=c.request("/api/jobs?limit=1&q=First")
        self.assertEqual(pick["jobs"][0]["name"],"First run")
        self.assertIsNone(pick["next_offset"])
        for platform in ("Instagram","TikTok"):
            r=c.request("/api/learning","POST",{"platform":platform,"action":"status"})
            self.assertEqual((r["eligible"],r["versions"]),(0,[]))
            c.request("/api/learning","POST",{"platform":platform,"action":"train"},expected=409)

    def test_original_views_and_static_limits(self):
        c=self.client
        html=c.request("/").decode()
        self.assertIn("Your Channel Analytics",html); self.assertIn("Script Analyzer",html)
        self.assertIn('id="sidebar"',html); self.assertIn('type="module"',html)
        for asset in ("script.js","ui.js","theme.js","app.js","editor.js","planner.js","analytics.js","research.js","style.css","mark.svg"):
            self.assertGreater(len(c.request("/"+asset)),100)
        for private in ("/.env","/.env.example","/.private/master.key","/launchpad/security.py","/run.py"):
            c.request(private,expected=404)

    def test_video_render_and_private_download(self):
        import shutil
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")): self.skipTest("FFmpeg unavailable")
        try: import PIL
        except ImportError: self.skipTest("Pillow unavailable")
        c=self.client;c.guest()
        original=self.directory/"sample.mp4"
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=80x80:r=12","-t","1","-c:v","libx264","-pix_fmt","yuv420p",str(original)],check=True)
        raw=original.read_bytes()
        asset=c.request("/api/assets","POST",raw=raw,expected=201)
        t=c.request("/api/timelines","POST",{"clips":[{"asset":asset["id"],"start":0,"end":.75}],"resolution":480,
                    "aspect":"1:1","variations":2,"overlays":[{"text":"Test edit","start":0,"end":.5}]})
        job=c.request("/api/timelines/"+t["id"]+"/render","POST",expected=202)
        tick()
        result=c.request("/api/jobs/"+job["id"])
        self.assertEqual((result["status"],result["saved"]),("Complete",2),result["note"])
        for index in (1,2):
            edited=c.request("/api/exports/"+job["id"]+"/"+str(index))
            self.assertIn(b"ftyp",edited[:20])
        self.assertEqual(c.request("/api/assets/"+asset["id"]),raw)
        self.assertEqual(c.request("/api/assets/"+asset["id"],headers={"HTTP_RANGE":"bytes=0-15"},expected=206),raw[:16])
        other=Client();other.guest();other.request("/api/exports/"+job["id"]+"/1",expected=404)
