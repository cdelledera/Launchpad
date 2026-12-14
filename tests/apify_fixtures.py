"""Offline Apify responses for integration tests."""
import hashlib
import os
from pathlib import Path
import time
from contextlib import contextmanager
from unittest.mock import patch

from launchpad import post_media, providers

MEDIA = Path(__file__).parent / "media"

def fixtures(platform,handle,now,count):
    """Deterministic example identities. Never fetch these synthetic post URLs."""
    themes=["A hook built around a single question","Three edits to compare side by side","What changed between two takes"]
    for i in range(count):
        key=hashlib.sha256(f"fixture:{platform}:{handle}:{i}".encode()).hexdigest()[:14]
        age=(i+1)*5*3600; views=[24000,8400,None,0,1750,19200][i%6]
        base={"id":str(int(key,16))}
        if platform=="Instagram":
            yield dict(base,shortCode="Test"+key,ownerUsername=handle,type=["Video","Image","Sidecar"][i%3],
                       productType="clips" if i%3==0 else "feed",timestamp=now-age,caption=themes[i%3],
                       likesCount=-1 if i%3==0 else 120+i*8,commentsCount=0 if i%2 else 14,isCommentsDisabled=i%2==1,
                       videoViewCount=views,videoPlayCount=int(views*1.18) if views and i%3==0 else None,
                       followersCount=5000 if i%3!=2 else None,videoUrl="https://cdninstagram.com/sample.mp4",displayUrl="https://cdninstagram.com/sample.jpg",
                       musicInfo={"song_name":"Original audio", "playUrl":"https://cdninstagram.com/sample.mp3"})
        else:
            yield dict(base,authorMeta={"name":handle,"nickName":"Demo creator","fans":12500,"following":180,"heart":68000,"video":105,"createTime":1583020800},createTime=now-age,
                       text=themes[i%3],playCount=views,diggCount=None if i%2 else 95,shareCount=i*3,collectCount=i*4,
                       commentsDisabled=i%2==1,commentCount=0,isSlideshow=i%3==1,musicMeta={"musicName":"Original sound"})


def fetch_media(url, target, room, authorization=None):
    media = {f"https://cdninstagram.com/sample.{ext}": MEDIA / f"sample.{ext}" for ext in ("jpg", "mp3", "mp4")}
    target.write_bytes(media[url].read_bytes())


@contextmanager
def mock_apify(rows=fixtures):
    """Replace only provider I/O; submit, poll, ingest and charge via the normal app."""
    datasets = {}
    def remote(method, path, key, body=None, query=None):
        if method == "POST" and path.startswith("actors/"):
            actor = path.split("/")[1]
            if actor == providers.ACTORS[providers.IG_PROFILE]:
                handle = body["usernames"][0]
                result = [{"username":handle, "fullName":"Test creator", "followersCount":5000, "followsCount":240,
                           "postsCount":80, "about":{"date_joined":"March 2021"},
                           "latestPosts":list(rows("Instagram", handle, time.time(), 12))}]
            elif actor == providers.ACTORS[providers.TIKTOK]:
                result = list(rows("TikTok", body["profiles"][0], time.time(), body["resultsPerPage"]))
            else:
                raise AssertionError(f"Unexpected test actor {actor}")
            run = str(len(datasets)+1)
            datasets[run] = result
            return {"data":{"id":run,"defaultDatasetId":run}}
        parts = path.split("/")
        if method == "GET" and parts[0] == "actor-runs":
            return {"data":{"status":"SUCCEEDED","usageTotalUsd":0,"defaultDatasetId":parts[1]}}
        if method == "GET" and parts[0] == "datasets" and parts[2] == "items":
            start = query["offset"]
            return datasets[parts[1]][start:start+query["limit"]]
        raise AssertionError(f"Unexpected test request {method} {path}")

    with patch.dict(os.environ, APIFY_TOKEN="fixture_test_server_key", APIFY_BACKUP_TOKENS=""), \
         patch.object(providers, "remote", side_effect=remote), patch.object(post_media, "fetch_file", side_effect=fetch_media):
        yield


if __name__ == "__main__":
    import runpy
    with mock_apify():
        runpy.run_module("run", run_name="__main__")
