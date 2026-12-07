import json
import math
import threading
import time
from decimal import Decimal
from . import billing, credential_files, host_tokens, profiles, post_media
from . import providers as provider
from .db import db, dump, uid
from .security import Problem, demand, vault

TERMINAL={"Complete","Partial","Failed","Canceled"}
ACTIVE_REMOTE={"READY","RUNNING","TIMING-OUT","ABORTING"}

def submit(d,ws,kind,name,cfg,item=None):
    item=item or uid()
    d.run("INSERT INTO jobs(id,ws,kind,name,config,status,created) VALUES(?,?,?,?,?,'Queued',?)",
          (item,ws,kind,name[:100],dump(cfg),time.time()))
    d.audit(ws,kind+".queued")
    return item

def create_scrape(d,user,body,cfg=None):
    if cfg is None:
        cfg=provider.config(body)
    ws=user["ws"]
    item=uid()
    previous=billing.claim_request(d,ws,body.get("request_id"),cfg,item)
    if previous: return {"id":previous}
    q=billing.quote(d,ws,cfg)
    demand(q["ready"],q["reason"],q["blocked_status"])
    if cfg["mode"] == "live":
        demand(body.get("request_id"), "Include a request ID so a live scrape can be retried safely.", 409)
        cfg["host_keys"] = "env"
    if q["source"] in ("workspace","shared"):
        demand(type(body.get("max_credits")) is int and body["max_credits"]==q["max_credits"]
               and body.get("price_version")==q["version"] and cfg["funding"]==q["source"],
               "Review the live credit quote before starting this collection.",409)
    cfg["pricing"]={k:v for k,v in q.items() if k not in ("available","ready","reason","blocked_status")}
    active=d.one("SELECT COUNT(*) n FROM jobs WHERE ws=? AND status IN ('Queued','Running')",(user["ws"],))["n"]
    demand(active<5,"Five jobs are already active. Wait for one to finish.",429)
    reference=cfg["model"]==provider.IG_REFERENCE
    name="Instagram reference score" if reference else str(body.get("name") or f"{cfg['platform']} · @{cfg['handles'][0]}")
    kind = "profile" if cfg.get("account_id") else "reference" if reference else "scrape"
    submit(d,ws,kind,name,cfg,item)
    if kind == "profile":
        d.run("UPDATE accounts SET profile_job=? WHERE id=? AND ws=?", (item,cfg["account_id"],ws))
    if reference:
        d.run("""INSERT INTO idea_reference_scores(idea_id,job_id,shortcode) VALUES(?,?,?)
                 ON CONFLICT(idea_id) DO UPDATE SET job_id=excluded.job_id,shortcode=excluded.shortcode,breakdown=NULL""",
              (cfg["idea_id"],item,cfg["handles"][0]))
    billing.reserve(d,item,ws,q)
    for h in cfg["handles"]:
        if cfg["lookup"] and cfg["mode"]=="live":
            d.run("INSERT INTO tasks(job_id,handle,stage) VALUES(?,?,'ready')",(item,"!"+h))
        d.run("INSERT INTO tasks(job_id,handle,stage) VALUES(?,?,'ready')",(item,h))
    return {"id":item}

def account_lookup(d, user, account_id, body, *, quote_only=False):
    from .workspace import owned
    ws = user["ws"]
    account = owned(d, "accounts", ws, account_id)
    cfg = provider.config({"platform":account["platform"], "handles":[account["handle"]], "limit":1,
                           "mode":body.get("mode","live"), "funding":body.get("funding","auto"), "days":None})
    cfg["account_id"] = account_id
    if quote_only:
        return billing.quote(d,ws,cfg)
    d.run("UPDATE accounts SET profile_job=profile_job WHERE id=? AND ws=?", (account_id,ws))
    active = d.one("""SELECT j.id FROM accounts a JOIN jobs j ON j.id=a.profile_job
                      WHERE a.ws=? AND a.id=? AND j.status IN ('Queued','Running')""",(ws,account_id))
    return {"id":active["id"]} if active else create_scrape(d,user,body,cfg)


def reference_request(d,user,idea_id,action,body):
    from .workspace import owned
    ws=user["ws"]
    if action=="start":
        d.run("UPDATE ideas SET updated=updated WHERE id=? AND ws=?",(idea_id,ws))
    draft=owned(d,"ideas",ws,idea_id)
    idea=json.loads(draft["data"])
    demand(idea["type"]=="Reference","Choose a reference idea.")
    link=provider.instagram_permalink(idea.get("reference",{}).get("url"))
    if action=="status" and not link:
        return {"lookup":None}
    demand(link,"Save a public Instagram post or Reel link to calculate a score.")
    code,url=link
    row=d.one("""SELECT j.id,j.status,j.note,j.created,j.finished,j.config,r.breakdown FROM idea_reference_scores r
                 JOIN jobs j ON r.job_id=j.id WHERE r.idea_id=? AND r.shortcode=? AND j.ws=?""",(idea_id,code,ws))
    if action=="status":
        if row:
            row["mode"]=json.loads(row.pop("config"))["mode"]
            if row["breakdown"]: row["breakdown"]=json.loads(row["breakdown"])
        return {"lookup":row}
    if "reference_url" in body:
        candidate=provider.instagram_permalink(body["reference_url"])
        demand(candidate and candidate[0]==code,"The reference link changed. Save the current link first.",409)
    funding=body.get("funding","auto")
    demand(funding in ("auto","workspace","shared","testing"),"Unrecognized funding source.")
    cfg=dict(platform="Instagram",model=provider.IG_REFERENCE,mode="live",funding=funding,
             reference_url=url,idea_id=idea_id,handles=[code],limit=1,lookup=False,
             media=["All"],days=None,start="",end="")
    if draft["source_id"]:
        source=owned(d,"posts",ws,draft["source_id"])
        original=provider.instagram_permalink(source["url"])
        if source["mode"]=="demo" and original and original[0]==code:
            cfg["mode"]="demo"
            cfg["sample_source"]=source["id"]
    if action=="quote":
        return billing.quote(d,ws,cfg)
    if row and row["status"] not in TERMINAL:
        return {"id":row["id"]}
    return create_scrape(d,user,body,cfg)

def job_record(row):
    return {k:(json.loads(v) if k=="config" else v) for k,v in row.items() if k not in ("owner","lease","ws","credit_payer")}

def history(d,ws,kind,limit=100,offset=0,search=""):
    sql="SELECT * FROM jobs WHERE ws=? AND kind=?"
    args=[ws,kind]
    if search:
        sql+=" AND (LOWER(name) LIKE ? OR LOWER(config) LIKE ? OR LOWER(status) LIKE ?)"
        args.extend(["%"+search.lower()+"%"]*3)
    sql+=" ORDER BY created DESC,id DESC LIMIT ? OFFSET ?"
    return [job_record(r) for r in d.all(sql,(*args,limit,offset))]

def current_post(post):
    grade = post["breakdown"]
    model = provider.IG_PROFILE if post["platform"] == "Instagram" else provider.TIKTOK
    if grade.get("model") != model or model == provider.IG_PROFILE and grade.get("score_max") != 10:
        post["breakdown"] = provider.score(grade["metrics"], post["platform"], grade["states"], model)
    return post


def result_rows(d,ws,item):
    return [post_media.present(dict(current_post(json.loads(r["payload"])),id=r["post_id"],observed=r["observed"],snapshot_id=r["id"]))
            for r in d.all("SELECT * FROM observations WHERE ws=? AND job_id=? ORDER BY observed DESC,id",(ws,item))]

def result_profiles(d, job, posts):
    cfg = json.loads(job["config"])
    profiles_by_handle = {}
    for row in d.all("SELECT handle,profile_detail FROM tasks WHERE job_id=? AND profile_detail IS NOT NULL ORDER BY handle", (job["id"],)):
        profiles_by_handle[row["handle"]] = json.loads(row["profile_detail"])
    for post in posts:
        if post["handle"] not in profiles_by_handle:
            profiles_by_handle[post["handle"]] = {"followers": post["breakdown"]["metrics"]["followers"], "updated":post["observed"]}
    return [dict(detail,handle=h,platform=cfg["platform"],mode=cfg["mode"],profile_url=provider.profile_url(cfg["platform"],h))
            for h,detail in profiles_by_handle.items()]


def creator_baseline(d,ws,snapshot):
    row=d.one("""SELECT o.post_id,o.observed,o.payload,p.platform,p.handle,p.media,p.mode FROM observations o
                 JOIN posts p ON p.id=o.post_id WHERE o.ws=? AND o.id=?""",(ws,snapshot))
    demand(row,"Snapshot not found.",404)
    grade=current_post(json.loads(row["payload"]))["breakdown"]
    if grade["score"] is None: return {"n":0,"percentile":None}
    rows=d.all("""SELECT o.post_id,o.payload FROM observations o JOIN posts p ON p.id=o.post_id
                  WHERE o.ws=? AND p.platform=? AND p.handle=? AND p.media=? AND p.mode=?
                  AND o.post_id<>? AND o.observed<? ORDER BY o.observed DESC,o.id DESC""",
               (ws,row["platform"],row["handle"],row["media"],row["mode"],row["post_id"],row["observed"]))
    scores={}
    for obs in rows:
        g=current_post(json.loads(obs["payload"]))["breakdown"]
        if g["score"] is not None and g["comparison_group"]==grade["comparison_group"]:
            scores.setdefault(obs["post_id"],g["score"])
    values=list(scores.values()); n=len(values); value=grade["score"]
    percentile=(sum(x<value for x in values)+.5*sum(x==value for x in values))*100/n if n>=5 else None
    return {"n":n,"percentile":round(percentile,1) if percentile is not None else None}

def keep_post(d,job,cfg,post,now,location):
    ws, item=job["ws"],job["id"]
    row=d.one("""INSERT INTO posts(id,ws,platform,external_id,mode,handle,media,published,url,detail)
                 VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(ws,platform,external_id,mode) DO UPDATE
                 SET published=excluded.published,url=excluded.url,detail=excluded.detail,media=excluded.media RETURNING id""",
              (uid(),ws,cfg["platform"],post["external_id"],cfg["mode"],post["handle"],post["media"],post["published"],
               post["url"],dump({k:v for k,v in post.items() if k!="breakdown"})))
    if not cfg.get("model"):
        count = post["breakdown"]["metrics"].get("followers")
        profiles.record(d, job, cfg, post["handle"], {"followers":count} if count is not None else {}, now)
    report=post["breakdown"]
    inserted=d.run("INSERT INTO observations VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(job_id,post_id) DO NOTHING",
                   (uid(),ws,row["id"],item,now,dump(dict(post,provenance=location,mode=cfg["mode"])),report["score"],report["method"]))
    return inserted.rowcount

def secret_for(d,ws,key_id):
    if ws == credential_files.HOST_SPACE and key_id and key_id.startswith("env:"):
        token = host_tokens.configured().get(key_id)
        demand(token, "The host key used to start this run is no longer available.", 409)
        return token
    rec=d.one("SELECT id,ciphertext FROM credentials WHERE ws=? AND id=?",(ws,key_id))
    demand(rec,"The credential attached to this run was removed.",409)
    envelope=rec["ciphertext"]
    if envelope==credential_files.FILE_MARKER:
        envelope=credential_files.read_file(credential_files.location(ws,key_id))
    return vault("open",envelope,ws,rec["id"])

def key_workspace(job,cfg):
    if cfg.get("host_keys") == "env" or cfg.get("pricing",{}).get("source") in ("workspace","shared"):
        return credential_files.HOST_SPACE
    return job["ws"]

def reported_cost(run):
    value=run.get("usageTotalUsd")
    return value if type(value) in (float,int) and math.isfinite(value) and value>=0 else None

def task_update(job,task,**values):
    allowed={"stage","remote_id","dataset","key_id","cursor_pos","found","saved","cost","note","profile_count","media_store"}
    assert set(values)<=allowed
    with db() as d:
        d.run("UPDATE tasks SET "+",".join(k+"=?" for k in values)+" WHERE job_id=? AND handle=?",
              (*values.values(),job["id"],task["handle"]))

def failed_task(job,task,note):
    with db() as d:
        d.run("""UPDATE tasks SET cost=CASE WHEN stage='ready' AND remote_id IS NULL THEN 0 ELSE cost END,
                 stage='failed', note=? WHERE job_id=? AND handle=?""", (note,job["id"],task["handle"]))

def start_actor(job,cfg,task):
    ws=key_workspace(job,cfg)
    if cfg.get("host_keys") == "env":
        key_ids = list(host_tokens.configured())
    else:
        # Finish jobs accepted under the previous release with their original key owner.
        with db() as d:
            key_ids = [row["id"] for row in d.all("SELECT id FROM credentials WHERE ws=? ORDER BY created,id",(ws,))]
    profile=task["handle"].startswith("!")
    options = {"waitForFinish": 0, "timeout": 1200}
    pricing = cfg.get("pricing", {})
    bound = pricing.get("profile_cap_micros" if profile else "post_cap_micros")
    if bound is None and "budget" in cfg and not pricing:
        calls = len(cfg["handles"]) * (2 if cfg["lookup"] else 1)
        bound = int(cfg["budget"] * billing.MICRO_USD / calls)
    if bound is not None:
        options["maxTotalChargeUsd"] = format(bound / billing.MICRO_USD, ".6f")
    payload=provider.actor_input(cfg,task["handle"].lstrip("!"),job["created"],profile)
    for key_id in key_ids:
        with db() as d: key=secret_for(d,ws,key_id)
        task_update(job,task,stage="submitting",key_id=key_id,cost=None)
        try:
            data=provider.remote("POST","actors/"+provider.actor_id(cfg)+"/runs",key,payload,
                                 options)
        except provider.ProviderError as exc:
            if exc.status==401:
                task_update(job,task,stage="ready",key_id=None,cost=0)
                continue
            if exc.ambiguous:
                task_update(job,task,stage="failed",note="Submission outcome unknown. Check the Apify console before rerunning.")
                return
            task_update(job,task,stage="failed",cost=0,note=str(exc))
            return
        run=data.get("data") or {}
        if not run.get("id"):
            task_update(job,task,stage="failed",note="Missing upstream run ID. Check the Apify console before rerunning.")
            return
        task_update(job,task,stage="poll",remote_id=run["id"],dataset=run.get("defaultDatasetId"),media_store=run.get("defaultKeyValueStoreId"))
        return
    task_update(job,task,stage="failed",cost=0,note="No available Apify key was accepted.")

def ingest(job,cfg,task,rows,finished,observed):
    model=cfg.get("model")
    dataset_count=len(rows)
    if model==provider.IG_REFERENCE:
        grade=next((g for row in rows if (g:=provider.reference_grade(row,task["handle"],observed)) is not None),None)
        with db() as d:
            if grade is not None:
                d.run("UPDATE idea_reference_scores SET breakdown=? WHERE job_id=?",(dump(grade),job["id"]))
            stage=task["stage"]
            note=task["note"]
            if grade is not None or finished:
                stage="done" if grade is not None and stage!="partial_dataset" else "failed"
                if grade is None: note="No matching public Instagram post was returned. Check the link or post visibility."
            d.run("UPDATE tasks SET stage=?,cursor_pos=?,found=?,saved=?,note=? WHERE job_id=? AND handle=?",
                  (stage,task["cursor_pos"]+dataset_count,task["found"]+dataset_count,int(grade is not None),
                   note,job["id"],task["handle"]))
        return
    profile=task["handle"].startswith("!")
    if profile:
        counts=[r.get("followersCount") for r in rows if isinstance(r,dict) and r.get("username","").lower()==task["handle"][1:]]
        value=next((v for v in counts if type(v) is int and 0<=v<=2**53-1),None)
        task_update(job,task,stage="done" if value is not None else "failed",profile_count=value,
                    note="" if value is not None else "Profile lookup returned no follower count.")
        return
    low,high=provider.bounds(cfg,job["created"])
    invalid_page=False
    if model==provider.IG_PROFILE:
        entries,matched=provider.profile_entries(rows,task["handle"])
        invalid_page=not matched and task["cursor_pos"]==0 and (dataset_count>0 or finished)
    else:
        entries=[(i,None,raw) for i,raw in enumerate(rows)]
        invalid_page=bool(rows) and all(isinstance(r,dict) and (r.get("error") or r.get("success") is False) for r in rows)
    with db() as d:
        seen_profile = None
        for row in rows:
            details = profiles.extract(cfg["platform"], row, task["handle"])
            if details is not None:
                seen_profile = {**details, **(seen_profile or {})}
        if seen_profile is None and not cfg.get("account_id") and not rows and finished and task["stage"] != "partial_dataset" and not invalid_page and not task.get("profile_detail"):
            seen_profile = {}
        if seen_profile is not None:
            prior = json.loads(task.get("profile_detail") or "{}")
            snapshot = dict(prior, **seen_profile)
            d.run("UPDATE tasks SET profile_detail=? WHERE job_id=? AND handle=?",
                  (dump(dict(snapshot,updated=observed)), job["id"], task["handle"]))
            profiles.record(d, job, cfg, task["handle"], seen_profile, observed)
        if cfg.get("account_id"):
            done = seen_profile is not None or finished
            stage = ("done" if seen_profile is not None else "failed") if done else task["stage"]
            note = "Account details were unavailable from the provider." if stage == "failed" else ""
            d.run("UPDATE tasks SET stage=?,found=?,saved=?,cursor_pos=?,note=? WHERE job_id=? AND handle=?",
                  (stage, int(seen_profile is not None), int(seen_profile is not None), task["cursor_pos"]+dataset_count,
                   note, job["id"], task["handle"]))
            return
        profile_row=d.one("SELECT profile_count FROM tasks WHERE job_id=? AND handle=?",(job["id"],"!"+task["handle"]))
        followers=profile_row["profile_count"] if profile_row else None
        saved=task["saved"]
        dropped=0
        for i,index,raw in entries:
            if saved>=cfg["limit"]: break
            post=provider.normalize(cfg["platform"],raw,task["handle"],observed,followers,model)
            if not post:
                dropped+=1
                continue
            pub=post["published"]
            if pub is None and (low or cfg["end"]):
                dropped+=1
                continue
            if pub is not None and not low<=pub<=high: continue
            if "All" not in cfg["media"] and post["media"] not in cfg["media"]: continue
            provenance={"actor":provider.actor_id(cfg) if cfg["mode"]=="live" else "local-fixture",
                        "run":task["remote_id"],"dataset":task["dataset"],"offset":task["cursor_pos"]+i}
            if index is not None: provenance["post_index"]=index
            saved+=keep_post(d,job,cfg,post,observed,provenance)
        done=finished or saved>=cfg["limit"]
        note=task["note"]
        if dropped: note=f"{dropped} incomplete or error rows in the latest page were skipped."
        stage=("failed" if task["stage"]=="partial_dataset" else "done") if done else task["stage"]
        if invalid_page:
            stage="failed"
            note="The actor returned no usable creator data. Check the handle and account visibility."
        d.run("UPDATE tasks SET stage=?,cursor_pos=?,found=?,saved=?,note=? WHERE job_id=? AND handle=?",
              (stage,task["cursor_pos"]+dataset_count,task["found"]+len(entries),saved,note,job["id"],task["handle"]))

def advance(job):
    cfg=json.loads(job["config"])
    with db() as d:
        t=d.one("SELECT * FROM tasks WHERE job_id=? AND stage NOT IN ('done','failed') ORDER BY handle LIMIT 1",(job["id"],))
    if not t: return 0
    try:
        legacy_timeout = not cfg.get("pricing", {}).get("unlimited") and time.time()-job["created"]>7200
        if job["canceled"] or legacy_timeout:
            note="Canceled." if job["canceled"] else "Local job time limit exceeded."
            cost=t["cost"]
            if t["remote_id"] and t["stage"] in ("poll","aborting"):
                with db() as d: key=secret_for(d,key_workspace(job,cfg),t["key_id"])
                path="actor-runs/"+t["remote_id"]
                if t["stage"]=="poll":
                    task_update(job,t,stage="aborting")
                    provider.remote("POST",path+"/abort",key,{})
                run=provider.remote("GET",path,key,query={"waitForFinish":1})["data"]
                if run["status"] in ACTIVE_REMOTE and time.time()-job["created"]<10800: return 3
                cost=reported_cost(run) if run["status"] not in ACTIVE_REMOTE else None
            elif t["stage"]=="ready" or cfg["mode"]=="demo":
                cost=0
            task_update(job,t,stage="failed",cost=cost,note=note)
        elif cfg["mode"]=="demo" and cfg.get("model")==provider.IG_REFERENCE:
            with db() as d:
                sample=d.one("SELECT payload FROM observations WHERE ws=? AND post_id=? ORDER BY observed DESC LIMIT 1",
                             (job["ws"],cfg["sample_source"]))
            if sample:
                post=json.loads(sample["payload"])
                counts=post["breakdown"]["metrics"]
                reasons=post["breakdown"]["states"]
                row={"shortcode":t["handle"],"post_url":cfg["reference_url"],"post_type":post["media"],
                     "posted_at":post["published"],"owner_follower_count":counts["followers"],"view_count":counts["views"],
                     "like_count":counts["likes"],"comment_count":counts["comments"],"likes_hidden":reasons["likes"]=="hidden",
                     "comments_disabled":reasons["comments"]=="disabled","repost_count":0,"save_count":4,
                     "metrics_availability":{"save_count":"available","share_count":"currently_unavailable"}}
                ingest(job,cfg,t,[row],True,job["created"])
            else:
                failed_task(job,t,"The original sample observation is no longer available.")
        elif cfg["mode"]=="demo":
            rows=list(provider.fixtures(cfg["platform"],t["handle"],job["created"],cfg["limit"]))
            if cfg.get("model")==provider.IG_PROFILE:
                rows=[{"username":t["handle"],"fullName":"Demo creator","followersCount":5000,"followsCount":240,
                       "postsCount":80,"about":{"date_joined":"March 2021"},"verified":False,"latestPosts":rows}]
            ingest(job,cfg,t,rows,True,job["created"])
        elif t["stage"]=="ready":
            start_actor(job,cfg,t)
        elif t["stage"]=="submitting":
            task_update(job,t,stage="failed",note="Interrupted during submission. Check Apify before starting another run.")
        else:
            with db() as d: key=secret_for(d,key_workspace(job,cfg),t["key_id"])
            if t["stage"]=="poll":
                run=provider.remote("GET","actor-runs/"+t["remote_id"],key,query={"waitForFinish":1})["data"]
                if run["status"] in ACTIVE_REMOTE: return 3
                good=run["status"]=="SUCCEEDED"; dataset=run.get("defaultDatasetId") or t["dataset"]
                task_update(job,t,stage=("dataset" if good else "partial_dataset") if dataset else "failed",dataset=dataset,
                            cost=reported_cost(run),
                            note="" if good and dataset else "Actor ended with "+str(run["status"])[:30]+".")
            else:
                rows=provider.remote("GET","datasets/"+t["dataset"]+"/items",key,query={"offset":t["cursor_pos"],"limit":100,"format":"json"})
                if not isinstance(rows,list): raise ValueError("Invalid dataset page.")
                ingest(job,cfg,t,rows,len(rows)<100,time.time())
    except (Problem,provider.ProviderError) as exc:
        message=str(exc)
        if job["canceled"] and t["remote_id"]: message="Could not verify remote cancellation. Check Apify."
        failed_task(job,t,message)
    except Exception:
        failed_task(job,t,"Provider response could not be processed. Inspect the upstream run before retrying.")
    return 0

def tick():
    now=time.time(); owner=uid()
    with db() as d:
        row=d.one("""UPDATE jobs SET status='Running',owner=?,lease=? WHERE id=(
                     SELECT id FROM jobs WHERE status IN ('Queued','Running') AND lease<=?
                     ORDER BY lease,created LIMIT 1) AND status IN ('Queued','Running') AND lease<=? RETURNING *""",
                  (owner,now+240,now,now))
    if not row: return False
    if row["kind"]=="render":
        from .video import render_job
        render_job(row)
        return True
    delay=advance(row)
    with db() as d:
        tasks=d.all("SELECT * FROM tasks WHERE job_id=? ORDER BY handle",(row["id"],))
        active=any(t["stage"] not in ("done","failed") for t in tasks)
        failed=any(t["stage"]=="failed" for t in tasks)
        saved=sum(t["saved"] for t in tasks); found=sum(t["found"] for t in tasks)
        notes=" ".join(f"{t['handle']}: {t['note']}" for t in tasks if t["note"])
        status="Running" if active else ("Canceled" if row["canceled"] else ("Partial" if failed and (saved or any(t["stage"]=="done" for t in tasks)) else "Failed" if failed else "Complete"))
        costs=[t["cost"] for t in tasks if t["cost"] is not None]
        cost=float(sum(Decimal(str(v)) for v in costs)) if len(costs)==len(tasks) else (0 if json.loads(row["config"])["mode"]=="demo" else None)
        changed=d.run("UPDATE jobs SET owner=NULL,lease=?,finished=?,status=?,note=?,found=?,saved=?,cost=? WHERE id=? AND owner=?",
              (time.time()+delay if active else 0,None if active else time.time(),status,notes[:3000],found,saved,cost,row["id"],owner))
        if not active and changed.rowcount:
            billing.settle(d,row["id"],cost)
    return True

def work(stop=None):
    stop=stop or threading.Event()
    while not stop.is_set():
        try: busy=tick()
        except Exception:
            # An expired lease permits recovery. No provider payloads or credentials in logs.
            print("Worker tick deferred after a storage or processing error.",flush=True)
            busy=False
        if not busy: stop.wait(.6)
