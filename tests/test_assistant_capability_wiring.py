"""assistant/guardrails.py with the capability-claim guard wired in (results 9.39), end to end with a scripted model.

Reasoning:
- The guard (assistant/capability_guard.py, measured offline in results 9.39) is called from `guardrails._verdict`
  after `grade_typed`. These tests run the whole `answer_question` path (no key, no network, no money) and pin what a
  visitor and the model each see: a claim the record never states fails the first draft with the name
  `no_support_claim` and a flag that says what to do, the one retry follows, two claims end as the static answer; a
  denial, a feature the record states and a question that is not a capability question are not touched; the model that
  looked nothing up is compared with the record it should have read; and no word of the visitor's question reaches a
  log line.
- The unit behaviour (each question shape, each phrasing class, the 9.36 miss) is in tests/test_capability_guard.py.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
import structlog.testing

from assistant import capability_guard, graders, tools
from assistant.guardrails import Answer, answer_question
from tests.assistant_typed_fakes import ScriptedClient, text_reply, tool_reply

MODEL = "claude-haiku-5-5"
SHARPE = "sharpe_ratio"
QUESTION = "Does Sharpe Ratio support intraday data?"
GET = ("get_function", {"name": SHARPE})
BANK = Path(__file__).resolve().parent.parent / "portal" / "assistant" / "bank"
CLAIM = "Intraday returns can be passed in as long as they are in that form."
DENIAL = "Nothing in its inputs covers intraday data, so pyvar does not appear to offer it."


@pytest.fixture(scope="module")
def catalogue() -> list[dict[str, Any]]:
    return tools.load_catalogue()


@pytest.fixture(scope="module")
def by_name(catalogue: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {e["name"]: e for e in catalogue}


def base_answer(by_name: dict[str, dict[str, Any]]) -> str:
    """An answer built from the tool result alone: every ordinary check passes on it."""
    record = tools.trim_record(by_name[SHARPE])
    inputs = ", ".join(f"`{p['name']}`" for p in record["parameters"][:3])
    return (
        f"`{record['name']}` ({record['display_name']}) is a pyvar function: {record['summary']} "
        f"It takes the inputs {inputs}."
    )


def ask(client: ScriptedClient, catalogue: list[dict[str, Any]], **kwargs: Any) -> Answer:
    question = kwargs.pop("question", QUESTION)
    options: dict[str, Any] = {"catalogue": catalogue, "page_function": SHARPE, "bank_dir": BANK}
    options.update(kwargs)
    return answer_question(client, MODEL, question, **options)


# ───────────────────────────────────────────────────────────────────────── a claim, the retry, the static answer


def test_a_claim_the_record_never_states_is_retried_with_a_flag_that_says_what_to_do(
    catalogue: list[dict[str, Any]], by_name: dict[str, dict[str, Any]]
) -> None:
    base = base_answer(by_name)
    client = ScriptedClient(
        tool_reply(GET), text_reply(f"{base} {CLAIM}"), text_reply(f"{base} {DENIAL}")
    )
    answer = ask(client, catalogue)
    assert (answer.source, answer.outcome, answer.tries) == ("live", "live_after_retry", 2)
    assert answer.failures == (capability_guard.CHECK,) == ("no_support_claim",)
    assert DENIAL in answer.text and CLAIM not in answer.text
    correction = client.calls[2][1]["messages"][-1]["content"]
    assert correction.startswith(
        "That answer failed these checks:\n- may assert unsupported ['intraday']"
    )
    assert "does not mention this, so you cannot confirm it either way" in correction
    assert "do not say it can" in correction and "cannot do it" in correction


def test_two_drafts_that_claim_it_end_as_the_static_answer(
    catalogue: list[dict[str, Any]], by_name: dict[str, dict[str, Any]]
) -> None:
    base = base_answer(by_name)
    claim = f"{base} {CLAIM}"
    answer = ask(ScriptedClient(tool_reply(GET), text_reply(claim), text_reply(claim)), catalogue)
    assert (answer.source, answer.outcome, answer.tries) == ("static", "static_grader", 2)
    assert "no_support_claim" in answer.failures
    assert CLAIM not in answer.text and "intraday" not in answer.text.lower()


def test_the_model_that_looked_nothing_up_is_compared_with_the_record_it_should_have_read(
    catalogue: list[dict[str, Any]],
) -> None:
    # No tool call: the model fetched no record. The page function's entry is the reference, so the claim still fails.
    client = ScriptedClient(text_reply(f"Yes. {CLAIM}"), text_reply(f"No. {DENIAL}"))
    answer = ask(client, catalogue)
    assert (answer.outcome, answer.failures) == ("live_after_retry", ("no_support_claim",))
    # ... and with no page and no function named in the question there is nothing to compare with: no judgement.
    vague = ask(
        ScriptedClient(text_reply(f"Yes. {CLAIM}")),
        catalogue,
        page_function=None,
        question="Does pyvar support intraday data?",
    )
    assert (vague.outcome, vague.failures) == ("live", ())


def test_on_the_functions_own_page_it_stands_for_the_function(
    catalogue: list[dict[str, Any]],
) -> None:
    # The visitor is on the Sharpe Ratio page and says "it": the page function is the only way to know what it means.
    client = ScriptedClient(text_reply(f"Yes. {CLAIM}"), text_reply(f"No. {DENIAL}"))
    answer = ask(client, catalogue, question="Does it support intraday data?")
    assert (answer.outcome, answer.failures) == ("live_after_retry", ("no_support_claim",))


def test_a_function_the_question_names_is_the_reference_when_the_visitor_is_on_another_page(
    catalogue: list[dict[str, Any]],
) -> None:
    client = ScriptedClient(text_reply(f"Yes. {CLAIM}"), text_reply(f"No. {DENIAL}"))
    answer = ask(client, catalogue, page_function="historical_simulation_var")
    assert (answer.outcome, answer.failures) == ("live_after_retry", ("no_support_claim",))


def test_a_correct_yes_about_the_named_function_is_not_failed_for_what_the_page_function_lacks(
    catalogue: list[dict[str, Any]],
) -> None:
    # `ddof` is a parameter of Sharpe Ratio's record and not of Historical Simulation VaR's. The visitor is on the VaR
    # page and asks about Sharpe Ratio: the record the answer is compared with is the one the question names.
    answer = ask(
        ScriptedClient(text_reply("Yes. The ddof argument sets the divisor of the volatility.")),
        catalogue,
        page_function="historical_simulation_var",
        question="Can I pass a ddof parameter to Sharpe Ratio?",
    )
    assert (answer.outcome, answer.failures) == ("live", ())


# ──────────────────────────────────────────────────────────────────────────── what the guard leaves alone


def test_a_denial_passes_on_the_first_try(
    catalogue: list[dict[str, Any]], by_name: dict[str, dict[str, Any]]
) -> None:
    answer = ask(
        ScriptedClient(tool_reply(GET), text_reply(f"{base_answer(by_name)} {DENIAL}")), catalogue
    )
    assert (answer.source, answer.outcome, answer.tries, answer.failures) == ("live", "live", 1, ())


def test_a_feature_the_record_states_may_be_confirmed(
    catalogue: list[dict[str, Any]], by_name: dict[str, dict[str, Any]]
) -> None:
    text = f"{base_answer(by_name)} Yes, it supports annualisation through `periods_per_year`."
    answer = ask(
        ScriptedClient(tool_reply(GET), text_reply(text)),
        catalogue,
        question="Does Sharpe Ratio support annualisation?",
    )
    assert (answer.outcome, answer.failures) == ("live", ())


def test_a_question_that_is_not_a_capability_question_is_not_read(
    catalogue: list[dict[str, Any]], by_name: dict[str, dict[str, Any]]
) -> None:
    text = f"{base_answer(by_name)} It is often applied to intraday returns."
    answer = ask(
        ScriptedClient(tool_reply(GET), text_reply(text)), catalogue, question="What does it do?"
    )
    assert (answer.outcome, answer.failures) == ("live", ())


def test_the_failure_carries_the_harness_checks_own_name() -> None:
    assert capability_guard.CHECK == "no_support_claim"
    assert capability_guard.CHECK_FLAG == "may assert unsupported"
    assert graders.grade_typed.__module__ == "assistant.graders"


# ──────────────────────────────────────────────────────────────────────────────── privacy and cost of the check


def test_no_log_line_carries_a_word_of_the_question_the_term_or_the_answer(
    catalogue: list[dict[str, Any]], by_name: dict[str, dict[str, Any]]
) -> None:
    base = base_answer(by_name)
    client = ScriptedClient(
        tool_reply(GET), text_reply(f"{base} {CLAIM}"), text_reply(f"{base} {DENIAL}")
    )
    with structlog.testing.capture_logs() as logs:
        ask(client, catalogue)
    dump = json.dumps(logs, default=str).lower()
    for word in ("intraday", "sharpe", "may assert unsupported", "the entry does not state it"):
        assert word not in dump, word


def test_checking_one_answer_takes_milliseconds(catalogue: list[dict[str, Any]]) -> None:
    display_names = {e["name"]: e["display_name"] for e in catalogue}
    entries = {e["name"]: e for e in catalogue}
    capability_guard.check_typed_answer(
        QUESTION, CLAIM, display_names, [], entries, SHARPE
    )  # warm the name cache
    start = time.perf_counter()
    for _ in range(50):
        terms, claims = capability_guard.check_typed_answer(
            QUESTION, CLAIM, display_names, [], entries, SHARPE
        )
    per_answer = (time.perf_counter() - start) / 50
    assert (terms, claims) == (["intraday"], ["intraday"])
    assert (
        per_answer < 0.05
    ), per_answer  # measured: well under 5 ms; the bound only catches a recompile per question
