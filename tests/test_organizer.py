import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from launchpad.db import db, dump, initialize, uid
from tests.test_workflows import Client


class Organizer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        flags = {"LAUNCHPAD_DATA":str(Path(temp.name)/"data"),"DATABASE_URL":"","LAUNCHPAD_ORIGIN":"",
                 "APIFY_TOKEN":"","APIFY_BACKUP_TOKENS":""}
        env = patch.dict(os.environ,flags)
        env.start()
        self.addCleanup(env.stop)
        initialize()
        self.c = Client()
        self.c.guest()

    def test_arbitrary_and_incomplete_reference_links_with_named_fields(self):
        fields = [{"scope":"plan","name":"Shot list","value":"Desk then window"},
                  {"scope":"reference","name":"Shot list","value":"Starts with a wide shot"}]
        idea=self.c.request("/api/ideas","POST",{"type":"Reference","status":"In Progress","overall":"Next video",
                    "caption":"New caption","finished_url":"an editing draft","custom_fields":fields,
                    "reference":{"url":"http://example.org/notes","concept":"Light changes across a room","concept_2":"Color","concept_3":"Window"}})
        for typed in ("https://vimeo.com/1234","link to find later","https://","data:text/plain,notes",""):
            new_fields=[dict(fields[0],name="Locations"),fields[1]]
            edited=self.c.request("/api/ideas/"+idea["id"],"PUT",{"updated":idea["updated"],
                              "reference":{"url":typed},"custom_fields":new_fields})
            self.assertEqual(edited["reference"],{"url":typed,"concept":"Light changes across a room","concept_2":"Color","concept_3":"Window"})
            self.assertEqual(edited["custom_fields"],new_fields)
            self.assertEqual(edited["finished_url"],"an editing draft")
            idea=edited
        edited=self.c.request("/api/ideas/"+idea["id"],"PUT",{"updated":idea["updated"],"custom_fields":[]})
        self.assertEqual(edited["custom_fields"],[])
        self.c.request("/api/ideas/"+idea["id"],"PUT",{"updated":idea["updated"],"custom_fields":fields},expected=409)
        self.assertEqual(self.c.request("/api/ideas")["ideas"][0]["custom_fields"],[])

    def test_old_filled_boxes_become_editable_without_reappearing_after_removal(self):
        key=uid(); now=time.time()
        ws=self.c.request("/api/credits")["workspace_id"]
        previous={"type":"Reference","platform":"Instagram","status":"Not Started","title":"Older plan","overall":"",
                  "hook":"Before and after","setup":"","caption":"Old caption",
                  "reference":{"url":"https://example.com/clip","concept":"A close-up","audio":"Old sound"}}
        with db() as d:
            d.run("INSERT INTO ideas VALUES(?,?,?,?,?,?)",(key,ws,None,dump(previous),now,now))
        idea=self.c.request("/api/ideas")["ideas"][0]
        self.assertEqual(idea["overall"],"Older plan")
        self.assertEqual(idea["custom_fields"],[{"scope":"plan","name":"Hook","value":"Before and after"},
                                                {"scope":"reference","name":"Reference audio","value":"Old sound"}])
        retained=idea["custom_fields"][1:]
        self.c.request("/api/ideas/"+key,"PUT",{"overall":idea["overall"],"custom_fields":retained,"updated":now})
        reloaded=self.c.request("/api/ideas")["ideas"][0]
        self.assertEqual(reloaded["caption"],"Old caption")
        self.assertEqual(reloaded["custom_fields"],retained)
        self.assertEqual(reloaded["reference"]["concept"],"A close-up")

    def test_platform_neutral_draft_keeps_fields_after_logging_to_tiktok(self):
        fields=[{"scope":"plan","name":"Location","value":"Brooklyn"}]
        idea=self.c.request("/api/ideas","POST",{"type":"Original","overall":"Film outside","custom_fields":fields})
        self.assertIsNone(idea["platform"])
        account=self.c.request("/api/accounts","POST",{"platform":"TikTok","handle":"demo.account"},expected=201)["id"]
        now=time.time()-1
        self.c.request("/api/published","POST",{"account_id":account,"idea_id":idea["id"],
                "url":"https://www.tiktok.com/@demo.account/video/123456","media":"Video",
                "published":now-3600,"observed":now,"metrics":{"views":10}})
        updated=self.c.request("/api/ideas")["ideas"][0]
        self.assertEqual((updated["status"],updated["platform"],updated["custom_fields"]),("Complete","TikTok",fields))
