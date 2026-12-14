"""Run in CI against its dedicated PostgreSQL service."""
import os
from tests.test_workflows import Client, initialize

if __name__=="__main__":
    if not os.getenv("LAUNCHPAD_TEST_DATABASE_URL"):
        raise SystemExit("Set LAUNCHPAD_TEST_DATABASE_URL to a dedicated disposable PostgreSQL database.")
    os.environ["DATABASE_URL"]=os.environ["LAUNCHPAD_TEST_DATABASE_URL"]
    initialize();c=Client();c.guest()
    try:
        j,posts=c.fixture_run(platform="TikTok",handles=["db.fixture"],limit=3)
        assert j["status"]=="Complete" and len(posts)==3
        draft=c.request("/api/ideas/from-post","POST",{"snapshot_id":posts[0]["snapshot_id"]},expected=201)
        assert draft["source_id"]==posts[0]["id"]
    finally:
        c.request("/api/workspace","DELETE",{"confirm":"DELETE"})
