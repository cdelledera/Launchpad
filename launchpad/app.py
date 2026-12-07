"""Same-origin HTTP boundary. Each API request resolves its workspace from the session."""
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import time
from http import HTTPStatus
from urllib.parse import parse_qs, unquote, urlsplit
from . import billing, credential_files, jobs, video, export_store, youtube_oauth, workspace as space
from .db import ROOT, db, dump, uid
from .scoring import MODELS, PLATFORMS, formula_catalog, score
from .security import GUEST_DAYS, Problem, account, cookie_token, demand, digest, key_info, password_hash, rate, session
from . import billing, credential_files, jobs, video, export_store, youtube_oauth, script_analyzer, workspace as space
WEB=ROOT/"web"
SECURITY=[("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
          ("X-Frame-Options","DENY"),("Cache-Control","no-store"),
          ("Permissions-Policy","camera=(), microphone=(), geolocation=()"),
          ("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")]

def response(data=None,status=200,headers=()):
    payload=dump(data or {}).encode()
    return status,[("Content-Type","application/json; charset=utf-8"),("Content-Length",str(len(payload))),*headers],[payload]

def body(env):
    try: length=int(env.get("CONTENT_LENGTH") or 0)
    except ValueError: raise Problem(400,"Invalid content length.") from None
    demand(0<=length<=512*1024,"Request too large.",413)
    demand(env.get("CONTENT_TYPE","").split(";")[0]=="application/json","Use a JSON request.",415)
    try: data=json.loads(env["wsgi.input"].read(length) or "{}")
    except (ValueError,UnicodeDecodeError): raise Problem(400,"Invalid JSON.") from None
    demand(isinstance(data,dict),"Expected an object.")
    return data

def serve_file(path,mime,env,download=False):
    demand(path.is_file(),"File not found.",404)
    size=path.stat().st_size; start=0; end=size-1; status=200
    headers=[("Content-Type",mime),("Accept-Ranges","bytes")]
    if download: headers.append(("Content-Disposition",'attachment; filename="'+path.name+'"'))
    if env.get("HTTP_RANGE"):
        m=re.fullmatch(r"bytes=(\d*)-(\d*)",env["HTTP_RANGE"])
        demand(m and (m[1] or m[2]),"Unsupported byte range.",416)
        if m[1]: start=int(m[1]); end=min(int(m[2]),end) if m[2] else end
        else: start=max(0,size-int(m[2]))
        demand(start<=end and start<size,"Range outside file.",416)
        headers.append(("Content-Range",f"bytes {start}-{end}/{size}")); status=206
    headers.append(("Content-Length",str(end-start+1)))
    def chunks():
        with path.open("rb") as f:
            f.seek(start); left=end-start+1
            while left>0:
                block=f.read(min(left,65536))
                if not block: break
                yield block
                left-=len(block)
    return status,headers,chunks()

def trusted_origin(env):
    host=env.get("HTTP_HOST",""); configured=os.environ.get("LAUNCHPAD_ORIGIN","").rstrip("/")
    if configured:
        parsed=urlsplit(configured)
        demand(parsed.scheme=="https" or parsed.scheme=="http" and parsed.hostname in ("127.0.0.1","localhost","::1"),
               "Remote access requires an HTTPS origin.",403)
        demand(host.lower()==urlsplit(configured).netloc.lower(),"Unrecognized host.",403)
        return configured
    demand(re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::\d{1,5})?",host,re.I),"Open Launchpad on localhost.",403)
    return "http://"+host

def public_user(u):
    return {k:u[k] for k in ("email","guest","csrf")} if u else None

def cookie(raw,secure,age,name="lp_session"):
    return ("Set-Cookie",f"{name}={raw}; Max-Age={age}; Path=/; HttpOnly; SameSite=Strict"+("; Secure" if secure else ""))

def restored_browser(d,cookies,secure):
    guest=session(d,cookies,"lp_guest")
    if guest and guest["guest"]:
        raw=cookie_token(cookies,"lp_guest")
        return response({"user":public_user(guest)},200,[cookie("",secure,0,"lp_guest"),cookie(raw,secure,GUEST_DAYS*86400)])

def route(env):
    origin=trusted_origin(env); secure=origin.startswith("https://")
    action=env["REQUEST_METHOD"]; path=env.get("PATH_INFO","/"); query=parse_qs(env.get("QUERY_STRING",""))
    if path=="/auth/login" and action=="GET": return youtube_oauth.start_login(origin)
    if path=="/auth/callback" and action=="GET": return youtube_oauth.finish_callback(env,origin)
    if not path.startswith("/api/"):
        demand(action in ("GET","HEAD"),"Method not allowed.",405)
        name=path.strip("/") or "index.html"
        demand(re.fullmatch(r"[a-zA-Z0-9_-]+\.(html|css|js|svg|ico)",name),"Page not found.",404)
        return serve_file(WEB/name,mimetypes.guess_type(name)[0] or "application/octet-stream",env)
    end=path[5:].strip("/").split("/"); kind=end[0]; ident=end[1] if len(end)>1 else None
    sub=end[2] if len(end)>2 else None
    writing=action not in ("GET","HEAD")
    if writing:
        demand(env.get("HTTP_ORIGIN",origin)==origin and env.get("HTTP_X_LAUNCHPAD")=="1","Request origin rejected.",403)
    if path=="/api/health" and action=="GET": return response({"status":"ready"})
    if path=="/api/status" and action=="GET": return response({"connected":youtube_oauth.is_connected()})
    if path=="/api/youtube/analytics" and action=="GET": return response(youtube_oauth.fetch_analytics())
    if path=="/api/formulas.csv" and action=="GET":
        platform=query.get("platform",["Instagram"])[0]; demand(platform in PLATFORMS,"Choose a platform.")
        model=query.get("model",[None])[0]
        demand(model is None or model in MODELS and MODELS[model][0]==platform,"Choose a scoring model for this platform.")
        return 200,[("Content-Type","text/csv; charset=utf-8"),("Content-Disposition",f'attachment; filename="{model or platform}-formulas.csv"')],formula_catalog(platform,model)
    upload=kind=="assets" and not ident and action=="POST"
    data=body(env) if writing and not upload else {}
    if path=="/api/analyze-script" and action=="POST": return response(script_analyzer.analyze(data.get("script","")))
    if kind=="auth" and action=="POST" and ident in ("signup","login","guest"):
        # Failed attempts count too, independently from the credential transaction.
        bucket="guest:" if ident=="guest" else "auth:"
        with db() as limits: rate(limits,bucket+env.get("REMOTE_ADDR","local"),600 if ident=="guest" else 30,600)
    with db() as d:
        user=session(d,env.get("HTTP_COOKIE"))
        if path=="/api/session" and action=="GET":
            if not user and cookie_token(env.get("HTTP_COOKIE"),"lp_guest"):
                restored=restored_browser(d,env.get("HTTP_COOKIE"),secure)
                if restored: return restored
            return response({"user":public_user(user)})
        if path=="/api/score" and action=="POST":
            return response(score(data.get("metrics",{}),data.get("platform","Instagram"),data.get("reasons"),data.get("model")))
        if kind=="auth" and action=="POST" and ident in ("signup","login","guest"):
            if user: demand(hmac.compare_digest(user["csrf"],env.get("HTTP_X_CSRF_TOKEN","")),"Refresh your session.",403)
            if ident=="guest" and user:
                return response({"user":public_user(user)})
            if ident=="signup" and user and user["guest"]:
                email=str(data.get("email","")).strip().lower(); pw=data.get("password")
                demand(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) and len(email)<=254 and isinstance(pw,str) and 12<=len(pw)<=256,"Use a valid email and a password of at least 12 characters.")
                demand(not d.one("SELECT id FROM users WHERE email=?",(email,)),"Unable to create this account.",409)
                salt=secrets.token_hex(16)
                d.run("UPDATE users SET email=?,password_hash=?,guest=0 WHERE id=?",(email,salt+":"+password_hash(pw,salt),user["id"]))
                raw=secrets.token_urlsafe(32)
                d.run("INSERT INTO sessions VALUES(?,?,?)",(digest(raw),user["id"],time.time()+7*86400))
            else:
                raw=account(d,data.get("email"),data.get("password"),ident=="signup",ident=="guest")
            extras=[]
            if ident=="login" and user and user["guest"]:
                extras.append(cookie(cookie_token(env.get("HTTP_COOKIE")),secure,GUEST_DAYS*86400,"lp_guest"))
            elif user:
                d.run("DELETE FROM sessions WHERE digest=?",(user["digest"],))
            u=session(d,"lp_session="+raw)
            return response({"user":public_user(u)},201,[*extras,cookie(raw,secure,(GUEST_DAYS if u["guest"] else 7)*86400)])
        demand(user,"Refresh the page to open your browser workspace.",401)
        ws=user["ws"]
        if writing:
            demand(hmac.compare_digest(user["csrf"],env.get("HTTP_X_CSRF_TOKEN","")),"Refresh the page and try again.",403)
        if kind=="auth" and ident=="logout" and action=="POST":
            d.run("DELETE FROM sessions WHERE digest=?",(user["digest"],))
            return restored_browser(d,env.get("HTTP_COOKIE"),secure) or response({},200,[cookie("",secure,0)])
        if kind=="credits" and not ident and action=="GET":
            return response(billing.availability(d,ws))
        if kind=="credits" and ident=="quote" and action=="POST":
            return response(billing.quote(d,ws,jobs.provider.config(data)))
        if kind=="keys":
            if action=="GET" and not ident: return response({"keys":key_info(d,ws)})
            if action=="POST": raise Problem(405,"The server operator manages Apify keys.")
            space.owned(d,"credentials",ws,ident)
            if action=="DELETE":
                active=d.one("""SELECT t.job_id FROM tasks t JOIN jobs j ON j.id=t.job_id
                                WHERE j.ws=? AND t.key_id=? AND j.status IN ('Queued','Running') LIMIT 1""",(ws,ident))
                demand(not active,"This key is attached to an active run.",409)
                d.run("DELETE FROM credentials WHERE id=? AND ws=?",(ident,ws)); d.audit(ws,"credential.remove")
                credential_files.remove_after_commit(d,ws,ident)
                return response({"removed":True})
        if kind == "competitors" and action == "GET" and not ident:
            return response({"profiles": jobs.profiles.directory(d,ws)})
        if kind == "post-media" and action == "GET":
            snapshot = space.owned(d,"observations",ws,ident)
            auth = None
            if sub in ("preview","thumbnail","post","audio"):
                handle = json.loads(snapshot["payload"])["handle"]
                task = d.one("""SELECT t.media_store,t.key_id,j.config,j.ws FROM tasks t JOIN jobs j ON j.id=t.job_id
                                WHERE j.ws=? AND j.id=? AND t.handle=?""",(ws,snapshot["job_id"],handle))
                if task and task["media_store"] and task["key_id"]:
                    auth = (task["media_store"], lambda: jobs.secret_for(d,jobs.key_workspace(task,json.loads(task["config"])),task["key_id"]))
            return jobs.post_media.download(snapshot["payload"],sub,auth)
        if kind == "accounts" and action == "POST" and sub in ("profile","profile-quote"):
            quote_only = sub == "profile-quote"
            return response(jobs.account_lookup(d,user,ident,data,quote_only=quote_only),200 if quote_only else 202)
        if kind=="groups":
            if action=="GET": return response({"groups":space.groups(d,ws)})
            if action in ("POST","PUT"): return response(space.save_group(d,ws,data,ident))
            if action=="DELETE":
                space.owned(d,"creator_groups",ws,ident); d.run("DELETE FROM creator_groups WHERE ws=? AND id=?",(ws,ident)); return response({"removed":True})
        if kind=="jobs":
            if not ident and action=="POST": return response(jobs.create_scrape(d,user,data),202)
            if not ident and action=="GET":
                limit=int(query.get("limit",["100"])[0]); offset=int(query.get("offset",["0"])[0])
                demand(1<=limit<=250 and offset>=0,"Invalid history page.")
                rows=jobs.history(d,ws,query.get("kind",["scrape"])[0],limit+1,offset,query.get("q",[""])[0][:150])
                return response({"jobs":rows[:limit],"next_offset":offset+limit if len(rows)>limit else None})
            j=space.owned(d,"jobs",ws,ident)
            if action=="GET":
                if sub=="results":
                    posts=jobs.result_rows(d,ws,ident)
                    return response({"posts":posts,"profiles":jobs.result_profiles(d,j,posts) if j["kind"]=="scrape" else []})
                return response(jobs.job_record(j))
            if action=="POST" and sub=="cancel":
                demand(j["status"] not in jobs.TERMINAL,"Job has already finished.",409)
                d.run("UPDATE jobs SET canceled=1 WHERE id=? AND ws=?",(ident,ws)); return response({"requested":True})
            if action=="DELETE":
                demand(j["status"] in jobs.TERMINAL,"Finish or cancel this job first.",409)
                demand(j["credit_status"] not in ("held","review"),"Settle the credit reservation before deleting this run.",409)
                if j["kind"]=="render":
                    cfg=json.loads(j["config"])
                    export_store.discard(cfg.get("object_bucket"),ws,ident,cfg["variations"])
                    for i in range(1,11): (video.directory(ws)/f"{ident}-{i}.mp4").unlink(missing_ok=True)
                else:
                    links={r["id"] for r in d.all("SELECT id FROM observations WHERE job_id=? AND ws=?",(ident,ws))}
                    for row in d.all("SELECT id,data FROM ideas WHERE ws=?",(ws,)):
                        idea=json.loads(row["data"])
                        if idea.get("snapshot_id") in links:
                            idea.pop("snapshot_id"); d.run("UPDATE ideas SET data=?,updated=? WHERE id=?",(dump(idea),time.time(),row["id"]))
                d.run("DELETE FROM jobs WHERE id=? AND ws=?",(ident,ws))
                d.run("""DELETE FROM posts WHERE ws=? AND NOT EXISTS(SELECT 1 FROM observations o WHERE o.post_id=posts.id)
                         AND NOT EXISTS(SELECT 1 FROM ideas i WHERE i.source_id=posts.id)
                         AND NOT EXISTS(SELECT 1 FROM published p WHERE p.source_id=posts.id)""",(ws,))
                return response({"removed":True})
        if kind=="ideas":
            if ident and sub:
                operation={("GET","reference-score"):"status",("POST","reference-score"):"start",
                           ("POST","reference-quote"):"quote"}.get((action,sub))
                demand(operation,"Unknown idea action.",404)
                return response(jobs.reference_request(d,user,ident,operation,data),202 if operation=="start" else 200)
            if action=="GET" and not ident:
                return response({"ideas":[space.idea_row(r) for r in d.all("SELECT * FROM ideas WHERE ws=? ORDER BY updated DESC",(ws,))]})
            if action=="POST" and ident=="from-post": return response(space.from_snapshot(d,ws,data.get("snapshot_id")),201)
            if action in ("POST","PUT"): return response(space.save_idea(d,ws,data,ident))
            if action=="DELETE":
                space.owned(d,"ideas",ws,ident); d.run("DELETE FROM ideas WHERE ws=? AND id=?",(ws,ident)); return response({"removed":True})
        if kind=="analytics" and action=="GET": return response(space.analytics(d,ws))
        if kind=="comparisons" and ident and action=="GET": return response(jobs.creator_baseline(d,ws,ident))
        if kind=="accounts" and action=="POST" and ident=="profile-quote" and not sub:
            cfg = jobs.provider.config({"platform":data.get("platform"),"handles":data.get("handle"),
                                        "limit":1,"days":None,"mode":data.get("mode","live"),"funding":data.get("funding","auto")})
            cfg["account_id"] = "preview"
            return response(billing.quote(d,ws,cfg))
        if kind=="accounts" and action=="POST" and not ident:
            result = space.add_account(d,ws,data)
            if data.get("profile_mode") in ("live","demo"):
                lookup = dict(data, mode=data["profile_mode"])
                result["profile_job"] = jobs.account_lookup(d,user,result["id"],lookup)["id"]
            return response(result,201)
        if kind=="accounts" and action=="POST" and sub=="observations": return response(space.add_followers(d,ws,ident,data))
        if kind=="published" and action=="POST": return response(space.posted(d,ws,data,ident))
        if kind in ("accounts","published") and action=="DELETE":
            space.owned(d,kind,ws,ident); d.run(f"DELETE FROM {kind} WHERE ws=? AND id=?",(ws,ident)); return response({"removed":True})
        if kind=="studio" and action=="GET":
            projects=d.all("SELECT id,name,data,updated FROM timelines WHERE ws=? ORDER BY updated DESC",(ws,))
            for p in projects: p["data"]=json.loads(p["data"])
            assets=d.all("SELECT id,name,duration,has_audio,size_bytes FROM assets WHERE ws=? ORDER BY created DESC",(ws,))
            return response({"assets":assets,"projects":projects,"jobs":jobs.history(d,ws,"render")})
        if upload:
            demand(env.get("HTTP_X_EDIT_RIGHTS")=="yes","Confirm you have editing rights first.")
            return response(video.ingest_asset(d,ws,env["wsgi.input"],int(env.get("CONTENT_LENGTH") or 0),
                                               unquote(env.get("HTTP_X_FILENAME","Video"))),201)
        if kind=="assets" and action=="GET":
            space.owned(d,"assets",ws,ident); thumb=sub=="thumbnail"
            f=video.directory(ws)/(ident+(".jpg" if thumb else ".media"))
            if thumb: mime="image/jpeg"
            else:
                with f.open("rb") as stream: mime="video/webm" if stream.read(4)==bytes.fromhex("1a45dfa3") else "video/mp4"
            return serve_file(f,mime,env)
        if kind=="timelines" and action in ("POST","PUT"):
            if sub=="render": return response(video.queue_render(d,ws,ident),202)
            return response(video.save_timeline(d,ws,data,ident))
        if kind=="exports" and action=="GET":
            j=space.owned(d,"jobs",ws,ident)
            demand(j["kind"]=="render" and sub and sub.isdigit() and 1<=int(sub)<=j["saved"],"Export not found.",404)
            bucket=json.loads(j["config"]).get("object_bucket")
            if bucket: return export_store.download(bucket,ws,ident,int(sub),env.get("HTTP_RANGE"))
            return serve_file(video.directory(ws)/f"{ident}-{int(sub)}.mp4","video/mp4",env,True)
        if kind=="learning":
            from .learning import research
            return response(research(d,ws,action,data))
        if kind=="workspace" and action=="DELETE":
            demand(data.get("confirm")=="DELETE","Type DELETE to confirm.")
            demand(not d.one("SELECT id FROM jobs WHERE ws=? AND status IN ('Queued','Running') LIMIT 1",(ws,)),"Finish or cancel active jobs before deleting this workspace.",409)
            demand(not d.one("SELECT id FROM jobs WHERE ws=? AND credit_status IN ('held','review') LIMIT 1",(ws,)),
                   "Settle all credit reservations before deleting this workspace.",409)
            folder=video.directory(ws)
            for job in d.all("SELECT id,config FROM jobs WHERE ws=? AND kind='render'",(ws,)):
                cfg=json.loads(job["config"])
                export_store.discard(cfg.get("object_bucket"),ws,job["id"],cfg["variations"])
            for key in key_info(d,ws):
                credential_files.remove_after_commit(d,ws,key["id"])
            d.run("DELETE FROM spaces WHERE id=?",(ws,)); d.run("DELETE FROM users WHERE id=?",(user["id"],))
            shutil.rmtree(folder)
            return response({"removed":True},200,[cookie("",secure,0)])
    raise Problem(404,"Endpoint not found.")

def application(env,start_response):
    try: status,headers,output=route(env)
    except Problem as exc: status,headers,output=response({"error":str(exc)},exc.status)
    except (ValueError,TypeError,KeyError,OverflowError): status,headers,output=response({"error":"Invalid request data."},400)
    except Exception: status,headers,output=response({"error":"The server could not complete this request."},500)
    secure=os.getenv("LAUNCHPAD_ORIGIN","").startswith("https://")
    start_response(f"{status} {HTTPStatus(status).phrase}",headers+SECURITY+([("Strict-Transport-Security","max-age=31536000")] if secure else []))
    return [] if env["REQUEST_METHOD"]=="HEAD" else output
