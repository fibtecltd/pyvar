#!/usr/bin/env bash
#
# scripts/ops/billing-clear-test-customers.sh: wraps scripts/billing_clear_test_customers.py (forget the sandbox's Stripe
# customers, once, before Stripe goes live; docs/plan-pro-tier-stripe.md section 11, step 7).
#
#   scripts/ops/billing-clear-test-customers.sh --env prod            # dry run: counts, and what is in the way
#   scripts/ops/billing-clear-test-customers.sh --env prod --apply    # clears them, after you confirm
#
# The script is a dry run unless it gets --yes; the wrapper adds --yes only for --apply, after the confirmation. The API
# refuses once the deployment's Stripe key is live, while checkout is open on prod, or while a Pro account is linked.
# The rules are in scripts/ops/_common.sh and scripts/ops/README.md.

OPS_SCRIPT="billing_clear_test_customers.py"
# shellcheck source=scripts/ops/_common.sh
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

ops_mode() { echo dryrun; }

ops_main "$@"
