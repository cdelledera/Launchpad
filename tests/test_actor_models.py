import csv
import itertools
import json
import math
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from launchpad import jobs, providers
from launchpad.db import db, initialize, uid
from launchpad.scoring import FIELDS, IG_PROFILE, IG_REFERENCE, MODELS, TIKTOK, formula_catalog, score
from tests.test_workflows import Client


class ActorModels(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env=patch.dict(os.environ,{"LAUNCHPAD_DATA":folder.name,"LAUNCHPAD_ENV_FILE":str(Path(folder.name)/"absent"),
            "APIFY_TOKEN":"fixture_actor_key","APIFY_BACKUP_TOKENS":"","DATABASE_URL":"",
            "LAUNCHPAD_REQUIRE_CREDITS":"0","LAUNCHPAD_ORIGIN":""})
        env.start()
        self.addCleanup(env.stop)
        initialize()
        self.client=Client()
        self.client.guest()

    def transport(self,actor,rows):
        calls=[]
        def exchange(method,path,key,body=None,query=None):
            self.assertEqual(key,"fixture_actor_key")
            if method=="POST":
                self.assertEqual(path,"actors/"+actor+"/runs")
                calls.append((body,query))
                return {"data":{"id":"example-run","defaultDatasetId":"example-data"}}
            if path=="actor-runs/example-run":
                return {"data":{"status":"SUCCEEDED","defaultDatasetId":"example-data","usageTotalUsd":.0025}}
            self.assertEqual(path,"datasets/example-data/items")
            self.assertEqual(query["offset"],0)
            return rows
        return calls,patch.object(providers,"remote",side_effect=exchange)

    def test_instagram_profile_contract_filters_and_cursor(self):
        recent={"type":"Image","timestamp":time.time()-86400,"likesCount":40,"commentsCount":5}
        rows=[{"username":"example","followersCount":1000,"latestPosts":[
            dict(recent,id="image",shortCode="One",childPosts=[dict(recent,id="child",shortCode="Child")]),
            dict(recent,id="reel",shortCode="Two",type="Video",productType="clips",videoViewCount=2000),
            dict(recent,id="old",shortCode="Old",timestamp=time.time()-100*86400)]}]
        calls,transport=self.transport("dSCLg0C3YEZ83HzYX",rows)
        with transport:
            job,posts=self.client.run(mode="live",limit=100,lookup=True,media=["Image"])
        self.assertEqual((job["status"],job["found"],job["saved"],job["config"]["limit"]),("Complete",3,1,12))
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][0],{"usernames":["example"],"includeAboutSection":True})
        self.assertNotIn("maxTotalChargeUsd",calls[0][1])
        post=posts[0]
        self.assertEqual(post["provenance"]["actor"],"dSCLg0C3YEZ83HzYX")
        self.assertEqual((post["provenance"]["offset"],post["provenance"]["post_index"]),(0,0))
        grade=post["breakdown"]
        self.assertEqual((grade["model"],grade["method"],grade["score"]),(IG_PROFILE,"mini_engagement",10))
        self.assertEqual(grade["states"]["views"],"not_applicable")
        self.assertEqual(grade["states"]["saves"],"not_applicable")
        with db() as d:
            self.assertEqual(d.one("SELECT cursor_pos FROM tasks WHERE job_id=?",(job["id"],))["cursor_pos"],1)
        idea=self.client.request("/api/ideas/from-post","POST",{"snapshot_id":post["snapshot_id"]},expected=201)
        self.assertEqual(idea["breakdown"],grade)

    def test_uncapped_tiktok_and_flat_or_nested_rows(self):
        base=dict(createTimeISO="2026-01-14T12:00:00Z",playCount=100,diggCount=20,collectCount=4,
                  commentCount=0,shareCount=3,repostCount=999)
        rows=[dict(base,webVideoUrl="https://www.tiktok.com/@example/video/100",**{"authorMeta.fans":80}),
              dict(base,id="200",authorMeta={"name":"example","fans":0},isSlideshow=True)]
        cfg=dict(platform="TikTok",mode="live",handles=["example","other"],budget=.99)
        q=self.client.request("/api/credits/quote","POST",cfg)
        self.assertTrue(q["ready"])
        self.assertNotIn("cap_micros",q)
        calls,transport=self.transport("GdWCkxBtKWOsKjdch",rows)
        with transport:
            job,posts=self.client.run(mode="live",platform="TikTok",limit=3,budget=.50,
                                      start="2026-01-01",end="2026-02-01")
        self.assertEqual((job["status"],job["saved"]),("Complete",2))
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][0],{"profiles":["example"],"resultsPerPage":3,"profileScrapeSections":["videos"],
            "profileSorting":"latest","shouldDownloadVideos":True,"shouldDownloadCovers":True,"shouldDownloadSlideshowImages":True,"oldestPostDateUnified":"2026-01-01","newestPostDate":"2026-02-01"})
        self.assertNotIn("maxTotalChargeUsd",calls[0][1])
        self.assertEqual(job["config"]["pricing"]["estimate_micros"],19900)
        self.assertEqual({p["media"] for p in posts},{"Video","Slideshow"})
        for p in posts:
            g=p["breakdown"]
            self.assertEqual((g["model"],g["weighted_engagement"],g["metrics"]["views"]),(TIKTOK,47,100))
            self.assertTrue(all(g["states"][k]=="not_applicable" for k in ("plays","reposts")))
        self.assertEqual({p["breakdown"]["metrics"]["followers"] for p in posts},{80,0})

    def test_tiktok_creator_medians_repeated_scrapes_and_saved_results(self):
        base = {"authorMeta":{"name":"example","fans":1_000_000}, "createTime":time.time()-3*86400}
        peers = [dict(base, id=str(i), playCount=v, diggCount=5000, shareCount=10)
                 for i, v in enumerate([80_000, 90_000, 100_000, 110_000, 8_000_000], 1)]
        target = dict(base, id="90", playCount=300_000, diggCount=15_000)
        missing = dict(base, id="91", shareCount=20)
        young = dict(base, id="92", playCount=99, createTime=time.time()-3600)
        photo = dict(base, id="93", playCount=99, isSlideshow=True)
        conflict = dict(base, id="94", playCount=0, diggCount=16)
        def scrape(client, rows):
            _, transport = self.transport("GdWCkxBtKWOsKjdch", rows)
            with transport:
                job, posts = client.run(platform="TikTok", mode="live", limit=20)
            self.assertEqual(job["status"], "Complete")
            return job["id"], {p["external_id"]:p for p in posts}

        first, posts = scrape(self.client, [target, young, *peers, missing, photo, conflict, target])
        snapshot = posts["90"]["snapshot_id"]
        grade = posts["90"]["breakdown"]
        self.assertEqual((grade["score"],grade["baseline"]["posts"],grade["baseline"]["median"]),(67.5,5,100_000))
        self.assertEqual((posts["91"]["breakdown"]["method"],posts["91"]["breakdown"]["score"]),
                         ("creator_interactions",66.67))
        self.assertEqual(posts["94"]["breakdown"]["method"],"conflicting_zero")
        idea = self.client.request("/api/ideas/from-post","POST",{"snapshot_id":snapshot},expected=201)
        self.assertEqual(idea["breakdown"],grade)
        _, again = scrape(self.client,[target,peers[0]])
        repeated = again["90"]["breakdown"]
        self.assertEqual((repeated["baseline"],repeated["score"]),(grade["baseline"],grade["score"]))
        self.assertGreaterEqual(repeated["metrics"]["age_hours"],grade["metrics"]["age_hours"])
        other = Client()
        other.guest()
        _, isolated = scrape(other,[target])
        self.assertEqual(isolated["90"]["breakdown"]["method"],"tiktok_engagement_only")
        _, later = scrape(self.client,[dict(base,id="95",playCount=8_000_000)])
        self.assertGreater(later["95"]["breakdown"]["baseline"]["posts"],5)

        # An upgrade uses the observations available to the original collection.
        with db() as d:
            data = json.loads(d.one("SELECT payload FROM observations WHERE id=?",(snapshot,))["payload"])
            old = dict(grade,version="LP-3.0/tiktok-post",method="view_reach",score=12.34)
            data["breakdown"] = old
            d.run("UPDATE observations SET payload=?,score_value=?,method=? WHERE id=?",
                  (json.dumps(data),old["score"],old["method"],snapshot))
            d.run("DELETE FROM schema_version WHERE version=6")
        initialize()
        updated = self.client.request("/api/jobs/"+first+"/results")["posts"]
        post = next(p for p in updated if p["snapshot_id"]==snapshot)
        self.assertEqual(post["breakdown"],grade)
        with db() as d:
            row = d.one("SELECT payload,score_value,method FROM observations WHERE id=?",(snapshot,))
            self.assertEqual(json.loads(row["payload"])["original_breakdown"],old)
            self.assertEqual((row["score_value"],row["method"]),(grade["score"],grade["method"]))

    def reference(self,url):
        return self.client.request("/api/ideas","POST",{"type":"Reference","reference":{"url":url}})

    def test_reference_job_row_availability_idempotency_and_ownership(self):
        idea=self.reference("https://instagram.com/reel/AbC_10/?utm_source=share")
        path="/api/ideas/"+idea["id"]+"/reference-"
        q=self.client.request(path+"quote","POST",{})
        self.assertEqual((q["source"],q["estimate_micros"],q["max_credits"]),("testing",4500,0))
        self.client.request(path+"score","POST",{"reference_url":"instagram.com/p/Other","request_id":uid()},expected=409)
        visitor=Client();visitor.guest()
        visitor.request(path+"score",expected=404)
        visitor.request(path+"score","POST",{"request_id":uid()},expected=404)
        payload={"request_id":uid(),"reference_url":"https://www.instagram.com/reel/AbC_10/"}
        job=self.client.request(path+"score","POST",payload,expected=202)
        self.assertEqual(self.client.request(path+"score","POST",{"request_id":uid()},expected=202),job)
        row={"shortcode":"AbC_10","post_type":"Reel","owner_follower_count":1000,"view_count":None,
             "play_count":2000,"like_count":0,"likes_hidden":True,"comment_count":0,"comments_disabled":True,
             "save_count":0,"share_count":0,"repost_count":5,"metrics_availability":{
                 "share_count":"currently_unavailable","save_count":"available"}}
        calls,transport=self.transport("LjQn99w1uTJa26p3T",[dict(row,shortcode="Other"),row])
        with transport:
            while jobs.tick(): pass
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][0],{"postUrls":["https://www.instagram.com/reel/AbC_10/"]})
        self.assertNotIn("maxTotalChargeUsd",calls[0][1])
        self.assertEqual(self.client.request(path+"score","POST",payload,expected=202),job)
        lookup=self.client.request(path+"score")["lookup"];grade=lookup["breakdown"]
        self.assertEqual((lookup["status"],lookup["mode"],grade["model"],grade["method"]),("Complete","live",IG_REFERENCE,"play_reach"))
        self.assertEqual((grade["weighted_engagement"],grade["score"],grade["metrics"]["saves"]),(25,66.94,0))
        self.assertEqual([grade["states"][k] for k in ("likes","comments","shares")],["hidden","disabled","not_reported"])
        self.assertIsNone(grade["play_adjustment"])
        self.client.request("/api/ideas/"+idea["id"],"PUT",{"reference":{"url":"other reference text"}})
        self.assertIsNone(self.client.request(path+"score")["lookup"])
        self.client.request(path+"quote","POST",{},expected=400)
        self.client.request(path+"score","POST",{"request_id":uid()},expected=400)

    def test_reference_provider_failure_and_insufficient_data_are_distinct(self):
        for case,rows,expected in [("Fail",[{"success":False,"postCode":"Fail","error":"Private"}],"Failed"),
                ("NoMetrics",[{"shortcode":"NoMetrics","post_type":"Image"}],"Complete"),
                ("Wrong",[{"shortcode":"SomeoneElse","view_count":100}],"Failed")]:
            with self.subTest(case=case):
                path="/api/ideas/"+self.reference("instagram.com/p/"+case)["id"]+"/reference-score"
                self.client.request(path,"POST",{"request_id":uid()},expected=202)
                _,transport=self.transport("LjQn99w1uTJa26p3T",rows)
                with transport:
                    while jobs.tick(): pass
                lookup=self.client.request(path)["lookup"]
                self.assertEqual(lookup["status"],expected)
                if expected=="Complete": self.assertIsNone(lookup["breakdown"]["score"])
                else: self.assertIsNone(lookup["breakdown"])

    def test_archived_sample_reference_requires_a_real_post_before_a_live_lookup(self):
        idea=self.reference("https://www.instagram.com/p/demo0123456789abcd/")
        base="/api/ideas/"+idea["id"]
        with patch.object(providers,"remote") as remote:
            self.client.request(base+"/reference-quote","POST",{},expected=400)
            self.client.request(base+"/reference-score","POST",{"request_id":uid()},expected=400)
            self.client.request(base,"PUT",{"reference":{"url":"https://www.instagram.com/p/Real123/"}})
            self.client.request(base+"/reference-quote","POST",{"mode":"demo"},expected=400)
            self.assertTrue(self.client.request(base+"/reference-quote","POST",{})["ready"])
            self.assertEqual(self.client.request("/api/jobs?kind=reference")["jobs"],[])
            remote.assert_not_called()

    def test_all_actor_equations_and_supported_inputs(self):
        for model,(platform,fields) in MODELS.items():
            csv_rows=csv.DictReader(line.decode() for line in formula_catalog(platform,model))
            scenarios=set()
            for values,row in zip(itertools.product((None,0,1),repeat=len(fields)),csv_rows,strict=True):
                grade=score(dict(zip(fields,values)),platform,model=model)
                scenarios.add(row["scenario"])
                self.assertEqual(row["equation"],grade["formula"])
                if model == TIKTOK:
                    with_peers = score(dict(zip(fields,values)),platform,model=model,baseline=(5,100))
                    self.assertEqual((row["creator_history_method"],row["creator_history_equation"]),
                                     (with_peers["method"],with_peers["formula"]))
                self.assertTrue(all(grade["states"][k]=="not_applicable" for k in set(FIELDS)-set(fields)))
                self.assertTrue(grade["score"] is None or math.isfinite(grade["score"]) and 0<=grade["score"]<=100)
            self.assertEqual(len(scenarios),3**len(fields))
        profile=lambda **kw: score(kw,"Instagram",model=IG_PROFILE)
        self.assertEqual(profile(followers=1000,views=2000,likes=50,age_hours=24)["score"],7)
        self.assertIsNone(profile(views=1000,comments=25)["score"])
        self.assertEqual(profile(views=0,likes=2,followers=100)["score"],4.67)
        self.assertEqual(profile(followers=10000,likes=300,comments=3)["score"],8.5)
        self.assertEqual(profile(likes=0,followers=10)["score"],0)
        self.assertIsNone(profile(likes=100)["score"])
