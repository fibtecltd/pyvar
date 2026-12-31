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
- The counts by account type use effective_tier(), like every other reading of a tier: an education grant that has
  ended counts as free. Each type carries its accounts' rows too (owner's request, 2026-12-31; the privacy page says the
  report gives the account type), so `by_tier` is as private as the CSV. The CSV itself stays what the script writes.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.tiers import effective_tier
from storage.models import ApiKey, User

# A spreadsheet runs a cell starting with one of these as a formula; such an address gets a leading '.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

# The account types always listed, in this order, a zero included. Any other type that holds a key ("internal") is
# listed after them, so that the types always add up to the totals.
REPORTED_TIERS = ("free", "education", "pro", "enterprise")


@dataclass(frozen=True)
class AccountKeys:
    """One account's address and how many keys it was issued: a row of the CSV."""

    email: str
    keys_issued: int


@dataclass(frozen=True)
class TierCount:
    """How many accounts of one type hold a key, how many keys they were issued, and each account's own row."""

    tier: str
    accounts: int
    keys: int
    rows: list[AccountKeys]


@dataclass(frozen=True)
class KeyReport:
    """The CSV (email,keys_issued) and the counts that go with it."""

    keys_csv: str
    named_accounts: int
    erased_accounts: int
    erased_keys: int
    total_keys: int
    legacy_digest_users: int
    by_tier: list[TierCount]


def _count_by_tier(named: list[tuple[str, int, str]]) -> list[TierCount]:
    """Accounts, keys and rows (in the CSV's order) per account type: REPORTED_TIERS first, then any other type present."""
    others = sorted({tier for _, _, tier in named} - set(REPORTED_TIERS))
    counts = []
    for tier in (*REPORTED_TIERS, *others):
        rows = [AccountKeys(email, count) for email, count, row_tier in named if row_tier == tier]
        counts.append(
            TierCount(
                tier=tier,
                accounts=len(rows),
                keys=sum(row.keys_issued for row in rows),
                rows=rows,
            )
        )
    return counts


def build_key_report(
    rows: list[tuple[str | None, int, str]], legacy_digest_users: int
) -> KeyReport:
    """Write the CSV: most keys first, then by address; accounts with no address in one last row.

    Args:
        rows: One (e-mail or None, number of keys, account type) per account that has a key.
        legacy_digest_users: Accounts that still hold a digest in users.api_key_hash.

    Returns:
        The CSV text and its counts. Erased accounts are in no type: they have their own count.
    """
    named = sorted(
        ((email, count, tier) for email, count, tier in rows if email is not None),
        key=lambda row: (-row[1], row[0]),
    )
    erased = [count for email, count, _ in rows if email is None]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["email", "keys_issued"])
    for email, count, _ in named:
        writer.writerow(["'" + email if email.startswith(FORMULA_START) else email, count])
    if erased:
        writer.writerow([f"(erased accounts: {len(erased)})", sum(erased)])
    return KeyReport(
        keys_csv=out.getvalue(),
        named_accounts=len(named),
        erased_accounts=len(erased),
        erased_keys=sum(erased),
        total_keys=sum(count for _, count, _ in named) + sum(erased),
        legacy_digest_users=legacy_digest_users,
        by_tier=_count_by_tier(named),
    )


async def read_key_report(session: AsyncSession) -> KeyReport:
    """Read the counts (revoked and expired keys included: api_keys rows are never deleted).

    Args:
        session: An open database session; only SELECTs are run on it.

    Returns:
        The report for every account that has at least one key.
    """
    per_account = await session.execute(
        select(User.email, func.count(ApiKey.id), User.tier, User.tier_expires_at)
        .join(ApiKey, ApiKey.user_id == User.id)
        .group_by(User.id, User.email, User.tier, User.tier_expires_at)
    )
    rows = [
        (email, int(count), effective_tier(tier, expires))
        for email, count, tier, expires in per_account.all()
    ]
    legacy = await session.execute(
        select(func.count()).select_from(User).where(User.api_key_hash.is_not(None))
    )
    return build_key_report(rows, int(legacy.scalar_one()))
