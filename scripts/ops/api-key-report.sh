#!/usr/bin/env bash
#
# scripts/ops/api-key-report.sh: wraps scripts/api_key_report.py (how many API keys each account has been issued, one CSV).
#
#   scripts/ops/api-key-report.sh run --env prod --out ~/reports/api-keys-2026-12-23.csv            # dry run
#   scripts/ops/api-key-report.sh run --env prod --out ~/reports/api-keys-2026-12-23.csv --apply    # starts one read-only task
#
# Without --apply the script only reads (the migrate task definition and the API service) and prints its plan. With it,
# you confirm by typing the environment, the wrapper adds --yes and --yes-prod, and ONE one-off task runs a read-only
# query; the CSV is a new file (never overwritten) and holds addresses, so keep it private.
# The rules are in scripts/ops/_common.sh and scripts/ops/README.md; the runbook is docs/api-key-report-runbook.md.

OPS_SCRIPT="api_key_report.py"
# shellcheck source=scripts/ops/_common.sh
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

ops_mode() { echo dryrun; }

ops_main "$@"
