#!/usr/bin/env python3
"""scripts/billing_clear_test_customers.py: forget the sandbox's Stripe customers, once, before Stripe goes live.

Reasoning:
- An account keeps the Stripe customer id of its first checkout. One made with a test key does not exist for a live
  key, so after go-live those accounts would get an error on Upgrade and Manage billing. This clears the ids; the next
  checkout makes a live customer. When to run it: docs/plan-pro-tier-stripe.md section 11, step 7.
- Like scripts/billing_checkout_allow.py it signs a 10-minute ADMIN token (audience "pyvar-admin", no tier) with the
  environment's secret, read from AWS Secrets Manager by the AWS CLI, and calls one admin route,
  /internal/admin/billing/clear-test-customers. No database access, and no Stripe call here or in the API.
- THE API DECIDES WHETHER IT IS SAFE (api/billing_unlink.py): it refuses once the deployment's Stripe key is not a test
  key, while a checkout can still be started on prod, and while a Pro account is still linked. There is no option here
  to skip a guard: run after go-live it would cut a paying customer off from their own subscription's events.
- DRY RUN BY DEFAULT: without `--yes` it only counts, by plan, and says what is still in the way. With `--yes` it sends
  the number it was just shown, and the API changes nothing if the number is another by then. It says "cleared" only when
  a second call finds no linked account.
- Counts only: no customer id, account identifier or address is read, printed or written. The ledger (default
  ~/.pyvar/clear-test-customers.jsonl, 0600) holds time, operator, environment and the counts.

Usage (repo root):
    python scripts/billing_clear_test_customers.py --env prod --yes-prod          # dry run
    python scripts/billing_clear_test_customers.py --env prod --yes-prod --yes

Exit codes: 0 done (and confirmed), nothing to do, or dry run shown; 2 refused by a guard or bad arguments; 3 the secret
could not be read; 5 the API refused, could not be reached, or the change could not be confirmed.
"""

from __future__ import annotations

import argparse
import getpass
import sys
import time
from pathlib import Path
from typing import Any, TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

from token_tools import (  # noqa: E402
    ACCOUNT_ID_PATTERN,
    DEFAULT_REGION,
    ENVS,
    ToolError,
    api_request,
    append_ledger,
    base_url_for,
    check_secret,
    iso,
    ledger_path,
    read_secret_from_aws,
    require_env,
    sign_admin_token,
)

ADMIN_AUDIENCE = "pyvar-admin"  # api/middleware/auth.py::ADMIN_TOKEN_AUDIENCE
ADMIN_TTL_SECONDS = 600
LEDGER_ENV = "PYVAR_CLEAR_TEST_CUSTOMERS_LEDGER"
LEDGER_NAME = "clear-test-customers.jsonl"
ROUTE = "/api/v1/internal/admin/billing/clear-test-customers"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clear the Stripe customer ids that sandbox checkouts left on accounts, before go-live."
    )
    parser.add_argument("--env", choices=ENVS, help="which environment's API to call")
    parser.add_argument("--yes-prod", action="store_true", help="required for prod")
    parser.add_argument("--yes", action="store_true", help="clear them (otherwise a dry run)")
    parser.add_argument(
        "--operator", default=getpass.getuser(), help="your label (the token's sub)"
    )
    parser.add_argument("--region", default=DEFAULT_REGION, help="the secret's region")
    parser.add_argument("--secret-stdin", action="store_true", help="read the secret from stdin")
    parser.add_argument("--base-url", help="loopback only, for tests")
    parser.add_argument("--ledger", help=f"ledger file (else ${LEDGER_ENV}, else ~/.pyvar/...)")
    return parser


def _admin_token(args: argparse.Namespace, env: str) -> str:
    if not ACCOUNT_ID_PATTERN.match(args.operator):
        raise ToolError("--operator must be 3-128 characters of letters, digits and . _ : @ -")
    raw = sys.stdin.read() if args.secret_stdin else read_secret_from_aws(env, args.region)
    secret = check_secret(raw)
    return sign_admin_token(
        secret, operator=args.operator, audience=ADMIN_AUDIENCE, ttl_seconds=ADMIN_TTL_SECONDS
    )


def _refusal(status: int, data: Any, action: str) -> ToolError:
    reasons = {
        401: "the admin token was refused: wrong environment's secret, or this API is not the new version",
        404: "the API has no such route: it is not the new version",
        422: "the API rejected the request as invalid",
    }
    detail = data.get("detail") if isinstance(data, dict) else None
    text = detail if isinstance(detail, str) and status != 404 else reasons.get(status)
    return ToolError(f"{action}: HTTP {status}: {text or 'unexpected answer'}", 5)


def run(args: argparse.Namespace, out: TextIO) -> int:
    env = require_env(args.env, args.yes_prod)
    url = f"{base_url_for(env, args.base_url)}{ROUTE}"
    token = _admin_token(args, env)

    status, data = api_request("POST", url, token, {"apply": False})
    if status != 200:
        raise _refusal(status, data, "clear (dry run)")
    linked: dict[str, int] = data["linked"]
    total = sum(linked.values())
    if not total:
        print("nothing to clear: no account is linked to a Stripe customer.", file=out)
        return 0
    by_tier = ", ".join(f"{tier} {count}" for tier, count in sorted(linked.items()))
    print(f"accounts linked to a Stripe customer: {total} ({by_tier})", file=out)
    for reason in data["reasons"]:
        print(f"in the way: {reason}", file=out)
    if not args.yes:
        ready = "Not ready yet." if data["blocked_by"] else "Add --yes to clear them."
        print(f"dry run: nothing was changed. {ready}", file=out)
        return 0
    if data["blocked_by"]:
        raise ToolError("nothing was changed: see what is in the way above")

    status, data = api_request("POST", url, token, {"apply": True, "expected": total})
    if status != 200 or not data.get("applied"):
        raise _refusal(status, data, "clear")
    cleared = int(data["cleared"])
    status, check = api_request("POST", url, token, {"apply": False})
    if status != 200 or sum(check["linked"].values()):
        raise ToolError(
            "asked to clear the ids but the API still shows a linked account, or did not answer: run the dry run",
            5,
        )
    append_ledger(
        ledger_path(args.ledger, LEDGER_ENV, LEDGER_NAME),
        {
            "at": iso(int(time.time())),
            "by": args.operator,
            "env": env,
            "action": "clear_test_customers",
            "linked": linked,
            "cleared": cleared,
        },
    )
    print(f"cleared: {cleared} account(s); confirmed by the API (none is linked now)", file=out)
    print(
        "Next: the live secrets and the gate (docs/plan-pro-tier-stripe.md section 11).", file=out
    )
    return 0


def main(
    argv: list[str] | None = None, *, stdout: TextIO | None = None, stderr: TextIO | None = None
) -> int:
    """Command entry point. `stdout` and `stderr` default to the process's; tests pass buffers."""
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    args = build_parser().parse_args(argv)
    try:
        return run(args, out)
    except ToolError as exc:
        print(f"refused: {exc}", file=err)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
