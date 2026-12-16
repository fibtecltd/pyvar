"""scripts/stress/db_probe.py: a READ-ONLY look at what a stress run left in the database.

Reasoning (docs/stress/PLAN.md sections 5 and 11):
- Run as an ECS one-off of the `pyvar-<env>-migrate` task definition, which carries the DB_* settings (the same
  pattern, and the same safety assertions, as docs/prompts/agent-a3-p95-measure.txt). The agent reads no secret.
- Every statement is a SELECT or SHOW inside one READ ONLY transaction with a statement timeout; the transaction is
  rolled back at the end. The module's QUERIES are plain text on purpose: tests/test_stress_scripts.py reads them and
  fails on anything that could write.
- It prints NUMBERS and fixed labels only: counts, ratios, connection states. No address, no account id, no task id.

Usage (the one-off's command):
    python scripts/stress/db_probe.py --run-id R1 --since 2026-12-07T06:00:00Z --until 2026-12-07T08:00:00Z
    python scripts/stress/db_probe.py --run-id R1 --final
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# :prefix is `stress-<run id>-%`; :since and :until are timestamps. Aggregates only.
QUERIES: dict[str, str] = {
    "var_jobs of the run by status": """
        SELECT status, count(*) FROM var_jobs
        WHERE user_id LIKE :prefix AND created_at >= :since AND created_at < :until
        GROUP BY status ORDER BY status""",
    "var_jobs of the run with user_id unknown": """
        SELECT count(*) FROM var_jobs
        WHERE user_id = 'unknown' AND created_at >= :since AND created_at < :until""",
    "var_jobs of the run: rows minus distinct task ids": """
        SELECT count(*) - count(DISTINCT task_id) FROM var_jobs
        WHERE user_id LIKE :prefix AND created_at >= :since AND created_at < :until""",
    "var_jobs of the run: success rows completed before created or never": """
        SELECT count(*) FROM var_jobs
        WHERE user_id LIKE :prefix AND created_at >= :since AND created_at < :until
          AND status = 'success' AND (completed_at IS NULL OR completed_at < created_at)""",
    "api_usage rows in the window by tier and status class": """
        SELECT tier, (status / 100) AS class, count(*) FROM api_usage
        WHERE created_at >= :since AND created_at < :until
        GROUP BY 1, 2 ORDER BY 1, 2""",
    "server max_connections": "SHOW max_connections",
    "connections now by state": """
        SELECT coalesce(state, 'none'), count(*) FROM pg_stat_activity
        WHERE datname = current_database() GROUP BY 1 ORDER BY 1""",
}
FINAL_QUERIES: dict[str, str] = {
    "var_jobs with the stress- prefix by status (the permanent footprint, six years)": """
        SELECT status, count(*) FROM var_jobs WHERE user_id LIKE 'stress-%' GROUP BY 1 ORDER BY 1""",
    "var_jobs with the stress- prefix, per run": """
        SELECT regexp_replace(user_id, '^stress-(.*)-(free|pro|ent|edu)-[0-9]+$', '\\1') AS run, count(*) FROM var_jobs
        WHERE user_id LIKE 'stress-%' GROUP BY 1 ORDER BY 1""",
    "users rows with an SES simulator address (these hold an address: to erase)": """
        SELECT count(*) FROM users WHERE email LIKE '%@simulator.amazonses.com'""",
    "api_usage rows in the last 24 hours": """
        SELECT count(*) FROM api_usage WHERE created_at >= now() - interval '24 hours'""",
    # Run st-20261209 saw free-tier traffic that its own subs did not send, and the privacy page says usage rows carry no
    # account identifier, so who is using the site is answered by counting accounts: how many exist, of which tier, and
    # since when. Counts only, simulator addresses left out, no address and no identifier.
    "users by tier and sign-up day, simulator addresses left out (counts only)": """
        SELECT tier, created_at::date AS day, count(*) FROM users
        WHERE email IS NULL OR email NOT LIKE '%@simulator.amazonses.com' GROUP BY 1, 2 ORDER BY 2, 1""",
}


def parse_time(text: str) -> datetime:
    """An ISO timestamp, read as UTC when it has no zone."""
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--since", help="UTC start of the window")
    parser.add_argument("--until", help="UTC end of the window")
    parser.add_argument(
        "--final", action="store_true", help="the footprint left in the database, no window"
    )
    return parser


async def probe(session: Any, args: argparse.Namespace, out: Any) -> None:
    """Run the queries in one READ ONLY transaction and print the rows."""
    from sqlalchemy import text  # noqa: PLC0415

    await session.execute(text("SET TRANSACTION READ ONLY"))
    await session.execute(text("SET LOCAL statement_timeout = '10s'"))
    queries = FINAL_QUERIES if args.final else QUERIES
    params: dict[str, Any] = {"prefix": f"stress-{args.run_id}-%"}
    if not args.final:
        params["since"] = parse_time(args.since)
        params["until"] = parse_time(args.until)
    for name, query in queries.items():
        wanted = {k: v for k, v in params.items() if f":{k}" in query}
        rows = (await session.execute(text(query), wanted)).all()
        print(f"## {name}", file=out, flush=True)
        for row in rows or []:
            print("  ", tuple(str(v) for v in row), file=out, flush=True)
        if not rows:
            print("   (no rows)", file=out, flush=True)
    await session.rollback()


async def amain(args: argparse.Namespace, out: Any) -> int:
    from storage.session import get_sessionmaker  # noqa: PLC0415

    async with get_sessionmaker()() as session:
        await probe(session, args, out)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.final and not (args.since and args.until):
        print("refused: give --since and --until, or --final", file=sys.stderr)
        return 2
    return asyncio.run(amain(args, sys.stdout))


if __name__ == "__main__":
    raise SystemExit(main())
