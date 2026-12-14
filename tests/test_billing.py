import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from launchpad import billing, credential_files, host_tokens, jobs, providers
from launchpad.db import db, initialize, uid
from launchpad.security import add_key, vault
from tests.test_workflows import Client


class CreditWorkflows(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env_file = self.root / ".env"
        flags = {"LAUNCHPAD_REQUIRE_CREDITS":"1", "LAUNCHPAD_ENV_FILE": str(self.env_file), "LAUNCHPAD_DATA": str(self.root/"data"), "LAUNCHPAD_KEY_DIR": str(self.root/"master"),
                 "LAUNCHPAD_CREDENTIAL_DIR": str(self.root/"tokens"), "DATABASE_URL": "",
                 "LAUNCHPAD_MASTER_KEY": "", "LAUNCHPAD_MASTER_KEY_FILE": "", "LAUNCHPAD_ORIGIN": ""}
        env = patch.dict(os.environ, flags)
        env.start()
        for name in host_tokens.NAMES:
            os.environ.pop(name,None)
        self.addCleanup(env.stop)
        initialize()
        self.c = Client()
        self.c.guest()
        self.ws = self.c.request("/api/credits")["workspace_id"]
        self.cfg = {"platform":"Instagram","handles":["example"],"limit":100,"days":30,
                    "mode":"live","budget":10,"funding":"workspace"}

    def hosted(self, ws, amount):
        self.env_file.write_text("APIFY_TOKEN=fixture_hosted_test_key\n")
        self.env_file.chmod(0o600)
        with db() as d:
            billing.grant(d, credential_files.HOST_SPACE, 1)
            billing.grant(d, ws, amount)

    def reviewed(self, c=None, cfg=None):
        c = c or self.c
        cfg = cfg or self.cfg
        q = c.request("/api/credits/quote", "POST", cfg)
        return dict(cfg, funding=q["source"], max_credits=q["max_credits"],
                    price_version=q["version"], request_id=uid())

    def test_live_rate_card_and_retired_sample_requests(self):
        with patch.dict(os.environ, LAUNCHPAD_REQUIRE_CREDITS="0"):
            for platform,days,expected in [("Instagram",30,20),("TikTok",None,1002),("TikTok",30,1262)]:
                cfg = dict(self.cfg, platform=platform, days=days)
                del cfg["mode"]
                q = self.c.request("/api/credits/quote","POST",cfg)
                self.assertEqual((q["estimated_credits"],q["source"],q["ready"]),(expected,"testing",False))
                self.assertIn("APIFY_TOKEN",q["reason"])
        with patch.object(providers,"remote") as remote:
            retired = dict(self.cfg, mode="demo", request_id=uid())
            for route in ("credits/quote","jobs","accounts/profile-quote"):
                self.c.request("/api/"+route,"POST",dict(retired,handle="example"),expected=400)
            self.c.request("/api/accounts","POST",{"platform":"TikTok","handle":"test","profile_mode":"demo"},expected=400)
            self.c.request("/api/accounts/profile-quote","POST",{"platform":"TikTok","handle":"test","profile_mode":"demo"},expected=400)
            self.c.request("/api/accounts","POST",{"platform":"TikTok","handle":"test","profile_mode":"live","mode":"demo"},expected=400)
            self.assertEqual(self.c.request("/api/analytics")["accounts"],[])
            self.assertEqual(self.c.request("/api/jobs")["jobs"],[])
            # A sample queued by an older app must never reach Apify after an upgrade.
            with db() as d:
                cfg = dict(providers.config(self.cfg), mode="demo")
                item = jobs.submit(d,self.ws,"scrape","Archived run",cfg)
                d.run("INSERT INTO tasks(job_id,handle,stage) VALUES(?,?,'ready')",(item,"example"))
            while jobs.tick(): pass
            job = self.c.request("/api/jobs/"+item)
            self.assertEqual((job["status"],job["cost"]),("Failed",0))
            remote.assert_not_called()

    def test_host_token_is_shared_without_revealing_or_accepting_visitor_keys(self):
        self.hosted(credential_files.HOST_SPACE,100)
        with db() as d: add_key(d,{"ws":self.ws},"Legacy private key","fixture_only_personal_key")
        other=Client(); other.guest()
        other.request("/api/keys","POST",{"key":"fixture_only_visitor_key"},expected=405)
        self.assertEqual(other.request("/api/keys")["keys"],[])
        for c in (self.c,other):
            q=c.request("/api/credits/quote","POST",dict(self.cfg,funding="auto"))
            self.assertEqual((q["source"],q["max_credits"],q["ready"]),("shared",2,True))
            self.assertNotIn("fixture_hosted_test_key",str(c.request("/api/credits"))+str(q))
        self.c.request("/api/jobs","POST",dict(self.cfg,funding="personal"),expected=400)
        self.assertEqual(other.request("/api/credits")["shared_balance"],101)

    def test_live_testing_accepts_empty_wallets_without_a_provider_cap(self):
        os.environ.pop("LAUNCHPAD_REQUIRE_CREDITS")
        access = self.c.request("/api/credits")
        self.assertFalse(access["credits_required"])
        self.assertEqual((access["workspace_balance"],access["shared_balance"]), (0,0))
        self.c.request("/api/jobs","POST",dict(self.cfg,request_id=uid()),expected=400)
        os.environ["APIFY_TOKEN"] = "fixture_live_testing_key"
        for platform, estimate in (("Instagram",20),("TikTok",1262)):
            with self.subTest(platform=platform):
                cfg = dict(self.cfg,platform=platform)
                quote = self.c.request("/api/credits/quote","POST",cfg)
                self.assertEqual((quote["source"],quote["ready"],quote["max_credits"],quote["available"],quote["live_credits"]),
                                 ("testing",True,0,None,estimate))
                payload = dict(cfg,request_id=uid())
                job = self.c.request("/api/jobs","POST",payload,expected=202)["id"]
                self.assertEqual(self.c.request("/api/jobs","POST",payload,expected=202)["id"],job)
                def actor(method,path,key,body=None,query=None):
                    self.assertEqual(key,"fixture_live_testing_key")
                    if path.startswith("actors/"):
                        self.assertNotIn("maxTotalChargeUsd",query)
                        return {"data":{"id":"fixture-run","defaultDatasetId":"fixture-data"}}
                    if path.startswith("actor-runs/"):
                        return {"data":{"status":"SUCCEEDED","defaultDatasetId":"fixture-data","usageTotalUsd":.012}}
                    return [{"username":"example","followersCount":0,"latestPosts":[]}] if platform=="Instagram" else []
                with patch.object(providers,"remote",side_effect=actor):
                    while jobs.tick(): pass
                record = self.c.request("/api/jobs/"+job)
                self.assertEqual((record["status"],record["credit_status"],record["credit_reserved"],
                                  record["credit_charged"],record["cost"]),("Complete","free",0,0,.012))
        with db() as d:
            self.assertEqual(d.one("SELECT COUNT(*) AS n FROM credit_entries")["n"],0)

    def test_testing_quote_cannot_opt_out_of_metered_billing_and_old_jobs_keep_their_terms(self):
        self.hosted(self.ws,80)
        paid = self.c.request("/api/jobs","POST",self.reviewed(),expected=202)["id"]
        with patch.dict(os.environ,{"LAUNCHPAD_REQUIRE_CREDITS":"0"}):
            payload = self.reviewed()
            free = self.c.request("/api/jobs","POST",payload,expected=202)["id"]
            with db() as d:
                self.assertEqual(billing.balance(d,self.ws),78)
                d.run("UPDATE jobs SET canceled=1 WHERE id=?", (paid,))
            with patch.object(providers,"remote",side_effect=AssertionError("Canceled job contacted Apify")):
                self.assertTrue(jobs.tick())
            self.assertEqual(self.c.request("/api/jobs/"+paid)["status"],"Canceled")
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],80)
        self.c.request("/api/jobs","POST",dict(payload,request_id=uid()),expected=409)
        self.assertEqual(self.c.request("/api/jobs","POST",payload,expected=202)["id"],free)
        with db() as d: d.run("UPDATE jobs SET canceled=1 WHERE id=?",(free,))
        with patch.object(providers,"remote",side_effect=AssertionError("Canceled jobs must not contact Apify")):
            while jobs.tick(): pass
        self.assertEqual(self.c.request("/api/jobs/"+free)["credit_charged"],0)
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],80)

    def test_host_env_private_template_quotes_backup_order_and_precedence(self):
        self.assertTrue(host_tokens.init_env())
        self.assertEqual(self.env_file.stat().st_mode & 0o777,0o600)
        self.env_file.write_text('APIFY_TOKEN="fixture_host_primary" # primary\n'
                                 "APIFY_BACKUP_TOKENS=fixture_host_backup,fixture_host_primary\n")
        self.assertFalse(host_tokens.init_env())
        ids=host_tokens.configured()
        self.assertEqual(list(ids.values()),["fixture_host_primary","fixture_host_backup"])
        with patch.dict(os.environ,{"APIFY_TOKEN":"fixture_override_key"}):
            self.assertEqual(list(host_tokens.configured().values()),
                             ["fixture_override_key","fixture_host_backup","fixture_host_primary"])
        self.env_file.chmod(0o644)
        self.assertFalse(host_tokens.available())
        self.assertFalse(self.c.request("/api/credits/quote","POST",self.cfg)["ready"])
        self.c.request("/.env",expected=404)

    def test_paid_run_quote_retry_and_settlement(self):
        self.hosted(self.ws,131)
        self.cfg.update(platform="TikTok")
        self.c.request("/api/jobs","POST",self.cfg,expected=409)
        payload=self.reviewed()
        self.c.request("/api/jobs","POST",dict(payload,max_credits=1),expected=409)
        job=self.c.request("/api/jobs","POST",payload,expected=202)["id"]
        self.assertEqual(self.c.request("/api/jobs","POST",payload,expected=202)["id"],job)
        self.c.request("/api/jobs","POST",dict(payload,limit=50),expected=409)
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],4)
        self.c.request("/api/jobs","POST",dict(payload,request_id=uid()),expected=402)
        def actor(method,path,key,body=None,query=None):
            self.assertEqual(key,"fixture_hosted_test_key")
            if path.startswith("actors/"):
                self.assertEqual(query["maxTotalChargeUsd"],"0.631000")
                return {"data":{"id":"example-run","defaultDatasetId":"example-data"}}
            if path.startswith("actor-runs/"):
                return {"data":{"status":"SUCCEEDED","defaultDatasetId":"example-data","usageTotalUsd":.12}}
            return []
        with patch.object(providers,"remote",side_effect=actor):
            while jobs.tick(): pass
        j=self.c.request("/api/jobs/"+job)
        self.assertEqual((j["credit_status"],j["credit_reserved"],j["credit_charged"]),("settled",127,24))
        self.assertNotIn("credit_payer",j)
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],107)
        with db() as d:
            billing.settle(d,job,0)
            self.assertEqual(billing.balance(d,self.ws),107)
        self.c.request("/api/jobs/"+job,"DELETE")
        self.c.request("/api/jobs","POST",payload,expected=410)
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],107)

    def test_shared_pool_no_cookie_refill_or_concurrent_double_spend(self):
        self.hosted(credential_files.HOST_SPACE,100)
        self.cfg.update(platform="TikTok",days=None)
        clients=[Client(),Client()]
        for c in clients: c.guest()
        payloads=[self.reviewed(c,dict(self.cfg,funding="shared")) for c in clients]
        def reserve(i):
            try:
                return clients[i].request("/api/jobs","POST",payloads[i],expected=202)["id"]
            except AssertionError as err:
                if "received 402" not in str(err): raise
                return None
        with ThreadPoolExecutor(max_workers=2) as executor:
            wins=[v for v in executor.map(reserve,range(2)) if v]
        self.assertEqual(len(wins),1)
        self.assertEqual(self.c.request("/api/credits")["shared_balance"],0)
        with db() as d: d.run("UPDATE jobs SET canceled=1 WHERE id=?",(wins[0],))
        with patch.object(providers,"remote",side_effect=AssertionError("Canceled before submission")):
            while jobs.tick(): pass
        self.assertEqual(self.c.request("/api/credits")["shared_balance"],101)

    def test_unknown_cost_holds_until_operator_reconciles(self):
        self.hosted(self.ws,60)
        item=self.c.request("/api/jobs","POST",self.reviewed(),expected=202)["id"]
        with patch.object(providers,"remote",side_effect=providers.ProviderError("uncertain",True)):
            while jobs.tick(): pass
        j=self.c.request("/api/jobs/"+item)
        self.assertEqual((j["credit_status"],j["credit_charged"]),("review",None))
        self.c.request("/api/jobs/"+item,"DELETE",expected=409)
        self.c.request("/api/workspace","DELETE",{"confirm":"DELETE"},expected=409)
        with db() as d:
            billing.settle(d,item,.007,review_only=True)
            billing.settle(d,item,.003,review_only=True)
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],58)

    def test_existing_account_logout_restores_original_browser_wallet(self):
        account=Client()
        account.signup("existing@example.test")
        account_ws=account.request("/api/credits")["workspace_id"]
        with db() as d: billing.grant(d,self.ws,17)
        self.c.request("/api/auth/login","POST",{"email":"existing@example.test",
                       "password":"local fixture password 28"},expected=201)
        self.assertEqual(self.c.request("/api/credits")["workspace_id"],account_ws)
        self.c.request("/api/auth/logout","POST")
        restored=self.c.request("/api/credits")
        self.assertEqual((restored["workspace_id"],restored["workspace_balance"]),(self.ws,17))

    def test_refund_when_local_key_cannot_open_before_submit(self):
        self.hosted(self.ws,60)
        item=self.c.request("/api/jobs","POST",self.reviewed(),expected=202)["id"]
        with patch.object(jobs,"secret_for",side_effect=RuntimeError("fixture vault unavailable")), \
             patch.object(providers,"remote",side_effect=AssertionError("Local vault failed first")) as remote:
            while jobs.tick(): pass
        remote.assert_not_called()
        job=self.c.request("/api/jobs/"+item)
        self.assertEqual((job["status"],job["credit_status"],job["credit_charged"]),("Failed","settled",0))
        self.assertEqual(self.c.request("/api/credits")["workspace_balance"],60)

    def test_existing_envelope_migration_file_rollback_and_removal(self):
        key=uid(); token="legacy_fixture_for_migration"
        with db() as d:
            envelope=vault("seal",token,self.ws,key)
            d.run("INSERT INTO credentials VALUES(?,?,?,?,?,?)",(key,self.ws,"apify","Old label",envelope,1))
        initialize(); initialize()
        file=credential_files.location(self.ws,key)
        self.assertEqual(file.read_text(),envelope)
        with db() as d:
            self.assertEqual(jobs.secret_for(d,self.ws,key),token)
            self.assertEqual(d.one("SELECT ciphertext FROM credentials WHERE id=?",(key,))["ciphertext"],credential_files.FILE_MARKER)
        initial=set(file.parent.iterdir())
        with self.assertRaises(RuntimeError):
            with db() as d:
                add_key(d,{"ws":self.ws},"Rollback","fixture_will_be_rolled_back")
                raise RuntimeError("roll back")
        self.assertEqual(set(file.parent.iterdir()),initial)
        self.c.request("/api/workspace","DELETE",{"confirm":"DELETE"})
        self.assertFalse(file.exists())


if __name__ == "__main__":
    unittest.main()
