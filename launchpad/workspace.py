import json
import time
from .db import dump, uid
from .providers import MEDIA, handles, profile_url, safe_link
from .scoring import FIELDS, MAX_COUNT, measured_age, measurement, score, timestamp
from .security import demand

PLAN_NOTES={"hook":"Hook","setup":"Setup or tension","payoff":"Payoff","script":"Script","audio":"Audio",
            "overlay":"Text overlay","cta":"Call to action","hashtags":"Hashtags","notes":"Production notes"}
REFERENCE_NOTES={"handle":"Creator handle","hook":"Reference hook","script":"Reference script",
                 "why":"Why the reference works","audio":"Reference audio","caption":"Reference caption"}
CORE=("overall","caption","finished_url")
STATUSES=("Not Started","In Progress","Complete")

def owned(d,table,ws,item):
    assert table in {"creator_groups","jobs","ideas","accounts","published","posts","assets","timelines","credentials","observations"}
    row=d.one(f"SELECT * FROM {table} WHERE id=? AND ws=?",(item,ws))
    demand(row,"Record not found.",404)
    return row

def bounded_text(obj,key,limit=12000):
    val=obj.get(key,"")
    demand(isinstance(val,str) and len(val)<=limit,f"Check the length of {key}.")
    return val.strip()

def groups(d,ws):
    return [dict(r,handles=[a["handle"] for a in d.all("SELECT handle FROM group_members WHERE group_id=? ORDER BY handle",(r["id"],))])
            for r in d.all("SELECT id,name,platform FROM creator_groups WHERE ws=? ORDER BY name",(ws,))]

def save_group(d,ws,b,item=None):
    name=bounded_text(b,"name",80); platform=b.get("platform"); members=handles(b.get("handles"))
    demand(name and platform in MEDIA,"Choose a platform and enter a group name.")
    match=d.one("SELECT id FROM creator_groups WHERE ws=? AND platform=? AND name=?",(ws,platform,name))
    demand(not match or match["id"]==item,"A group with this name already exists.",409)
    if item:
        owned(d,"creator_groups",ws,item)
        d.run("UPDATE creator_groups SET name=?,platform=? WHERE id=? AND ws=?",(name,platform,item,ws))
        d.run("DELETE FROM group_members WHERE group_id=?",(item,))
    else:
        item=uid()
        d.run("INSERT INTO creator_groups VALUES(?,?,?,?)",(item,ws,name,platform))
    for h in members: d.run("INSERT INTO group_members VALUES(?,?)",(item,h))
    return {"id":item}

def legacy_notes(data):
    notes = []
    title = data.get("title", "")
    if title and data.get("overall") and title != data["overall"]:
        notes.append({"scope":"plan","name":"Idea title","value":title})
    for scope, values, labels in (("plan",data,PLAN_NOTES), ("reference",data.get("reference") or {},REFERENCE_NOTES)):
        for key, name in labels.items():
            if values.get(key):
                notes.append({"scope":scope,"name":name,"value":values[key]})
    return notes


def custom_fields(value, kind):
    demand(isinstance(value,list) and len(value)<=100, "Use up to 100 additional fields.")
    fields = []
    for field in value:
        demand(isinstance(field,dict), "Invalid additional field.")
        scope = field.get("scope","plan")
        demand(scope=="plan" or (scope=="reference" and kind=="Reference"), "Invalid field section.")
        fields.append({"scope":scope,"name":bounded_text(field,"name",120),"value":bounded_text(field,"value")})
    return fields


def idea_row(row):
    data = json.loads(row["data"])
    if "custom_fields" not in data:
        data["custom_fields"] = legacy_notes(data)
        if not data.get("overall"):
            data["overall"] = data.get("title","")
    if data.get("snapshot_id") and data.get("breakdown") and data.get("platform"):
        from .jobs import current_post
        data["breakdown"] = current_post(data)["breakdown"]
    return dict(data,id=row["id"],source_id=row["source_id"],created=row["created"],updated=row["updated"])


def save_idea(d,ws,b,item=None):
    old = owned(d,"ideas",ws,item) if item else None
    previous = json.loads(old["data"]) if old else {}
    if old and b.get("updated") is not None:
        demand(b["updated"]==old["updated"],"This draft changed in another tab. Reopen the latest version.",409)
    data = {**previous, **b}
    kind = data.get("type","Original")
    platform = data.get("platform")
    status = data.get("status","Not Started")
    demand(kind in ("Reference","Original") and (platform is None or platform in MEDIA) and status in STATUSES,
           "Invalid idea type, platform or status.")
    source = b.get("source_id",old["source_id"] if old else None) if kind=="Reference" else None
    info = {k:bounded_text(data,k) for k in CORE}
    if source:
        post = owned(d,"posts",ws,source)
        demand(not platform or post["platform"]==platform,"The source and idea platforms differ.")
        platform = post["platform"]
        info["source_mode"] = post["mode"]
    info.update(type=kind,platform=platform,status=status)
    if kind == "Reference":
        incoming = b.get("reference",{})
        demand(isinstance(incoming,dict), "Invalid reference.")
        ref = {**(previous.get("reference") or {}), **incoming}
        info["reference"] = {k:bounded_text(ref,k) for k in ("url","concept")}
        for key in ("concept_2", "concept_3"):
            if ref.get(key):
                info["reference"][key] = bounded_text(ref, key)
        if "metrics" in b or "reasons" in b:
            info["breakdown"] = score(b.get("metrics") or {}, platform or "Instagram", b.get("reasons"))
        elif previous.get("breakdown") is not None:
            info["breakdown"] = previous["breakdown"]
        snap = b.get("snapshot_id", previous.get("snapshot_id"))
        if snap:
            snapshot=owned(d,"observations",ws,snap)
            demand(source==snapshot["post_id"],"This snapshot belongs to a different post.")
            info["snapshot_id"]=snap
            info["breakdown"]=json.loads(snapshot["payload"])["breakdown"]
    if "custom_fields" in data:
        info["custom_fields"] = custom_fields(data["custom_fields"],kind)
        summary = info["overall"] or info.get("reference",{}).get("concept","")
        info["title"] = summary[:100]
    else:
        # Accept earlier clients and expose filled legacy boxes as editable named fields.
        info.update({k:bounded_text(data,k) for k in ("title",*PLAN_NOTES)})
        if kind == "Reference":
            info["reference"].update({k:bounded_text(ref,k) for k in REFERENCE_NOTES})
    now=time.time()
    if old:
        cur=d.run("UPDATE ideas SET data=?,source_id=?,updated=? WHERE id=? AND ws=? AND updated=?",
                  (dump(info),source,now,item,ws,old["updated"]))
        demand(cur.rowcount,"This idea changed in another tab. Reopen the latest version.",409)
    else:
        item=uid(); d.run("INSERT INTO ideas VALUES(?,?,?,?,?,?)",(item,ws,source,dump(info),now,now))
    return idea_row(owned(d,"ideas",ws,item))

def from_snapshot(d,ws,snap):
    row=owned(d,"observations",ws,snap); post=json.loads(row["payload"]); grade=post["breakdown"]
    b={"type":"Reference","platform":post["platform"],"source_id":row["post_id"],"snapshot_id":snap,
       "custom_fields":[],"metrics":grade["metrics"],"reasons":grade["states"],
       "reference":{"url":post["url"],"concept":post["caption"]}}
    return save_idea(d,ws,b)

def point(value, label):
    n=timestamp(value)
    demand(n is not None and 0<=n<=time.time()+60,f"Enter a valid {label} in the past or present.")
    return n

def add_account(d,ws,body):
    platform=body.get("platform"); h=handles(body.get("handle"))
    demand(platform in MEDIA and len(h)==1,"Choose one platform and handle.")
    item=uid()
    cur=d.run("INSERT INTO accounts(id,ws,platform,handle,label,created) VALUES(?,?,?,?,?,?) ON CONFLICT(ws,platform,handle) DO NOTHING",
              (item,ws,platform,h[0],bounded_text(body,"label",100),time.time()))
    demand(cur.rowcount,"You already track this account.",409)
    return {"id":item}

def add_followers(d,ws,item,b):
    owned(d,"accounts",ws,item)
    f,_=measurement(b.get("followers"),"followers",""); g,s=measurement(b.get("following"),"followers","")
    demand(f is not None and s!="invalid","Follower counts must be nonnegative whole numbers.")
    when=point(b.get("observed"),"observation time")
    d.run("""INSERT INTO followers(id,account_id,observed,follower_count,following_count) VALUES(?,?,?,?,?) ON CONFLICT(account_id,observed) DO UPDATE
             SET follower_count=excluded.follower_count,following_count=excluded.following_count,source=excluded.source""",(uid(),item,when,f,g))
    return {"saved":True}

def posted(d,ws,b,item=None):
    if item:
        post=owned(d,"published",ws,item)
        account=owned(d,"accounts",ws,post["account_id"])
    else:
        account=owned(d,"accounts",ws,b.get("account_id"))
        url=safe_link(b.get("url"),account["platform"]); media=b.get("media")
        demand(url and media in MEDIA[account["platform"]],"Enter a valid platform URL and post format.")
        pub=point(b.get("published"),"publication time")
        idea=owned(d,"ideas",ws,b["idea_id"]) if b.get("idea_id") else None
        plan=json.loads(idea["data"]) if idea else None
        if plan and plan.get("platform"):
            demand(plan["platform"]==account["platform"],"Choose an account on the idea's platform.")
        item=uid()
        cur=d.run("INSERT INTO published VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(ws,url) DO NOTHING",
                  (item,ws,account["id"],idea["id"] if idea else None,idea["source_id"] if idea else None,url,media,pub))
        demand(cur.rowcount,"This URL is already logged. Add a measurement to the existing post.",409)
        post=owned(d,"published",ws,item)
        if idea:
            plan.update(finished_url=url,status="Complete",platform=account["platform"])
            d.run("UPDATE ideas SET data=?,updated=? WHERE ws=? AND id=?",(dump(plan),time.time(),ws,idea["id"]))
    observation=point(b.get("observed"),"measurement time")
    demand(observation>=post["published"],"Measurement time must be on or after publication.")
    metrics=b.get("metrics") or {}; reasons=b.get("reasons") or {}
    demand(isinstance(metrics,dict) and isinstance(reasons,dict),"Invalid measurement.")
    metrics=dict(metrics,age_hours=measured_age(post["published"],observation))
    reasons={k:v for k,v in reasons.items() if k!="age_hours"}
    grade=score(metrics,account["platform"],reasons)
    demand("invalid" not in grade["states"].values(),"Correct invalid counts or mark them unavailable.")
    visits, state = measurement(b.get("profile_visits"), "profile_visits", None)
    demand(state != "invalid", "Profile visits must be a nonnegative whole number.")
    d.run("""INSERT INTO measurements(id,post_id,observed,payload,score_value,method,profile_visits) VALUES(?,?,?,?,?,?,?) ON CONFLICT(post_id,observed) DO UPDATE
             SET payload=excluded.payload,score_value=excluded.score_value,method=excluded.method,profile_visits=excluded.profile_visits""",
          (uid(),item,observation,dump(grade),grade["score"],grade["method"],visits))
    return {"id":item,"breakdown":grade}

def analytics(d,ws):
    accounts=d.all("SELECT a.id,a.platform,a.handle,a.label,a.created,a.profile,a.profile_job,j.status AS profile_status,j.note AS profile_note FROM accounts a LEFT JOIN jobs j ON a.profile_job=j.id AND j.ws=a.ws WHERE a.ws=? ORDER BY a.platform,a.handle",(ws,))
    followers=d.all("""SELECT f.* FROM followers f JOIN accounts a ON a.id=f.account_id
                       WHERE a.ws=? ORDER BY f.observed""",(ws,))
    for a in accounts:
        a["profile"] = json.loads(a["profile"])
        a["profile_url"]=profile_url(a["platform"],a["handle"])
        a["history"]=[f for f in followers if f["account_id"]==a["id"]]
    posts=d.all("SELECT id,account_id,idea_id,source_id,url,media,published FROM published WHERE ws=? ORDER BY published DESC",(ws,))
    obs=d.all("""SELECT m.* FROM measurements m JOIN published p ON p.id=m.post_id WHERE p.ws=? ORDER BY m.observed""",(ws,))
    by_post={}
    for r in obs:
        by_post.setdefault(r["post_id"],[]).append({"observed":r["observed"],"profile_visits":r["profile_visits"],"breakdown":json.loads(r["payload"])})
    for p in posts: p["history"]=by_post.get(p["id"],[])
    return {"accounts":accounts,"posts":posts}
