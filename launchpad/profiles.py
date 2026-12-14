"""Account-level observations, separate from scraped posts."""
import json
import re
from .db import dump, uid
from .providers import first, profile_url, safe_link
from .scoring import measurement, timestamp


def extract(platform, row, handle):
    if not isinstance(row, dict) or row.get("error") or row.get("success") is False:
        return None
    if platform == "Instagram":
        author = row
        name = author.get("username")
        about = author.get("about") or {}
        if not isinstance(about, dict):
            about = {}
        joined = first(about, "date_joined", "date_joined_as_timestamp")
        country = about.get("country")
        numeric = {"followers": "followersCount", "following": "followsCount", "posts": "postsCount",
                   "highlights": "highlightReelCount", "igtv": "igtvVideoCount"}
    else:
        author = dict(row.get("authorMeta") or {}) if isinstance(row.get("authorMeta"), dict) else {}
        author.update({k[11:]: v for k, v in row.items() if k.startswith("authorMeta.") and v is not None})
        name = first(author, "name", "uniqueId")
        if not name:
            link = safe_link(row.get("webVideoUrl"), "TikTok")
            match = re.search(r"/@([^/]+)/(video|photo)/", link)
            name = match[1] if match else None
        joined = first(author, "createTimeISO", "createTime", "createdAt")
        country = author.get("region")
        numeric = {"followers": "fans", "following": "following", "posts": "video",
                   "total_likes": "heart", "friends": "friends", "liked_posts": "digg"}
    if str(name or "").lower().lstrip("@") != handle:
        return None
    if type(joined) in (int, float) or isinstance(joined,str) and joined.isdecimal():
        from datetime import datetime, timezone
        seconds = float(joined)
        seconds = timestamp(seconds/1000 if seconds > 253402300799 else seconds)
        joined = datetime.fromtimestamp(seconds, timezone.utc).date().isoformat() if seconds else None
    result = {key: measurement(author.get(key_in), "followers", None)[0] for key, key_in in numeric.items()}
    result.update(full_name=first(author, "fullName", "nickName"), biography=first(author, "biography", "signature"),
                  joined=joined, country=country, verified=first(author, "verified", "isVerified"),
                  private=first(author, "private", "privateAccount"), business=author.get("isBusinessAccount"),
                  category=first(author, "businessCategoryName", "categoryName"),
                  website=safe_link(first(author, "externalUrl", "bioLink")), account_id=author.get("id"))
    return {k: (str(v)[:2000] if k == "account_id" or isinstance(v, str) else v)
            for k, v in result.items() if type(v) in (int, str, bool) and v != ""}


def record(d, job, cfg, handle, profile, observed):
    platform, mode, ws = cfg["platform"], cfg["mode"], job["ws"]
    if cfg.get("account_id"):
        account_id = cfg["account_id"]
        row = d.one("SELECT profile FROM accounts WHERE ws=? AND id=? AND profile_job=?", (ws, account_id, job["id"]))
        if not row:
            return
        previous = json.loads(row["profile"])
        detail = previous if previous.get("mode") == mode else {}
        detail = dict(detail, **profile, mode=mode, observed=observed)
        d.run("UPDATE accounts SET profile=? WHERE id=? AND ws=? AND profile_job=?", (dump(detail), account_id, ws, job["id"]))
        if profile.get("followers") is not None:
            d.run("""INSERT INTO followers(id,account_id,observed,follower_count,following_count,source) VALUES(?,?,?,?,?,?)
                     ON CONFLICT(account_id,observed) DO NOTHING""",
                  (uid(), account_id, observed, profile["followers"], profile.get("following"),mode))
        return
    key = (ws, platform, handle, mode)
    old = d.one("""INSERT INTO creators(ws,platform,handle,mode,profile_url,updated,detail) VALUES(?,?,?,?,?,?,'{}')
                   ON CONFLICT(ws,platform,handle,mode) DO UPDATE SET handle=excluded.handle RETURNING detail,updated""",
                (*key, profile_url(platform,handle), observed))
    prior = json.loads(old["detail"])
    merged = {**prior, **profile} if observed >= old["updated"] else {**profile, **prior}
    d.run("UPDATE creators SET detail=?,updated=? WHERE ws=? AND platform=? AND handle=? AND mode=?",
          (dump(merged), max(observed,old["updated"]), *key))


def directory(d, ws):
    rows = d.all("SELECT platform,handle,mode,profile_url,updated,detail FROM creators WHERE ws=? AND mode='live' ORDER BY handle,platform", (ws,))
    return [{**json.loads(r.pop("detail")), **r} for r in rows]


def backfill(d):
    # Older observations contain a follower count, but no join date or full profile.
    for row in d.run("""SELECT p.ws,p.platform,p.handle,p.mode,o.observed,o.payload FROM posts p
                        JOIN observations o ON o.post_id=p.id ORDER BY o.observed DESC"""):
        r = dict(row)
        payload = json.loads(r["payload"])
        followers = payload.get("breakdown", {}).get("metrics", {}).get("followers")
        detail = {"followers": followers} if followers is not None else {}
        record(d, {"ws": r["ws"]}, r, r["handle"], detail, r["observed"])
