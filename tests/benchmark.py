"""Local ETL benchmark using 1,000 disclosed synthetic provider records. Never used for ML."""
import collections
import json
import os
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from tests.test_workflows import Client, initialize, providers

def rows(platform,handle,now,count):
    template=list(original(platform,handle,now,9))
    for i in range(count):
        row=dict(template[i%len(template)])
        row.update(id=f"{handle}-{i}",shortCode=f"{handle}-{i}",timestamp=now-3600*(i+1))
        yield row

original=providers.fixtures
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(LAUNCHPAD_DATA=str(Path(tmp)/"data"),DATABASE_URL="",LAUNCHPAD_ORIGIN="")
        initialize();c=Client();c.guest();handles=[f"fixture{i}" for i in range(20)]
        elapsed=[];checks={}
        with patch.object(providers,"fixtures",side_effect=rows):
            for i in range(3):
                start=time.perf_counter()
                job,posts=c.run(platform="TikTok",handles=handles,limit=50)
                elapsed.append(round(time.perf_counter()-start,4))
                assert job["saved"]==1000 and len(posts)==1000
                checks.update(methods=dict(collections.Counter(p["breakdown"]["method"] for p in posts)),
                              likes_hidden=sum(p["breakdown"]["states"]["likes"]=="hidden" for p in posts),
                              comments_disabled=sum(p["breakdown"]["states"]["comments"]=="disabled" for p in posts))
        print(json.dumps(dict(records_per_run=1000,times_seconds=elapsed,median_seconds=statistics.median(elapsed),**checks)))
