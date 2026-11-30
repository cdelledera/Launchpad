"""Owner commands for hosted keys, prepaid credits and verified provider costs."""
import argparse
from decimal import Decimal, InvalidOperation

from launchpad import billing, credential_files, host_tokens
from launchpad.db import db, initialize
from launchpad.security import Problem, demand, key_info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init-env", help="Create .env next to run.py with owner-only access")
    actions.add_parser("check-env", help="Check server token configuration without printing token values")
    actions.add_parser("host-keys", help="List previous encrypted host keys for cleanup")
    remove = actions.add_parser("remove-host-key", help="Remove a hosted key by ID")
    remove.add_argument("key_id")
    grant = actions.add_parser("grant", help="Allocate whole credits to a workspace ID or the shared trial pool")
    grant.add_argument("wallet", help="A workspace ID or shared")
    grant.add_argument("amount", type=int)
    reconcile = actions.add_parser("settle", help="Settle a run under review using its verified total Apify cost")
    reconcile.add_argument("job_id")
    reconcile.add_argument("usd", type=Decimal)
    args = parser.parse_args()
    if args.action == "init-env":
        created = host_tokens.init_env()
        print("Created .env. Set APIFY_TOKEN in that file." if created else "Existing .env preserved.")
        return 0
    if args.action == "check-env":
        count = len(host_tokens.configured())
        print(f"Configured Apify keys: {count}.")
        return 0 if count else 1
    initialize()
    host = credential_files.HOST_SPACE
    with db() as d:
        if args.action == "host-keys":
            for item in key_info(d, host):
                print(item["id"], item["role"], item["label"])
        elif args.action == "remove-host-key":
            demand(d.one("SELECT id FROM credentials WHERE ws=? AND id=?", (host, args.key_id)), "Hosted key not found.")
            demand(not d.one("""SELECT t.job_id FROM tasks t JOIN jobs j ON j.id=t.job_id
                                WHERE t.key_id=? AND j.status IN ('Queued','Running') LIMIT 1""", (args.key_id,)),
                   "This key is in use by an active run.")
            d.run("DELETE FROM credentials WHERE ws=? AND id=?", (host, args.key_id))
            credential_files.remove_after_commit(d, host, args.key_id)
            print("Hosted key removed.")
        elif args.action == "grant":
            wallet = host if args.wallet == "shared" else args.wallet
            available = billing.grant(d, wallet, args.amount)
            print(f"Available balance: {available} credits.")
        elif args.action == "settle":
            row = d.one("SELECT credit_status FROM jobs WHERE id=?", (args.job_id,))
            demand(row and row["credit_status"] == "review", "Only runs awaiting a verified total need settlement.")
            billing.settle(d, args.job_id, args.usd, review_only=True)
            print("Verified total recorded. Unused credits returned.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Problem, OSError, ValueError, InvalidOperation) as error:
        raise SystemExit(str(error)) from None
