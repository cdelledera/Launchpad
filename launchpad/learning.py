"""Within-workspace 24-hour view estimation from genuine owned-post observations."""
import json
import math
import statistics
import time
from .db import dump, uid
from .scoring import PLATFORMS
from .security import demand, rate

MIN_POSTS=60
FEATURES=["log_first_views","age_hours","log_followers","followers_observed","log_weighted_engagement","engagement_observed"]

def features(grade):
    metrics=grade["metrics"]; views=metrics.get("views"); age=metrics.get("age_hours")
    if views is None or age is None or not 1<=age<=6:
        return None
    f=metrics.get("followers"); w=grade["weighted_engagement"]
    return [math.log1p(views),age,math.log1p(f or 0),int(f is not None),math.log1p(w or 0),int(w is not None)]

def histories(d,ws,platform):
    records=d.all("""SELECT p.id,p.published,m.observed,m.payload FROM published p
                     JOIN accounts a ON a.id=p.account_id JOIN measurements m ON m.post_id=p.id
                     WHERE p.ws=? AND a.platform=? ORDER BY p.published,p.id,m.observed""",(ws,platform))
    groups={}
    for r in records:
        p=groups.setdefault(r["id"],{"id":r["id"],"published":r["published"],"early":None,"target":None})
        grade=json.loads(r["payload"]); f=features(grade); age=grade["metrics"]["age_hours"]; views=grade["metrics"]["views"]
        if f is not None: p["early"]=(r["observed"],f)
        if age is not None and views is not None and 23<=age<=25:
            if p["target"] is None or abs(age-24)<p["target"][2]:
                p["target"]=(r["observed"],views,abs(age-24))
    return list(groups.values())

def split_series(rows):
    rows=sorted(rows,key=lambda r:(r["early"][0],r["id"]))
    a,b=int(.60*len(rows)),int(.80*len(rows))
    train=[x for x in rows[:a] if x["target"][0]<rows[a]["early"][0]]
    validation=[x for x in rows[a:b] if x["target"][0]<rows[b]["early"][0]]
    return train,validation,rows[b:]

def tree_spec(tree):
    t=tree.tree_
    return {"left":t.children_left.tolist(),"right":t.children_right.tolist(),"f":t.feature.tolist(),
            "threshold":t.threshold.tolist(),"v":t.value[:,0,0].tolist()}

def predict(spec,x):
    name=spec["name"]
    if name=="Persistence": return math.expm1(x[0])
    if name=="Pace baseline": return math.expm1(x[0])*24/x[1]
    if name=="Ridge": log=spec["bias"]+sum(a*b for a,b in zip(spec["coef"],x))
    else:
        vals=[]
        for tree in spec["trees"]:
            i=0
            while tree["left"][i]!=-1:
                i=tree["left"][i] if x[tree["f"][i]]<=tree["threshold"][i] else tree["right"][i]
            vals.append(tree["v"][i])
        log=statistics.mean(vals) if name=="Random forest" else spec["bias"]+spec["rate"]*sum(vals)
    return math.expm1(max(0,min(log,math.log1p(2**53-1))))

def fit(name,rows):
    if name in ("Persistence","Pace baseline"): return {"name":name}
    try:
        from sklearn.linear_model import Ridge
        from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
    except ImportError:
        from .security import Problem
        raise Problem(503,"Install scikit-learn to train models.") from None
    x=[r["early"][1] for r in rows]; y=[math.log1p(r["target"][1]) for r in rows]
    if name=="Ridge":
        reg=Ridge(alpha=3).fit(x,y)
        return {"name":name,"coef":reg.coef_.tolist(),"bias":float(reg.intercept_)}
    if name=="Random forest":
        reg=RandomForestRegressor(n_estimators=32,max_depth=5,min_samples_leaf=4,n_jobs=1,random_state=17).fit(x,y)
        return {"name":name,"trees":[tree_spec(t) for t in reg.estimators_]}
    reg=GradientBoostingRegressor(n_estimators=32,max_depth=2,learning_rate=.06,min_samples_leaf=4,random_state=17).fit(x,y)
    return {"name":name,"trees":[tree_spec(t[0]) for t in reg.estimators_],"rate":reg.learning_rate,"bias":float(reg.init_.constant_[0,0])}

def errors(spec,rows):
    return [abs(predict(spec,r["early"][1])-r["target"][1]) for r in rows]

def research(d,ws,method,body):
    platform=body.get("platform","Instagram"); demand(platform in PLATFORMS,"Choose Instagram or TikTok.")
    posts=histories(d,ws,platform); pairs=[p for p in posts if p["early"] and p["target"]]
    versions=d.all("SELECT id,created,active,report FROM models WHERE ws=? AND platform=? ORDER BY created DESC",(ws,platform))
    for v in versions: v["report"]=json.loads(v["report"])
    action=body.get("action","status") if method=="POST" else "status"
    if action=="status":
        actuals={p["id"]:p["target"] for p in posts if p["target"]}
        logged=d.all("""SELECT f.post_id,f.predicted,f.created FROM forecasts f JOIN models m ON m.id=f.model_id
                        WHERE f.ws=? AND m.platform=? AND m.active=1 ORDER BY f.created DESC""",(ws,platform))
        fresh_errors=[abs(f["predicted"]-actuals[f["post_id"]][1]) for f in logged
                      if f["post_id"] in actuals and f["created"]<actuals[f["post_id"]][0]][:100]
        return {"platform":platform,"eligible":len(pairs),"required":MIN_POSTS,"versions":versions,
                "recent_outcomes":len(fresh_errors),"recent_mae":statistics.mean(fresh_errors) if fresh_errors else None,
                "forecastable":[p["id"] for p in posts if p["early"] and not p["target"] and time.time()-p["published"]<24*3600]}
    if action=="train":
        demand(len(pairs)>=MIN_POSTS,f"Need {MIN_POSTS} owned posts with an early and a 24-hour observation.",409)
        rate(d,"train:"+ws,2,3600)
        train,validation,test=split_series(pairs[-5000:])
        demand(len(train)>=20 and len(validation)>=5 and len(test)>=5,"Collect more time-separated outcomes before fitting.",409)
        contenders=["Persistence","Pace baseline","Ridge","Random forest","Gradient boosting"]
        scores={name:statistics.mean(errors(fit(name,train),validation)) for name in contenders}
        name=min(scores,key=scores.get); spec=fit(name,train+validation); residuals=errors(spec,test)
        report={"target":"Views at 24h (23–25h window)","features":FEATURES,"selected":name,"validation_mae":scores,
                "test_mae":statistics.mean(residuals),"test_median_absolute_error":statistics.median(residuals),
                "test_p90_abs_error":sorted(residuals)[min(len(test)-1,math.ceil(len(test)*.9)-1)],
                "split_sizes":[len(train),len(validation),len(test)],"test_from":test[0]["early"][0],"test_to":test[-1]["target"][0]}
        item=uid(); d.run("UPDATE models SET active=0 WHERE ws=? AND platform=?",(ws,platform))
        d.run("INSERT INTO models VALUES(?,?,?,?,?,?,?)",(item,ws,platform,time.time(),1,dump(spec),dump(report)))
        d.audit(ws,"model.train"); return {"id":item,"report":report}
    if action=="activate":
        rec=d.one("SELECT id FROM models WHERE ws=? AND platform=? AND id=?",(ws,platform,body.get("id")))
        demand(rec,"Model version not found.",404)
        d.run("UPDATE models SET active=0 WHERE ws=? AND platform=?",(ws,platform))
        d.run("UPDATE models SET active=1 WHERE ws=? AND id=?",(ws,rec["id"]));d.audit(ws,"model.activate")
        return {"active":rec["id"]}
    demand(action=="predict","Choose a model action.")
    model=d.one("SELECT * FROM models WHERE ws=? AND platform=? AND active=1",(ws,platform))
    demand(model,"Train or activate a model first.",409)
    p=next((v for v in posts if v["id"]==body.get("post_id")),None)
    demand(p and p["early"] and not p["target"] and time.time()-p["published"]<86400,"Select a recent post with a 1–6h observation.",409)
    value=predict(json.loads(model["spec"]),p["early"][1])
    d.run("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?) ON CONFLICT(model_id,post_id,early_time) DO NOTHING",
          (uid(),ws,model["id"],p["id"],p["early"][0],time.time(),value))
    return {"id":model["id"],"expected_views":round(value),"historical_test_mae":json.loads(model["report"])["test_mae"]}
