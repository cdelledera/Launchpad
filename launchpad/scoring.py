"""One calculation service for scraped posts, reference ideas and owned posts."""
import csv
import io
import itertools
import math
from datetime import datetime, timezone

VERSION = "LP-2.0"
WEIGHTS = {"likes": 1, "comments": 2, "saves": 3, "shares": 5, "reposts": 5}
FIELDS = ("views", "followers", "age_hours", "plays", *WEIGHTS)
REASONS = {"missing", "hidden", "disabled", "not_applicable", "invalid", "not_reported"}
PLATFORMS = {"Instagram", "TikTok"}
# Actor-specific interpretation happens in ingestion. These settings are versioned per platform.
RULES = {name: {"weights": WEIGHTS.copy(), "age_floor": 6, "bonus_cap": 0.25} for name in PLATFORMS}
MAX_COUNT = 2**53 - 1
IG_PROFILE = "instagram-profile"
TIKTOK = "tiktok-post"
TIKTOK_VERSION = "LP-4.0/" + TIKTOK
TIKTOK_MIN_PEERS = 5
TIKTOK_INTERACTIONS = ("likes", "comments", "saves", "shares")
IG_REFERENCE = "instagram-reference"
MODELS = {
    IG_PROFILE: ("Instagram", ("followers", "likes", "comments")),
    TIKTOK: ("TikTok", ("views", "followers", "age_hours", *TIKTOK_INTERACTIONS)),
    IG_REFERENCE: ("Instagram", FIELDS),
}


def timestamp(value):
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        if isinstance(value, (float, int)):
            number = float(value)
            return number if math.isfinite(number) and 0 <= number <= 253402300799 else None
        point = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if point.tzinfo is None:
            point = point.replace(tzinfo=timezone.utc)
        return point.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def measured_age(published, observed):
    a, b = timestamp(published), timestamp(observed)
    if a is None or b is None:
        return None
    return (b - a) / 3600


def measurement(raw, field, reason):
    if reason in REASONS:
        return None, reason
    if raw is None or raw == "":
        return None, "not_reported"
    if isinstance(raw, bool):
        return None, "invalid"
    try:
        n = float(raw)
        if not math.isfinite(n) or not 0 <= n <= MAX_COUNT or (field != "age_hours" and not n.is_integer()):
            return None, "invalid"
    except (ValueError, TypeError, OverflowError):
        return None, "invalid"
    return (n if field == "age_hours" else int(n)), "observed"


def score(metrics, platform="Instagram", reasons=None, model=None, *, baseline=None):
    if platform not in PLATFORMS:
        raise ValueError("Choose Instagram or TikTok.")
    if not isinstance(metrics, dict) or not isinstance(reasons or {}, dict):
        raise ValueError("Metrics and availability must be objects.")
    if model is not None and (model not in MODELS or MODELS[model][0] != platform):
        raise ValueError("Choose a scoring model for this platform.")
    rule = RULES[platform]
    supported = MODELS[model][1] if model else FIELDS
    weights = {k:v for k,v in rule["weights"].items() if k in supported}
    version = "LP-3.0/" + model if model else VERSION
    values, states = {}, {}
    for key in FIELDS:
        reason = (reasons or {}).get(key) if key in supported else "not_applicable"
        values[key], states[key] = measurement(metrics.get(key), key, reason)
    if model == IG_PROFILE:
        return instagram_engagement(values, states)
    v, f, age, plays = (values[k] for k in FIELDS[:4])
    active = [k for k in weights if values[k] is not None]
    weighted = sum(weights[k] * values[k] for k in active) if active else None
    terms = " + ".join(k if weights[k] == 1 else f"{weights[k]}×{k}" for k in active)
    if model == TIKTOK:
        return tiktok_score(values, states, weighted, terms, baseline)
    w = f"({terms})"
    scale = math.sqrt(24 / max(age, rule["age_floor"])) if age is not None else None
    age_term = f" × √(24/max(age_hours,{rule['age_floor']}))" if scale is not None else ""
    source = "views" if v is not None else ("plays" if plays is not None else None)
    exposure = values[source] if source else None
    bonus = (rule["bonus_cap"] * min(max(plays / v - 1, 0), 1)
             if not model and v is not None and v > 0 and plays is not None else None)
    rate = weighted / exposure if weighted is not None and exposure else None
    ratio = exposure / f if exposure is not None and f else None
    message = []
    expr, method, raw, result = "", "insufficient", None, None
    if age is None:
        message.append("Age adjustment omitted. Publication age is unavailable or invalid.")
    if len(active) != len(weights):
        message.append("Only observed interactions contribute. Hidden counts are not estimated.")
    if exposure == 0 and ((weighted or 0) > 0 or (v == 0 and (plays or 0) > 0)):
        method = "conflicting_zero"
        message.append("Reported zero exposure conflicts with positive activity. Check the measurement times.")

    elif exposure is not None and f is not None and f > 0:
        method = "view_reach" if source == "views" else "play_reach"
        expr = f"({source}/followers)" + age_term
        x = ratio * (scale if scale is not None else 1)
        if rate is not None:
            x *= 1 + min(rate, 1)
            expr += f" × (1 + min({w}/{source},1))"
        if bonus is not None:
            x *= 1 + bonus
            expr += f" × (1 + {rule['bonus_cap']}×min(max(plays/views − 1,0),1))"
        raw, result = 100*x, 100*x/(1+x)
        if exposure == 0:
            message.append("Observed zero exposure. No engagement or replay division applies.")
    elif exposure is None and f and weighted is not None:
        method = "interaction_per_follower"
        expr = f"({w}/followers)" + age_term
        x = weighted/f * (scale if scale is not None else 1)
        raw, result = 100*x, 100*x/(1+x)
        message.append("Interaction proxy. The post has no observed exposure count.")
    elif exposure and weighted is not None:
        method = "interaction_per_exposure"
        expr = f"100 × min({w}/{source},1)"
        result = 100*min(rate, 1)
        message.append("Engagement-only proxy. A positive follower denominator is unavailable. Age is not used.")
    else:
        message.append("Insufficient evidence for a normalized score.")
    if source == "plays":
        message.append("Plays substitute for exposure. No replay bonus applies.")
    age_methods = ("view_reach","play_reach","interaction_per_follower","profile_signals","profile_interactions")
    used_age = scale if method in age_methods else None
    if method in (*age_methods,"profile_engagement_rate"):
        formula = f"x = {expr}; score = 100 × x/(1+x)"
    elif result is not None:
        formula = f"score = {expr}"
    else:
        formula = "N/A: insufficient usable numerator or denominator" if method != "conflicting_zero" else "N/A: inconsistent zero exposure"
    scenario = "".join("?" if n is None else ("0" if n == 0 else "+") for n in values.values())
    mask = "".join("1" if values[k] is not None else "0" for k in FIELDS)
    return {"version":version,"model":model,"platform":platform,"score":None if result is None else round(result, 2),
            "method":method,"scenario":scenario,"coverage_mask":mask,"comparison_group":f"{version}/{platform}/{method}/{mask}",
            "formula":formula,"engagement_formula":terms or None,"weighted_engagement":weighted,
            "engagement_rate":rate,"exposure_per_follower":ratio,"age_adjustment":used_age,
            "play_adjustment":bonus if method == "view_reach" else None,"raw":raw,"source":source,
            "observed":sum(n is not None for n in values.values()),"total":len(FIELDS),
            "applicable":sum(state!="not_applicable" for state in states.values()),
            "metrics":values,"states":states,"explanation":message}


def tiktok_age_band(hours):
    if hours is None:
        return "Unknown age"
    if hours < 24:
        return "Under 24 hours"
    return "1 to under 7 days" if hours < 168 else "7 days or older"


def tiktok_score(values, states, weighted, terms, baseline):
    views = values["views"]
    count, typical = baseline or (0, None)
    metric = "views" if views is not None else "weighted_interactions"
    age_band = tiktok_age_band(values["age_hours"])
    amount = views if views is not None else weighted
    lift = amount / typical if count >= TIKTOK_MIN_PEERS and typical and amount is not None else None
    rate = weighted / views if views and weighted is not None else None
    # Five weighted interactions per 100 views is the app's midpoint.
    engagement = 100 * weighted / (weighted + 0.05 * views) if rate is not None else None
    engagement_term = f"100 × ({terms}) / (({terms}) + 0.05 × views)"
    reach_term = "100 × views / (views + median_views)"
    explanation = []
    if views == 0:
        if weighted:
            method, result, formula = "conflicting_zero", None, "N/A (zero views with positive interactions)"
            lift = None
            explanation.append("The reported views and interactions conflict.")
        else:
            method, result, formula = "zero_views", 0, "0 (observed zero views)"
    elif lift is not None:
        relative = 100 * lift / (1 + lift)
        if views is None:
            method, result = "creator_interactions", relative
            formula = f"100 × ({terms}) / (({terms}) + median_weighted_interactions)"
            explanation.append("Views are unavailable. The comparison uses the same visible interaction types on each post.")
        elif engagement is None:
            method, result, formula = "creator_reach", relative, reach_term
            explanation.append("Only reach contributes because all interaction counts are unavailable.")
        else:
            method, result = "creator_reach_engagement", 0.70 * relative + 0.30 * engagement
            formula = f"0.70 × ({reach_term}) + 0.30 × ({engagement_term})"
        explanation.append("The median uses other posts from this creator with the same format and age range.")
    elif engagement is not None:
        method, result, formula = "tiktok_engagement_only", engagement, engagement_term
        explanation.append("Engagement-only estimate. A creator comparison needs five other comparable posts and a positive median.")
    else:
        method, result, formula = "insufficient", None, "N/A (insufficient comparable data)"
        explanation.append("A score needs views with visible interactions or a measurable comparison with the creator's other posts.")
    if engagement is not None:
        explanation.append("Five weighted interactions per 100 views gives 50 engagement points.")
    fields = MODELS[TIKTOK][1]
    mask = "".join("1" if values[k] is not None else "0" for k in fields)
    # Only inputs used by the score determine which results rank together.
    interactions = "".join("1" if values[k] is not None else "0" for k in TIKTOK_INTERACTIONS)
    group = f"{TIKTOK_VERSION}/{method}/{interactions}"
    if lift is not None:
        group += "/" + age_band
    return {"version": TIKTOK_VERSION, "model": TIKTOK, "platform": "TikTok", "score_max": 100,
            "score": round(result, 2) if result is not None else None, "method": method, "formula": formula,
            "coverage_mask": mask, "comparison_group": group,
            "scenario": "".join("?" if values[k] is None else "0" if values[k] == 0 else "+" for k in fields),
            "metrics": values, "states": states, "observed": mask.count("1"), "applicable": len(fields), "total": len(fields),
            "weighted_engagement": weighted, "engagement_formula": terms or None, "engagement_rate": rate,
            "baseline": {"metric": metric, "median": typical, "posts": count, "age_band": age_band},
            "baseline_lift": lift, "play_adjustment": None, "age_adjustment": None, "exposure_per_follower": None,
            "raw": None, "source": "views" if views is not None else None, "explanation": explanation}


def instagram_engagement(values, states):
    fields = MODELS[IG_PROFILE][1]
    likes, comments, followers = (values[k] for k in ("likes", "comments", "followers"))
    counts = [k for k in ("likes", "comments") if values[k] is not None]
    rate = sum(values[k] for k in counts) / followers if counts and followers else None
    comment_rate = comments / likes if likes and comments is not None else None
    parts = []
    if rate is not None:
        parts.append((7 * min(rate / .03, 1), "7 × min((" + " + ".join(counts) + ")/followers/0.03, 1)"))
    if comment_rate is not None:
        parts.append((3 * min(comment_rate / .02, 1), "3 × min(comments/likes/0.02, 1)"))
    mask = "".join("1" if values[k] is not None else "0" for k in fields)
    version = "LP-4.0/" + IG_PROFILE
    method = "mini_engagement" if parts else "insufficient"
    return {"version": version, "model": IG_PROFILE, "platform": "Instagram", "score_max": 10,
            "score": round(sum(n for n, _ in parts), 2) if parts else None, "method": method,
            "formula": " + ".join(term for _, term in parts) or "No usable ratio",
            "scenario": "".join("?" if values[k] is None else "0" if values[k] == 0 else "+" for k in fields),
            "comparison_group": f"{version}/{method}/{mask}", "coverage_mask": mask,
            "observed": mask.count("1"), "total": len(fields), "applicable": len(fields),
            "metrics": values, "states": states, "engagement_rate": rate, "comment_rate": comment_rate,
            "weighted_engagement": None, "engagement_formula": None, "exposure_per_follower": None,
            "age_adjustment": None, "play_adjustment": None, "raw": None, "source": None,
            "explanation": ["Up to 7 points for interactions per follower and 3 for comments per like. Missing inputs earn no points for unavailable ratios."]}


def formula_catalog(platform, model=None):
    """Stream all nine-input unknown/zero/positive branches. Reasons stay in states."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    fields = MODELS[model][1] if model else FIELDS
    extra = ["creator_history_method", "creator_history_equation"] if model == TIKTOK else []
    writer.writerow(["version","platform",*fields,"scenario","method","equation",*extra])
    yield buffer.getvalue().encode()
    for combination in itertools.product((None,0,1), repeat=len(fields)):
        metrics = dict(zip(fields, combination))
        data = score(metrics, platform, model=model)
        history = []
        if model == TIKTOK:
            with_peers = score(metrics, platform, model=model, baseline=(TIKTOK_MIN_PEERS, 1))
            history = [with_peers["method"], with_peers["formula"]]
        buffer.seek(0)
        buffer.truncate()
        writer.writerow([data["version"],platform,*("unknown" if v is None else "zero" if v == 0 else "positive" for v in combination),
                         "S:"+data["scenario"],data["method"],data["formula"],*history])
        yield buffer.getvalue().encode()
