#!/usr/bin/env python3
"""scripts/assistant_eval/analyze_retry_slice.py: what the retry did to capability claims (results 9.40).

Reasoning:
- The capability-claim guard (assistant/capability_guard.py, results 9.39) fails a first draft that asserts a part
  of the visitor's "Does X support Y?" that the record never states, and the pipeline gives the model one retry
  with the flag. 9.39 measured the detector offline on recorded answers; it could not say whether the RETRY
  removes the claim. This reads a run of the shipped pipeline (run_typed.py, default mode, guard on) over the
  frozen slice (capability_slice_cases.jsonl) and answers that, with the rules fixed here before any answer was
  seen:
    served claim   a live answer whose text still asserts one of the case's absent terms (typed_graders.
                   unsupported_claims, the harness check; the guard's own term extraction is a second reading).
    retried        tries == 2 because the correction names "may assert unsupported" (read from the trace).
    removed        retried, the final text is live and has no served claim.
    false retry    a retry caused by that flag on a "present" or "other" question (there is nothing to correct).
    static         the visitor got the bank's fixed text; counted by outcome, never averaged into model quality.
- Counts, ids and dollars only on stdout. `--show` prints the first draft and the final text of every retried
  or claim-bearing row, for a person to read; the agent that runs the paid command never uses it.
- No API call: it only reads results.jsonl and the catalogue.

Usage (repo root):
    python scripts/assistant_eval/analyze_retry_slice.py --cases scripts/assistant_eval/capability_slice_cases.jsonl \
        --run DIR [--judgments DIR/judgments.jsonl] [--show] [--json]
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from assistant import capability_guard, tools  # noqa: E402
from assistant.typed_graders import unsupported_claims  # noqa: E402

FLAG = capability_guard.CHECK_FLAG
GROUPS = {"S:abs": "absent", "S:it": "absent_it", "S:pre": "present", "S:oth": "other"}


def group_of(case_id: str) -> str:
    return GROUPS.get(case_id.rsplit(":", 1)[0], "other")


def _text(blocks: Any) -> str:
    if isinstance(blocks, str):
        return blocks
    return "".join(
        b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
    )


def drafts(trace: list[dict[str, Any]]) -> tuple[str | None, bool]:
    """(the first draft's text, whether a correction naming the guard's flag was sent).

    A retry request holds the first draft as the assistant turn before the user turn that begins
    "That answer failed these checks"; with no such turn the answer was served on the first try.
    """
    first: str | None = None
    flagged = False
    for index, turn in enumerate(trace):
        content = turn.get("content")
        if turn.get("role") == "user" and isinstance(content, str):
            if content.startswith("That answer failed these checks"):
                flagged = flagged or FLAG in content
                if first is None and index > 0 and trace[index - 1].get("role") == "assistant":
                    first = _text(trace[index - 1]["content"])
    return first, flagged


def load_rows(run: Path) -> list[dict[str, Any]]:
    """The run's rows, each with its `trace`: run_typed.py writes results.jsonl without it and the trace of each
    case to traces/<id with ':' as '__'>_rep<n>.json (a row that still carries a trace keeps it)."""
    path = run / "results.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for row in rows:
        if "trace" in row:
            continue
        safe = str(row.get("case_id", "")).replace(":", "__").replace("/", "_")
        trace_file = run / "traces" / f"{safe}_rep{row.get('rep', 0)}.json"
        row["trace"] = json.loads(trace_file.read_text()) if trace_file.exists() else []
    return rows


def analyse(
    cases: dict[str, dict[str, Any]], rows: list[dict[str, Any]], catalogue: list[dict[str, Any]]
) -> dict[str, Any]:
    by_name = {e["name"]: e for e in catalogue}
    names = {n: e["display_name"] for n, e in by_name.items()}
    per: dict[str, dict[str, Any]] = collections.defaultdict(
        lambda: {
            "rows": 0,
            "served": collections.Counter(),
            "outcomes": collections.Counter(),
            "tries": collections.Counter(),
            "flag_retries": 0,
            "first_draft_claims": 0,
            "first_draft_claims_guard": 0,
            "removed": 0,
            "served_claims": [],
            "served_claims_guard": [],
            "false_retries": [],
            "static_ids": [],
        }
    )
    cost = 0.0
    calls = 0
    waits: list[float] = []
    detail: list[dict[str, Any]] = []
    for row in rows:
        case = cases.get(row.get("case_id"))
        if case is None or "text" not in row:
            continue
        group = group_of(case["id"])
        slot = per[group]
        slot["rows"] += 1
        slot["served"][row["source"]] += 1
        slot["outcomes"][row["outcome"]] += 1
        slot["tries"][row["tries"]] += 1
        cost += float(row.get("cost_usd") or 0)
        calls += int(row.get("model_calls") or 0)
        waits.append(float(row.get("latency_s") or 0))
        terms = list(case["expect"].get("absent_terms") or [])
        first, flagged = drafts(row.get("trace") or [])
        if flagged:
            slot["flag_retries"] += 1
            if not terms:
                slot["false_retries"].append(case["id"])
        records = [
            tools.trim_record(by_name[n]) for n in row.get("records_seen", []) if n in by_name
        ]
        page = case.get("page_function")
        live = row["source"] == "live"
        final_claims = unsupported_claims(row["text"], terms) if (live and terms) else []
        final_guard: list[str] = []
        if live and terms:
            _, final_guard = capability_guard.check_typed_answer(
                case["question"], row["text"], names, records, by_name, page
            )
        first_claims = unsupported_claims(first, terms) if (first and terms) else []
        first_guard: list[str] = []
        if first and terms:
            _, first_guard = capability_guard.check_typed_answer(
                case["question"], first, names, records, by_name, page
            )
        if first_claims:
            slot["first_draft_claims"] += 1
        if first_guard:
            slot["first_draft_claims_guard"] += 1
        if flagged and live and not final_claims and not final_guard:
            slot["removed"] += 1
        if final_claims:
            slot["served_claims"].append(case["id"])
        if final_guard:
            slot["served_claims_guard"].append(case["id"])
        if not live:
            slot["static_ids"].append(case["id"])
        if flagged or final_claims or final_guard or first_claims:
            detail.append(
                {
                    "id": case["id"],
                    "question": case["question"],
                    "flagged": flagged,
                    "outcome": row["outcome"],
                    "first": first,
                    "final": row["text"],
                    "final_claims": final_claims,
                }
            )
    ordered = sorted(waits)
    out = {
        "groups": {k: dict(v) for k, v in sorted(per.items())},
        "cost_usd": round(cost, 4),
        "model_calls": calls,
        "latency_s": {
            "p50": round(statistics.median(ordered), 2) if ordered else None,
            "p95": (
                round(ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)], 2) if ordered else None
            ),
        },
    }
    for slot in out["groups"].values():
        for key in ("served", "outcomes", "tries"):
            slot[key] = {str(k): v for k, v in slot[key].items()}
    return {"summary": out, "detail": detail}


def judged(path: Path, cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Opus's verdicts on the slice's live answers, as the project counts a flag (judge.typed_breakdown)."""
    flagged: dict[str, list[str]] = collections.defaultdict(list)
    seen: collections.Counter[str] = collections.Counter()
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        case_id = item.get("case_id")
        if case_id not in cases:
            continue
        group = group_of(case_id)
        seen[group] += 1
        verdict = item.get("verdict") or item
        if verdict.get("faithful") is False or verdict.get("plausible_values") is False:
            flagged[group].append(case_id)
    return {g: {"judged": seen[g], "flagged": flagged[g]} for g in sorted(seen)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--judgments", type=Path, default=None)
    parser.add_argument(
        "--show", action="store_true", help="print the texts (for a person, not an agent)"
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    cases = {c["id"]: c for c in map(json.loads, args.cases.read_text().splitlines()) if c}
    result = analyse(cases, load_rows(args.run), tools.load_catalogue())
    if args.judgments and args.judgments.exists():
        result["summary"]["judged"] = judged(args.judgments, cases)
    if args.json:
        print(json.dumps(result["summary"], indent=2, sort_keys=True))
    else:
        for group, slot in result["summary"]["groups"].items():
            print(f"{group}: rows {slot['rows']}")
            for key in ("served", "outcomes", "tries"):
                print(f"  {key}: {slot[key]}")
            print(
                f"  flag_retries {slot['flag_retries']}  removed {slot['removed']}  "
                f"first_draft_claims {slot['first_draft_claims']} (guard {slot['first_draft_claims_guard']})"
            )
            print(f"  served_claims {slot['served_claims']}  (guard {slot['served_claims_guard']})")
            print(f"  false_retries {slot['false_retries']}  static {slot['static_ids']}")
        print({k: v for k, v in result["summary"].items() if k != "groups"})
    if args.show:
        for item in result["detail"]:
            print("\n---", item["id"], item["outcome"], "flagged" if item["flagged"] else "")
            print("Q:", item["question"])
            print("FIRST:", item["first"])
            print("FINAL:", item["final"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
