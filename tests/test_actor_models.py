import csv
import itertools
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
        self.assertEqual(calls[0][0],{"usernames":["example"],"includeAboutSection":False})
        self.assertEqual(calls[0][1]["maxTotalChargeUsd"],"0.002600")
        post=posts[0]
        self.assertEqual(post["provenance"]["actor"],"dSCLg0C3YEZ83HzYX")
        self.assertEqual((post["provenance"]["offset"],post["provenance"]["post_index"]),(0,0))
        grade=post["breakdown"]
        self.assertEqual((grade["model"],grade["method"],grade["score"]),(IG_PROFILE,"profile_interactions",50))
        self.assertEqual(grade["states"]["views"],"not_applicable")
        self.assertEqual(grade["states"]["saves"],"not_applicable")
        with db() as d:
            self.assertEqual(d.one("SELECT cursor_pos FROM tasks WHERE job_id=?",(job["id"],))["cursor_pos"],1)
        idea=self.client.request("/api/ideas/from-post","POST",{"snapshot_id":post["snapshot_id"]},expected=201)
        self.assertEqual(idea["breakdown"],grade)

    def test_tiktok_payload_floor_and_flat_or_nested_rows(self):
        base=dict(createTimeISO="2026-01-14T12:00:00Z",playCount=100,diggCount=20,collectCount=4,
                  commentCount=0,shareCount=3,repostCount=999)
        rows=[dict(base,webVideoUrl="https://www.tiktok.com/@example/video/100",**{"authorMeta.fans":80}),
              dict(base,id="200",authorMeta={"name":"example","fans":0},isSlideshow=True)]
        cfg=dict(platform="TikTok",mode="live",handles=["example","other"],budget=.99)
        q=self.client.request("/api/credits/quote","POST",cfg)
        self.assertFalse(q["ready"])
        self.assertIn("$1.00",q["reason"])
        with patch.object(providers,"remote") as remote:
            self.client.request("/api/jobs","POST",dict(cfg,request_id=uid()),expected=400)
            remote.assert_not_called()
        calls,transport=self.transport("GdWCkxBtKWOsKjdch",rows)
        with transport:
            job,posts=self.client.run(mode="live",platform="TikTok",limit=3,budget=.50,
                                      start="2026-01-01",end="2026-02-01")
        self.assertEqual((job["status"],job["saved"]),("Complete",2))
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][0],{"profiles":["example"],"resultsPerPage":3,"profileScrapeSections":["videos"],
            "profileSorting":"latest","shouldDownloadVideos":False,"oldestPostDateUnified":"2026-01-01","newestPostDate":"2026-02-01"})
        self.assertEqual(calls[0][1]["maxTotalChargeUsd"],"0.500000")
        self.assertEqual(job["config"]["pricing"]["estimate_micros"],16000)
        self.assertEqual({p["media"] for p in posts},{"Video","Slideshow"})
        for p in posts:
            g=p["breakdown"]
            self.assertEqual((g["model"],g["weighted_engagement"],g["metrics"]["views"]),(TIKTOK,47,100))
            self.assertTrue(all(g["states"][k]=="not_applicable" for k in ("plays","reposts")))
        self.assertEqual({p["breakdown"]["metrics"]["followers"] for p in posts},{80,0})

    def reference(self,url):
        return self.client.request("/api/ideas","POST",{"type":"Reference","reference":{"url":url}})

    def test_reference_job_row_availability_idempotency_and_ownership(self):
        idea=self.reference("https://instagram.com/reel/AbC_10/?utm_source=share")
        path="/api/ideas/"+idea["id"]+"/reference-"
        q=self.client.request(path+"quote","POST",{})
        self.assertEqual((q["source"],q["cap_micros"],q["max_credits"]),("testing",4500,0))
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
        self.assertEqual(calls[0][1]["maxTotalChargeUsd"],"0.004500")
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

    def test_sample_reference_works_without_host_key_or_apify(self):
        with patch.dict(os.environ,{"APIFY_TOKEN":""}),patch.object(providers,"remote") as remote:
            _,posts=self.client.run(limit=1)
            idea=self.client.request("/api/ideas/from-post","POST",{"snapshot_id":posts[0]["snapshot_id"]},expected=201)
            path="/api/ideas/"+idea["id"]+"/reference-"
            q=self.client.request(path+"quote","POST",{})
            self.assertEqual((q["source"],q["ready"]),("demo",True))
            self.client.request(path+"score","POST",{"request_id":uid()},expected=202)
            while jobs.tick(): pass
            result=self.client.request(path+"score")["lookup"]
            self.assertEqual((result["mode"],result["breakdown"]["model"]),("demo",IG_REFERENCE))
            self.assertEqual(result["breakdown"]["states"]["shares"],"not_reported")
            remote.assert_not_called()

    def test_all_actor_equations_and_supported_inputs(self):
        for model,(platform,fields) in MODELS.items():
            csv_rows=csv.DictReader(line.decode() for line in formula_catalog(platform,model))
            scenarios=set()
            for values,row in zip(itertools.product((None,0,1),repeat=len(fields)),csv_rows,strict=True):
                grade=score(dict(zip(fields,values)),platform,model=model)
                scenarios.add(row["scenario"])
                self.assertEqual(row["equation"],grade["formula"])
                self.assertTrue(all(grade["states"][k]=="not_applicable" for k in set(FIELDS)-set(fields)))
                self.assertTrue(grade["score"] is None or math.isfinite(grade["score"]) and 0<=grade["score"]<=100)
            self.assertEqual(len(scenarios),3**len(fields))
        profile=lambda **kw: score(kw,"Instagram",model=IG_PROFILE)
        self.assertEqual(profile(followers=1000,views=2000,likes=50,age_hours=24)["score"],60)
        self.assertEqual(profile(views=1000,comments=25)["score"],50)
        self.assertIsNone(profile(views=0,likes=2,followers=100)["score"])
        self.assertEqual(profile(likes=0,followers=10)["score"],0)
        self.assertIsNone(profile(likes=100)["score"])
