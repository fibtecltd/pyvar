"""
api/key_report.py — API keys issued per account, for the daily report e-mail.

Reasoning (docs/api-key-report-runbook.md, section 5):
- The same output as scripts/api_key_report.py, read through the API's own database session, so that
  pyvar-cdk/lambda/token_report_publisher can put it in the mail it already sends. The Lambda has no
  database or ECS access.
- Not imported from scripts/: a change there does not start the pipeline (CLAUDE.md 8.1), so the running API
  would silently lag it. tests/test_key_report.py instead compares the two, byte for byte, on the same rows.
- The result holds e-mail addresses. Nothing here logs one, and only the route guarded by the report token
  (api/middleware/auth.py::require_report_token) returns it.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from storage.models import ApiKey, User

# A spreadsheet runs a cell starting with one of these as a formula; such an address gets a leading '.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class KeyReport:
    """The CSV (email,keys_issued) and the counts that go with it."""

    keys_csv: str
    named_accounts: int
    erased_accounts: int
    erased_keys: int
    total_keys: int
    legacy_digest_users: int


def build_key_report(rows: list[tuple[str | None, int]], legacy_digest_users: int) -> KeyReport:
    """Write the CSV: most keys first, then by address; accounts with no address in one last row.

    Args:
        rows: One (e-mail or None, number of keys) pair per account that has a key.
        legacy_digest_users: Accounts that still hold a digest in users.api_key_hash.

    Returns:
        The CSV text and its counts.
    """
    named = sorted(
        ((email, count) for email, count in rows if email is not None),
        key=lambda row: (-row[1], row[0]),
    )
    erased = [count for email, count in rows if email is None]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["email", "keys_issued"])
    for email, count in named:
        writer.writerow(["'" + email if email.startswith(FORMULA_START) else email, count])
    if erased:
        writer.writerow([f"(erased accounts: {len(erased)})", sum(erased)])
    return KeyReport(
        keys_csv=out.getvalue(),
        named_accounts=len(named),
        erased_accounts=len(erased),
        erased_keys=sum(erased),
        total_keys=sum(count for _, count in named) + sum(erased),
        legacy_digest_users=legacy_digest_users,
    )


async def read_key_report(session: AsyncSession) -> KeyReport:
    """Read the two counts (revoked and expired keys included: api_keys rows are never deleted).

    Args:
        session: An open database session; only SELECTs are run on it.

    Returns:
        The report for every account that has at least one key.
    """
    per_account = await session.execute(
        select(User.email, func.count(ApiKey.id))
        .join(ApiKey, ApiKey.user_id == User.id)
        .group_by(User.id, User.email)
    )
    rows = [(email, int(count)) for email, count in per_account.all()]
    legacy = await session.execute(
        select(func.count()).select_from(User).where(User.api_key_hash.is_not(None))
    )
    return build_key_report(rows, int(legacy.scalar_one()))
