"""scripts/stress/count_scan.py: list the request models' integer fields that look like a work count, and their bounds.

Reasoning (docs/stress/d9-uncapped-counts.md):
- A count that drives a loop or an array (`n_steps`, `n_years`, `n_paths`, ...) needs an upper bound before the engine
  runs, or one request can hold the API task's event loop or exhaust its memory. This reads the Pydantic models and the
  routes (text only; nothing is called, nothing is sent) and prints, for each such field, its `ge` and `le` and whether
  a route compares it with the tier's `max_simulations`, and whether the model refuses it above a limit of its own
  (`count_limits`, schemas/limits.py: enforced by a validator, so it does not show in the OpenAPI schema).
- It is the check to run again after a cap is added, and the model for a test that fails on a new count with no bound.

Usage (repo root, the application's environment variables as CI sets them):
    python scripts/stress/count_scan.py [--json out.json] [--unbounded-only]
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import pkgutil
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
COUNT = re.compile(
    r"(^n_|^num_|_n$|paths|sims|simulation|scenario|steps|iterations|samples|trials|draws|bootstrap"
    r"|replications|grid|points|nodes|bins|horizon|periods|lags)",
    re.IGNORECASE,
)
# fields that are scale factors, not work (a year has 252 or 12 periods)
HARMLESS = {"periods_per_year", "n_breaches", "n_observations", "horizon_days"}


def route_sources() -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "api" / "routes").glob("*.py")}


def bounds(field: Any) -> tuple[int | None, int | None]:
    """(ge, le) from a field's metadata; gt and lt are turned into ge and le."""
    low: int | None = None
    high: int | None = None
    for item in field.metadata:
        if getattr(item, "ge", None) is not None:
            low = item.ge
        if getattr(item, "gt", None) is not None:
            low = item.gt + 1
        if getattr(item, "le", None) is not None:
            high = item.le
        if getattr(item, "lt", None) is not None:
            high = item.lt - 1
    return low, high


def scan() -> list[dict[str, Any]]:
    """One row per count-like integer field of a request model."""
    from pydantic import BaseModel  # noqa: PLC0415

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import schemas  # noqa: PLC0415

    sources = route_sources()
    rows: list[dict[str, Any]] = []
    for info in pkgutil.iter_modules(schemas.__path__):
        module = importlib.import_module(f"schemas.{info.name}")
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if not issubclass(cls, BaseModel) or cls.__module__ != module.__name__:
                continue
            if not name.endswith("Request"):
                continue
            for field_name, field in cls.model_fields.items():
                annotation = str(field.annotation)
                if "int" not in annotation or "list" in annotation.lower():
                    continue
                if not COUNT.search(field_name) or field_name in HARMLESS:
                    continue
                low, high = bounds(field)
                limit = getattr(cls, "count_limits", {}).get(field_name)
                tier_capped = any(
                    re.search(rf"body\.{field_name}\s*>\s*user\.max_simulations", text)
                    and name in text
                    for text in sources.values()
                )
                rows.append(
                    {
                        "module": info.name,
                        "model": name,
                        "field": field_name,
                        "ge": low,
                        "le": high,
                        "limit": limit,
                        "tier_capped": tier_capped,
                        "bounded": high is not None or limit is not None or tier_capped,
                    }
                )
    return sorted(rows, key=lambda r: (r["field"], r["module"], r["model"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--json", dest="json_out", help="write the rows here")
    parser.add_argument(
        "--unbounded-only", action="store_true", help="only fields with no bound of any kind"
    )
    args = parser.parse_args(argv)
    rows = scan()
    if args.unbounded_only:
        rows = [r for r in rows if not r["bounded"]]
    for row in rows:
        capped = "tier" if row["tier_capped"] else "-"
        limit = row["limit"] if row["limit"] is not None else row["le"]
        print(f"{row['field']:<16}{row['model']:<46}limit={limit!s:<10}{capped}")
    print(f"{len(rows)} fields", file=sys.stderr)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
