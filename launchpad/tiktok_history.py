"""Score a TikTok collection using observations available when it ran."""
import json
from statistics import median

from .db import dump
from .scoring import TIKTOK, TIKTOK_INTERACTIONS, TIKTOK_MIN_PEERS, TIKTOK_VERSION, WEIGHTS, score, tiktok_age_band

MAX_PEERS = 20
HISTORY_SECONDS = 90 * 86400


def comparison(post_id, post, recent):
    metrics = post["breakdown"]["metrics"]
    age = tiktok_age_band(metrics.get("age_hours"))
    use_views = metrics.get("views") is not None
    visible = [k for k in TIKTOK_INTERACTIONS if metrics.get(k) is not None]
    if not use_views and not visible:
        return 0, None
    amounts = []
    for other_id, other in recent:
        if other_id == post_id or other["media"] != post["media"]:
            continue
        counts = other["breakdown"]["metrics"]
        if tiktok_age_band(counts.get("age_hours")) != age:
            continue
        views = counts.get("views")
        if views == 0 and any(counts.get(k) for k in TIKTOK_INTERACTIONS):
            continue
        if use_views:
            if views is None:
                continue
            amounts.append(views)
        elif all(counts.get(k) is not None for k in visible):
            amounts.append(sum(WEIGHTS[k] * counts[k] for k in visible))
        if len(amounts) == MAX_PEERS:
            break
    return len(amounts), median(amounts) if len(amounts) >= TIKTOK_MIN_PEERS else None


def score_collection(d, ws, job_id, handle, mode, started):
    targets = d.all("""SELECT o.id,o.post_id,o.payload FROM observations o JOIN posts p ON p.id=o.post_id
                       WHERE o.ws=? AND o.job_id=? AND p.platform='TikTok' AND p.handle=?""",
                    (ws, job_id, handle))
    if not targets:
        return
    history = d.all("""SELECT o.post_id,o.payload FROM posts p JOIN observations o ON o.id=(
                         SELECT h.id FROM observations h WHERE h.ws=p.ws AND h.post_id=p.id
                         AND h.job_id<>? AND h.observed>=? AND h.observed<? ORDER BY h.observed DESC,h.id DESC LIMIT 1)
                       WHERE p.ws=? AND p.platform='TikTok' AND p.mode=? AND p.handle=?
                       ORDER BY p.published DESC NULLS LAST,p.external_id LIMIT 100""",
                    (job_id, started - HISTORY_SECONDS, started, ws, mode, handle))
    posts = {row["post_id"]: json.loads(row["payload"]) for row in history}
    # A new observation replaces an older one for the same post, including hidden counts.
    posts.update((row["post_id"], json.loads(row["payload"])) for row in targets)
    recent = sorted(((key, post) for key, post in posts.items() if post["handle"] == handle),
                    key=lambda pair: (pair[1].get("published") or 0, pair[1]["external_id"]), reverse=True)
    for row in targets:
        post = posts[row["post_id"]]
        previous = post["breakdown"]
        context = comparison(row["post_id"], post, recent)
        grade = score(previous["metrics"], "TikTok", previous["states"], TIKTOK, baseline=context)
        if grade == previous:
            continue
        if previous.get("version") != TIKTOK_VERSION:
            post.setdefault("original_breakdown", previous)
        post["breakdown"] = grade
        d.run("UPDATE observations SET payload=?,score_value=?,method=? WHERE id=? AND ws=?",
              (dump(post), grade["score"], grade["method"], row["id"], ws))


def backfill(d):
    batches = d.all("""SELECT DISTINCT o.ws,o.job_id,p.handle,p.mode,j.created
                       FROM observations o JOIN posts p ON p.id=o.post_id JOIN jobs j ON j.id=o.job_id
                       WHERE p.platform='TikTok' ORDER BY j.created,o.job_id,p.handle""")
    for batch in batches:
        score_collection(d, batch["ws"], batch["job_id"], batch["handle"], batch["mode"], batch["created"])
