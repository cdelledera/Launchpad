"""Allowlisted Apify transport, platform-specific normalization and offline fixtures."""
import hashlib
import json
import math
import os
import re
import ssl
import sys
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from .scoring import IG_PROFILE, IG_REFERENCE, TIKTOK, measured_age, score, timestamp
from .security import demand

ACTORS={IG_PROFILE:"dSCLg0C3YEZ83HzYX",TIKTOK:"GdWCkxBtKWOsKjdch",IG_REFERENCE:"LjQn99w1uTJa26p3T"}
LEGACY_ACTORS={"Instagram":("INSTAGRAM_ACTOR","apify~instagram-scraper"),"TikTok":("TIKTOK_ACTOR","clockworks~tiktok-scraper")}
MEDIA={"Instagram":["Reel","Image","Carousel","Video"],"TikTok":["Video","Slideshow"]}

def handles(value):
    if isinstance(value,str):
        value=re.split(r"[,;\s]+",value)
    demand(isinstance(value,list),"Enter one or more creator handles.")
    cleaned=list(dict.fromkeys(str(x).strip().lower().removeprefix("@") for x in value if str(x).strip()))
    demand(cleaned and all(re.fullmatch(r"[a-z0-9._]{1,30}",v) for v in cleaned),
           "Enter creator handles with letters, numbers, periods or underscores.")
    return cleaned

def integer(v,low,high,label):
    demand(isinstance(v,int) and not isinstance(v,bool) and low<=v<=high,f"{label} must be a whole number from {low} to {high}.")
    return v

def config(body):
    platform=body.get("platform")
    demand(platform in MEDIA,"Choose a platform.")
    creators=handles(body.get("handles"))
    media=body.get("media") or ["All"]
    demand(isinstance(media,list) and all(x in ["All",*MEDIA[platform]] for x in media),"Choose supported media types.")
    mode=body.get("mode","demo")
    demand(mode in ("demo","live"),"Choose a data source.")
    funding=body.get("funding","auto")
    if mode == "demo" and funding == "demo":
        funding = "auto"
    demand(funding in ("auto","workspace","shared","testing"),"Unrecognized scrape funding source.")
    limit=integer(body.get("limit",10),1,100,"Per-creator limit")
    days=body.get("days",30)
    if days is not None:
        integer(days,1,3650,"Maximum age")
    start,end=body.get("start") or "",body.get("end") or ""
    if start or end:
        demand(start and end and re.fullmatch(r"\d{4}-\d{2}-\d{2}",start) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",end)
               and timestamp(start) is not None and timestamp(end) is not None and start<=end,"Choose a valid inclusive start and end date.")
        days=None

    model = IG_PROFILE if platform=="Instagram" else TIKTOK
    return dict(platform=platform,model=model,handles=creators,media=list(dict.fromkeys(media)),mode=mode,funding=funding,
                limit=min(limit,12) if model==IG_PROFILE else limit, days=days,start=start,end=end,lookup=False)

def bounds(cfg, now):
    if cfg["start"]:
        return timestamp(cfg["start"]), min(timestamp(cfg["end"])+86400-0.000001,now)
    return (now-cfg["days"]*86400 if cfg["days"] is not None else 0),now

def actor_id(cfg):
    if cfg.get("model"):
        return ACTORS[cfg["model"]]
    var, default=LEGACY_ACTORS[cfg["platform"]]
    value=os.getenv(var,default).replace("/","~")
    demand(re.fullmatch(r"[\w.-]+(?:~[\w.-]+)?",value),"Invalid actor configuration.",500)
    return value

def profile_url(platform,handle):
    return ("https://www.instagram.com/" if platform=="Instagram" else "https://www.tiktok.com/@")+handle

def actor_input(cfg,handle,now,profile=False):
    if cfg.get("model")==IG_REFERENCE:
        return {"postUrls":[cfg["reference_url"]]}
    # Runs saved under the old budget have already been quoted without paid add-ons.
    include_extras = "budget" not in cfg
    if cfg.get("model")==IG_PROFILE:
        return {"usernames":[handle],"includeAboutSection":include_extras}
    start,_=bounds(cfg,now)
    date=datetime.fromtimestamp(start,timezone.utc).strftime("%Y-%m-%d") if start else None
    if cfg["platform"]=="Instagram":
        out={"directUrls":[profile_url("Instagram",handle)],
             "resultsType":"details" if profile else ("reels" if cfg["media"]==["Reel"] else "posts"),
             "resultsLimit":1 if profile else cfg["limit"]}
        if date and not profile: out["onlyPostsNewerThan"]=date
        return out
    download_media = include_extras and not cfg.get("account_id")
    out={"profiles":[handle],"resultsPerPage":cfg["limit"],"profileScrapeSections":["videos"],"profileSorting":"latest","shouldDownloadVideos":download_media}
    if download_media:
        out.update(shouldDownloadCovers=True, shouldDownloadSlideshowImages=True)
    if date: out["oldestPostDateUnified"]=date
    if cfg.get("end"): out["newestPostDate"]=cfg["end"]
    return out

def instagram_permalink(value):
    """Identify a single public post without fetching a visitor-supplied URL."""
    if not isinstance(value,str):
        return None
    match=re.fullmatch(r"(?:https?://)?(?:(?:www|m)\.)?instagram\.com/(p|reels?|tv)/([A-Za-z0-9_-]{1,64})/?(?:[?#][^\s]*)?",
                       value.strip(),re.IGNORECASE)
    if not match:
        return None
    kind=match[1].lower().removesuffix("s")
    return (match[2],f"https://www.instagram.com/{kind}/{match[2]}/")

class ProviderError(Exception):
    def __init__(self,status,ambiguous=False):
        self.status,self.ambiguous=status,ambiguous
        super().__init__(f"Apify request failed ({status}).")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def provider_tls_context():
    cafile = None
    if sys.platform == "darwin" and "SSL_CERT_FILE" not in os.environ and "SSL_CERT_DIR" not in os.environ:
        paths = ssl.get_default_verify_paths()
        if not paths.cafile and not paths.capath and os.path.isfile("/etc/ssl/cert.pem"):
            cafile = "/etc/ssl/cert.pem"
    context = ssl.create_default_context(cafile=cafile)
    context.set_alpn_protocols(["http/1.1"])
    return context

def remote(method,path,key,body=None,query=None):
    url="https://api.apify.com/v2/"+path+("?"+urlencode(query) if query else "")
    headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json"}
    req=Request(url,data=json.dumps(body).encode() if body is not None else None,method=method,headers=headers)
    opener=build_opener(NoRedirect(), HTTPSHandler(context=provider_tls_context()))
    for attempt in range(4):
        try:
            with opener.open(req,timeout=28) as response:
                data=response.read(32*1024*1024+1)
                if len(data)>32*1024*1024: raise ProviderError("oversized response")
                return json.loads(data)
        except HTTPError as exc:
            # Never surface raw provider bodies, headers or credentials.
            if method=="GET" and (exc.code==429 or exc.code>=500) and attempt<3:
                retry=exc.headers.get("Retry-After","")
                time.sleep(min(8,int(retry)) if retry.isdigit() else 2**attempt)
                continue
            raise ProviderError(exc.code, method=="POST" and exc.code>=500) from None
        except (OSError,URLError,ValueError) as exc:
            if method=="GET" and attempt<3:
                time.sleep(2**attempt)
                continue
            raise ProviderError("network or response error",method=="POST") from None

def safe_link(value,platform=None):
    if not isinstance(value,str) or len(value)>3000: return ""
    try:
        u=urlsplit(value)
        if u.scheme!="https" or not u.hostname or u.username or u.password: return ""
        if platform:
            domain="instagram.com" if platform=="Instagram" else "tiktok.com"
            if u.hostname!=domain and not u.hostname.endswith("."+domain): return ""
        return value
    except ValueError:
        return ""

def first(row,*names):
    return next((row[k] for k in names if row.get(k) is not None),None)

def profile_entries(rows, handle):
    entries=[]
    matched=False
    for offset,profile in enumerate(rows):
        if not isinstance(profile,dict) or profile.get("error") or str(profile.get("username","")).lower()!=handle:
            continue
        recent=profile.get("latestPosts")
        matched=True
        if not isinstance(recent,list):
            continue
        for index,item in enumerate(recent[:12]):
            if isinstance(item,dict):
                post=dict(item,ownerUsername=item.get("ownerUsername") or handle,followersCount=profile.get("followersCount"))
                entries.append((offset,index,post))
    return entries,matched

def reference_grade(row, shortcode, observed):
    if not isinstance(row,dict) or row.get("error") or row.get("success") is False:
        return None
    link=instagram_permalink(first(row,"post_url","url","postUrl"))
    code=first(row,"shortcode","code","postCode","shortCode") or (link and link[0])
    if code!=shortcode and not (isinstance(code,str) and (instagram_permalink(code) or (None,))[0]==shortcode):
        return None
    if link and link[0]!=shortcode:
        return None
    columns={"views":"view_count","plays":"play_count","likes":"like_count","comments":"comment_count",
             "saves":"save_count","shares":"share_count","reposts":"repost_count","followers":"owner_follower_count"}
    metrics={key:row.get(name) for key,name in columns.items()}
    owner=row.get("user") or row.get("owner") or {}
    if metrics["followers"] is None and isinstance(owner,dict):
        metrics["followers"]=first(owner,"follower_count","followersCount")
    metrics["age_hours"]=measured_age(first(row,"posted_at","taken_at","timestamp"),observed)
    availability=row.get("metrics_availability") or {}
    reasons={}
    for key,name in columns.items():
        status=availability.get(name) if isinstance(availability,dict) else None
        if status is not None and status not in ("available","observed",True):
            reasons[key]=status if status in ("hidden","disabled","not_applicable","invalid") else "not_reported"
    if row.get("like_and_view_counts_disabled") is True:
        reasons.update(likes="hidden",views="hidden")
    if row.get("likes_hidden") is True or metrics["likes"]==-1:
        reasons["likes"]="hidden"
    if row.get("comments_disabled") is True or row.get("commenting_disabled") is True:
        reasons["comments"]="disabled"
    if str(row.get("post_type","")).lower() in ("photo","image","carousel"):
        for key in ("views","plays"):
            if metrics[key] is None: reasons.setdefault(key,"not_applicable")
    return score(metrics,"Instagram",reasons,IG_REFERENCE)

def normalize(platform,row,requested,observed,profile_count=None,model=None):
    if not isinstance(row,dict) or row.get("error") or row.get("success") is False: return None
    fields=row.get("authorMeta") or row.get("owner") or {}
    if not isinstance(fields,dict): fields={}
    reasons={}
    if platform=="Instagram":
        handle=first(row,"ownerUsername","username") or fields.get("username")
        key=first(row,"id","shortCode")
        code=first(row,"shortCode","code")
        url=safe_link(row.get("url"),platform) or ("https://www.instagram.com/p/"+quote(str(code),safe="")+"/" if code else "")
        raw_type=str(row.get("type","")).lower()
        media="Reel" if row.get("productType")=="clips" or "/reel/" in url else {
            "sidecar":"Carousel","carousel":"Carousel","image":"Image","video":"Video","reel":"Reel"}.get(raw_type,"Unknown")
        published=timestamp(first(row,"timestamp","takenAtTimestamp"))
        metrics={"views":first(row,"videoViewCount","viewCount"),"plays":first(row,"videoPlayCount","playCount"),
                 "followers":first(row,"followersCount","ownerFollowersCount"),"likes":row.get("likesCount"),
                 "comments":row.get("commentsCount"),"saves":row.get("savesCount"),"shares":row.get("sharesCount"),"reposts":row.get("repostsCount")}
        if row.get("likeAndViewCountsDisabled") is True:
            reasons.update(likes="hidden",views="hidden")
        if row.get("likesHidden") is True or row.get("likesCount")==-1: reasons["likes"]="hidden"
        if row.get("isCommentsDisabled") is True or row.get("commentsDisabled") is True: reasons["comments"]="disabled"
        if media in ("Carousel","Image") and metrics["plays"] is None: reasons["plays"]="not_applicable"
        caption=row.get("caption") or ""
        audio=row.get("musicInfo") or row.get("audio") or {}
        thumb=row.get("displayUrl")
    else:
        handle=fields.get("name") or fields.get("uniqueId") or first(row,"authorMeta.name","authorMeta.uniqueId","authorName")
        key=row.get("id"); url=safe_link(row.get("webVideoUrl"),platform)
        if url:
            identity=re.fullmatch(r"/@([^/]+)/(?:video|photo)/(\d+)/?",urlsplit(url).path)
            if identity:
                handle=handle or identity[1]
                key=key or identity[2]
        if not url and key and handle:
            kind="photo" if row.get("isSlideshow") is True else "video"
            url=profile_url(platform,str(handle))+"/"+kind+"/"+quote(str(key),safe="")
        media="Slideshow" if row.get("isSlideshow") is True or row.get("imagePost") or row.get("slideshowImageLinks") else "Video"
        published=timestamp(first(row,"createTimeISO","createTime"))
        followers=first(fields,"fans","followersCount")
        metrics={"views":first(row,"playCount","viewCount"),"followers":followers if followers is not None else row.get("authorMeta.fans"),"likes":row.get("diggCount"),
                 "comments":row.get("commentCount"),"saves":row.get("collectCount"),"shares":row.get("shareCount"),
                 "reposts":row.get("repostCount"),"plays":None}
        reasons["plays"]="not_applicable"  # Same metric as TikTok view count at this source.
        if row.get("commentsDisabled") is True: reasons["comments"]="disabled"
        if row.get("likesHidden") is True: reasons["likes"]="hidden"
        caption=row.get("text") or ""; audio=row.get("musicMeta") or {}
        thumb=(row.get("videoMeta") or {}).get("coverUrl") if isinstance(row.get("videoMeta"),dict) else None
    handle=str(handle or "").lower().lstrip("@")
    if handle!=requested or not key or not url: return None
    if metrics["followers"] is None: metrics["followers"]=first(fields,"followersCount","fans") if profile_count is None else profile_count
    metrics["age_hours"]=measured_age(published,observed)
    if model==IG_PROFILE and media in ("Carousel","Image") and metrics["views"] is None:
        reasons.setdefault("views","not_applicable")
    if model == IG_PROFILE:
        metrics = {k: metrics.get(k) for k in ("followers","likes","comments")}
    elif model == TIKTOK:
        metrics.pop("reposts", None)
        metrics.pop("plays", None)
    grade=score(metrics,platform,reasons,model)
    if not isinstance(audio,dict): audio={"name":str(audio)}
    title = str(first(audio,"song_name","musicName","name","title") or "")
    original = any(audio.get(k) is True for k in ("musicOriginal","isOriginalAudio","uses_original_audio","is_original_audio"))
    if original or re.match(r"^original (sound|audio)\b",title,re.I):
        title = "Original sound"
    else:
        artist = first(audio,"artist_name","musicAuthor","artistName")
        if artist and title:
            title += " · " + str(artist)
    video = safe_link(row.get("videoUrl"))
    meta = row.get("videoMeta") or {}
    if not isinstance(meta,dict): meta = {}
    thumb = safe_link(row.get("coversOriginUrl")) or safe_link(row.get("coversDefaultUrl")) or safe_link(thumb) or safe_link(meta.get("originalCoverUrl"))
    media_items = []
    if media in ("Carousel","Slideshow"):
        parts = row.get("childPosts") or row.get("mediaUrls") or row.get("slideshowImageLinks") or row.get("images") or []
        for part in parts if isinstance(parts,list) else []:
            if isinstance(part,dict):
                clip = safe_link(part.get("videoUrl"))
                image = safe_link(first(part,"displayUrl","url","downloadUrl"))
            else:
                clip, image = "", safe_link(part)
            if clip or image:
                media_items.append({"kind":"video" if clip else "image","url":clip or image})
    else:
        urls = row.get("mediaUrls")
        if not video and isinstance(urls,list) and urls:
            video = safe_link(urls[0])
        video = video or safe_link(first(meta,"downloadAddr","playAddr","downloadUrl"))
    tags=row.get("hashtags") or []
    return {"external_id":str(key)[:250],"platform":platform,"handle":handle,"media":media,"published":published,
            "url":url,"caption":str(caption)[:10000],"audio":title[:500],
            "audio_id":str(first(audio,"audio_id","musicId","id") or "")[:150],"thumbnail":safe_link(thumb),
            "video_url":video,"media_items":media_items,"audio_url":safe_link(first(audio,"playUrl","audioUrl","audio_url","progressive_download_url")),
            "profile_url":profile_url(platform,handle),
            "creator_id":str(first(row,"ownerId") or fields.get("id") or "")[:150],
            "hashtags":[str(t.get("name","") if isinstance(t,dict) else t)[:100] for t in tags[:100]] if isinstance(tags,list) else [],
            "breakdown":grade}

def fixtures(platform,handle,now,count):
    """Deterministic example identities. Never fetch these synthetic post URLs."""
    themes=["A hook built around a single question","Three edits to compare side by side","What changed between two takes"]
    for i in range(count):
        key=hashlib.sha256(f"fixture:{platform}:{handle}:{i}".encode()).hexdigest()[:14]
        age=(i+1)*5*3600; views=[24000,8400,None,0,1750,19200][i%6]
        base={"id":"demo"+key}
        if platform=="Instagram":
            yield dict(base,shortCode="demo"+key,ownerUsername=handle,type=["Video","Image","Sidecar"][i%3],
                       productType="clips" if i%3==0 else "feed",timestamp=now-age,caption=themes[i%3],
                       likesCount=-1 if i%3==0 else 120+i*8,commentsCount=0 if i%2 else 14,isCommentsDisabled=i%2==1,
                       videoViewCount=views,videoPlayCount=int(views*1.18) if views and i%3==0 else None,
                       followersCount=5000 if i%3!=2 else None,musicInfo={"song_name":"Original audio"})
        else:
            yield dict(base,authorMeta={"name":handle,"nickName":"Demo creator","fans":12500,"following":180,"heart":68000,"video":105,"createTime":1583020800},createTime=now-age,
                       text=themes[i%3],playCount=views,diggCount=None if i%2 else 95,shareCount=i*3,collectCount=i*4,
                       commentsDisabled=i%2==1,commentCount=0,isSlideshow=i%3==1,musicMeta={"musicName":"Original sound"})
