"""scripts/stress/analyse.py: turn the generator's JSON lines into percentiles and a PASS/FAIL table.

Reasoning (docs/stress/PLAN.md sections 3 and 11): the stress prompts also carry a Logs Insights query, so the agent can
do this by hand; this script does it the same way every time. Input is the `e="stress"` lines (one JSON object per
line, from a file, from stdin, or from a Logs Insights export saved as lines); the output is numbers only.

Usage:
    python scripts/stress/analyse.py --run R1 lines.jsonl [--json out.json] [--targets static=400,auth=300]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from typing import Any, TextIO

# p95 targets in ms (the baseline session's checks; docs/stress/PLAN.md section 3). Classes not listed are only reported.
DEFAULT_TARGETS = {
    "static": 400.0,
    "auth": 300.0,
    "cheap": 400.0,
    "heavy": 4000.0,
    "vsub": 300.0,
    "vend": 15000.0,
}
ERROR_BUDGET = 0.001  # 0.1% of requests may be 5xx or timeouts


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q / 100.0
    low, high = int(pos), min(int(pos) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def parse_lines(stream: TextIO, run: str) -> list[dict[str, Any]]:
    """The generator's lines of one run; anything else on the stream is ignored."""
    rows = []
    for text in stream:
        text = text.strip()
        if not text.startswith("{"):
            continue
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if row.get("e") == "stress" and row.get("run") == run:
            rows.append(row)
    return rows


def analyse(rows: list[dict[str, Any]], targets: dict[str, float]) -> dict[str, Any]:
    times: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    statuses: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    aborts = [r.get("why") for r in rows if r.get("cls") == "abort"]
    for row in rows:
        cls, status = row.get("cls"), row.get("s")
        if not isinstance(cls, str) or not isinstance(status, int) or status == -1:
            continue
        times[cls].append(float(row.get("ms", 0.0)))
        statuses[cls][str(status)] += 1
        if status == 0 or status >= 500:
            errors[cls] += 1
    out: dict[str, Any] = {"aborts": aborts, "classes": {}}
    for cls in sorted(times):
        n = len(times[cls])
        p95 = round(percentile(times[cls], 95), 1)
        target = targets.get(cls)
        verdict = "NOT SEEN" if target is None else ("PASS" if p95 <= target else "FAIL")
        out["classes"][cls] = {
            "n": n,
            "p50": round(percentile(times[cls], 50), 1),
            "p95": p95,
            "p99": round(percentile(times[cls], 99), 1),
            "errors": errors[cls],
            "error_rate": round(errors[cls] / n, 5) if n else 0.0,
            "p95_target": target,
            "verdict": verdict,
            "statuses": dict(sorted(statuses[cls].items())),
        }
    total = sum(len(v) for k, v in times.items() if k != "health")
    bad = sum(v for k, v in errors.items() if k != "health")
    out["error_rate"] = round(bad / total, 5) if total else 0.0
    out["error_verdict"] = "PASS" if (bad / total if total else 0.0) <= ERROR_BUDGET else "FAIL"
    return out


def render(result: dict[str, Any], out: TextIO) -> None:
    print(
        f"{'class':<14}{'n':>7}{'p50':>9}{'p95':>9}{'p99':>9}{'err':>6}  target  verdict", file=out
    )
    for cls, row in result["classes"].items():
        target = "-" if row["p95_target"] is None else f"{row['p95_target']:.0f}"
        print(
            f"{cls:<14}{row['n']:>7}{row['p50']:>9}{row['p95']:>9}{row['p99']:>9}{row['errors']:>6}  {target:>6}  {row['verdict']}",
            file=out,
        )
    print(f"error rate {result['error_rate']:.3%}: {result['error_verdict']}", file=out)
    for why in result["aborts"]:
        print(f"ABORT: {why}", file=out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    parser.add_argument("files", nargs="*", help="JSON-line files (stdin when none)")
    parser.add_argument("--json", dest="json_out", help="write the numbers here")
    parser.add_argument(
        "--targets", default="", help="class=p95_ms,... to add to or change the defaults"
    )
    args = parser.parse_args(argv)
    targets = dict(DEFAULT_TARGETS)
    for part in filter(None, args.targets.split(",")):
        name, _, value = part.partition("=")
        targets[name] = float(value)
    rows: list[dict[str, Any]] = []
    for path in args.files or ["-"]:
        if path == "-":
            rows += parse_lines(sys.stdin, args.run)
        else:
            with open(path, encoding="utf-8") as handle:
                rows += parse_lines(handle, args.run)
    result = analyse(rows, targets)
    render(result, sys.stdout)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
