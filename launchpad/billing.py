"""Server-side Apify estimates, prepaid credit reservations and settlement."""
import json
import os
import re
import time
from decimal import Decimal, ROUND_CEILING

from . import host_tokens, providers
from .credential_files import HOST_SPACE
from .db import dump, uid
from .security import demand

VERSION = "2026-11-27.actors"
MICRO_USD = 1_000_000
CREDIT_MICROS = 10_000  # $0.01 face value.
PRICE_MULTIPLIER = 2


def micros(usd):
    return int((Decimal(str(usd)) * MICRO_USD).to_integral_value(rounding=ROUND_CEILING))


def credits(cost_micros, multiplier=PRICE_MULTIPLIER, unit=CREDIT_MICROS):
    return (cost_micros * multiplier + unit - 1) // unit


def balance(d, ws):
    row = d.one("SELECT available FROM credit_wallets WHERE ws=?", (ws,))
    return row["available"] if row else 0


def availability(d, ws):
    return {"workspace_id": ws, "workspace_balance": balance(d, ws),
            "shared_balance": balance(d, HOST_SPACE), "host_key": host_tokens.available(),
            "credits_required": os.environ.get("LAUNCHPAD_REQUIRE_CREDITS", "0") != "0"}


def price(cfg):
    """Use undiscounted actor event prices. Each bound is in millionths of a dollar."""
    count = len(cfg["handles"])
    limit = cfg["limit"]
    if cfg["model"] == providers.IG_REFERENCE:
        post_task = 2_000 + 2_500
        minimum = post_task
    elif cfg["model"] == providers.IG_PROFILE:
        post_task = minimum = 2_600
    else:
        dated = bool(cfg["start"]) or cfg["days"] is not None
        post_task = 1_000 + (3_700 + (1_300 if dated else 0)) * limit
        minimum = 500_000
    estimate = count * post_task
    posts_cap = min(max(post_task,minimum), micros(cfg["budget"]) // count)
    cap = count * posts_cap
    return {"version": VERSION, "estimate_micros": estimate, "cap_micros": cap,
            "post_cap_micros": posts_cap, "minimum_budget_micros": count*minimum,
            "live_credits": credits(cap), "credit_usd": "0.01",
            "multiplier": PRICE_MULTIPLIER, "credit_micros": CREDIT_MICROS}


def quote(d, ws, cfg):
    result = price(cfg)
    access = availability(d, ws)
    source = cfg.get("funding", "auto")
    if cfg["mode"] == "demo":
        source = "demo"
    elif not access["credits_required"]:
        source = "testing"
    elif source in ("auto", "testing"):
        if access["workspace_balance"] or not access["shared_balance"]:
            source = "workspace"
        else:
            source = "shared"
    paid = source in ("workspace", "shared")
    available = access.get(source + "_balance") if paid else None
    needed = result["live_credits"] if paid else 0
    reason = ""
    blocked_status = 400
    if cfg["mode"] == "live" and not access["host_key"]:
        reason = "Live scraping needs the host's Apify key. Try a sample scrape."
    elif cfg["mode"] == "live" and result["cap_micros"] < result["minimum_budget_micros"]:
        minimum=result["minimum_budget_micros"]/MICRO_USD
        reason=f"TikTok requires a $0.50 spending cap per creator. Set the total cap to at least ${minimum:.2f} or use fewer creators."
    elif paid and available < needed:
        blocked_status = 402
        reason = f"This balance has {available} credits. The run needs up to {needed}."
    return dict(result, source=source, max_credits=needed, available=available,
                ready=not reason, reason=reason, blocked_status=blocked_status)


def grant(d, ws, amount):
    demand(type(amount) is int and 1 <= amount <= 100_000_000, "Enter 1 to 100,000,000 credits.")
    if ws == HOST_SPACE:
        d.run("INSERT INTO spaces VALUES(?,?) ON CONFLICT(id) DO NOTHING", (ws, "Hosted scrape pool"))
    demand(d.one("SELECT id FROM spaces WHERE id=?", (ws,)), "Workspace not found.", 404)
    d.run("""INSERT INTO credit_wallets(ws,available) VALUES(?,?)
             ON CONFLICT(ws) DO UPDATE SET available=credit_wallets.available+excluded.available""", (ws, amount))
    d.run("INSERT INTO credit_entries VALUES(?,?,NULL,'grant',?,?)", (uid(), ws, amount, time.time()))
    return balance(d, ws)


def reserve(d, job, ws, q):
    amount = q["max_credits"]
    if q["source"] in ("demo", "testing"):
        d.run("UPDATE jobs SET credit_status='free',credit_charged=0 WHERE id=?", (job,))
        return
    payer = HOST_SPACE if q["source"] == "shared" else ws
    updated = d.run("UPDATE credit_wallets SET available=available-? WHERE ws=? AND available>=?",
                    (amount, payer, amount))
    demand(updated.rowcount == 1, "Insufficient credits. Review the updated estimate.", 402)
    d.run("UPDATE jobs SET credit_status='held',credit_payer=?,credit_reserved=? WHERE id=?", (payer, amount, job))
    d.run("INSERT INTO credit_entries VALUES(?,?,?,'reserve',?,?)", (uid(), payer, job, -amount, time.time()))


def settle(d, job, provider_cost, *, review_only=False):
    row = d.one("SELECT credit_status,credit_payer,credit_reserved,config FROM jobs WHERE id=?", (job,))
    if not row or row["credit_status"] not in ("held", "review"):
        return
    if provider_cost is None:
        d.run("UPDATE jobs SET credit_status='review' WHERE id=? AND credit_status='held'", (job,))
        return
    actual = Decimal(str(provider_cost))
    demand(actual.is_finite() and actual >= 0, "Enter the verified nonnegative provider total.")
    tariff = json.loads(row["config"])["pricing"]
    due = min(row["credit_reserved"], credits(micros(actual), tariff["multiplier"], tariff["credit_micros"]))
    prior = "review" if review_only else row["credit_status"]
    changed = d.run("""UPDATE jobs SET credit_status='settled',credit_charged=?,cost=?
                       WHERE id=? AND credit_status=?""", (due, float(actual), job, prior))
    if not changed.rowcount:
        return
    refund = row["credit_reserved"] - due
    d.run("UPDATE credit_wallets SET available=available+? WHERE ws=?", (refund, row["credit_payer"]))
    d.run("INSERT INTO credit_entries VALUES(?,?,?,'release',?,?)",
          (uid(), row["credit_payer"], job, refund, time.time()))


def claim_request(d, ws, nonce, cfg, job):
    """Claim a client retry token in the same transaction as the job and credit hold."""
    if nonce is None:
        return None
    demand(isinstance(nonce, str) and re.fullmatch(r"[a-zA-Z0-9_-]{12,80}", nonce), "Invalid request ID.")
    fingerprint = dump(cfg)
    added = d.run("""INSERT INTO scrape_requests VALUES(?,?,?,?)
                     ON CONFLICT(ws,nonce) DO NOTHING""", (ws, nonce, fingerprint, job))
    if added.rowcount:
        return None
    existing = d.one("SELECT config,job_id FROM scrape_requests WHERE ws=? AND nonce=?", (ws, nonce))
    demand(existing["config"] == fingerprint, "This request ID belongs to another collection.", 409)
    demand(d.one("SELECT id FROM jobs WHERE id=? AND ws=?", (existing["job_id"], ws)),
           "The original collection was deleted.", 410)
    return existing["job_id"]
