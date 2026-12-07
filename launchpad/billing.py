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

VERSION = "2026-12.testing"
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
            "unlimited": os.environ.get("LAUNCHPAD_REQUIRE_CREDITS", "0") == "0",
            "credits_required": os.environ.get("LAUNCHPAD_REQUIRE_CREDITS", "0") != "0"}


def price(cfg, metered=False):
    count = len(cfg["handles"])
    if cfg["model"] == providers.IG_REFERENCE:
        per_creator = 4_500
    elif cfg["model"] == providers.IG_PROFILE:
        per_creator = 2_600 + 7_000  # Profile and About account.
    else:
        dated = bool(cfg["start"]) or cfg["days"] is not None
        download = 0 if cfg.get("account_id") else 1_300
        per_creator = 1_000 + (3_700 + (1_300 if dated else 0) + download) * cfg["limit"]
    estimate = count * per_creator
    unit = CREDIT_MICROS if metered else 1_000
    result = {"version": VERSION, "estimate_micros": estimate, "live_credits": credits(estimate, unit=unit),
              "credit_usd": str(Decimal(unit) / MICRO_USD), "multiplier": PRICE_MULTIPLIER, "credit_micros": unit}
    if metered:
        bound = max(per_creator, 500_000) if cfg["model"] == providers.TIKTOK else per_creator
        result.update(post_cap_micros=bound, cap_micros=count*bound)
    return result


def quote(d, ws, cfg):
    access = availability(d, ws)
    paid = cfg["mode"] == "live" and access["credits_required"]
    result = price(cfg, paid)
    available, needed, reason, status = None, 0, "", 400
    if cfg["mode"] == "demo":
        source = "demo"
    elif not paid:
        source = "testing"
    else:
        source = cfg.get("funding", "auto")
        if source in ("auto", "testing"):
            source = "workspace" if access["workspace_balance"] or not access["shared_balance"] else "shared"
        available = access[source + "_balance"]
        needed = credits(result["cap_micros"])
    if cfg["mode"] == "live" and not access["host_key"]:
        reason = "Set the host Apify key to use live data, or choose demo data."
    elif paid and available < needed:
        reason, status = f"This balance has {available} credits. The run needs up to {needed}.", 402
    return dict(result, source=source, max_credits=needed, available=available,
                estimated_credits=0 if source == "demo" else result["live_credits"],
                unlimited=access["unlimited"], ready=not reason, reason=reason, blocked_status=status)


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
