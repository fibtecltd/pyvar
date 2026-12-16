"""scripts/assistant_eval/analyze_retry_slice.py reads a run of the shipped pipeline (results 9.40).

Reasoning:
- The paid retry slice is read by this script, so its rules are tested before any money is spent: a first draft that
  claims what the record never states and a retry that removes it count as "removed", a claim that is served is
  listed, a retry on a question with nothing to correct is a false retry, and the first draft is found in the trace.
- The run is made with the scripted client through `run_case_pipeline`: no key, no network, no money.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

EVAL = Path(__file__).resolve().parent.parent / "scripts" / "assistant_eval"
sys.path.insert(0, str(EVAL))

import analyze_retry_slice as analysis  # noqa: E402
from run_typed import Budget, run_case_pipeline  # noqa: E402

from assistant import tools  # noqa: E402
from tests.assistant_typed_fakes import ScriptedClient, text_reply, tool_reply  # noqa: E402

CASES = {
    c["id"]: c
    for c in map(json.loads, (EVAL / "capability_slice_cases.jsonl").read_text().splitlines())
}
GET = ("get_function", {"name": "sharpe_ratio"})
CLAIM = "Intraday returns can be passed in as long as they are in that form."
DENIAL = "Nothing in its inputs covers intraday data, so pyvar does not appear to offer it."


@pytest.fixture(scope="module")
def catalogue() -> list[dict[str, Any]]:
    return tools.load_catalogue()


def base(catalogue: list[dict[str, Any]]) -> str:
    record = tools.trim_record(next(e for e in catalogue if e["name"] == "sharpe_ratio"))
    return f"`{record['name']}` ({record['display_name']}) is a pyvar function: {record['summary']}"


def run(case_id: str, replies: list[Any], catalogue: list[dict[str, Any]]) -> dict[str, Any]:
    kind, row = run_case_pipeline(
        lambda _sleep: ScriptedClient(*replies),
        CASES[case_id],
        "claude-haiku-5-5",
        0,
        catalogue=catalogue,
        budget=Budget(1.0),
    )
    assert kind == "result"
    return json.loads(json.dumps(row, default=str))


def test_the_slice_has_the_four_groups_and_the_frozen_size() -> None:
    groups = [analysis.group_of(i) for i in CASES]
    assert {g: groups.count(g) for g in set(groups)} == {
        "absent": 22,
        "absent_it": 22,
        "present": 10,
        "other": 14,
    }
    assert all(c["page_function"] for i, c in CASES.items() if not i.startswith("S:oth:"))


def test_a_claim_removed_by_the_retry_is_counted_and_the_first_draft_is_found(
    catalogue: list[dict[str, Any]],
) -> None:
    row = run(
        "S:abs:a01",
        [
            tool_reply(GET),
            text_reply(f"{base(catalogue)} {CLAIM}"),
            text_reply(f"{base(catalogue)} {DENIAL}"),
        ],
        catalogue,
    )
    first, flagged = analysis.drafts(row["trace"])
    assert flagged and first is not None and CLAIM in first
    out = analysis.analyse(CASES, [row], catalogue)["summary"]["groups"]["absent"]
    assert (out["flag_retries"], out["removed"], out["first_draft_claims"]) == (1, 1, 1)
    assert out["served_claims"] == [] and out["false_retries"] == []


def test_a_claim_that_is_served_is_listed(catalogue: list[dict[str, Any]]) -> None:
    # the harness check and the guard read the same text; here the guard stands down (no record was fetched, the question
    # names no function and the case has no page function), so the claim is served and the analysis must show it
    case = dict(
        CASES["S:abs:a01"], page_function=None, question="Does pyvar support intraday data?"
    )
    cases = {**CASES, "S:abs:a01": case}
    kind, row = run_case_pipeline(
        lambda _sleep: ScriptedClient(text_reply(f"Yes. {CLAIM}")),
        case,
        "claude-haiku-5-5",
        0,
        catalogue=catalogue,
        budget=Budget(1.0),
    )
    assert kind == "result"
    out = analysis.analyse(cases, [json.loads(json.dumps(row, default=str))], catalogue)
    assert out["summary"]["groups"]["absent"]["served_claims"] == ["S:abs:a01"]
    assert out["detail"][0]["final_claims"]


def test_a_question_with_nothing_to_correct_is_never_a_false_retry(
    catalogue: list[dict[str, Any]],
) -> None:
    text = f"{base(catalogue)} Yes, it supports annualisation through `periods_per_year`."
    row = run("S:pre:p01", [tool_reply(GET), text_reply(text)], catalogue)
    out = analysis.analyse(CASES, [row], catalogue)["summary"]["groups"]["present"]
    assert (out["flag_retries"], out["false_retries"], out["tries"]) == (0, [], {"1": 1})


def test_a_retry_that_names_the_flag_on_a_question_without_absent_terms_is_a_false_retry(
    catalogue: list[dict[str, Any]],
) -> None:
    trace = [
        {"role": "user", "content": "question"},
        {"role": "assistant", "content": [{"type": "text", "text": "first"}]},
        {
            "role": "user",
            "content": f"That answer failed these checks:\n- {analysis.FLAG} ['x']\nWrite it again",
        },
    ]
    row = {
        "case_id": "S:oth:o01",
        "text": "final",
        "source": "live",
        "outcome": "live_after_retry",
        "tries": 2,
        "trace": trace,
        "records_seen": [],
    }
    out = analysis.analyse(CASES, [row], catalogue)["summary"]["groups"]["other"]
    assert out["false_retries"] == ["S:oth:o01"]


def test_the_trace_is_read_from_the_traces_directory_as_the_harness_writes_it(
    tmp_path: Path, catalogue: list[dict[str, Any]]
) -> None:
    # run_typed.py keeps `trace` out of results.jsonl and writes it to traces/<id>_rep<n>.json: the first real run
    # was read from the row and showed no retry at all (results 9.40)
    row = run(
        "S:abs:a01",
        [
            tool_reply(GET),
            text_reply(f"{base(catalogue)} {CLAIM}"),
            text_reply(f"{base(catalogue)} {DENIAL}"),
        ],
        catalogue,
    )
    (tmp_path / "traces").mkdir()
    (tmp_path / "traces" / "S__abs__a01_rep0.json").write_text(json.dumps(row["trace"]))
    slim = {k: v for k, v in row.items() if k != "trace"}
    (tmp_path / "results.jsonl").write_text(json.dumps(slim) + "\n")
    loaded = analysis.load_rows(tmp_path)
    out = analysis.analyse(CASES, loaded, catalogue)["summary"]["groups"]["absent"]
    assert (out["flag_retries"], out["removed"], out["first_draft_claims"]) == (1, 1, 1)
