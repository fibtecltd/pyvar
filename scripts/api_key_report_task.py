"""Runs inside the pyvar-<env>-migrate task as `python -c`: two read-only SELECTs, encrypted output.
Started by scripts/api_key_report.py (docs/api-key-report-runbook.md). No email is ever printed in the clear.
Keep it short and self-contained: the whole file travels in a run-task override (limit 8,192 characters).
"""

import base64
import csv
import io
import json
import os
import re
import zlib

LINE_TAG = "PYVAR-KEYREPORT-V1"
# Fargate's log driver splits a line over 16 KB into several events; the pieces would lose the LINE_TAG prefix.
CHUNK = 8_000
SQL_PER_EMAIL = "SELECT u.email, count(k.id) FROM users u JOIN api_keys k ON k.user_id = u.id GROUP BY u.id, u.email"
SQL_LEGACY = "SELECT count(*) FROM users WHERE api_key_hash IS NOT NULL"
_WRITE_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|do|merge|lock|vacuum|set|into)\b",
    re.IGNORECASE,
)


def check_sql(statements: list[str]) -> None:
    """Refuse anything but exactly two plain SELECT statements."""
    if len(statements) != 2:
        raise ValueError("expected exactly two statements")
    for text in statements:
        if (
            not text.strip().lower().startswith("select")
            or ";" in text
            or _WRITE_WORDS.search(text)
        ):
            raise ValueError("statement refused: not a plain SELECT")


def build_report(
    rows: list[tuple[str | None, int]], legacy_users: int
) -> tuple[bytes, dict[str, int]]:
    """CSV (email,keys_issued) and the counts-only summary. NULL emails collapse into one row."""
    named = sorted(((e, n) for e, n in rows if e is not None), key=lambda r: (-r[1], r[0]))
    erased = [n for e, n in rows if e is None]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["email", "keys_issued"])
    writer.writerows(named)
    if erased:
        writer.writerow([f"(erased accounts: {len(erased)})", sum(erased)])
    summary = {
        "named_accounts": len(named),
        "erased_accounts": len(erased),
        "erased_keys": sum(erased),
        "total_keys": sum(n for _, n in named) + sum(erased),
        "legacy_digest_users": legacy_users,
    }
    return out.getvalue().encode("utf-8"), summary


def encrypt_report(csv_bytes: bytes, public_pem: bytes) -> bytes:
    """2-byte length + RSA-OAEP(SHA-256)-wrapped Fernet key + Fernet token of the zlib-compressed CSV."""
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    public_key = serialization.load_pem_public_key(public_pem)
    fernet_key = Fernet.generate_key()
    token = Fernet(fernet_key).encrypt(zlib.compress(csv_bytes, 9))
    oaep = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    wrapped = public_key.encrypt(fernet_key, oaep)  # type: ignore[union-attr]
    return len(wrapped).to_bytes(2, "big") + wrapped + token


def to_log_lines(blob: bytes, summary: dict[str, int]) -> list[str]:
    text = base64.urlsafe_b64encode(blob).decode("ascii")
    parts = [text[i : i + CHUNK] for i in range(0, len(text), CHUNK)] or [""]
    lines = [f"{LINE_TAG} DATA {i}/{len(parts)} {part}" for i, part in enumerate(parts, start=1)]
    lines.append(f"{LINE_TAG} SUMMARY {json.dumps(summary, sort_keys=True)}")
    return lines


def run_report(connect, public_pem: bytes) -> list[str]:  # type: ignore[no-untyped-def]
    """Run the two SELECTs in a read-only session and return the log lines to print."""
    check_sql([SQL_PER_EMAIL, SQL_LEGACY])
    rows: list[tuple[str | None, int]] = []
    legacy_users = 0
    conn = connect()
    try:
        conn.set_session(readonly=True)
        cur = conn.cursor()
        cur.execute(SQL_PER_EMAIL)
        rows = [(email, int(count)) for email, count in cur.fetchall()]
        cur.execute(SQL_LEGACY)
        legacy_users = int(cur.fetchone()[0])
    finally:
        conn.close()
    csv_bytes, summary = build_report(rows, legacy_users)
    return to_log_lines(encrypt_report(csv_bytes, public_pem), summary)


def main() -> None:
    import psycopg2

    public_pem = os.environ["PYVAR_REPORT_PUBKEY"].encode("ascii")

    def connect():  # type: ignore[no-untyped-def]
        return psycopg2.connect(
            host=os.environ["DB_HOST"],
            port=os.environ["DB_PORT"],
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            options="-c statement_timeout=30000 -c default_transaction_read_only=on",
            connect_timeout=15,
        )

    for line in run_report(connect, public_pem):
        print(line, flush=True)


if __name__ == "__main__":
    main()
